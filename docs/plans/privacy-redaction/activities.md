# Activities

1. Identify actual account, subscription, project, resource and billing details in tracked files. Distinguish official constants and synthetic test data.
2. Keep original private operator records in an ignored local directory with restrictive permissions. Redact actual identities, subscription-specific balances and similar private information from tracked documentation without implying the replacements are real resources.
3. Replace embedded operator-specific account mappings in scripts with validated values supplied by ignored local operator inputs; preserve bounded read-only behavior and test with synthetic values. Update tests accordingly.
4. Run focused tests, lint and repository scans. Independently review the resulting diff and verify ignored local files are not staged. Commit and push only the current-tree cleanup; old Git history remains unchanged and must not be described as purged.
