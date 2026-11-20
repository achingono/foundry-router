# Selected production deployment guard

Independently approved after read-only ARM2025 discovery returned neither a header ETag nor a body ETag. Conditional-write support is unverified. The selected implementation is only a fail-closed production workflow guard and reviewed-maintenance runbook. The [automated image-promotion design](deferred-image-promotion.md) is deferred and is not an implementation requirement for this change.

1. Skip image build and its dependent staging validation for a production dispatch.
2. Replace the production deployment job with an immediate explicit refusal. It has no Azure login, credentials, mutation, paid smoke, or sample Bicep path. Preserve production concurrency with cancel-in-progress:false.
3. Remove the old production smoke job, which incorrectly used Bicep outputs and could dispatch paid requests. Staging keeps its existing behavior.
4. Document the independently reviewed maintenance path, immutable tested image evidence, protected configuration/state, single mutation owner, bounded rollout/readback and truthful uncertainty. Do not claim that a hash comparison prevents concurrent writes, that conditional writes are supported, or that automated promotion is available.
5. Validate YAML/job dependencies and production/push/manual-staging branches, review the diff and links, and obtain independent review. No runtime code is added, so runtime coverage/Docker rebuild are not applicable to this isolated workflow/documentation guard. Actual runtime releases retain their full verification gates.
