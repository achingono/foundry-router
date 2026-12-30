# Model Alias Inputs

## Required Inputs

Environment-specific historical details were redacted. Original operator records are retained privately.

## User-Supplied Background

- [Codex issue 24879](https://github.com/openai/codex/issues/24879)
- [Codex model catalog](https://github.com/openai/codex/blob/main/codex-rs/models-manager/models.json)
- [Codex model metadata](https://github.com/openai/codex/blob/main/codex-rs/protocol/src/openai_models.rs)
- [Codex issue 47916](https://github.com/openai/codex/issues/47916)

These references and the asserted `auto_review_model_override` behavior were supplied by the
user; their current contents were not verified during drafting. The general alias design depends
on the observed naming failure and router contracts, not an assumed Codex setting or issue status.
Verify the actual client version/request contract before claiming reviewer compatibility.

## Optional Inputs

- Additional explicit aliases and operator-selected canonical targets.
- Bounded synthetic approval-client cases with expected allow, deny and error dispositions.
- Live-only configuration/credential references and request/token/spend limits.

## Input Validation Checklist
- [x] Clean tree at `333db5e`, canonical docs, source and affected tests inspected.
- [x] Actual error name distinguished from the additional user-requested alias.
- [x] Independent review completed and findings addressed.
- [ ] Target pool and client contract reverified before live enablement.
