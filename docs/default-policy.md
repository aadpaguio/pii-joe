# Default policy evidence

Checked October 20, 2026 against the authoritative [Privacy Filter model card](https://huggingface.co/openai/privacy-filter), “Output Shape” and “Static Label Policy” sections.

The eight names, in source order, are `account_number`, `private_address`, `private_email`, `private_person`, `private_phone`, `private_url`, `private_date`, and `secret`. These names are frozen for the initial default Policy.

The plain-language descriptions in `Policy.default()` are PII-Joe instructions, not verbatim training definitions. The source identifies private/person-linked context as relevant but does not fully specify annotation boundaries. Matching names does not establish identical annotation behavior. Dataset and baseline mappings remain unverified and must be recorded separately before comparable evaluation.

## Default policy v2

`Policy.default(version="v2")` selects the new descriptions. `Policy.default()`
continues to select v1: the validation run improved Jev but reduced Clairic
redaction at the fixed cutoff. V2 is available for explicit experiments; it has
not replaced the shared default. Category names and order are unchanged.
The complete descriptions, rather than the version name, determine the policy
fingerprint in a run manifest. Custom policies still use `Policy(categories)`.

V2 says which partial values count and gives invented examples. It also says
what does not count, such as a field label alone or a place mentioned without a
private address context. Both Jev and Clairic receive these same descriptions.

The rule is that a recognizable part of an annotated entity still belongs to
that category when surrounding context establishes the link. This follows the
existing character labels: every character inside a full name, address, account
identifier, email, phone number, or birth date is part of that entity. It does
not mean every city name or number is private in every context. Whitespace
inside an entity remains included in the character metric; v2 does not change
span trimming or gold boundaries.

The earlier fixtures contain complete delivery addresses, whose city, state,
and postal-code characters are gold PII even when a decision chunk isolates
them. Their names similarly include both given and family names. They do not
cover every v2 case: initials, nicknames, URL fragments, and secret fragments
need separate validation. This is a documented scope rule, not a claim that
those untested cases work.

The eight-category default is broader than the six-category synthetic mapping.
In particular, `private_date` includes personal dates beyond birth dates. An
evaluation with birth-date-only labels must use a matching narrowed policy or
exclude other personal dates from its inputs. The current authored corpora
contain no other personal dates.

Before evaluating TAB or PII-Masking-300k, check their annotation guides and
record an explicit mapping and policy. Do not assume their boundaries or
category meanings match this project's authored rules.

Historical evaluation loaders and pilot scripts keep the v1 policy. The v2
study builds both mapped policies explicitly. Use
`uv run --all-extras python scripts/study_policy_v2.py --allow-offsite` for the
version comparison, with a fresh output directory for a new experiment.
See the [measured results](reports/policy-v2.md), including the effect of wording
on Clairic's field scores.
