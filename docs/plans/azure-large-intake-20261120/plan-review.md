# Independent payload benchmark plan review

Astra reviewer `/root/recovery_plan_review`, November20: **APPROVED for phase1 local no-provider benchmark harness and architecture measurement after G1 source-writer handoff**. No Critical/Major blocker for that scope.

This is not yet approval of runtime features or a1GiB production envelope. Return measurements and a selected concrete architecture for review. Provider egress must be isolated, credentials synthetic, generator/mock memory outside the measured router cgroup, and router descendants/page cache/overlapping buffers counted. An independent concurrent process measures readiness including GIL stalls. Benchmark-only ceiling overrides must be explicit; a413 is not a capacity pass.

Independently hashed twice, unchanged:

```
751bbf2d69e406afef0fb2585391cc1fe1d32fdbd6b945494994a6b000ca9ce2 activities.md
5e45f8c18afbcb1c96d8c80c708bb6cafedf5bb6a824a1f93d0d952bc8ce7438 evidence.md
1ca292c0a83faeedbd2700cdd1225acd7db70ba2941e7f8f5e32fea0b3a1b647 exit-criteria.md
0ee7ac9b35181b6cdae588c3907ed237451db543ee8695a898e20ab693ef51b2 index.md
0571756ca9d7016fe6d0d41f569300ab71eebe5f588f691c086f01cf9acb69dc inputs.md
977575ea90f08b6b14c9eb382ffd23e61b3a6e5d22ffe286e2072f5086b0b934 outputs.md
ced7cb4dbdacea3a60281f8d9f3bb354a5c799d2ff244e496408aeac5c212997 risk-register.md
```

Docker host inspection:14CPUs,16,745,230,336 bytes available,aarch64. The proposed4CPU/8GiB limits fit this host; deployed images remain Linux/amd64 and architecture/performance differences must be identified in measurements.
