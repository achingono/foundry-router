# ACA exec transport amendment

Status: proposed for independent review before implementation. Core maintenance scope, fixed inference bodies, financial rules, approvals, one-use consumption and the remote inference program remain unchanged.

## Observed failure

Read-only preparation failed before any child START or prepared packet. The persistent run directory remains empty; no inference, ingress mutation or restart occurred. Azure CLI 2.93.0 forwards its complete startup command in the WebSocket URL. Harmless fixed-print probes showed a command of 1,837 bytes (1,849 URL-encoded) succeeding and one of 3,437 bytes (3,449 encoded) failing at the WebSocket handshake with HTTP 404. The full manifest command was 3,676 bytes (4,044 encoded). A double-quoted launcher also failed, so quoting alone is not an established cause.

A 207-byte fixed-print command successfully received 3,500 bytes over stdin after the remote READY marker and local PTY cbreak state were observed. Writing before handshake failed because the installed CLI calls `tty.setcbreak` with its flushing default after starting its reader. These probes printed only fixed markers and input lengths; no provider or router inference endpoint was invoked.

## Minimal transport change

The sole writer changes only the acceptance capsule, its unit tests and assigned evidence. Send a fixed compressed loader through the known working double-quoted `python -c` form, with only the public nonce and expected remote-program SHA256 as arguments. Require both raw and URL-encoded command lengths below 2 KiB. The loader imports the small standard-library prerequisites and installs a 10-second SIGALRM calling `os._exit(124)` before READY or stdin reads.

The loader emits one strict nonce/hash-bound READY record. The parent validates and persists it, then waits until the local PTY has ICANON cleared before sending any payload. A payload contains only the unchanged reviewed REMOTE_PROGRAM and fixed public argv; no credential value is transmitted. Encode a JSON envelope with exactly `program` and `argv` using zlib and base64, split into lines of at most 768 characters, and terminate with a dot line. Cap encoded input at 16 KiB, each line below 1 KiB and decompressed envelope at 64 KiB. Reject invalid base64, incomplete or trailing compressed data, unexpected fields, non-string or oversized argv, program-hash mismatch and nonce mismatch before executing the program. No files, listeners or descendants are created.

Use nonblocking writes and select-writable with offsets and a bounded transfer deadline, while retaining the collector's total 60-second deadline and output caps. Each byte is sent once; a partial write advances the offset, never restarts a command or replays an earlier segment. Missing/duplicate/mismatched READY, no cbreak, failed or incomplete transfer, malformed payload or missing runtime completion refuses and preserves the consumed marker. Bind loader and transfer artifacts into remote/independent-exit receipts. Existing runtime START/HTTP/TERMINAL/DONE sequencing is unchanged; the exit probe uses the same loader transport.

The unchanged runtime program resets its own 45-second alarm after loading. The explicit maximum from loader start is therefore 10 seconds for loading plus 45 seconds for program execution, not a claimed universal 45-second child lifetime. Local CLI termination remains insufficient evidence of remote exit; the independent same-instance PID/start/nonce probe is still mandatory. The loader alarm also bounds a process left waiting if the local executor disappears before sending the payload. No inference retry, fallback or extra allocation is introduced.

## Verification

Check command and payload caps, exact argv round-trip including JSON packages, readiness/cbreak ordering, no write before both, duplicate/wrong markers, short-write offsets, bounded backpressure, frame/aggregate/decompression limits, malformed/truncated input, hash/nonce mismatch, and preserved consumed state on failures. Run the fixed loader on the pinned Linux image, including no-input alarm exit and successful unchanged program plus separate exit probe. Rerun focused coverage/static checks and full verification; obtain independent code review before a fresh read-only prepare and exact-packet review. Actual ACA calibration remains required before paid cases.
