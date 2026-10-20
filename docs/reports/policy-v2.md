# Default policy v2: measured results

V2 explains which fragments count as PII and gives invented examples. The wording was committed before the 20 new validation documents were authored. It was not changed after seeing model answers. The five reserved hard cases were not used.

## Same saved chunks, different descriptions

We asked the category question on all 71 saved v3 chunks, with the exact same protected context and region. Each chunk was asked once with each policy. Gold labels identify 36 chunks containing PII and 35 without PII. A chunk may contain several categories; a category answer is counted as correct if it matches any gold category in that chunk.

| Category answer | V1 | V2 |
|---|---:|---:|
| PII chunks answered `none` | 3 | 0 |
| PII chunks given a matching category | 29 | 33 |
| PII chunks given a wrong category | 4 | 3 |
| PII-free chunks given a category | 12 | 8 |

On PII chunks, 3 changed from `none` to a category; 2 of those changed to a matching category. 0 changed in the other direction, to `none`.

On PII-free chunks, v2 added 1 unwanted answer(s) and removed 5 old category answers.

These are answers on chunks reached by the old search, not full detector recall. One answer per policy cannot separate wording effects from all model variation.

## Both methods on new documents

All 20 documents finished under both methods and both policies. The four conditions ran in shuffled order within each document, using seed 593. The redaction cutoff stayed at 0.5, Jev leaves at three words, and all other detector settings stayed fixed. This part includes changes to discovery and protected context.

| Method | Policy | PII hidden | Innocent text hidden | Requests | Input tokens | Cost |
|---|---|---:|---:|---:|---:|---:|
| Jev | v1 | 84.3% (306/363) | 42.7% (467/1094) | 210 | 91,425 | $0.003840 |
| Jev | v2 | 92.3% (335/363) | 30.9% (338/1094) | 202 | 150,036 | $0.006302 |
| Clairic | v1 | 76.9% (279/363) | 2.7% (29/1094) | 20 | 9,185 | $0.000919 |
| Clairic | v2 | 58.7% (213/363) | 4.4% (48/1094) | 20 | 21,465 | $0.002146 |

### Why Clairic hid less PII

Before applying any score cutoff, Clairic returned spans covering 357/363 PII characters under v1 and 360/363 under v2. The drop at 0.5 therefore does not mean it extracted much less PII. More of the returned PII had field scores below 0.5.

The cutoff left 78 returned PII characters visible under v1, versus 147 under v2. Keeping every returned span would also hide 57 innocent characters under v1 and 88 under v2. This is a saved-result diagnostic, not a recommendation to lower the cutoff.

Policy wording changes the meaning of a field answer and its score. The shared 0.5 cutoff was fixed for this experiment; the scores are not calibrated across methods or policy versions. Any new cutoff needs separate calibration data.

V2 remains available through `Policy.default(version="v2")`. V1 remains the shared default because v2 did not improve both methods at the existing cutoff.

Clairic cost is an estimate from input tokens; Jev cost is provider-reported. Longer instructions increase tokens per request. Policy wording is not a free change.

| Method / policy | PII characters sent, counting repeats |
|---|---:|
| decision-v1 | 3583 |
| decision-v2 | 3463 |
| extraction-v1 | 363 |
| extraction-v2 | 363 |

## Limits and reproducibility

These are small authored sets, not external benchmarks. The new set was authored after the policy, but by the same project and with the same labeling rules. Each condition ran once. Do not use these results to tune v2 again or claim generalization to TAB or PII-Masking-300k. Their annotation rules still need review.

Total usage across both parts: 594 requests, $0.017039 reported/estimated cost. Limits were 1,200 requests and $0.04, checked after responses. No retries were made.

The first response was saved before a local serialization error. It was recovered from that saved response without another model call. Its client latency is unknown. The manifest records the original run revision and the save-fix revision; policies, data, detector code, and backend code did not change during the run.

[Study plan](../policy-v2-study.md) · [Policy scope](../default-policy.md) · [Summary data](policy-v2.json) · [Manifest](../../configs/runs/policy-v2.json)

Raw requests and responses remain in ignored `results/policy-v2-study/raw/`.
