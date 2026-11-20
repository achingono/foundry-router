# Independent integration-plan review

An independent Astra session conditionally approved the disabled first increment and proposed integration contracts in [the integration amendment](runtime-integration-amendment.md), SHA256 `46811d6e032d3d9a6744791da78663112ec03067c64f215b3d85bdb059d621b3`, with no Critical/Major plan findings.

Required implementation conditions:

- Both children receive a secret-free environment, closed unrelated file descriptors, bounded metadata, deadlines and resource controls. Validate bindings and numeric estimates before reservations.
- Track uncertainty per upstream attempt, including internal retries. Preparation failure releases only its undispatched reservation; it never erases liability from an earlier possibly dispatched attempt.
- Preserve the frozen estimate through deadline and settlement fallbacks; distinguish preparation from dispatch in the current in-attempt timeout handling.
- Retain ownership until actual child exit, outstanding I/O completion and downstream ASGI finalization. Uncertain cleanup keeps capacity unavailable, and middleware preserves existing generated-output cleanup.
- Calibrate complete estimator/adapter/serializer execution and mixed traffic before enablement. The current192MBbenchmark margin does not establish runtime headroom.

The existing parser/serializer is justified as the first implementation. The giant final matrix remains a release gate but need not precede authoring an unreachable foundation. Source implementation waits for the current writer's release. This verdict approves neither a resource envelope, new provider capabilities nor deployment.
