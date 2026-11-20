# Native Azure intake operations

Status: **Implemented, default off; production enablement Planned.** This integration does
not authorize enabling the flag or changing a production resource envelope. Production
remains memory-backed with one worker and `maxReplicas: 1`.

Set `FOUNDRY_AZURE_INTAKE_ENABLED=false` for the existing request path. Enabled startup
validates Linux resource controls, an explicitly calibrated child address-space budget,
free private scratch capacity and one bounded no-network parser/serializer worker probe.
Liveness and admin remain available on unavailable intake startup. Readiness includes
`azure_intake_ready`; authenticated Responses/embeddings fail with controlled 503 before
credit or backend dispatch when the runtime/policy or cleanup proof is unavailable.
Admin `azure_intake` exposes effective limits and aggregate lease/large/child/cleanup counts.
It contains no scratch paths, request content or process credentials. A single bounded
recovery task retries uncertain lease cleanup; capacity returns only after child exit,
outstanding I/O completion and owned-spool cleanup are proved. Shutdown removes only
its empty private lifetime directory, retaining uncertain producer-owned data. Closing and
closed runtimes refuse admission and cannot regain readiness through recovery.

Enabled intake reads the network ASGI input once into an admitted private spool. Actual
ordinary-sized input replays through the existing parser and provider route, including
signed JSON offload. Declared larger Content-Length does not extend the original intake
deadline. Crossing the actual ordinary byte limit may promote intake to the Azure
absolute deadline measured from the same start. Unsupported, unknown and mixed oversized
pools retain 413. Oversized prepared support is native `azure_foundry` Responses/embeddings
only. Translated-provider enlargement remains a separate increment.

Child A shares the absolute intake deadline. Child B encodes only the selected backend
under the smaller of the unchanged reservation deadline and configured child wall allowance.
Retries replay verified identical bytes; failover drains old reader ownership before encoding
another backend. The immutable checked estimate drives routing and quota. Credit admission
reserves at most the configured retry count times that estimate for each selected backend;
settlement charges observed usage or the frozen estimate plus each uncertain earlier upload.
Successful-response financial facts remain owned through later health, routing and settlement
awaits, including cancellation. Dispatch liability is independent of monetary price.
Each internal HTTP retry admits its own quota entry under remaining reservation time, and
settles the previous entry conservatively. Every backend selection binds its configured quota
group; selecting an unlimited group clears the earlier binding. Unsent current retry quota is released without
removing earlier recorded consumption. Failover settles first-backend liability before
reserving another backend. Confirmed preparation failures refund the unused credit reserve.

Intake spools stay owned through actual ASGI delivery for streaming and nonstreaming
responses. Slow sends use the reservation deadline; ordinary Google retains its tighter
intake/reservation deadline and generated-output finalizers. Meaningful SSE output never
triggers retry or failover. Upstream usage and cleanup remain owned by the existing stream
finalizers, including an unstarted-response fallback for a stalled response-start send.

Full runtime Unicode representation/mixed-traffic capacity calibration, actual ACA above-old-limit
no-provider acceptance, vertical resource/cost selection and exact deployment approval remain
release gates. Small and 8 MiB synthetic transport checks establish semantics only, with
no real provider traffic. See [configuration](../configuration/index.md) and
[integration evidence](../plans/azure-large-intake-20261120/native-route-integration-evidence.md).
