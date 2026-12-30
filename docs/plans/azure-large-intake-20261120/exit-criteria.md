# Azure large intake exit criteria

## Architecture and implementation gates

- [ ] Independent plan review before benchmark/feature implementation; source ownership handed off from the current G1 writer.
- [ ] Required ordinary idle cases pass the strict parse, conservative estimate, upstream rewrite and consuming mock on the selected Linux shape.
- [ ] Peak router cgroup memory is at most 70% of 8 GiB (candidate shape), no OOM/leak, and maximum concurrent readiness response is 2 seconds or less.
- [ ] Measured decode/parse/serialize GIL stalls, scratch and worker lifetime justify the chosen full-object or separately reviewed fallback architecture.
- [ ] Final Azure provider/operation eligibility, aliases/mixed pools/model-last and non-Azure size/deadline precedence are tested.
- [ ] Actual-byte bounds and aggregate lane ownership apply before large allocation and persist until all work/delivery releases once.
- [ ] Estimator/reservation parity, media-profile and pricing failure behavior, quota separation and SSE/no-retry semantics hold.
- [ ] Azure Anthropic/MAI above-old-byte-cap supported text cases pass their own adapter/recheck tests; unsupported features are unchanged.
- [ ] New implemented code and full runtime meet at least 80% coverage; applicable tests/static/build/emulator/Sonar and deep review recorded, unresolved Major/Critical addressed.

## Deployment gates

- [ ] Production Table/one migration passed before payload rollout; no stale seed or simultaneous memory writer.
- [ ] Exact release packet independently reviewed; actual CPU/memory/admission/deadline settings meet measured capacity and preserved provider/account scope.
- [ ] Deployed readiness, effective settings and bounded no-provider intake probes pass; giant synthetic data was never sent to paid providers.
- [ ] Operations/API/configuration/security/architecture/traceability and links/secrets/claims reflect measured scope.

## Required capacity matrix

Image inputs include structurally valid ordinary inline representations near both 512,000,000 and 536,870,912 content bytes, with raw/Base64/full JSON sizes recorded separately; include below/at/above headroom probes without locally asserting Azure acceptance. PDF input uses its distinct near-50 MB representation. Exercise compact/ordinary whitespace, Unicode escaping, model-last chunking, image lists and server-priced tool/schema metadata. Embeddings and Azure translated text use their supported shapes and consuming mocked semantic errors; no exact local tokenizer/context validation is introduced.

A failed idle supported representation is a failed capability gate. A 503 is successful overload handling only for genuine concurrent contention after that idle gate passes. This matrix is a measured service envelope, not every possible JSON encoding or provider-acceptance claim.

| Role | Status |
| --- | --- |
| Plan author | Sol; plan only |
| Independent reviewer | Pending |
| Source/test writer | Awaiting G1 handoff and plan/benchmark decision |
| Deployment executor | Current user scope authorizes completion; exact technical release gates pending |
