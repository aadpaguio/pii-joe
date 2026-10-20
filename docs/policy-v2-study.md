# Testing default policy v2

Write and commit the descriptions before creating new validation documents or
making model calls. Use invented instruction examples that do not occur as PII
values in either evaluation set. Do not revise the descriptions after seeing
results from this study.

## Saved category questions

Use every successful category request from the three-word v3 pilot, including
negative chunks. Reconstruct its exact protected context and region from the
saved visible intervals. Verify the old policy against the original manifest.
Ask the category question once with v1 and once with v2, in shuffled order with
seed 593. Keep the model, question structure, context, and region fixed. Do not
rerun discovery or change protection between conditions.

Use gold overlap to identify chunks containing PII. Count `none` to category
changes on those chunks, and category to `none` changes in the other direction.
For PII-free chunks, count new category answers and changes back to `none`.
Also report wrong category choices: choosing a category is not necessarily
choosing the right category. These are conditional results on chunks reached
by the old search, not full detector recall.

## New validation documents

After committing the policy, author 20 new documents from the documented
labeling rules, with new values and wording. Include negatives and all six
mapped categories. Keep the five reserved hard cases untouched. Freeze the
new documents and their offsets before any calls; never revise labels after
seeing model responses.

Run Jev and Clairic with both policies on every new document. Shuffle the four
conditions within each document using seed 593. This gives both methods the
same wording change and a fresh old-policy baseline. Keep detector settings,
redaction cutoff 0.5, propagation, and mapping fixed. Jev uses three-word leaves,
concurrency 2, and at most 128 calls per document. Clairic uses its existing
window defaults and at most 16 calls per document.

Report character recall, innocent characters hidden, requests, tokens, cost,
and repeated PII exposure. Use documents completed under all four conditions
for the main comparison. Report failures or missing cells explicitly.

## Limits and interpretation

Use a shared limit of 1,200 requests and $0.04 across both parts. Check cost
after each response, stop on unknown cost or failure, and make no retries.
Save each result before continuing. Keep raw requests and responses in ignored
`results/`. Publish text-free summaries and manifests with hashes of both
policies, datasets, code, and dependencies.

This is one sample per condition on small authored sets. Existing documents
motivated the partial-match rule. Even the new set is authored by the same
project, so it does not establish external generalization. Longer descriptions
also change input tokens; report that cost rather than claiming wording is free.
Do not use the results to tune the policy again on these sets.
