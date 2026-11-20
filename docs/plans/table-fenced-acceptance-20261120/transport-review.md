# Independent transport amendment review

Astra reviewer `/root/recovery_deep_review` approved implementation of [the transport amendment](transport-amendment.md), SHA256 `069998de1537788876cb5360ed53f1d8e9b255b1ef0c1e8c88bb13eb0eb5a3be`, with no Critical/Major plan findings.

The bounded stdin loader addresses the measured command-length failure while preserving one-use consumption, unchanged inference code and independent exit verification. The maximum loader-plus-runtime lifetime is 55 seconds; only the runtime portion retains its 45-second alarm. Code review must verify bounded decompression, exact READY/nonce/hash validation, no writes before READY plus local cbreak, and offset-based partial writes without replay. Linux verification and fresh ACA calibration remain required before paid execution.

This verdict authorizes implementation, not live acceptance.

The subsequent frozen code review approved fresh read-only prepare and later exact-packet review, with no Critical/Major findings. Capsule SHA256: `eed3420556df86b34e491049be32aa9bf31b758a7486d9a746c39e91b688278a`; tests SHA256: `432bc9ebe6b43fabf5a35abafd73915d1a7cff5d3702105557de988b158464ab`. The reviewer verified bounded decompression/framing, READY/nonce/hash checks, READY-plus-cbreak ordering, offset writes without replay, transport receipt bindings, and the actual launcher's named nonce needed by the survivor scan. Loader and unchanged runtime hashes matched the supplied values. Native/full verification and live calibration remain separate gates before paid cases.
