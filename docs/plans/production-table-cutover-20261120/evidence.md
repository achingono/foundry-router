# Production Table cutover evidence

Environment-specific operational details were redacted; original records remain in ignored operator-local files.

## Read-only resource preparation

Environment-specific historical details were redacted. Original operator records are retained privately.

## Dedicated production resources created and reconciled

After independent G1 acceptance, fresh identity, target absence, unchanged parent settings and exact template/parameter/what-if hash checks passed. Independent review approved exact create proposal SHA256 `374a4e9c55c9eb5258e15cfb997a9bdd0404e9a0027d1904086e7800158bdf8e`, including deployment name `fr-prod-tables-20261120`. A persistent create-only marker preceded the single Incremental deployment; Azure reported Succeeded.

The initial postcheck used unsupported Azure CLI `role assignment list --scope ... --all` together and stopped after deployment. The command log confirms: “group or scope are not required when --all is used”. No deployment replay occurred. Subsequent read-only reconciliation verified both dedicated tables, exactly one intended Table Data Contributor grant per table for the existing production runtime identity, unchanged storage parent and unchanged production configuration. Receipt SHA256 `56676906e9db2bead46fb629000316de394ebda821f88d0d8b0cc51479c40be6`, stored privately under `20261120-production-tables` in the persistent acceptance directory.

Whole-table emptiness through the runtime identity is still pending. No seeds, app secrets, ingress, production revisions or Table initialization were changed by this resource operation. Production remains memory/min1/max1. The [fixed batch amendment](batch-amendment.md) has [independent implementation approval](batch-review.md) to reduce exec connections during later paid tests.


## Production identity whole-table observation

Exact scan packet `3060c30cfbedbce26ce5d894da81136610a7fb0529048bdeb967fea24b0c210d` passed independent review. The complete command measured1,710raw/1,858URL-encoded bytes below the existing2,048-byte bound. The unchanged fixed scanner ran once through the exact production runtime identity, exhausted both whole-table enumerations with zero rows, reached natural CLI exit0, and passed its separate process-exit probe. Exactly two exec sessions were consumed; no retry, provider call or mutation occurred.

Receipt SHA256 `5fc6098b8757939a41712152663f7d9e6851ce587f42212e2ff5e6a6c86dd684` is in private persistent directory `20261120-production-scan-81b63593`. Emptiness is observed at those times under the no-writer premise, not guaranteed perpetually. Revalidate the same table identity/grants and absence of intervening writers before initialization. Production remains memory-backed and public; no seed or application reference was written.


## Unused maintenance model/price versions prepared

Independent review approved proposal `d31f305c013fc98999f38c217526c75c6b184017ad997f3448c25a2a0c40f293` to create the two unused temporary-pool and price versions before fencing, shortening the later outage without changing application references. Fresh original model/price equality and unused names were verified; each secret had a create-only marker before its single `set`. Returned version references and exact content hashes were re-read and verified.

The first tool request was not executed because automatic approval review hit a model token-rate limit. After backoff the same authorized operation passed automatic review and ran once. Both versions are verified in private persistent directory `20261120-production-maintenance-secrets`, receipt SHA256 `3d9432b2af82684582cf77cb4aafe46b2687ecb8a5557eef7a1395e577a1b2f9`. Production configuration stayed unchanged. Neither secret is referenced by the app; no seed, provider call or additional test reservation occurred. Fresh post-fence canonical seeds and reviewed activation remain required.
