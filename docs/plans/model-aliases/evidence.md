# Model Alias Evidence

## Status

**Implemented** with unit/integration verification. The subsequent [production rollout](../model-aliases-production/evidence.md) passed ACR/Azurite/Docker gates, six live Responses cases and actual approval-client allow/deny/error validation. Production remains memory/one; exact unfenced credit continuity and GitHub CI remain limitations. No approval-policy change.

## Evidence Log

Environment-specific historical details were redacted. Original operator records are retained privately.

## Review Dispositions

| Finding | Severity | Disposition |
| --- | --- | --- |
| Escalation error wording could imply an independently confirmed provider root cause | Suggestion | Quote/attribute the retained tool's reported HTTP404/model name and state provider logs/body were not independently inspected. |

The reviewer confirmed no blocking design findings. This is a plan review, not implementation,
current target availability or actual approval-client validation.

## Cross-Plan Review Findings

Independent cross-plan review session, 2026-10-05. Reviewed alongside
`google-ai-studio-adapter` and `google-ai-studio-tools-multimodal` plans.

| Finding | Severity | Disposition |
| --- | --- | --- |
| `FOUNDRY_MODEL_ALIASES_JSON` runtime parser caps at 256 KiB but Azure Container Apps env vars are practically bounded to ~32 KiB | Minor | Document that the runtime bound is defensive; container environment configuration in Bicep is practically limited by Azure Container Apps environment limits |
| `execute_with_single_failover` / `select_candidate_backend` do not accept `requested_model` or `is_alias` parameters | Minor | During A2, update routing signatures to accept optional `requested_model` / `is_alias` (or an immutable `ModelIdentityContext`) defaulting to direct-model behavior for backward compatibility |
| `/admin/status` schema placement of `model_aliases` is unspecified (top-level vs nested under `config`) | Minor | Confirm during A3 that `model_aliases` is a top-level key alongside `models` for consistent admin tooling discovery |
| `foundry_router_starting` log event in `main.py` does not include alias information | Minor | Add `model_aliases=list(settings.model_aliases.keys())` (or alias count) to the startup event during A5 so operators can verify active aliases on container start |
| Provider response `model` string (e.g. `gpt-6.1-sol-2024-08-06`) is returned unchanged; client must accept it | Minor | Plan correctly mandates no SSE rewriting (R7); verify client acceptance during Separate Live Gates |

Verdict: **Approved for implementation** with no blocking findings. All five items are
minor and addressable during their respective implementation activities (A2–A5 and
live gates) without plan revision.

## Future Evidence

Record actual unit/integration/coverage/lint/type/Docker/Bicep/CI and implementation review results.
Keep live route success and actual reviewer-contract verification separate; retain no sensitive
reviewer context, prompt/output bodies or credentials. User-provided references are background,
not verified Codex configuration documentation.
