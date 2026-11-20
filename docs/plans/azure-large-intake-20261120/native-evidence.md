# Native helper measurements, November20

**Verified helper/resource probes; runtime integration and production capacity remain unverified.** The independently approved native packet SHA256 was `a775f98e2b0e2e7baed9c2d627ecc93b41ab17d8f0e3818eed358b82ddd11679`. Its frozen benchmark source SHA256 was `dd3e4a6334e554709a4fb2b7353891c3dd5d1b5fffdadf96be3c8f11f4079bc4`; the pinned image digest was `sha256:36d453f80c2fd8af990eab43f9030c3da1e0992b247aaaf742b31aff9c3bcea4`.

All seven cases ran sequentially on existing native x86_64 Walnut capacity. The worker was enforced at6GiB, with separate512MiB driver,256MiB mock and256MiB coordinator. The target service budget was8GiB, and the benchmark gate remained70%of that target. Fresh available host memory exceeded9GiB before every launch. Containers had no published ports; worker traffic used the isolated internal mock network. No provider credentials or inference traffic were used.

| Case | Input wire bytes | Peak worker cgroup bytes | Maximum readiness seconds |
| --- | ---: | ---: | ---: |
| 1MiB image | 1,398,266 | 91,869,184 | 0.03727 |
| 1MiB image, literal Unicode | 1,406,546 | 106,622,976 | 0.04410 |
| 1MiB image, escaped Unicode | 1,406,582 | 99,295,232 | 0.03884 |
| 536,870,911-byte image content | 715,828,046 | 2,951,958,528 | 0.11778 |
| Same image, literal Unicode | 715,836,326 | 5,820,612,608 | 0.14046 |
| Same image, escaped Unicode | 715,836,362 | 2,952,183,808 | 0.14421 |
| 8MiB text, late emoji | 8,388,683 | 176,484,352 | 0.03964 |

Every case had zero readiness failures, no OOM, successful child exit, proven spool cleanup and matching expected input/encoded upstream byte counts and digest. Literal and escaped forms normalized to the same encoded bytes/digest within their size class. Native literal Unicode peaked at67.8%of the8GiB target, only192,341,606bytes below the70%threshold. This is insufficient evidence for complete runtime/estimator/mixed-traffic headroom or a4GiB address-space limit. Those remain enablement calibration gates.

Pressure observations were recorded in the explicit order `/proc/pressure/memory`, then `/proc/pressure/cpu`. CPU `some` avg10 peaked at44.61%on the shared4CPU host. Memory `some` and `full` avg10 peaked at0.66%only during the large literal-Unicode case; the other cases recorded0%. CPU `full` remained0%. A preflight before the escaped-Unicode **smoke** sawCPU18.90%and refused to launch; the later low-pressure recheck passed before that case's sole launch. No consumed benchmark case was replayed. SharedCPU contention remains a reproducibility limitation.

All coordinators exited0 without OOM. Their inherited API-image Docker healthchecks timed out because the coordinator entrypoint runs the benchmark, not the API server; this is distinct from the independently sampled worker readiness above. The benchmark did not change host service or registry configuration.

Exact post-run verification found all28owned containers and7owned networks absent, no remaining container mount under the owned host directory, and then removed only the known copied source/results and empty temporary directories. The cached pinned image remains. Local private evidence, including per-case results/inspect/pressure/cleanup records and final cleanup, is under `/private/tmp/foundry-native-packet-vvpm5evq/`.

Independent read-only evidence verification confirmed source/packet identity, all seven result invariants, normalization parity and cleanup record linkage. Its first pressure interpretation reversed the two files; the ordering and corrected values above were checked directly by the executor. These are synthetic resource probes: near-maximum image content plus instructions may exceed a provider's combined-content limit, and no provider acceptance is claimed.
