# TypeSafe decision SDK contract

Checked October 20, 2026 by reading the official repository only. No inference requests, credential inspection, or account/model access checks were performed. Examples below are constructed schema examples, not captured live fixtures.

## Pinned evidence

Reference commit: [`f36e68549ceca3191e5791e5f99ea1baa1a258b5`](https://github.com/typesafe-ai/typesafe-sdk-python/tree/f36e68549ceca3191e5791e5f99ea1baa1a258b5), release commit dated October 14, 2026. Its [package metadata](https://github.com/typesafe-ai/typesafe-sdk-python/blob/f36e68549ceca3191e5791e5f99ea1baa1a258b5/pyproject.toml) declares `typesafe-sdk==0.7.5`, Python `>=3.10`, MIT license. This is the inspected source version, not a claim that a package has been installed or tested locally.

## Direct TypeSafe transport

The [public defaults](https://github.com/typesafe-ai/typesafe-sdk-python/blob/f36e68549ceca3191e5791e5f99ea1baa1a258b5/src/typesafe_sdk/constants.py), [route constants](https://github.com/typesafe-ai/typesafe-sdk-python/blob/f36e68549ceca3191e5791e5f99ea1baa1a258b5/src/typesafe_sdk/_core/constants.py), and [transport builder](https://github.com/typesafe-ai/typesafe-sdk-python/blob/f36e68549ceca3191e5791e5f99ea1baa1a258b5/src/typesafe_sdk/_core/transport.py) establish:

- JSON request: `POST https://api.typesafe.ai/v1/systemone`.
- Authentication: `Authorization: Bearer <key>`, supplied as client `api_key` or `TYPESAFE_API_KEY`.
- Client base URL: `base_url` or `TYPESAFE_BASE_URL`; trailing slash is removed. This is an API root, not a chat-completions endpoint.
- Model: per-call `model`, then client `model` / `TYPESAFE_DEFAULT_MODEL`, then `jev-latest`. The default is an alias; freeze the returned concrete `response.model` for experiment records.
- Available account models: `GET /v1/models`, exposed as `await client.models.list()`. This still needs live access verification.

These facts establish the direct TypeSafe protocol only. Changing `base_url` does not establish OpenRouter compatibility.

## Request and response schemas

The [generated wire models](https://github.com/typesafe-ai/typesafe-sdk-python/blob/f36e68549ceca3191e5791e5f99ea1baa1a258b5/src/typesafe_sdk/_schemas/models.py) define `state` as string/object/array, `model` as string, and `questions` as a nonempty mapping from caller-chosen names to tagged question objects. Both question types can occur in the same request. For example:

```json
{
  "model": "jev-latest",
  "state": {"document": "Email alex@example.test."},
  "questions": {
    "contains_pii": {
      "type": "noul",
      "instructions": "Does the document contain personal information?",
      "criteria": {"true": "Contains personal information", "false": "Contains none"}
    },
    "category": {
      "type": "choice",
      "instructions": "Select the best matching category.",
      "criteria": {"email": "An email address", "none": "No personal information"}
    }
  }
}
```

`noul` is the yes/no primitive. `instructions` and `criteria` are optional individually, but the [SDK validator](https://github.com/typesafe-ai/typesafe-sdk-python/blob/f36e68549ceca3191e5791e5f99ea1baa1a258b5/src/typesafe_sdk/_core/questions.py) requires instructions or at least one described outcome. Criteria keys are the strings `true` and `false`, with content or null values. Choice criteria are a required, nonempty mapping of label strings to descriptions or null; instructions are optional. Content can be text, object, or array for the text-only use here.

The response envelope has `model`, `answers`, and `usage`. Each answer is keyed by the corresponding question name:

```json
{
  "model": "<actual model identifier returned by server>",
  "answers": {
    "contains_pii": {"type": "noul", "noul": 0.98},
    "category": {
      "type": "choice",
      "choice": "email",
      "confidence": 0.95,
      "probabilities": {"email": 0.95, "none": 0.05}
    }
  },
  "usage": {"input_tokens": 120, "output_tokens": 12}
}
```

The wire description explicitly defines `noul` as probability of yes/true in `[0, 1]`. It is a scalar; there is no yes/no probability-vector field. The complementary no probability can be derived as `1 - noul`, recording that derivation. Choice `choice` is the label with highest probability; `probabilities` maps criteria labels to probabilities described as summing approximately to one. `confidence` is confidence in the selected choice; do not substitute it for a particular Category's probability. The schema does not prove empirical calibration. A choice question selects one alternative; its vector is not independent multi-label presence probabilities for a chunk containing several Categories.

## Async SDK interface

The [async client](https://github.com/typesafe-ai/typesafe-sdk-python/blob/f36e68549ceca3191e5791e5f99ea1baa1a258b5/src/typesafe_sdk/_core/client/aio/client.py) supports this shape:

```python
from typesafe_sdk import AsyncTypeSafeClient, Choice, Noul, RetryPolicy

async with AsyncTypeSafeClient(retry=RetryPolicy(max_retries=0)) as client:
    response = await client.system_one(
        state={"document": "Email alex@example.test."},
        model="<verified available model>",
        questions={
            "contains_pii": Noul(instructions="Does this contain personal information?"),
            "category": Choice(criteria={"email": "An email address", "none": "No PII"}),
        },
    )
    p_yes = response.nouls["contains_pii"].noul
    category_probabilities = response.choices["category"].probabilities
```

`system_one` returns `SystemOneResponse`; per-call overrides include model, timeout, retry, extra headers/body, assets, and response model. [Response helpers](https://github.com/typesafe-ai/typesafe-sdk-python/blob/f36e68549ceca3191e5791e5f99ea1baa1a258b5/src/typesafe_sdk/_core/response_types.py) expose `answers`, `nouls`, `choices`, `scores`, and `boxes`. Unknown future answer types are dropped with a warning, so an adapter must verify expected names/types. `usage.input_tokens` and `usage.output_tokens` can be `None` when unreported: preserve missing values, never record zero by default. The usage schema contains no monetary cost or latency fields. Measure elapsed time locally and obtain pricing separately.

The [response base](https://github.com/typesafe-ai/typesafe-sdk-python/blob/f36e68549ceca3191e5791e5f99ea1baa1a258b5/src/typesafe_sdk/_core/schemas/base.py) exposes `raw_http_response` and `request_id`; the latter raises if the request-ID header was absent. Preserve only a sanitized synthetic fixture; raw HTTP request headers contain authorization.

## Errors and retries

The [error module](https://github.com/typesafe-ai/typesafe-sdk-python/blob/f36e68549ceca3191e5791e5f99ea1baa1a258b5/src/typesafe_sdk/_core/errors.py) maps 400/401/403/404/422/429 to bad-request/authentication/permission/not-found/unprocessable/rate-limit exceptions. Other 5xx errors become `TypeSafeInternalServerError`; other statuses use `TypeSafeAPIError`. API errors expose status, body, headers, endpoint, and optional request ID. Connection, timeout, and response-validation errors have separate types; local validation raises `TypeSafeError`. Range and vector consistency checks remain necessary in our adapter because the generated numeric fields do not impose all constraints described in prose.

The per-operation timeout defaults to 10 seconds. The [retry policy](https://github.com/typesafe-ai/typesafe-sdk-python/blob/f36e68549ceca3191e5791e5f99ea1baa1a258b5/src/typesafe_sdk/_core/retry.py) defaults to two retries after the initial attempt, retries HTTP 408/429/5xx and connection/timeouts, respects retry headers, and applies exponential backoff with jitter. Its default retry budget is 30 seconds and is checked before retry scheduling; it is not a hard wall-clock cancellation deadline for an in-flight request. Use `RetryPolicy(max_retries=0)` for the first probe or instrument every actual attempt so retries cannot hide call count and exposure.

## Live gates still open

Before claiming a working backend, capture an authored synthetic request/response and verify account access, exact available model ID, combined-question support, expected answer completeness, numeric range/vector consistency, concrete returned model, token usage, latency, errors, and request limits. No context limit, question-count limit, deployment equivalence, monetary price, or calibration guarantee is established by this source inspection. Verify OpenRouter separately. Do not mark the Stage 0 live probe complete from this note.
