# Azure large request intake — measured implementation plan

**Status: Planned.** Preserve the ordinary/non-Azure intake policy and add an explicitly enabled Azure resource envelope after server-owned model/operation resolution. Begin with the simplest full-JSON pipeline on a 4 CPU / 8 GiB Linux candidate; use one early-owned large lane and bounded small intake. Measure copies, GIL stalls, actual worker/delivery lifetime and consuming-mock forwarding before selecting the implementation.

The provisional 1 GiB wire envelope covers ordinary inline representations of the documented 512 MB image content plus Base64/JSON overhead. It is not a published Azure wire maximum. One idle required representation must pass; returning busy is acceptable only for measured concurrent contention. Keep maximum readiness latency <=2 seconds and peak memory <=70% of the candidate container. A failing full-object candidate requires a concrete separately reviewed fallback, rather than an automatic spool/process framework.

Table/one migration precedes payload deployment. The source writer begins only after the current G1 handoff and independent plan review. Azure OpenAI Responses/embeddings and the already-supported Azure Anthropic/MAI text shapes are explicit increments; other providers and financial/streaming safety stay preserved. No paid giant-payload inference is needed.

- [Inputs and inspected constraints](inputs.md)
- [Ordered implementation and benchmark activities](activities.md)
- [Outputs](outputs.md)
- [Measurable exit criteria](exit-criteria.md)
- [Risks and measurement decisions](risk-register.md)
- [Planning evidence](evidence.md)
