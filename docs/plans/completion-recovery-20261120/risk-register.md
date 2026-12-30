# Completion recovery risks

| ID | Risk | Mitigation | Status |
| --- | --- | --- | --- |
| R1 | Broken/unreviewed existing draft mistaken for deployment candidate | Minimal recovery; tests and separate contextual review; disabled operational status | Open |
| R2 | Historical state or disappeared ledger used for replay | Current ARM/financial discovery; preserve consumed history, no reconstruction | Open |
| R3 | Broker research grows beyond actual acceptance requirement | Evaluate a permanently fenced local-only acceptance candidate with independent review; disclose evidence limits | Open |
| R4 | Memory restart or simultaneous writers creates credit | Drain/capture/freeze before Table migration; conservative canonical group seeds, no old revision auto-recovery | Open |
| R5 | Large-request fix exhausts memory or scale duplicates wallets | Measured resources and cancellation; shared state before scale, verify aggregation | Open |
| R6 | Required external model unavailable | Disclosed Sol fallback allowed by user routing; independent Astra retained | Confirmed |
| R7 | Untested prior draft semantics have further failures | Report failures; functional amendment before behavior changes | Open |

Open decisions: exact isolated acceptance design, original ledger recovery versus separately reviewed fresh accounting disposition, actual Linux host only if broker still required, measured resource envelope and final replica bounds.
