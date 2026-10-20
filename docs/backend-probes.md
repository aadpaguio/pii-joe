# Backend contract probes

Status: October 20, 2026. No live inference has been performed. No provider response fixtures have been invented. Shared-core tests use explicit synthetic scores.

| Backend | Known documentation | Unverified gate / next probe |
| --- | --- | --- |
| Decision / Jev | [Official TypeSafe Python SDK](https://github.com/typesafe-ai/typesafe-sdk-python) identified by the plan | Verify exact SDK/version, endpoint, combined yes/no and choice envelopes, normalized probabilities, usage, errors, and latency on authored synthetic input. Freeze winning Category leaf probability convention before calibration comparisons. |
| Clairic | [Model reference](https://developers.cloudflare.com/workers-ai/models/clairic/) identified by the plan | Verify live list alignment, empty/single/multiple values, Unicode offset units/end convention, truncation, usage passes, and score event. Field confidence requires an explicit ADR clarification before comparable curves; no fabricated per-item scores. |

Neither adapter nor concrete Detector is shipped in this first shared-core milestone. Next: verify access, capture sanitized synthetic response fixtures, settle probability semantics, then define backend protocols from observed contracts. Hosted adapters must enforce explicit offsite opt-in before transport.
