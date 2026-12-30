# Selected guard exit criteria

- Production dispatch cannot build, log into Azure, deploy sample parameters, select memory defaults, or call paid smoke tests.
- The production guard fails explicitly and points to the maintenance runbook; it is not reported as a successful deployment.
- Existing push-to-staging behavior and its dependency graph remain unchanged.
- YAML structure, branch conditions, relative links and the final diff are checked and independently reviewed.
- The runbook preserves existing Table ledgers and configuration, distinguishes observed readback from concurrency guarantees, and does not present the deferred image-promotion design as implemented.
- No cloud mutation or new inference budget is introduced by this guard.
