# Production Table cutover risks

| Risk | Control |
| --- | --- |
| Duplicated wallet from concurrent memory/Table or stale seed replay | Fence/drain/freshfloor, stopallmemory, createonce dedicated tables, permanent Table identity afterward |
| Lost control-plane acknowledgement | Consume once, read-only reconciliation; no automatic resend/recovery |
| Cycle change during cutover | Refresh and bound packet within cycle margin; stop stale seed promotion |
| Floating-point residual or duplicated backend mirrors | Canonical groups only, subtract tinyresidual then Decimalfloor; reviewer arithmetic |
| Missing budget history | Retain priorUSD1unknown, consumeG1newreserve and G2withinremaining overallUSD0.10 |
| Wrong group served by weighted routing | Two temporary single-candidate maintenance pools; preserve original pools and restore exact references |
| Role/secret changes exceed scope | Existingtablesmodule, table-scopedruntime grants; minimalactualoperatorsecretwritepermission onlyifneeded, remove taskcreatedgrant |
| Failed restoration or partialrows | Remain fenced; no delete/reseed/newtable/oldmemory shortcut |
| Broader feature accidentally implied | Table/one only; quota/payload/metrics/scaling remain separately gated |
