# Production deployment preservation inputs

The production workflow currently passes placeholder parameters to the general Bicep deployment. The sample requests new resources and omits state settings, whose defaults select memory. It also reconstructs secret references rather than preserving the verified immutable versions. A later deployment could undo the completed Table migration and provider configuration.

The user authorized finishing/deploying the production router. The existing infrastructure and ledger must persist across image upgrades. Resource IDs, endpoints, credentials and environment-specific configuration must not be committed. Preserve the unrelated experimental watchdog work.

Owning scope: a production image-promotion utility, the production branch of `.github/workflows/deploy.yml`, focused tests and operational documentation. General Bicep provisioning and staging behavior remain separate workflows. The final live protected-configuration hash is an external production environment variable, derived after the current acceptance gates pass.

Selected scope after independent review: only the workflow guard and maintenance runbook. A read-only ARM2025 response provided neither a header nor body ETag; conditional-write support remains unverified. The proposed automated promotion framework is deferred. No production resource or credential is changed by this implementation.
