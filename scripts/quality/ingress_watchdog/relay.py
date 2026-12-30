"""Bounded relay framing, UDS peer-credential checks, and TLS channel helpers.

Every frame is a 4-byte big-endian length prefix followed by a canonical JSON
object with an exact ``kind``, ASCII identifiers, and bounded size. Protocol
violations close the connection; nothing is interpreted, cached, or retried.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import ctypes
import ctypes.util
import hashlib
import json
import socket
import ssl
import sys
from typing import TYPE_CHECKING

from .errors import AuthorizationError, ProtocolError
from .schema import canonical_json
from .transport import (
    create_ingress_server_context,
    create_origin_client_context,
)

if TYPE_CHECKING:
    from asyncio import StreamReader, StreamWriter

MAX_FRAME_BYTES = 256_000
MAX_KIND_LENGTH = 64
UCRED_BYTE_LENGTH = 12
PULSE_KIND = "pulse"
EVENT_KIND = "event"
REQUEST_KIND = "request"
RESULT_KIND = "result"
HELLO_KIND = "hello"


def b64_object(encoded: bytes) -> str:
    """Encode exact signed-object bytes for embedding inside canonical frames."""
    if not encoded:
        raise ProtocolError("signed object is empty")
    return base64.b64encode(encoded).decode("ascii")


def b64_decode_object(value: object, label: str) -> bytes:
    if not isinstance(value, str) or not value or len(value) > 172 * 256:
        raise ProtocolError(f"{label} payload is missing or oversized")
    try:
        decoded = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ProtocolError(f"{label} payload is not valid base64") from exc
    if not decoded:
        raise ProtocolError(f"{label} payload is empty")
    return decoded


async def send_frame(writer: StreamWriter, *, kind: str, payload: dict[str, object]) -> None:
    """Write one bounded frame; the transport is single-flight by contract."""
    kind = _clean_kind(kind)
    frame = canonical_json({"kind": kind, "payload": payload})
    encoded = len(frame).to_bytes(4, "big") + frame
    writer.write(encoded)
    try:
        await writer.drain()
    except (BrokenPipeError, ConnectionResetError):
        raise ProtocolError("relay peer disconnected before the frame was sent") from None


async def recv_frame(
    reader: StreamReader, *, expected_kinds: frozenset[str]
) -> tuple[str, dict[str, object]]:
    """Read exactly one frame; unknown kinds, oversize, and ambiguity fail closed."""
    try:
        head = await reader.readexactly(4)
    except (asyncio.IncompleteReadError, ConnectionResetError) as exc:
        raise ProtocolError("relay peer disconnected before a frame arrived") from exc
    length = int.from_bytes(head, "big")
    if length > MAX_FRAME_BYTES:
        raise ProtocolError("relay frame exceeds the bounded size")
    try:
        encoded = await reader.readexactly(length)
    except (asyncio.IncompleteReadError, ConnectionResetError) as exc:
        raise ProtocolError("relay frame ended before its declared length") from exc
    try:
        value = json.loads(encoded.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ProtocolError("relay frame is not valid JSON") from exc
    if not isinstance(value, dict) or set(value) != {"kind", "payload"}:
        raise ProtocolError("relay frame must have exactly kind and payload")
    kind = value["kind"]
    _clean_kind(kind if isinstance(kind, str) else "")
    if kind not in expected_kinds:
        raise ProtocolError("relay frame kind is unknown or unexpected")
    payload = value["payload"]
    if not isinstance(payload, dict):
        raise ProtocolError("relay frame payload must be an object")
    return kind, payload


def peer_credentials(sock: socket.socket, *, allowed_uids: frozenset[int]) -> tuple[int, int]:
    """Return verified peer uid/gid for a connected Unix-domain socket."""
    if sock.family is not socket.AF_UNIX:
        raise AuthorizationError("peer credentials require a Unix-domain socket")
    uid, gid = _system_peer_credentials(sock)
    if uid not in allowed_uids:
        raise AuthorizationError("relay peer identity is not allowlisted")
    return uid, gid


def _system_peer_credentials(sock: socket.socket) -> tuple[int, int]:
    if hasattr(socket, "SO_PEERCRED"):
        data = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, UCRED_BYTE_LENGTH)
        if len(data) != UCRED_BYTE_LENGTH:
            raise AuthorizationError("peer credential structure is incomplete")
        _pid, uid, gid = (
            int.from_bytes(data[:4], sys.byteorder),
            int.from_bytes(data[4:8], sys.byteorder),
            int.from_bytes(data[8:12], sys.byteorder),
        )
        return uid, gid
    if sys.platform == "darwin":
        uid, gid = _getpeereid(sock.fileno())
        return uid, gid
    raise AuthorizationError("peer credentials cannot be verified on this host")


def _getpeereid(fd: int) -> tuple[int, int]:
    try:
        library = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        uid = ctypes.c_uint()
        gid = ctypes.c_uint()
        if library.getpeereid(fd, ctypes.byref(uid), ctypes.byref(gid)) != 0:
            raise AuthorizationError("peer credentials could not be queried")
    except OSError as exc:
        raise AuthorizationError("peer credential query failed") from exc
    return uid.value, gid.value


class RelayServer:
    """Connection-oriented framing for the server side of a relay link."""

    def __init__(
        self, reader: StreamReader, writer: StreamWriter, *, kinds: frozenset[str]
    ) -> None:
        self._reader = reader
        self._writer = writer
        self._kinds = kinds

    async def recv(self) -> tuple[str, dict[str, object]]:
        return await recv_frame(self._reader, expected_kinds=self._kinds)

    async def send(self, *, kind: str, payload: dict[str, object]) -> None:
        await send_frame(self._writer, kind=kind, payload=payload)

    def close(self) -> None:
        self._writer.close()

    def peer_eof(self) -> bool:
        """True when the peer has half-closed and this side drained its buffer."""
        return self._reader.at_eof()

    def is_closing(self) -> bool:
        return self._writer.is_closing()


class RelayClient:
    """Connection-oriented framing for one client side of a relay link."""

    def __init__(
        self, reader: StreamReader, writer: StreamWriter, *, kinds: frozenset[str]
    ) -> None:
        self._reader = reader
        self._writer = writer
        self._kinds = kinds

    async def request(
        self,
        *,
        kind: str,
        payload: dict[str, object],
        expected_result_kinds: frozenset[str],
    ) -> dict[str, object]:
        await send_frame(self._writer, kind=kind, payload=payload)
        kind_name, response = await recv_frame(self._reader, expected_kinds=expected_result_kinds)
        del kind_name
        return response

    async def recv(self) -> tuple[str, dict[str, object]]:
        return await recv_frame(self._reader, expected_kinds=self._kinds)

    async def send(self, *, kind: str, payload: dict[str, object]) -> None:
        await send_frame(self._writer, kind=kind, payload=payload)

    def close(self) -> None:
        self._writer.close()

    def peer_eof(self) -> bool:
        """True when the peer has half-closed and this side drained its buffer."""
        return self._reader.at_eof()

    def is_closing(self) -> bool:
        return self._writer.is_closing()


def server_context(
    *, certificate_file: str, private_key_file: str, client_ca_file: str
) -> ssl.SSLContext:
    """mTLS server context used for control-plane TLS channels."""
    return create_ingress_server_context(
        certificate_file=certificate_file,
        private_key_file=private_key_file,
        client_ca_file=client_ca_file,
    )


def client_context(
    *, ca_file: str, client_certificate_file: str, client_private_key_file: str
) -> ssl.SSLContext:
    """mTLS client context used for control-plane TLS channels."""
    return create_origin_client_context(
        origin_ca_file=ca_file,
        client_certificate_file=client_certificate_file,
        client_private_key_file=client_private_key_file,
    )


def peer_fingerprint(writer: StreamWriter) -> str:
    """Return the connecting client's leaf fingerprint, or refuse the link."""
    ssl_object = writer.get_extra_info("ssl_object")
    if not isinstance(ssl_object, ssl.SSLObject):
        raise AuthorizationError("control client did not present TLS")
    certificate = ssl_object.getpeercert(binary_form=True)
    if not certificate:
        raise AuthorizationError("control client certificate is missing")
    return hashlib.sha256(certificate).hexdigest()


def _clean_kind(kind: str) -> str:
    if not kind or not kind.isascii() or len(kind) > MAX_KIND_LENGTH or "/" in kind:
        raise ProtocolError("relay frame kind is invalid")
    return kind
