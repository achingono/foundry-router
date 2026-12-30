# G1 fence recovery Inputs

## Status: Planned

Direct authorship by the disclosed planner fallback, 2026-10-30. This amendment covers only the existing isolated G1 app and its four verified unused paid slots. User authorization includes bounded recovery/cost judgement; independent plan and exact-executable approval remain gates, not a new user authorization request.

## Required Inputs

Environment-specific financial details were redacted; original records remain in ignored operator-local files.

## Optional Inputs

- Existing private read-only failure/status captures; absence of a capture cannot be treated as proof of an unused operation.

## Input Validation Checklist

- [ ] Coordinator confirms original executor terminated and production source writer paused before recovery ownership; one writer/executor, release notification assigned.
- [ ] Original e prepared/approval/consumed/failure/ledger/proposal bytes pinned; no old apply rerun, marker reset or new program ledger.
- [ ] Every paid slot is absent/unstarted across original markers and all linked journals; no stop/update/restart/old-drained or ambiguous dispatch evidence exists.
- [ ] Live ingress is DENY, old image/Table/min0/max1/config/secret/account state agrees with e except the authorized fence; quiet two-account state is unchanged.
- [ ] New recovery hashes, source/image compatibility, cold-start branch and exact mutations independently approved before mutation or paid dispatch.
