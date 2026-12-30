"""No-provider measurements of current Azure intake helpers and copy candidates.

``run`` uses a cached image, an internal Docker network, an independent mock,
and a separate internal-network generator/readiness observer. ``worker`` overrides
only the benchmark's byte ceiling; no production configuration is changed.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import hashlib
import http.client
import json
import multiprocessing
import os
import platform
import queue
import re
import resource
import stat
import struct
import subprocess
import sys
import tempfile
import time
import uuid
import zlib
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.requests import ClientDisconnect

from foundry_router.api.adapters.azure import AzureAdapter
from foundry_router.api.adapters.google_schema import load_bounded_json
from foundry_router.api.common import request_body
from foundry_router.config import Settings
from foundry_router.credit import estimate_request_cost_checked

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable, Iterator

    from starlette.types import Message

MAX_CONTENT_BYTES = 512 * 1024 * 1024
MAX_WIRE_BYTES = 1024 * 1024 * 1024
MEMORY_BYTES = 8 * 1024 * 1024 * 1024
NATIVE_MEMORY_BYTES = 6 * 1024 * 1024 * 1024
MAX_TEXT_FIXTURE_BYTES = 8 * 1024 * 1024
FIXTURE_KINDS = ("image", "image-unicode", "image-unicode-escaped", "text-unicode")
_ORDINARY_INSTRUCTIONS = "x" * 8192 + ' café 中文 \\ " 😀'
_ORDINARY_METADATA = {"note": 'café 中文 \\ " 😀'}
PNG_CHUNK_BYTES = 768 * 1024
MEMORY_FRACTION = 0.70
READINESS_SECONDS = 2.0
INTAKE_SECONDS = 120.0
RUN_SECONDS = 240
DOCKER_SECONDS = 30
MAX_RESULT_BYTES = 64 * 1024
MIN_CONTENT_BYTES = 128
PNG_CHUNK_OVERHEAD = 12
MAX_CID_FILE_BYTES = 128
IO_CHUNK_BYTES = 1024 * 1024
SMALL_PARITY_BYTES = 1024 * 1024
SCRATCH_BYTES = 2304 * 1024 * 1024
_SCRATCH_ROOT = Path("/scratch")
_SCRATCH_OPTIONS = "rw,noexec,nosuid,nodev,size=2304m,mode=1777"
HTTP_OK = 200
MAX_READY_SAMPLES = 10000
CPU_NANOS = 4_000_000_000
MOCK_MEMORY_BYTES = 256 * 1024 * 1024
DRIVER_MEMORY_BYTES = 512 * 1024 * 1024
AUXILIARY_CPU_NANOS = 1_000_000_000
PIDS_LIMIT = 32
OUTPUT_TOKENS = 8
SPOOL_FILE_MODE = 0o600
_SCRIPT_PATH = str(Path(__file__).resolve())
_DISPATCH_FILE = Path("/control/dispatch")
_WORKER_ORIGIN = "http://worker:8000"
OWNER_MODE = 0o700
MODES = ("current", "minimal", "minimal-thread", "process-spool")
_CID = re.compile(r"^[0-9a-f]{64}$")
_PINNED_IMAGE = re.compile(r"^[A-Za-z0-9._:/-]+@sha256:[0-9a-f]{64}$")
_MOCK_URL = "http://mock:8000/consume"
_MODEL = "benchmark-model"
_DEPLOYMENT = "benchmark-physical"


class BenchmarkError(ValueError):
    """A bounded benchmark prerequisite or operation failed."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise BenchmarkError(message)


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png_chunks(content_bytes: int) -> Iterator[bytes]:
    """A valid one-pixel PNG padded with bounded ancillary chunks, never a giant buffer."""
    if not MIN_CONTENT_BYTES <= content_bytes <= MAX_CONTENT_BYTES:
        raise BenchmarkError("PNG content size is outside the benchmark envelope")
    header = b"\x89PNG\r\n\x1a\n" + _png_chunk(
        b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    )
    ending = _png_chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\xff")) + _png_chunk(b"IEND", b"")
    remaining = content_bytes - len(header) - len(ending)
    if not PNG_CHUNK_OVERHEAD <= remaining <= MAX_CONTENT_BYTES:
        raise BenchmarkError("PNG content size is outside the benchmark envelope")
    yield header
    while remaining:
        count = min(PNG_CHUNK_BYTES, remaining - PNG_CHUNK_OVERHEAD)
        if 0 < remaining - count - PNG_CHUNK_OVERHEAD < PNG_CHUNK_OVERHEAD:
            count -= PNG_CHUNK_OVERHEAD
        yield _png_chunk(b"beNc", bytes(count))
        remaining -= count + PNG_CHUNK_OVERHEAD
    yield ending


def base64_chunks(chunks: Iterator[bytes]) -> Iterator[bytes]:
    carry = b""
    for part in chunks:
        combined = carry + part
        boundary = len(combined) // 3 * 3
        if boundary:
            yield base64.b64encode(combined[:boundary])
        carry = combined[boundary:]
    if carry:
        yield base64.b64encode(carry)


def fixture_edges(*, model_last: bool, fixture_kind: str = "image") -> tuple[bytes, bytes]:
    require(fixture_kind in FIXTURE_KINDS, "Unsupported benchmark fixture")
    model = b'"model":"benchmark-model",'
    prefix = b"{" + (b"" if model_last else model)
    if fixture_kind == "text-unicode":
        prefix += b'"input":"'
        suffix = b'"'
    else:
        prefix += (
            b'"input":[{"role":"user","content":[{"type":"input_image",'
            b'"image_url":"data:image/png;base64,'
        )
        suffix = b'"}]}]'
    if fixture_kind in {"image-unicode", "image-unicode-escaped"}:
        extra = json.dumps(
            {"instructions": _ORDINARY_INSTRUCTIONS, "metadata": _ORDINARY_METADATA},
            ensure_ascii=fixture_kind == "image-unicode-escaped",
            separators=(",", ":"),
        ).encode("utf-8")
        suffix += b"," + extra[1:-1]
    suffix += b',"max_output_tokens":8,"stream":false'
    suffix += b',"model":"benchmark-model"}' if model_last else b"}"
    return prefix, suffix


def fixture_size(content_bytes: int, *, model_last: bool, fixture_kind: str = "image") -> int:
    require(MIN_CONTENT_BYTES <= content_bytes <= MAX_CONTENT_BYTES, "Fixture size is restricted")
    prefix, suffix = fixture_edges(model_last=model_last, fixture_kind=fixture_kind)
    if fixture_kind == "text-unicode":
        require(
            MIN_CONTENT_BYTES <= content_bytes <= MAX_TEXT_FIXTURE_BYTES,
            "Text fixture size is restricted",
        )
        payload_bytes = content_bytes
    else:
        payload_bytes = 4 * ((content_bytes + 2) // 3)
    return len(prefix) + payload_bytes + len(suffix)


def fixture_chunks(
    content_bytes: int, *, model_last: bool, fixture_kind: str = "image"
) -> Iterator[bytes]:
    fixture_size(content_bytes, model_last=model_last, fixture_kind=fixture_kind)
    prefix, suffix = fixture_edges(model_last=model_last, fixture_kind=fixture_kind)
    yield prefix
    if fixture_kind == "text-unicode":
        ending = "😀".encode()
        remaining = content_bytes - len(ending)
        while remaining:
            count = min(remaining, IO_CHUNK_BYTES)
            yield b"x" * count
            remaining -= count
        yield ending
    else:
        yield from base64_chunks(png_chunks(content_bytes))
    yield suffix


def benchmark_settings(max_wire_bytes: int) -> Settings:
    """Synthetic settings; model_copy is an explicit benchmark-only ceiling override."""
    settings = Settings(  # type: ignore[call-arg]  # Pydantic private kw disables .env input.
        _env_file=None,
        backends_json=json.dumps(
            {
                "mock": {
                    "endpoint": "https://mock.example.invalid",
                    "credential": "benchmark-only",
                    "deployment": _DEPLOYMENT,
                }
            }
        ),
        models_json=json.dumps({_MODEL: {"backends": {"mock": 1.0}}}),
        pricing_json=json.dumps({_MODEL: {"input_per_million": 10.0, "output_per_million": 30.0}}),
        client_api_keys_json='["benchmark-only"]',
        admin_api_keys_json='["benchmark-admin-only"]',
        backend_cycle_start_day_json="{}",
        backend_cycle_allowance_usd_json="{}",
        backend_initial_estimated_remaining_usd_json="{}",
    )
    return settings.model_copy(update={"max_request_body_bytes": max_wire_bytes})


def _minimal_parse(
    raw: bytearray, max_wire_bytes: int, timings: dict[str, float] | None = None
) -> dict[str, Any]:
    started = time.monotonic()
    text = raw.decode("utf-8")
    raw.clear()
    decoded = time.monotonic()
    body = load_bounded_json(text, max_bytes=max_wire_bytes)
    del text
    if timings is not None:
        timings.update(
            {
                "decode_seconds": decoded - started,
                "strict_parse_seconds": time.monotonic() - decoded,
            }
        )
    if not isinstance(body, dict) or not isinstance(body.get("model"), str):
        raise BenchmarkError("Benchmark requires an object with a model")
    if "stream" in body and not isinstance(body["stream"], bool):
        raise BenchmarkError("Benchmark requires a boolean stream flag")
    return body


async def minimal_intake(
    request: Request, max_wire_bytes: int, *, thread: bool, timings: dict[str, float] | None = None
) -> dict[str, Any]:
    raw = bytearray()
    async for chunk in request.stream():
        if len(chunk) > max_wire_bytes - len(raw):
            raise BenchmarkError("Benchmark input exceeded its wire ceiling")
        raw.extend(chunk)
    if thread:
        return await asyncio.to_thread(_minimal_parse, raw, max_wire_bytes, timings)
    return _minimal_parse(raw, max_wire_bytes, timings)


def memory_observation() -> dict[str, int | None]:
    def read_number(names: tuple[str, ...]) -> int | None:
        for name in names:
            path = Path(name)
            if path.exists():
                return int(path.read_text().strip())
        return None

    memory_stat: dict[str, int] = {}
    memory_path = Path("/sys/fs/cgroup/memory.stat")
    if memory_path.exists():
        for line in memory_path.read_text().splitlines():
            key, value = line.split()
            if key in {"file", "shmem", "anon"}:
                memory_stat[key] = int(value)
    return {
        "cgroup_file_bytes": memory_stat.get("file"),
        "cgroup_shmem_bytes": memory_stat.get("shmem"),
        "cgroup_anon_bytes": memory_stat.get("anon"),
        "cgroup_peak_bytes": read_number(
            ("/sys/fs/cgroup/memory.peak", "/sys/fs/cgroup/memory/memory.max_usage_in_bytes")
        ),
        "cgroup_limit_bytes": read_number(
            ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes")
        ),
        "process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }


def _upstream(
    body: dict[str, Any], timings: dict[str, float]
) -> tuple[dict[str, Any], dict[str, Any]]:
    require(body.get("model") == _MODEL, "Unexpected benchmark model")
    settings = benchmark_settings(MAX_WIRE_BYTES)
    started = time.monotonic()
    estimate = estimate_request_cost_checked(
        model=_MODEL, operation="responses", body=body, pricing=settings.pricing, settings=settings
    )
    require(estimate is not None, "Current conservative estimator failed")
    assert estimate is not None
    estimated = time.monotonic()
    upstream = AzureAdapter().build_upstream_body(
        "responses", body, deployment=_DEPLOYMENT, default_output_tokens=8
    )
    timings.update(
        {"estimate_seconds": estimated - started, "rewrite_seconds": time.monotonic() - estimated}
    )
    return upstream, {
        "rewritten_model": upstream["model"] == _DEPLOYMENT,
        "estimated_input_tokens": estimate.input_tokens,
        "estimated_cost_usd": estimate.estimated_cost_usd,
    }


def _httpx_encoded(body: dict[str, Any]) -> bytes:
    return httpx.Request("POST", _MOCK_URL, json=body).content


def _encoding_preflight(body: dict[str, Any], wire_bytes: int, limit: int) -> int:
    if wire_bytes <= SMALL_PARITY_BYTES:
        bound = wire_bytes * 6 + 4096
    else:
        fields = {"model", "input", "max_output_tokens", "stream"}
        require(
            set(body) in (fields, fields | {"instructions", "metadata"}),
            "Giant fixture shape is restricted",
        )
        require(
            body.get("model") in {_MODEL, _DEPLOYMENT}
            and body.get("max_output_tokens") == OUTPUT_TOKENS
            and body.get("stream") is False,
            "Giant fixture scalar metadata is restricted",
        )
        if "instructions" in body:
            require(
                body["instructions"] == _ORDINARY_INSTRUCTIONS
                and body["metadata"] == _ORDINARY_METADATA,
                "Giant fixture Unicode metadata is restricted",
            )
        items = body.get("input")
        if isinstance(items, str):
            require(
                "instructions" not in body
                and len(items) <= MAX_TEXT_FIXTURE_BYTES
                and re.fullmatch("x*😀", items) is not None,
                "Large text fixture is restricted",
            )
            # ASCII x plus one final astral scalar: default HTTPX emits two escapes.
            bound = (
                len(_httpx_encoded({**body, "input": ""})) + len(items) - 1 + len(b"\\ud83d\\ude00")
            )
        else:
            require(
                isinstance(items, list) and len(items) == 1 and isinstance(items[0], dict),
                "Giant fixture input is restricted",
            )
            assert isinstance(items, list)
            item = items[0]
            blocks = item.get("content")
            require(
                set(item) == {"role", "content"}
                and item.get("role") == "user"
                and isinstance(blocks, list)
                and len(blocks) == 1
                and isinstance(blocks[0], dict),
                "Giant fixture content is restricted",
            )
            block = blocks[0]
            image = block.get("image_url")
            require(
                set(block) == {"type", "image_url"}
                and block.get("type") == "input_image"
                and isinstance(image, str)
                and re.fullmatch(r"data:image/png;base64,[A-Za-z0-9+/]*={0,2}", image) is not None,
                "Giant fixture requires canonical ASCII image data",
            )
            empty = {
                **body,
                "input": [{"role": "user", "content": [{"type": "input_image", "image_url": ""}]}],
            }
            bound = len(_httpx_encoded(empty)) + len(image)
    require(bound <= limit, "Encoded fixture preflight exceeds output bound")
    return bound


def _owned_spool_path(path: Path) -> None:
    require(
        path.is_absolute() and not path.is_symlink() and path.is_file(),
        "Spool file identity differs",
    )
    info = path.stat()
    require(
        info.st_uid == os.getuid()
        and stat.S_IMODE(info.st_mode) == SPOOL_FILE_MODE
        and info.st_nlink == 1,
        "Spool file ownership differs",
    )
    parent = path.parent
    require(
        not parent.is_symlink()
        and parent.stat().st_uid == os.getuid()
        and stat.S_IMODE(parent.stat().st_mode) == OWNER_MODE,
        "Spool directory ownership differs",
    )


def _write_all(handle: Any, data: bytes | memoryview) -> None:
    view = memoryview(data)
    while view:
        count = handle.write(view)
        require(type(count) is int and 0 < count <= len(view), "Incomplete spool write")
        view = view[count:]


def process_child(
    input_path: Path, output_path: Path, deadline: float, limit: int = MAX_WIRE_BYTES
) -> dict[str, Any]:
    """Pure helper work: no child network call, body IPC or runtime configuration."""
    phases: dict[str, float] = {}
    result: dict[str, Any] = {
        "child_pid": os.getpid(),
        "child_phases": phases,
        "child_started_monotonic": time.monotonic(),
    }
    stage = "child_read"
    try:
        _owned_spool_path(input_path)
        _owned_spool_path(output_path)
        require(
            input_path.parent == output_path.parent and input_path != output_path,
            "Spool pair identity differs",
        )
        raw = bytearray()
        started = time.monotonic()
        require(started < deadline, "Child deadline")
        with os.fdopen(os.open(input_path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as handle:
            while chunk := handle.read(IO_CHUNK_BYTES):
                require(len(chunk) <= limit - len(raw), "Input spool exceeds its bound")
                raw.extend(chunk)
                require(time.monotonic() < deadline, "Child deadline")
        del chunk
        wire_bytes = len(raw)
        phases["read_seconds"] = time.monotonic() - started
        stage = "child_parse"
        body = _minimal_parse(raw, limit, phases)
        del raw
        require(time.monotonic() < deadline, "Child deadline")
        stage = "child_estimate_rewrite"
        upstream, metrics = _upstream(body, phases)
        result.update(metrics)
        stage = "child_preflight"
        started = time.monotonic()
        _encoding_preflight(upstream, wire_bytes, limit)
        phases["preflight_seconds"] = time.monotonic() - started
        require(time.monotonic() < deadline, "Child deadline")
        stage = "child_encoding"
        started = time.monotonic()
        encoded = _httpx_encoded(upstream)
        phases["encoding_seconds"] = time.monotonic() - started
        require(len(encoded) <= limit, "Encoded spool exceeds its bound")
        del body, upstream
        stage = "child_output_write"
        started = time.monotonic()
        digest = hashlib.sha256()
        with os.fdopen(
            os.open(output_path, os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW), "wb"
        ) as handle:
            view = memoryview(encoded)
            for offset in range(0, len(view), IO_CHUNK_BYTES):
                piece = view[offset : offset + IO_CHUNK_BYTES]
                digest.update(piece)
                _write_all(handle, piece)
                require(time.monotonic() < deadline, "Child deadline")
        phases["output_write_close_seconds"] = time.monotonic() - started
        result.update(
            {
                "wire_bytes": wire_bytes,
                "encoded_bytes": len(encoded),
                "upstream_sha256": digest.hexdigest(),
                "child_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            }
        )
    except (ValueError, OSError) as exc:
        result.update({"pipeline_error": type(exc).__name__, "failure_stage": stage})
    return result


async def _finish_task(task: asyncio.Task[Any]) -> Any:
    """Repeated cancellation cannot abandon a still-live owned operation."""
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            continue
    return task.result()


async def _completed_io(function: Callable[..., Any], *arguments: Any) -> Any:
    task = asyncio.create_task(asyncio.to_thread(function, *arguments))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await _finish_task(task)
        raise


async def _metadata_read(stream: asyncio.StreamReader) -> dict[str, Any]:
    raw = bytearray()
    while chunk := await stream.read(4096):
        require(len(chunk) <= MAX_RESULT_BYTES - len(raw), "Child metadata exceeded its bound")
        raw.extend(chunk)
    data = load_bounded_json(raw.decode("utf-8"), max_bytes=MAX_RESULT_BYTES)
    allowed = {
        "child_pid",
        "child_started_monotonic",
        "child_peak_rss_kib",
        "child_phases",
        "rewritten_model",
        "estimated_input_tokens",
        "estimated_cost_usd",
        "wire_bytes",
        "encoded_bytes",
        "upstream_sha256",
        "pipeline_error",
        "failure_stage",
    }
    require(isinstance(data, dict) and set(data) <= allowed, "Child metadata shape differs")
    return dict(data)


class SpoolCase:
    """Own handles, outstanding I/O and one child until observed termination."""

    def __init__(self) -> None:
        self.directory = Path(tempfile.mkdtemp(prefix="case-", dir=_SCRATCH_ROOT))
        self.paths = [self.directory / "input", self.directory / "output"]
        self.child: asyncio.subprocess.Process | None = None
        self.stage = "spool_create"
        self.termination = "not_started"
        created: list[Path] = []
        try:
            for path in self.paths:
                descriptor = os.open(
                    path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, SPOOL_FILE_MODE
                )
                created.append(path)
                os.close(descriptor)
        except OSError:
            for path in created:
                _owned_spool_path(path)
                path.unlink()
            self.directory.rmdir()
            raise

    async def child_result(self, deadline: float, request: Request) -> dict[str, Any]:
        self.stage = "child_start"
        task = asyncio.create_task(
            asyncio.create_subprocess_exec(
                sys.executable,
                _SCRIPT_PATH,
                "process-child",
                "--input",
                str(self.paths[0]),
                "--output",
                str(self.paths[1]),
                "--deadline",
                str(deadline),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                limit=MAX_RESULT_BYTES + 1,
            )
        )
        try:
            self.child = await asyncio.shield(task)
        except asyncio.CancelledError:
            self.child = await _finish_task(task)
            raise
        self.termination = "running"
        assert self.child.stdout is not None
        self.stage = "child_wait"
        # Read while waiting: a full pipe must not deadlock the child/waiter.
        read = asyncio.create_task(_metadata_read(self.child.stdout))
        wait = asyncio.create_task(self.child.wait())
        watch = asyncio.create_task(_disconnect_watch(request, self.child))
        try:
            async with asyncio.timeout_at(deadline):
                metadata, code, _ = await asyncio.gather(read, wait, watch)
        finally:
            for pending in (read, wait, watch):
                if not pending.done():
                    pending.cancel()
            await asyncio.gather(read, wait, watch, return_exceptions=True)
        self.termination = "exited"
        require(metadata.get("child_pid") == self.child.pid, "Child identity differs")
        metadata["child_exit_code"] = code
        metadata["child_exit_proven"] = True
        if code != 0:
            metadata.setdefault("pipeline_error", "BenchmarkError")
            metadata.setdefault("failure_stage", "child_nonzero_exit")
        return dict(metadata)

    async def close(self) -> bool:
        if self.child is not None and self.child.returncode is None:
            self.termination = "terminate"
            with contextlib.suppress(ProcessLookupError):
                self.child.terminate()
            try:
                await asyncio.wait_for(self.child.wait(), timeout=2)
            except TimeoutError:
                self.termination = "kill"
                with contextlib.suppress(ProcessLookupError):
                    self.child.kill()
                try:
                    await asyncio.wait_for(self.child.wait(), timeout=5)
                except TimeoutError:
                    self.termination = "unproven"
                    return False
        if (
            self.child is not None
            and self.child.returncode is not None
            and self.termination == "running"
        ):
            self.termination = "exited"
        for path in self.paths:
            _owned_spool_path(path)
            path.unlink()
        self.directory.rmdir()
        return True


async def _disconnect_watch(request: Request, child: asyncio.subprocess.Process) -> None:
    while child.returncode is None:
        require(not await request.is_disconnected(), "Client disconnected during child work")
        await asyncio.sleep(0.05)


async def _loop_observer(stop: asyncio.Event) -> dict[str, Any]:
    samples = 0
    maximum = 0.0
    while not stop.is_set() and samples < MAX_READY_SAMPLES:
        started = time.monotonic()
        await asyncio.sleep(0.05)
        maximum = max(maximum, time.monotonic() - started - 0.05)
        samples += 1
    return {
        "samples": samples,
        "maximum_lag_seconds": maximum,
        "sample_bound_reached": samples == MAX_READY_SAMPLES,
    }


async def _mock_forward(content: Any, size: int, digest: str) -> dict[str, Any]:
    async with httpx.AsyncClient(
        timeout=INTAKE_SECONDS, trust_env=False, follow_redirects=False
    ) as client:
        response = await client.post(
            _MOCK_URL,
            content=content,
            headers={"Content-Type": "application/json", "Content-Length": str(size)},
        )
    response.raise_for_status()
    data = response.json()
    require(
        data.get("received_bytes") == size and data.get("sha256") == digest,
        "Mock byte or digest parity failed",
    )
    return {"upstream_received_bytes": size, "upstream_sha256": digest}


async def _spool_pipeline(  # noqa: PLR0915 -- one owned I/O/child/delivery lifecycle
    request: Request, limit: int, result: dict[str, Any], deadline: float
) -> None:
    spool = SpoolCase()
    result["spool_cleanup_proven"] = False
    phases = result["phases"]
    try:
        spool.stage = "input_spool"
        started = time.monotonic()
        received = 0
        write_wait = 0.0
        with spool.paths[0].open("wb", buffering=0) as handle:
            async for chunk in request.stream():
                require(len(chunk) <= limit - received, "Input spool exceeds its bound")
                before = time.monotonic()
                view = memoryview(chunk)
                for offset in range(0, len(view), IO_CHUNK_BYTES):
                    await _completed_io(_write_all, handle, view[offset : offset + IO_CHUNK_BYTES])
                write_wait += time.monotonic() - before
                received += len(chunk)
                del view, chunk
        phases.update(
            {
                "input_spool_seconds": time.monotonic() - started,
                "input_write_wait_seconds": write_wait,
            }
        )
        result["wire_bytes"] = received
        started = time.monotonic()
        result.update(await spool.child_result(deadline, request))
        require("pipeline_error" not in result, "Child pipeline failed")
        phases["child_lifetime_seconds"] = time.monotonic() - started
        phases["child_startup_seconds"] = result["child_started_monotonic"] - started
        size = result["encoded_bytes"]
        require(
            type(size) is int and 0 < size <= limit and spool.paths[1].stat().st_size == size,
            "Outbound spool size differs",
        )
        require(result.get("wire_bytes") == received, "Child input receipt differs")
        spool.stage = "outbound_spool"

        async def chunks() -> AsyncGenerator[bytes, None]:
            with spool.paths[1].open("rb", buffering=0) as handle:
                phases["output_read_wait_seconds"] = 0.0
                while True:
                    require(
                        not await request.is_disconnected(), "Client disconnected during outbound"
                    )
                    before = time.monotonic()
                    chunk = await _completed_io(handle.read, IO_CHUNK_BYTES)
                    phases["output_read_wait_seconds"] += time.monotonic() - before
                    if not chunk:
                        break
                    yield chunk

        started = time.monotonic()
        content = chunks()
        try:
            result.update(await _mock_forward(content, size, result["upstream_sha256"]))
        finally:
            await content.aclose()
        phases["transport_seconds"] = time.monotonic() - started
    except (ValueError, OSError, TimeoutError, httpx.HTTPError, ClientDisconnect) as exc:
        result.setdefault("pipeline_error", type(exc).__name__)
        result.setdefault("failure_stage", spool.stage)
        raise
    finally:
        started = time.monotonic()
        cleanup = asyncio.create_task(spool.close())
        cleaned = await _finish_task(cleanup)
        phases["cleanup_seconds"] = time.monotonic() - started
        result["spool_cleanup_proven"] = cleaned
        result["child_termination"] = spool.termination
        result["child_exit_proven"] = spool.child is not None and spool.child.returncode is not None
        result["child_exit_code"] = spool.child.returncode if spool.child is not None else None
        if not cleaned:
            result.update(
                {"pipeline_error": "BenchmarkError", "failure_stage": "child_termination_unproven"}
            )


def worker_app(mode: str, max_wire_bytes: int) -> FastAPI:  # noqa: PLR0915 -- benchmark lifecycle

    if mode not in MODES or not 1 <= max_wire_bytes <= MAX_WIRE_BYTES:
        raise BenchmarkError("Invalid benchmark mode or wire ceiling")
    app = FastAPI()
    app.state.benchmark_started = False

    @app.get("/health/live")
    async def health() -> dict[str, bool]:
        return {"ready": True}

    @app.post("/benchmark")
    async def benchmark(request: Request) -> JSONResponse:  # noqa: PLR0915 -- phase instrumentation
        if request.headers.get("authorization") != "Bearer benchmark-only":
            return JSONResponse({"error": "synthetic_auth_required"}, status_code=401)
        if app.state.benchmark_started:
            return JSONResponse({"error": "one_case_per_worker"}, status_code=409)
        app.state.benchmark_started = True
        received = 0
        eof = 0.0
        original_receive = request.receive
        started = time.monotonic()
        phases: dict[str, float] = {}
        result: dict[str, Any] = {
            "benchmark_only_ceiling_override": True,
            "mode": mode,
            "machine": platform.machine(),
            "credit_admission_exercised": False,
            "phases": phases,
            "worker_started_monotonic": started,
        }
        stop = asyncio.Event()
        observer = asyncio.create_task(_loop_observer(stop))

        async def counted_receive() -> Message:
            nonlocal received, eof
            message = await original_receive()
            received += len(message.get("body", b""))
            if message.get("type") == "http.request" and not message.get("more_body", False):
                eof = time.monotonic()
            return message

        counted_request = Request(request.scope, counted_receive)
        try:
            async with asyncio.timeout_at(started + INTAKE_SECONDS):
                if mode == "process-spool":
                    await _spool_pipeline(
                        counted_request, max_wire_bytes, result, started + INTAKE_SECONDS
                    )
                else:
                    if mode == "current":
                        body = await request_body(
                            counted_request,
                            "responses",
                            max_body_bytes=max_wire_bytes,
                            deadline_monotonic=started + INTAKE_SECONDS,
                        )
                        if isinstance(body, JSONResponse):
                            raise BenchmarkError("Current intake rejected")
                    else:
                        body = await minimal_intake(
                            counted_request,
                            max_wire_bytes,
                            thread=mode == "minimal-thread",
                            timings=phases,
                        )
                    parsed = time.monotonic()
                    result["intake_parse_seconds"] = parsed - started
                    phases["post_eof_finalize_parse_seconds"] = parsed - eof if eof else 0
                    upstream, metrics = _upstream(body, phases)
                    result.update(metrics)
                    rewritten = time.monotonic()
                    encoded = _httpx_encoded(upstream)
                    encoded_at = time.monotonic()
                    phases["encoding_seconds"] = encoded_at - rewritten
                    digest = hashlib.sha256(encoded).hexdigest()
                    phases["digest_seconds"] = time.monotonic() - encoded_at
                    forwarded = time.monotonic()
                    result.update(await _mock_forward(encoded, len(encoded), digest))
                    phases["transport_seconds"] = time.monotonic() - forwarded
                    result["estimate_seconds"] = phases["estimate_seconds"]
                    result["rewrite_seconds"] = phases["rewrite_seconds"]
                    result["serialize_transport_seconds"] = time.monotonic() - rewritten
        except (ValueError, TimeoutError, OSError, httpx.HTTPError, ClientDisconnect) as exc:
            result.setdefault("pipeline_error", type(exc).__name__)
            result.setdefault("failure_stage", "worker_pipeline")
        finally:
            stop.set()
            result["loop"] = await _finish_task(observer)
        phases["intake_receive_seconds"] = eof - started if eof else 0
        result.update(
            {
                "wire_bytes": received,
                "total_seconds": time.monotonic() - started,
                **memory_observation(),
            }
        )
        return JSONResponse(result, status_code=500 if "pipeline_error" in result else HTTP_OK)

    return app


def mock_app() -> FastAPI:
    app = FastAPI()

    @app.get("/health/live")
    async def health() -> dict[str, bool]:
        return {"ready": True}

    @app.post("/consume")
    async def consume(request: Request) -> dict[str, Any]:
        received = 0
        digest = hashlib.sha256()
        async for chunk in request.stream():
            received += len(chunk)
            digest.update(chunk)
        return {"received_bytes": received, "sha256": digest.hexdigest()}

    return app


def docker(arguments: list[str], *, timeout: int = DOCKER_SECONDS) -> str:
    result = subprocess.run(
        ["docker", *arguments], capture_output=True, text=True, timeout=timeout, check=False
    )
    if result.returncode:
        raise BenchmarkError("Docker operation failed; raw output withheld")
    if len(result.stdout) > MAX_RESULT_BYTES:
        raise BenchmarkError("Docker metadata exceeded its bound")
    return result.stdout.strip()


def _owned_cid(path: Path) -> str | None:
    if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_CID_FILE_BYTES:
        return None
    value = path.read_text().strip()
    return value if _CID.fullmatch(value) else None


def _owned_resource(kind: str, identity: str, run_id: str) -> dict[str, Any]:
    if not _CID.fullmatch(identity):
        raise BenchmarkError("Unusable owned Docker identity")
    data = json.loads(docker([kind, "inspect", identity]))[0]
    labels = (
        data.get("Config", {}).get("Labels", {}) if kind == "container" else data.get("Labels", {})
    )
    if labels.get("foundry-intake-benchmark") != run_id:
        raise BenchmarkError("Docker resource ownership mismatch")
    return dict(data)


def _readiness_observer(origin: str, stop: Any, ready: Any, result: Any) -> None:
    latencies: list[float] = []
    failures = 0
    while not stop.is_set():
        started = time.monotonic()
        try:
            response = httpx.get(origin + "/health/live", timeout=5, trust_env=False)
            if response.status_code != HTTP_OK:
                failures += 1
        except httpx.HTTPError:
            failures += 1
        latencies.append(time.monotonic() - started)
        ready.set()
        if len(latencies) >= MAX_READY_SAMPLES:
            failures += 1
            break
        stop.wait(0.05)
    result.put(
        {
            "samples": len(latencies),
            "failures": failures,
            "maximum_seconds": max(latencies, default=0),
        }
    )


def _send_fixture(
    content_bytes: int, *, model_last: bool, fixture_kind: str = "image"
) -> dict[str, Any]:
    connection = http.client.HTTPConnection("worker", 8000, timeout=RUN_SECONDS)
    try:
        connection.putrequest("POST", "/benchmark")
        connection.putheader("Content-Type", "application/json")
        connection.putheader("Authorization", "Bearer benchmark-only")
        connection.putheader(
            "Content-Length",
            str(fixture_size(content_bytes, model_last=model_last, fixture_kind=fixture_kind)),
        )
        connection.endheaders()
        for chunk in fixture_chunks(
            content_bytes, model_last=model_last, fixture_kind=fixture_kind
        ):
            connection.send(chunk)
        response = connection.getresponse()
        raw = response.read(MAX_RESULT_BYTES + 1)
        if len(raw) > MAX_RESULT_BYTES:
            raise BenchmarkError("Benchmark result exceeded its bound")
        data = _driver_result(raw.decode("utf-8"))
        if response.status != HTTP_OK:
            data.setdefault("pipeline_error", "BenchmarkError")
            data.setdefault("failure_stage", "worker_response")
        return data
    finally:
        connection.close()


def _state_evidence(data: dict[str, Any]) -> dict[str, Any]:
    state = data.get("State", {})
    status = state.get("Status")
    return {
        "status": status
        if status in {"created", "running", "exited", "dead", "paused", "restarting", "removing"}
        else "unknown",
        "running": state.get("Running") is True,
        "exit_code": state.get("ExitCode") if type(state.get("ExitCode")) is int else None,
        "oom_killed": state.get("OOMKilled") is True,
    }


def _verify_confinement(
    data: dict[str, Any],
    network_id: str,
    image_id: str,
    *,
    role: str,
    worker_memory_bytes: int = MEMORY_BYTES,
) -> None:
    memory = {
        "worker": worker_memory_bytes,
        "mock": MOCK_MEMORY_BYTES,
        "driver": DRIVER_MEMORY_BYTES,
    }[role]
    cpus = CPU_NANOS if role == "worker" else AUXILIARY_CPU_NANOS
    host = data.get("HostConfig", {})
    require(
        host.get("Memory") == memory
        and host.get("MemorySwap") == memory
        and host.get("NanoCpus") == cpus
        and host.get("PidsLimit") == PIDS_LIMIT,
        "Container limits differ from the approved shape",
    )
    require(
        host.get("ReadonlyRootfs") is True
        and host.get("Privileged") is False
        and host.get("CapDrop") == ["ALL"]
        and not host.get("CapAdd")
        and "no-new-privileges" in (host.get("SecurityOpt") or [])
        and len(data.get("Mounts", [])) == (2 if role == "driver" else 1)
        and all(mount.get("RW") is False for mount in data.get("Mounts", [])),
        "Container privilege or mount confinement differs",
    )
    network = data.get("NetworkSettings", {})
    memberships = list(network.get("Networks", {}).values())
    require(
        len(memberships) == 1
        and memberships[0].get("NetworkID") == network_id
        and host.get("NetworkMode") == network_id
        and not host.get("PortBindings")
        and all(not ports for ports in (network.get("Ports") or {}).values()),
        "Container network confinement differs",
    )
    if role == "worker" and "/scratch" in host.get("Tmpfs", {}):
        require(host["Tmpfs"]["/scratch"] == _SCRATCH_OPTIONS, "Scratch mount confinement differs")
    require(data.get("Image") == image_id, "Container did not use the bound cached image")
    require(data.get("State", {}).get("Running") is True, "Container is not running")


def _wait_for_dispatch() -> None:
    end = time.monotonic() + DOCKER_SECONDS
    while time.monotonic() < end:
        if _DISPATCH_FILE.is_file():
            require(not _DISPATCH_FILE.is_symlink(), "Dispatch gate must be a regular file")
            return
        time.sleep(0.05)
    raise BenchmarkError("Confinement dispatch gate deadline")


def _wait_for_liveness() -> None:
    end = time.monotonic() + DOCKER_SECONDS
    for origin in (_WORKER_ORIGIN, "http://mock:8000"):
        while time.monotonic() < end:
            try:
                if (
                    httpx.get(origin + "/health/live", timeout=1, trust_env=False).status_code
                    == HTTP_OK
                ):
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        else:
            raise BenchmarkError("Container liveness deadline")


def driver_case(
    content_bytes: int, *, model_last: bool, fixture_kind: str = "image"
) -> dict[str, Any]:
    """Stream only after host-verified confinement, outside the worker cgroup."""
    result: dict[str, Any] = {}
    observed: Any = None
    stop: Any = None
    result_queue: Any = None
    stage = "dispatch_gate"
    try:
        _wait_for_dispatch()
        stage = "liveness"
        _wait_for_liveness()
        stage = "observer_start"
        context = multiprocessing.get_context("spawn")
        stop, ready = context.Event(), context.Event()
        result_queue = context.Queue(maxsize=1)
        observed = context.Process(
            target=_readiness_observer, args=(_WORKER_ORIGIN, stop, ready, result_queue)
        )
        observed.start()
        require(ready.wait(10), "Independent readiness observer failed to start")
        stage = "fixture_pipeline"
        result.update(
            _send_fixture(content_bytes, model_last=model_last, fixture_kind=fixture_kind)
        )
    except (ValueError, OSError, TimeoutError, httpx.HTTPError, http.client.HTTPException) as exc:
        result["pipeline_error"] = type(exc).__name__
        result["failure_stage"] = stage
    finally:
        if stop is not None:
            stop.set()
        if observed is not None:
            observed.join(10)
            if observed.is_alive():
                observed.terminate()
                observed.join(5)
            try:
                result["readiness"] = result_queue.get(timeout=2)
            except queue.Empty:
                result["readiness"] = {"samples": 0, "failures": 1, "maximum_seconds": 0}
            result_queue.close()
    return result


def _driver_result(raw: str) -> dict[str, Any]:
    if len(raw.encode("utf-8")) > MAX_RESULT_BYTES:
        raise BenchmarkError("Driver result exceeded its bound")
    data = load_bounded_json(raw, max_bytes=MAX_RESULT_BYTES)
    if not isinstance(data, dict):
        raise BenchmarkError("Driver result must be an object")
    allowed = {
        "benchmark_only_ceiling_override",
        "mode",
        "machine",
        "wire_bytes",
        "upstream_received_bytes",
        "rewritten_model",
        "estimated_input_tokens",
        "estimated_cost_usd",
        "credit_admission_exercised",
        "intake_parse_seconds",
        "estimate_seconds",
        "rewrite_seconds",
        "serialize_transport_seconds",
        "total_seconds",
        "cgroup_peak_bytes",
        "cgroup_limit_bytes",
        "process_peak_rss_kib",
        "readiness",
        "pipeline_error",
        "failure_stage",
        "phases",
        "worker_started_monotonic",
        "child_phases",
        "loop",
        "child_pid",
        "child_started_monotonic",
        "child_peak_rss_kib",
        "child_exit_code",
        "child_exit_proven",
        "spool_cleanup_proven",
        "child_termination",
        "encoded_bytes",
        "upstream_sha256",
        "cgroup_file_bytes",
        "cgroup_shmem_bytes",
        "cgroup_anon_bytes",
    }
    require(set(data) <= allowed, "Driver result contains unsupported metadata")
    return data


def _capacity_pass(result: dict[str, Any]) -> bool:
    peak = result.get("cgroup_peak_bytes")
    readiness = result.get("readiness")
    if not isinstance(readiness, dict):
        return False
    samples = readiness.get("samples")
    maximum = readiness.get("maximum_seconds")
    return bool(
        type(peak) is int
        and 0 < peak <= MEMORY_FRACTION * MEMORY_BYTES
        and type(result.get("target_memory_bytes")) is int
        and result.get("target_memory_bytes") == MEMORY_BYTES
        and type(result.get("enforced_memory_bytes")) is int
        and result.get("enforced_memory_bytes") in {MEMORY_BYTES, NATIVE_MEMORY_BYTES}
        and result.get("cgroup_limit_bytes") == result.get("enforced_memory_bytes")
        and peak <= result["enforced_memory_bytes"]
        and type(samples) is int
        and 0 < samples <= MAX_READY_SAMPLES
        and type(readiness.get("failures")) is int
        and readiness["failures"] == 0
        and isinstance(maximum, (int, float))
        and not isinstance(maximum, bool)
        and 0 <= maximum <= READINESS_SECONDS
        and result.get("rewritten_model") is True
        and result.get("benchmark_only_ceiling_override") is True
        and result.get("credit_admission_exercised") is False
        and result.get("confinement_verified_before_dispatch") is True
        and not any(state["oom_killed"] for state in result["role_states"].values())
        and not result["cleanup_errors"]
        and "pipeline_error" not in result
        and (
            result.get("mode") != "process-spool"
            or (
                result.get("child_exit_proven") is True
                and result.get("spool_cleanup_proven") is True
                and result.get("child_exit_code") == 0
                and result.get("child_termination") == "exited"
            )
        )
    )


def run_case(  # noqa: PLR0912, PLR0913, PLR0915 -- one bounded owned-resource lifecycle
    image: str,
    mode: str,
    content_bytes: int,
    *,
    model_last: bool,
    fixture_kind: str = "image",
    worker_memory_bytes: int = MEMORY_BYTES,
) -> dict[str, Any]:
    if (
        not _PINNED_IMAGE.fullmatch(image)
        or not MIN_CONTENT_BYTES <= content_bytes <= MAX_CONTENT_BYTES
        or mode not in MODES
        or fixture_kind not in FIXTURE_KINDS
        or type(worker_memory_bytes) is not int
        or worker_memory_bytes not in {MEMORY_BYTES, NATIVE_MEMORY_BYTES}
    ):
        raise BenchmarkError(
            "Benchmark requires a pinned image, supported mode and bounded fixture"
        )
    expected_wire_bytes = fixture_size(
        content_bytes, model_last=model_last, fixture_kind=fixture_kind
    )
    cached = json.loads(docker(["image", "inspect", image]))[0]
    if cached.get("Architecture") != "amd64" or cached.get("Os") != "linux":
        raise BenchmarkError("The bound benchmark image must be Linux amd64")
    run_id = uuid.uuid4().hex
    network_id: str | None = None
    result: dict[str, Any] = {
        "run_id": run_id,
        "owned_container_ids": [],
        "role_states": {},
        "content_bytes": content_bytes,
        "expected_wire_bytes": expected_wire_bytes,
        "fixture_kind": fixture_kind,
        "target_memory_bytes": MEMORY_BYTES,
        "enforced_memory_bytes": worker_memory_bytes,
        "model_last": model_last,
        "image": image,
        "image_architecture": cached["Architecture"],
        "host_machine": platform.machine(),
        "confinement_verified_before_dispatch": False,
    }
    cleanup_errors: list[str] = []
    stage = "network_create"
    with tempfile.TemporaryDirectory(prefix="foundry-intake-") as directory:
        control = Path(directory) / "control"
        # The parent remains owner-only; this empty gate directory is readable
        # by the cached image's unprivileged user through its read-only bind.
        control.mkdir(mode=0o755)
        cid_files = {role: Path(directory) / f"{role}.cid" for role in ("mock", "worker", "driver")}
        try:
            network_id = docker(
                [
                    "network",
                    "create",
                    "--internal",
                    "--label",
                    f"foundry-intake-benchmark={run_id}",
                    f"foundry-intake-{run_id}",
                ]
            )
            network = _owned_resource("network", network_id, run_id)
            require(network.get("Internal") is True, "Benchmark network is not internal")
            mount = f"type=bind,source={Path(__file__).resolve()},target=/bench.py,readonly"
            common = [
                "run",
                "--detach",
                "--pull=never",
                "--platform=linux/amd64",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                f"--pids-limit={PIDS_LIMIT}",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,size=16m",
                "--network",
                network_id,
                "--label",
                f"foundry-intake-benchmark={run_id}",
                "--mount",
                mount,
            ]
            shapes = {
                "mock": ("256m", "1"),
                "worker": (str(worker_memory_bytes), "4"),
                "driver": ("512m", "1"),
            }
            for role, (memory, cpus) in shapes.items():
                stage = f"{role}_start"
                extra = (
                    ["--mount", f"type=bind,source={control},target=/control,readonly"]
                    if role == "driver"
                    else []
                )
                if role == "worker" and mode == "process-spool":
                    extra.extend(["--tmpfs", f"/scratch:{_SCRATCH_OPTIONS}"])
                arguments = ["--mode", mode] if role == "worker" else []
                if role == "driver":
                    arguments = [
                        "--content-bytes",
                        str(content_bytes),
                        "--fixture-kind",
                        fixture_kind,
                    ]
                    if model_last:
                        arguments.append("--model-last")
                docker(
                    [
                        *common,
                        "--cidfile",
                        str(cid_files[role]),
                        "--network-alias",
                        role,
                        f"--memory={memory}",
                        f"--memory-swap={memory}",
                        f"--cpus={cpus}",
                        *extra,
                        "--entrypoint=python",
                        image,
                        "/bench.py",
                        role,
                        *arguments,
                    ]
                )
            stage = "confinement"
            for role, path in cid_files.items():
                identity = _owned_cid(path)
                require(identity is not None, "Container identity was not recorded")
                assert identity is not None
                data = _owned_resource("container", identity, run_id)
                result["role_states"][role] = _state_evidence(data)
                _verify_confinement(
                    data,
                    network_id,
                    cached["Id"],
                    role=role,
                    worker_memory_bytes=worker_memory_bytes,
                )
                if role == "worker" and mode == "process-spool":
                    require(
                        data["HostConfig"].get("Tmpfs", {}).get("/scratch") == _SCRATCH_OPTIONS,
                        "Scratch mount was not confined",
                    )
            result.update(
                {
                    "isolated_internal_network": True,
                    "no_published_ports": True,
                    "confinement_verified_before_dispatch": True,
                    "generator_mock_observer_outside_router_cgroup": True,
                }
            )
            stage = "dispatch"
            (control / "dispatch").touch(exist_ok=False)
            driver_id = _owned_cid(cid_files["driver"])
            assert driver_id is not None
            stage = "driver_wait"
            exit_code = docker(["container", "wait", driver_id], timeout=RUN_SECONDS)
            driver = _owned_resource("container", driver_id, run_id)
            result["role_states"]["driver"] = _state_evidence(driver)
            stage = "driver_result"
            result.update(_driver_result(docker(["container", "logs", "--tail", "1", driver_id])))
            require(exit_code == "0" and driver["State"].get("ExitCode") == 0, "Driver failed")
            require(
                result.get("wire_bytes") == expected_wire_bytes,
                "Fixture receipt differs",
            )
        except (
            ValueError,
            OSError,
            TimeoutError,
            httpx.HTTPError,
            subprocess.TimeoutExpired,
        ) as exc:
            result.setdefault("pipeline_error", type(exc).__name__)
            result.setdefault("failure_stage", stage)
        finally:
            for role, path in reversed(cid_files.items()):
                identity = _owned_cid(path)
                if identity is not None:
                    result["owned_container_ids"].append(identity)
                    try:
                        data = _owned_resource("container", identity, run_id)
                        result["role_states"][role] = _state_evidence(data)
                        if (
                            role == "worker"
                            and mode == "process-spool"
                            and result.get("confinement_verified_before_dispatch")
                            and result.get("child_exit_proven") is not True
                        ):
                            result["forced_worker_shutdown"] = True
                            docker(["container", "stop", "--time", "5", identity])
                            stopped = _owned_resource("container", identity, run_id)
                            require(
                                stopped["State"].get("Running") is False,
                                "Worker tree termination unproven",
                            )
                            result["role_states"][role] = _state_evidence(stopped)
                            result["worker_tree_exit_proven"] = True
                        docker(["container", "rm", "--force", identity])
                    except (BenchmarkError, subprocess.TimeoutExpired, OSError):
                        cleanup_errors.append(f"{role}_retained")
            if network_id is not None:
                result["owned_network_id"] = network_id
                try:
                    _owned_resource("network", network_id, run_id)
                    docker(["network", "rm", network_id])
                except (BenchmarkError, subprocess.TimeoutExpired, OSError):
                    cleanup_errors.append("owned_network_retained")
    result["cleanup_errors"] = cleanup_errors
    result["capacity_pass"] = _capacity_pass(result)
    return result


def write_result(path: Path, result: dict[str, Any]) -> None:
    parent = path.parent
    if (
        not path.is_absolute()
        or parent.is_symlink()
        or parent.stat().st_uid != os.getuid()
        or stat.S_IMODE(parent.stat().st_mode) != OWNER_MODE
    ):
        raise BenchmarkError("Results require an absolute path in an owner-only directory")
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(result, handle, sort_keys=True)
        handle.flush()
        os.fsync(handle.fileno())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--image", required=True)
    run.add_argument("--mode", choices=MODES, required=True)
    run.add_argument("--content-bytes", type=int, default=1024 * 1024)
    run.add_argument("--model-last", action="store_true")
    run.add_argument("--fixture-kind", choices=FIXTURE_KINDS, default="image")
    run.add_argument("--worker-memory-gib", type=int, choices=(6, 8), default=8)
    run.add_argument("--output", type=Path, required=True)
    worker = commands.add_parser("worker")
    worker.add_argument("--mode", choices=MODES, required=True)
    commands.add_parser("mock")
    driver = commands.add_parser("driver")
    driver.add_argument("--content-bytes", type=int, required=True)
    driver.add_argument("--model-last", action="store_true")
    driver.add_argument("--fixture-kind", choices=FIXTURE_KINDS, default="image")
    child = commands.add_parser("process-child")
    child.add_argument("--input", type=Path, required=True)
    child.add_argument("--output", type=Path, required=True)
    child.add_argument("--deadline", type=float, required=True)
    args = parser.parse_args()
    if args.command == "run":
        result = run_case(
            args.image,
            args.mode,
            args.content_bytes,
            model_last=args.model_last,
            fixture_kind=args.fixture_kind,
            worker_memory_bytes=args.worker_memory_gib * 1024 * 1024 * 1024,
        )
        write_result(args.output, result)
        print(json.dumps(result, sort_keys=True))
    elif args.command == "process-child":
        result = process_child(args.input, args.output, args.deadline)
        raw = json.dumps(result, sort_keys=True)
        require(len(raw.encode()) <= MAX_RESULT_BYTES, "Child result exceeded its bound")
        print(raw)
        if "pipeline_error" in result:
            raise SystemExit(1)
    elif args.command == "driver":
        result = driver_case(
            args.content_bytes, model_last=args.model_last, fixture_kind=args.fixture_kind
        )
        print(json.dumps(result, sort_keys=True))
        if "pipeline_error" in result:
            raise SystemExit(1)
    else:
        import uvicorn  # noqa: PLC0415 -- host coordinator does not start a server

        app = mock_app() if args.command == "mock" else worker_app(args.mode, MAX_WIRE_BYTES)
        uvicorn.run(
            app,
            host="0.0.0.0",
            port=8000,
            access_log=False,
            log_level="warning",
            proxy_headers=False,
        )


if __name__ == "__main__":
    main()
