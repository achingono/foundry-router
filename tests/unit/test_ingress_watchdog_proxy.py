"""Origin inspection and downstream HTTP framing share a complete response lifecycle."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import h11
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/quality"))

from ingress_watchdog.proxy import ProxyProcess


class OriginReader:
    def __init__(self, raw: bytes) -> None:
        # Fragment headers, JSON, SSE frames and chunk-size lines independently.
        self.chunks = [raw[n : n + 7] for n in range(0, len(raw), 7)]

    async def read(self, _maximum: int) -> bytes:
        return self.chunks.pop(0) if self.chunks else b""


class RunnerWriter:
    def __init__(self, *, fail_body: bool = False) -> None:
        self.raw = bytearray()
        self.writes = 0
        self.fail_body = fail_body

    def write(self, data: bytes) -> None:
        self.writes += 1
        if self.fail_body and self.writes > 1:
            raise OSError("synthetic downstream failure")
        self.raw.extend(data)

    async def drain(self) -> None:
        return None


def response_body(stream: bool) -> bytes:
    completed = {
        "status": "completed",
        "usage": {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5},
    }
    if not stream:
        return json.dumps(completed, separators=(",", ":")).encode()
    delta = {"type": "response.output_text.delta", "delta": "synthetic"}
    terminal = {"type": "response.completed", "response": completed}
    return (
        b": keepalive\n\nevent: response.output_text.delta\ndata: "
        + json.dumps(delta, separators=(",", ":")).encode()
        + b"\n\nevent: response.completed\ndata: "
        + json.dumps(terminal, separators=(",", ":")).encode()
        + b"\n\n"
    )


def origin_response(body: bytes, *, stream: bool, chunked: bool) -> bytes:
    content_type = b"text/event-stream" if stream else b"application/json"
    head = b"HTTP/1.1 200 OK\r\nContent-Type: " + content_type + b"\r\n"
    if not chunked:
        return head + b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body
    chunks = [body[n : n + 11] for n in range(0, len(body), 11)]
    framed = b"".join(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n" for chunk in chunks)
    return head + b"Transfer-Encoding: chunked\r\n\r\n" + framed + b"0\r\n\r\n"


def decode_runner_response(raw: bytes) -> tuple[h11.Response, bytes]:
    connection = h11.Connection(h11.CLIENT)
    connection.send(
        h11.Request(
            method="POST", target="/openai/v1/responses", headers=[("Host", "gateway.invalid")]
        )
    )
    connection.send(h11.EndOfMessage())
    connection.receive_data(raw)
    head = connection.next_event()
    assert isinstance(head, h11.Response)
    body = bytearray()
    while True:
        event = connection.next_event()
        if isinstance(event, h11.Data):
            body.extend(event.data)
        elif isinstance(event, h11.EndOfMessage):
            return head, bytes(body)
        else:
            pytest.fail(f"downstream response did not complete: {type(event).__name__}")


def process_with_witness(monkeypatch):
    process = object.__new__(ProxyProcess)
    evidence = []
    events = []
    monkeypatch.setattr(process, "_trusted_sample", lambda: SimpleNamespace(utc_ns=123))

    def witness(_packet, _case, _permit, value):
        evidence.append(value)
        return b"synthetic-signed-witness"

    async def emit(kind, signed, context):
        events.append((kind, signed, context))

    monkeypatch.setattr(process, "_gateway_witness", witness)
    monkeypatch.setattr(process, "_emit", emit)
    return process, evidence, events


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("chunked", [False, True])
async def test_origin_body_is_h11_framed_and_witnessed(monkeypatch, stream, chunked):
    process, evidence, events = process_with_witness(monkeypatch)
    body = response_body(stream)
    reader = OriginReader(origin_response(body, stream=stream, chunked=chunked))
    writer = RunnerWriter()
    case = SimpleNamespace(
        case_id="synthetic-case", stream=stream, max_input_tokens=10, max_output_tokens=10
    )
    await process._stream_origin_response(
        SimpleNamespace(), case, SimpleNamespace(), reader, writer
    )
    head, received = decode_runner_response(bytes(writer.raw))
    assert received == body
    headers = dict(head.headers)
    assert headers[b"connection"] == b"close"
    if stream or chunked:
        assert headers[b"transfer-encoding"] == b"chunked"
        assert bytes(writer.raw).endswith(b"0\r\n\r\n")
    else:
        assert headers[b"content-length"] == str(len(body)).encode()
    assert len(evidence) == 1
    assert evidence[0].response_sha256 == hashlib.sha256(body).hexdigest()
    assert evidence[0].completed and evidence[0].clean_eof
    assert (evidence[0].input_tokens, evidence[0].output_tokens) == (3, 2)
    assert events == [
        ("case-completed", b"synthetic-signed-witness", {"case_id": "synthetic-case"})
    ]


@pytest.mark.asyncio
async def test_downstream_write_failure_keeps_origin_inspection_and_witness(monkeypatch):
    process, evidence, events = process_with_witness(monkeypatch)
    body = response_body(True)
    reader = OriginReader(origin_response(body, stream=True, chunked=True))
    writer = RunnerWriter(fail_body=True)
    case = SimpleNamespace(
        case_id="synthetic-case", stream=True, max_input_tokens=10, max_output_tokens=10
    )
    await process._stream_origin_response(
        SimpleNamespace(), case, SimpleNamespace(), reader, writer
    )
    assert len(evidence) == len(events) == 1
    assert evidence[0].response_sha256 == hashlib.sha256(body).hexdigest()
    assert evidence[0].clean_eof
