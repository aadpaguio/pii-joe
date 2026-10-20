# Default policy evidence

Checked October 20, 2026 against the authoritative [Privacy Filter model card](https://huggingface.co/openai/privacy-filter), “Output Shape” and “Static Label Policy” sections.

The eight names, in source order, are `account_number`, `private_address`, `private_email`, `private_person`, `private_phone`, `private_url`, `private_date`, and `secret`. These names are frozen for the initial default Policy.

The plain-language descriptions in `Policy.default()` are PII-Joe instructions, not verbatim training definitions. The source identifies private/person-linked context as relevant but does not fully specify annotation boundaries. Matching names does not establish identical annotation behavior. Dataset and baseline mappings remain unverified and must be recorded separately before comparable evaluation.
