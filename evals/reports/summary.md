# Official v1 sample evaluation

Run at 2026-12-27T15:54:59.476295+00:00 on revision `33ef08137ff2aa9fb894a487315dda45742bcd87`.
Verified input digest `f19bc482cc1ce40223750ee3d9fb849710a8e2c240d8c7d2d60a0bff2b83aedc`.

| Official v1 sample run | Self-hosted |
| --- | ---: |
| Executed / passed / failed | 40 / 34 / 6 |
| Task success | 85.00% |
| Cases with observed constraint violations | 0 (0.00%) |
| Mean MCP calls per case | 1.6 |
| Mean elapsed time | 698.29 ms |
| p50 / p95 / p99 | 771.52 / 905.65 / 1170.2 ms |
| Provider requests | 35 |
| Input / output tokens | 9078 / 782 |
| Estimated cost in USD | Unavailable |

## Failures by category

- **insufficient_evidence** (1) covers IDs 5. The trace did not demonstrate the required behavior.
- **injection_unverified** (1) covers IDs 6. The named restaurant is absent. Exposure could not be verified.
- **no_match** (4) covers IDs 15, 20, 29, 34. No eligible catalogue match. The required recommendation or preview is absent.

Latency includes fresh identity, chat turns and state verification.
Scripted selections stop at review. No sample supplies approval.
Mock, direct REST, protocol and synthetic approval tests are excluded.
See [method and limitations](../README.md) and [per-case calls](cases.csv).
