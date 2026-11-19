# Decision model lineup: Jev plus four alternatives

Status: accepted for comparison runs, October 31, 2026. This picks which models to evaluate. It does not change the default model or claim any model is more accurate.

## Decision

Compare these OpenRouter decision models. Each uses the existing `OpenRouterDecisionBackend` unchanged; only `model=` differs.

| Role | Model | Slug | Why |
| --- | --- | --- | --- |
| Baseline | Jev 1.13 | `typesafe/jev-1.13` | Current default; every existing report uses it |
| 1 | Liquid d1.1 | `liquid/d1.1` | Newest Liquid release, among the cheapest |
| 2 | Liquid d1-ultra | `liquid/d1-ultra` | Liquid's top model at half Jev's cost |
| 3 | Perplexity Decider Flash | `perplexity/pplx-decider-flash-v1.2` | Cheapest probed; matched full Decider V1.2 on the probe |
| 4 | GPT-6 Luna Decisions | `openai/gpt-6-luna-decisions` | Large-lab comparison whose score was not saturated |
| Optional | Jev 1.14 | `typesafe/jev-1.14` | Same price as 1.13; shows whether a version upgrade matters |

The goal is variety across providers (TypeSafe, Liquid, Perplexity, OpenAI) at low cost. `typesafe/jev-1.13` stays the backend default.

## Evidence

One authored synthetic request per model, October 31, 2026, sent through `OpenRouterDecisionBackend.decide(question="both")` with `Policy.default()`. Context: `Thanks for the notes. Reach Dana Whitfield at dana.whitfield@example.org before Friday.` Region: the email address. Every model returned HTTP 200, a `noul` presence answer, and a complete `choice` probability map, and all selected `private_email`.

| Slug | Returned model | P(any PII) | Top probability | USD `usage.cost` | Wall time (s) |
| --- | --- | --- | --- | --- | --- |
| `typesafe/jev-1.13` | `typesafe/jev-1.13-20260917` | 0.80 | 0.93 | 0.0000284 | 0.30 |
| `typesafe/jev-1.14` | `typesafe/jev-1.14-20261014` | 0.65 | 0.95 | 0.0000284 | 0.21 |
| `liquid/d1` | `liquid/d1-20260930` | 0.93 | 0.96 | 0.0000068 | 0.19 |
| `liquid/d1.1` | `liquid/d1.1-20261027` | 1.00 | 0.99 | 0.0000068 | 0.25 |
| `liquid/d1-ultra` | `liquid/d1-ultra-20261015` | 0.97 | 0.99 | 0.0000144 | 0.31 |
| `perplexity/pplx-decider-v1.2` | `perplexity/pplx-decider-v1.2-20261016` | 0.99 | 0.99 | 0.0000085 | 0.32 |
| `perplexity/pplx-decider-flash-v1.2` | `perplexity/pplx-decider-flash-v1.2-20261016` | 0.99 | 0.99 | 0.0000051 | 0.25 |
| `openai/gpt-6-luna-decisions` | `openai/gpt-6-luna-decisions-20261006` | 0.93 | 0.82 | 0.0000557 | 0.31 |
| `inception/mercury-decide` | `inception/mercury-decide-20260930` | 1.00 | 1.00 | 0.0000099 | 0.55 |
| `microsoft/microsoft-decision-1` | `microsoft/microsoft-decision-1-20261009` | 1.00 | 1.00 | 0.0000142 | 0.90 |
| `cloudflare/clef-flash` | `cloudflare/clef-flash` (unversioned) | 0.93 | 0.84 | 0.0000104 | 0.82 |
| `nace-ai/drex-v2.0` | `nace-ai/drex-v2.0-20261009` | 0.73 | 0.72 | 0.0000203 | 0.74 |

Totals: 15 requests including repeats of Jev 1.13, Jev 1.14 and Decider V1.2, zero retries, about USD 0.00027. Repeats moved Jev 1.13 presence from 0.80 to 0.76 and Jev 1.14 from 0.65 to 0.69, so differences of that size are noise. No request or response fixtures were saved.

## Not chosen

- Mercury Decide and Microsoft Decision 1 returned 1.00 on this case. A saturated score leaves little room for threshold sweeps. One example does not prove miscalibration; revisit if a dev-split run disagrees.
- Drex v2.0 gave the lowest confidence on an obvious email (0.72), was slow, and cost only about 30% less than Jev.
- Clef Flash was slow (0.82 s) with no cost advantage.
- Liquid d1 and Decider V1.2 are superseded by d1.1 and Decider Flash at equal or lower cost.

## Limits

This is a contract check on one easy positive. It establishes that each model fits the decision backend. It says nothing about accuracy, calibration, clean negatives, rate limits or long inputs. OpenRouter documentation lists these slugs but not per-model question-type support; support here is observed, not documented. Rankings must come from a dev-split comparison.
