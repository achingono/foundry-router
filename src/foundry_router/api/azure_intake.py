"""Disabled Azure intake foundation; request leases own actual work and delivery."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import stat
import sys
import tempfile
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from foundry_router.api.adapters.google_schema import load_bounded_json
from foundry_router.credit import RequestEstimate

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable

_SOURCE_ROOT = str(Path(__file__).resolve().parents[2])
MIB = 1024 * 1024
SMALL_INPUT_BYTES = 2 * MIB
IO_CHUNK_BYTES = 64 * 1024
METADATA_BYTES = 64 * 1024
POLICY_BYTES = METADATA_BYTES // 2
AZURE_PROVIDERS = frozenset({"azure_foundry", "azure_anthropic", "azure_mai"})
_STATE_KEY = "_foundry_azure_intake_delivery"
_T = TypeVar("_T")


class AzureIntakeError(ValueError):
    """A controlled preparation failure; it proves no dispatch for this preparation."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.confirmed_pre_dispatch = True


class _FrozenModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)


class AzureIntakeLimits(_FrozenModel):
    max_input_bytes: int = Field(ge=1024, le=1024 * MIB)
    max_output_bytes: int = Field(ge=1024, le=1024 * MIB)
    child_address_space_bytes: int = Field(ge=64 * MIB)
    child_cpu_seconds: int = Field(ge=1, le=120)
    scratch_bytes: int = Field(ge=1024)

    @model_validator(mode="after")
    def scratch_fits_pair(self) -> AzureIntakeLimits:
        if self.scratch_bytes < self.max_input_bytes + self.max_output_bytes:
            raise ValueError("Scratch must hold the complete input/output pair")
        return self


class _Price(_FrozenModel):
    input_per_million: float = Field(ge=0)
    output_per_million: float = Field(ge=0)
    cached_input_per_million: float | None = Field(default=None, ge=0)
    image_input_tokens: int | None = Field(default=None, ge=258)
    pdf_document_tokens: int | None = Field(default=None, ge=258)
    audio_file_tokens: int | None = Field(default=None, ge=96)
    video_file_tokens: int | None = Field(default=None, ge=558)
    image_output_per_image: float | None = Field(default=None, ge=0)
    audio_output_per_second: float | None = Field(default=None, ge=0)


class _Backend(_FrozenModel):
    provider: str = Field(min_length=1, max_length=64)
    deployment: str = Field(min_length=1, max_length=512)
    operations: tuple[Literal["responses", "embeddings"], ...]


class _Model(_FrozenModel):
    backends: tuple[str, ...]
    streaming_enabled: bool
    price: _Price | None


class _PolicyDocument(_FrozenModel):
    limits: AzureIntakeLimits
    ordinary_bytes: int = Field(ge=1024, le=100_000_000)
    ordinary_timeout_seconds: float = Field(gt=0, le=120)
    timeout_seconds: float = Field(gt=0, le=120)
    aliases: dict[str, str]
    models: dict[str, _Model]
    backends: dict[str, _Backend]

    @model_validator(mode="after")
    def validate_references(self) -> _PolicyDocument:
        if self.limits.max_input_bytes < self.ordinary_bytes:
            raise ValueError("Azure envelope cannot lower the ordinary byte bound")
        for name, model in self.models.items():
            if not name or not model.backends or len(set(model.backends)) != len(model.backends):
                raise ValueError("Invalid model policy")
            if any(backend not in self.backends for backend in model.backends):
                raise ValueError("Unknown policy backend")
        if any(
            alias in self.models or target not in self.models
            for alias, target in self.aliases.items()
        ):
            raise ValueError("Invalid policy alias")
        return self


def _json_bytes(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()


@dataclass(frozen=True)
class AzureIntakePolicy:
    """Immutable serialized allow-list; settings credentials and endpoints never enter it."""

    wire: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.wire, bytes) or len(self.wire) > POLICY_BYTES:
            raise ValueError("Policy exceeds its bounded metadata allowance")
        load_bounded_json(self.wire.decode(), max_bytes=POLICY_BYTES)
        _PolicyDocument.model_validate_json(self.wire)

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.wire).hexdigest()

    @property
    def document(self) -> _PolicyDocument:
        # Return a new projection; mutating a returned nested map cannot change the binding.
        return _PolicyDocument.model_validate_json(self.wire)

    @classmethod
    def from_settings(cls, settings: Any) -> AzureIntakePolicy:
        memory = settings.azure_intake_child_address_space_bytes
        if memory is None:
            raise ValueError("An explicitly calibrated child address-space budget is required")
        wire_bound = settings.azure_effective_max_request_body_bytes
        timeout = settings.azure_effective_intake_timeout_seconds
        prices = {
            name: {field: getattr(price, field) for field in _Price.model_fields}
            for name, price in settings.pricing.items()
        }
        value = {
            "limits": {
                "max_input_bytes": wire_bound,
                "max_output_bytes": wire_bound,
                "child_address_space_bytes": memory,
                "child_cpu_seconds": max(1, math.ceil(timeout)),
                "scratch_bytes": 2304 * MIB,
            },
            "ordinary_bytes": settings.max_request_body_bytes,
            "ordinary_timeout_seconds": settings.intake_timeout_seconds,
            "timeout_seconds": timeout,
            "aliases": dict(settings.model_aliases),
            "models": {
                name: {
                    "backends": list(pool.backends),
                    "streaming_enabled": pool.streaming_enabled,
                    "price": prices.get(name),
                }
                for name, pool in settings.models.items()
            },
            "backends": {
                name: {
                    "provider": backend.provider,
                    "deployment": backend.deployment or name,
                    "operations": list(backend.supported_operations or ()),
                }
                for name, backend in settings.backends.items()
            },
        }
        return cls(_json_bytes(value))


class PreparedEstimate(_FrozenModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    estimated_cost_usd: float = Field(ge=0)

    def request_estimate(self) -> RequestEstimate:
        return RequestEstimate(self.input_tokens, self.output_tokens, self.estimated_cost_usd)


class PreparedAzureIntake(_FrozenModel):
    policy_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_bytes: int = Field(gt=0)
    requested_model: str = Field(min_length=1, max_length=512)
    model: str = Field(min_length=1, max_length=512)
    operation: Literal["responses", "embeddings"]
    stream: bool
    backends: tuple[str, ...]
    accepted_backends: tuple[str, ...]
    max_encoded_bytes: int = Field(gt=0)
    estimate: PreparedEstimate


class PreparedAzureAttempt(_FrozenModel):
    policy_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    backend_id: str
    provider: str
    deployment: str
    output_bytes: int = Field(gt=0)
    output_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class _Rejection(_FrozenModel):
    status: Literal[400, 404, 408, 413, 422, 503]
    code: Literal[
        "invalid_request",
        "model_not_found",
        "request_timeout",
        "router_request_resource_exceeded",
        "router_intake_busy",
        "router_intake_unavailable",
        "unsupported_input",
        "streaming_not_supported",
        "request_estimation_unavailable",
    ]


class _WorkerReply(_FrozenModel):
    prepared: PreparedAzureIntake | None = None
    attempt: PreparedAzureAttempt | None = None
    error: _Rejection | None = None

    @model_validator(mode="after")
    def exactly_one_result(self) -> _WorkerReply:
        if sum(item is not None for item in (self.prepared, self.attempt, self.error)) != 1:
            raise ValueError("Invalid child result shape")
        return self


class _WorkerControl(_FrozenModel):
    stage: Literal["prepare", "encode"]
    policy: _PolicyDocument
    policy_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_bytes: int = Field(gt=0)
    output_limit_bytes: int = Field(ge=1024)
    operation: Literal["responses", "embeddings"]
    started_monotonic: float = Field(ge=0)
    deadline_monotonic: float = Field(gt=0)
    prepared: PreparedAzureIntake | None = None
    backend_id: str | None = None


class AzureIntakeResources:
    """Nonqueued process-local admission; capacity remains charged until cleanup is proven."""

    def __init__(self, root: Path, limits: AzureIntakeLimits, *, small_slots: int = 32) -> None:
        if type(small_slots) is not int or not 1 <= small_slots <= 32:
            raise ValueError("Invalid small intake capacity")
        info = root.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or stat.S_IMODE(info.st_mode) != 0o700
            or info.st_uid != os.getuid()
        ):
            raise ValueError("Scratch root must be an existing private owned directory")
        self.root = root
        self.limits = limits
        self.small_slots = small_slots
        self.active = 0
        self.scratch_reserved = 0
        self.large_owner: AzureIntakeLease | None = None
        self.child_owner: AzureIntakeLease | None = None
        self.uncertain: set[AzureIntakeLease] = set()

    @property
    def ready(self) -> bool:
        return not self.uncertain

    @property
    def small_reservation(self) -> int:
        return min(SMALL_INPUT_BYTES, self.limits.max_input_bytes) + min(
            2 * SMALL_INPUT_BYTES, self.limits.max_output_bytes
        )

    def acquire(self) -> AzureIntakeLease:
        if (
            not self.ready
            or self.active >= self.small_slots
            or self.scratch_reserved + self.small_reservation > self.limits.scratch_bytes
        ):
            raise AzureIntakeError(503, "router_intake_busy")
        lease = AzureIntakeLease(self)
        self.active += 1
        self.scratch_reserved += lease.reserved
        return lease

    def upgrade(self, lease: AzureIntakeLease) -> None:
        if self.large_owner is lease:
            return
        required = self.limits.max_input_bytes + self.limits.max_output_bytes
        delta = required - lease.reserved
        if (
            not self.ready
            or self.large_owner is not None
            or self.scratch_reserved + delta > self.limits.scratch_bytes
        ):
            raise AzureIntakeError(503, "router_intake_busy")
        self.large_owner = lease
        self.scratch_reserved += delta
        lease.reserved = required


class AzureIntakeLease:
    def __init__(self, resources: AzureIntakeResources) -> None:
        self.resources = resources
        self.reserved = resources.small_reservation
        self.started = time.monotonic()
        self.input_bytes = 0
        self._digest = hashlib.sha256()
        self._directory: Path | None = None
        self._io: asyncio.Task[Any] | None = None
        self._spawn: asyncio.Task[asyncio.subprocess.Process] | None = None
        self._process: asyncio.subprocess.Process | None = None
        self._wait: asyncio.Task[int] | None = None
        self._reap: asyncio.Task[bool] | None = None
        self._cleanup: asyncio.Task[bool] | None = None
        self._reader: Any = None
        self._sealed = False
        self._failed_io = False
        self._closing = False
        self.closed = False
        self._delivery_transferred = False
        self.prepared: PreparedAzureIntake | None = None
        self.attempt: PreparedAzureAttempt | None = None

    @property
    def input_path(self) -> Path:
        if self._directory is None:
            raise AzureIntakeError(503, "router_intake_unavailable")
        return self._directory / "input.json"

    @property
    def output_path(self) -> Path:
        return self.input_path.with_name("output.json")

    async def _run_io(self, operation: Callable[[], _T]) -> _T:
        if self._io is not None:
            raise AzureIntakeError(503, "router_intake_busy")
        task = asyncio.create_task(asyncio.to_thread(operation))
        self._io = task
        try:
            return await asyncio.shield(task)
        finally:
            if task.done():
                self._io = None

    def _create_spools(self) -> None:
        self._directory = Path(tempfile.mkdtemp(prefix="azure-intake-", dir=self.resources.root))
        for path in (self.input_path, self.output_path):
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            os.close(descriptor)

    def _write(self, chunk: bytes) -> None:
        descriptor = os.open(self.input_path, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "wb", buffering=0) as handle:
            view = memoryview(chunk)
            for offset in range(0, len(view), IO_CHUNK_BYTES):
                piece = view[offset : offset + IO_CHUNK_BYTES]
                while piece:
                    count = handle.write(piece)
                    if count is None or count <= 0:
                        raise OSError("Incomplete private spool write")
                    piece = piece[count:]
            self._digest.update(chunk)
            self.input_bytes += len(chunk)

    async def write(self, chunk: bytes) -> None:
        if self._closing or self._sealed or self._failed_io or not isinstance(chunk, bytes):
            raise AzureIntakeError(503, "router_intake_unavailable")
        if len(chunk) > self.resources.limits.max_input_bytes - self.input_bytes:
            raise AzureIntakeError(413, "invalid_request")
        if self.input_bytes + len(chunk) > SMALL_INPUT_BYTES:
            self.resources.upgrade(self)
        try:
            if self._directory is None:
                await self._run_io(self._create_spools)
            await self._run_io(lambda: self._write(chunk))
        except OSError as exc:
            self._failed_io = True
            raise AzureIntakeError(503, "router_intake_unavailable") from exc

    async def _reap_child(self) -> bool:
        if self._spawn is None:
            return True
        if self._spawn.cancelled():
            self.resources.uncertain.add(self)
            return False
        if self._spawn.done() and self._spawn.exception() is not None:
            self._spawn = None
            if self.resources.child_owner is self:
                self.resources.child_owner = None
            return True
        try:
            async with asyncio.timeout(2):
                if self._process is None:
                    self._process = await asyncio.shield(self._spawn)
                if self._wait is None:
                    self._wait = asyncio.create_task(self._process.wait())
                if self._process.returncode is None:
                    with suppress(ProcessLookupError):
                        self._process.terminate()
                try:
                    async with asyncio.timeout(0.5):
                        await asyncio.shield(self._wait)
                except TimeoutError:
                    if self._process.returncode is None:
                        with suppress(ProcessLookupError):
                            self._process.kill()
                    await asyncio.shield(self._wait)
        except (TimeoutError, OSError):
            self.resources.uncertain.add(self)
            return False
        self._spawn = None
        self._process = None
        self._wait = None
        if self.resources.child_owner is self:
            self.resources.child_owner = None
        return True

    async def _finish_child(self) -> bool:
        if self._reap is None or self._reap.done():
            self._reap = asyncio.create_task(self._reap_child())
        return await asyncio.shield(self._reap)

    def _validate_prepared(
        self, value: PreparedAzureIntake, policy: AzureIntakePolicy, operation: str
    ) -> None:
        document = policy.document
        model = document.models.get(value.model)
        if (
            value.policy_digest != policy.digest
            or value.input_digest != self._digest.hexdigest()
            or value.input_bytes != self.input_bytes
            or value.operation != operation
            or document.aliases.get(value.requested_model, value.requested_model) != value.model
            or model is None
            or value.backends != model.backends
            or not value.accepted_backends
            or value.accepted_backends
            != tuple(name for name in model.backends if name in value.accepted_backends)
            or (value.stream and not model.streaming_enabled)
            or model.price is None
            or not 0 < value.max_encoded_bytes <= self.resources.limits.max_output_bytes
            or any(
                document.backends[name].provider not in AZURE_PROVIDERS
                or operation not in document.backends[name].operations
                for name in value.backends
            )
        ):
            raise AzureIntakeError(503, "router_intake_unavailable")
        price = model.price
        try:
            if all(document.backends[name].provider == "azure_mai" for name in value.backends):
                expected = price.image_output_per_image
                if value.estimate.input_tokens or value.estimate.output_tokens:
                    expected = None
            else:
                expected = (
                    value.estimate.input_tokens * price.input_per_million
                    + value.estimate.output_tokens * price.output_per_million
                ) / 1_000_000
        except OverflowError as exc:
            raise AzureIntakeError(503, "router_intake_unavailable") from exc
        if (
            expected is None
            or not math.isfinite(expected)
            or expected != value.estimate.estimated_cost_usd
        ):
            raise AzureIntakeError(503, "router_intake_unavailable")

    async def _child(self, control: _WorkerControl, deadline: float) -> _WorkerReply:
        if (
            self._closing
            or self._failed_io
            or not self.resources.ready
            or self.resources.child_owner is not None
        ):
            raise AzureIntakeError(503, "router_intake_busy")
        self.resources.child_owner = self
        raw = control.model_dump_json().encode()
        if len(raw) > METADATA_BYTES:
            self.resources.child_owner = None
            raise AzureIntakeError(503, "router_intake_unavailable")
        limits = self.resources.limits
        bootstrap = "import sys; sys.path.insert(0, sys.argv.pop(1)); from foundry_router.api.azure_intake_worker import main; raise SystemExit(main())"
        self._spawn = asyncio.create_task(
            asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-c",
                bootstrap,
                _SOURCE_ROOT,
                str(self.input_path),
                str(self.output_path),
                str(limits.child_address_space_bytes),
                str(limits.child_cpu_seconds),
                str(control.output_limit_bytes),
                str(deadline),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                limit=METADATA_BYTES + 1,
                env={"PATH": "", "PYTHONDONTWRITEBYTECODE": "1"},
                close_fds=True,
                start_new_session=True,
            )
        )
        try:
            async with asyncio.timeout_at(deadline):
                self._process = await asyncio.shield(self._spawn)
                self._wait = asyncio.create_task(self._process.wait())
                if self._process.stdin is None or self._process.stdout is None:
                    raise AzureIntakeError(503, "router_intake_unavailable")
                self._process.stdin.write(raw)
                await self._process.stdin.drain()
                self._process.stdin.close()
                await self._process.stdin.wait_closed()
                metadata = bytearray()
                while len(metadata) <= METADATA_BYTES:
                    chunk = await self._process.stdout.read(METADATA_BYTES + 1 - len(metadata))
                    if not chunk:
                        break
                    metadata.extend(chunk)
                code = await asyncio.shield(self._wait)
                if len(metadata) > METADATA_BYTES or code != 0:
                    raise AzureIntakeError(503, "router_intake_unavailable")
                load_bounded_json(metadata.decode(), max_bytes=METADATA_BYTES)
                return _WorkerReply.model_validate_json(metadata)
        except TimeoutError as exc:
            raise AzureIntakeError(408, "request_timeout") from exc
        except (OSError, ValueError) as exc:
            if isinstance(exc, AzureIntakeError):
                raise
            raise AzureIntakeError(503, "router_intake_unavailable") from exc
        finally:
            await self._finish_child()

    def _control(
        self,
        policy: AzureIntakePolicy,
        operation: Literal["responses", "embeddings"],
        deadline: float,
        *,
        backend_id: str | None = None,
    ) -> _WorkerControl:
        if (
            policy.document.limits != self.resources.limits
            or self._directory is None
            or not self.input_bytes
            or self._io is not None
            or self._failed_io
            or self._closing
        ):
            raise AzureIntakeError(503, "router_intake_unavailable")
        if (
            time.monotonic() >= deadline
            or deadline > self.started + policy.document.timeout_seconds
        ):
            raise AzureIntakeError(408, "request_timeout")
        self._sealed = True
        limits = self.resources.limits
        return _WorkerControl(
            stage="prepare" if backend_id is None else "encode",
            policy=policy.document,
            policy_digest=policy.digest,
            input_digest=self._digest.hexdigest(),
            input_bytes=self.input_bytes,
            output_limit_bytes=(
                limits.max_output_bytes
                if self.resources.large_owner is self
                else min(limits.max_output_bytes, 2 * SMALL_INPUT_BYTES)
            ),
            operation=operation,
            started_monotonic=self.started,
            deadline_monotonic=deadline,
            prepared=self.prepared,
            backend_id=backend_id,
        )

    async def prepare(
        self,
        policy: AzureIntakePolicy,
        operation: Literal["responses", "embeddings"],
        *,
        deadline: float,
    ) -> PreparedAzureIntake:
        reply = await self._child(self._control(policy, operation, deadline), deadline)
        if reply.error is not None:
            raise AzureIntakeError(reply.error.status, reply.error.code)
        if reply.prepared is None:
            raise AzureIntakeError(503, "router_intake_unavailable")
        self._validate_prepared(reply.prepared, policy, operation)
        self.prepared = reply.prepared
        return reply.prepared

    def _verify_output(self, attempt: PreparedAzureAttempt) -> None:
        digest = hashlib.sha256()
        count = 0
        descriptor = os.open(self.output_path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as handle:
            while chunk := handle.read(IO_CHUNK_BYTES):
                count += len(chunk)
                if count > self.resources.limits.max_output_bytes:
                    raise ValueError("Output exceeds its bound")
                digest.update(chunk)
        if count != attempt.output_bytes or digest.hexdigest() != attempt.output_digest:
            raise ValueError("Output binding mismatch")

    async def encode(
        self, policy: AzureIntakePolicy, backend_id: str, *, deadline: float
    ) -> PreparedAzureAttempt:
        prepared = self.prepared
        if prepared is None or self._reader is not None or self._delivery_transferred:
            raise AzureIntakeError(503, "router_intake_unavailable")
        self._validate_prepared(prepared, policy, prepared.operation)
        if backend_id not in prepared.accepted_backends:
            raise AzureIntakeError(503, "router_intake_unavailable")
        # The child proved the encoded envelope using the mature serializer.
        # Promote only this request's actual possible output, preserving small capacity.
        if prepared.max_encoded_bytes > min(
            self.resources.limits.max_output_bytes, 2 * SMALL_INPUT_BYTES
        ):
            self.resources.upgrade(self)
        # A failed/cancelled replacement never authorizes reading the previous capability.
        self.attempt = None
        reply = await self._child(
            self._control(policy, prepared.operation, deadline, backend_id=backend_id), deadline
        )
        if reply.error is not None:
            raise AzureIntakeError(reply.error.status, reply.error.code)
        attempt = reply.attempt
        backend = policy.document.backends[backend_id]
        if (
            attempt is None
            or attempt.policy_digest != policy.digest
            or attempt.input_digest != prepared.input_digest
            or attempt.backend_id != backend_id
            or attempt.provider != backend.provider
            or attempt.deployment != backend.deployment
            or attempt.output_bytes > self.resources.limits.max_output_bytes
        ):
            raise AzureIntakeError(503, "router_intake_unavailable")
        try:
            await self._run_io(lambda: self._verify_output(attempt))
        except (OSError, ValueError) as exc:
            raise AzureIntakeError(503, "router_intake_unavailable") from exc
        self.attempt = attempt
        return attempt

    async def output_chunks(self, attempt: PreparedAzureAttempt) -> AsyncIterator[bytes]:
        if (
            self._closing
            or not isinstance(attempt, PreparedAzureAttempt)
            or attempt != self.attempt
            or self._reader is not None
        ):
            raise AzureIntakeError(503, "router_intake_unavailable")

        def open_reader() -> None:
            descriptor = os.open(self.output_path, os.O_RDONLY | os.O_NOFOLLOW)
            self._reader = os.fdopen(descriptor, "rb")

        await self._run_io(open_reader)
        try:
            while chunk := await self._run_io(lambda: self._reader.read(IO_CHUNK_BYTES)):
                yield chunk
        finally:
            if self._io is None:
                await self._run_io(self._close_reader)

    def _close_reader(self) -> None:
        if self._reader is not None:
            self._reader.close()
            self._reader = None

    def _remove_spools(self) -> None:
        self._close_reader()
        if self._directory is not None:
            for name in ("input.json", "output.json"):
                (self._directory / name).unlink(missing_ok=True)
            self._directory.rmdir()
            self._directory = None

    async def _close(self) -> bool:
        if self._io is not None:
            try:
                async with asyncio.timeout(2):
                    await asyncio.shield(self._io)
            except TimeoutError:
                self.resources.uncertain.add(self)
                return False
            except (OSError, ValueError):
                self._failed_io = True
            finally:
                if self._io.done():
                    self._io = None
        if not await self._finish_child():
            return False
        try:
            await self._run_io(self._remove_spools)
        except OSError:
            self.resources.uncertain.add(self)
            return False
        self.resources.active -= 1
        self.resources.scratch_reserved -= self.reserved
        if self.resources.large_owner is self:
            self.resources.large_owner = None
        self.resources.uncertain.discard(self)
        self.closed = True
        return True

    async def close(self) -> bool:
        if self.closed:
            return True
        self._closing = True
        if self._cleanup is None or self._cleanup.done():
            self._cleanup = asyncio.create_task(self._close())
        return await asyncio.shield(self._cleanup)


class AzureIntakeDeliveryOwner:
    """Attach only when future route integration transfers the lease to ASGI delivery."""

    def __init__(self) -> None:
        self.lease: AzureIntakeLease | None = None
        self.deadline: float | None = None
        self._finalized = False

    def transfer(self, lease: AzureIntakeLease, deadline: float) -> None:
        if (
            self._finalized
            or self.lease is not None
            or lease.closed
            or lease._closing
            or lease._delivery_transferred
            or not math.isfinite(deadline)
        ):
            raise ValueError("Invalid intake delivery transfer")
        lease._delivery_transferred = True
        self.lease = lease
        self.deadline = deadline

    async def finalize(self) -> None:
        self._finalized = True
        if self.lease is not None:
            await self.lease.close()


class AzureIntakeDeliveryMiddleware:
    """Unregistered foundation; outer wrapping leaves existing output finalizers intact."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        owner = AzureIntakeDeliveryOwner()
        scope.setdefault("state", {})[_STATE_KEY] = owner

        async def bounded_send(message: Any) -> None:
            if owner.lease is None:
                await send(message)
            else:
                async with asyncio.timeout_at(owner.deadline):
                    await send(message)

        try:
            await self.app(scope, receive, bounded_send)
        finally:
            await owner.finalize()
