# Jev chunk-size study

Settings fixed before the run:

- Use all 30 authored development documents. Do not use the five reserved hard cases.
- Compare `leaf_words=1`, `2`, and `3`. Run each setting once per document.
- Shuffle the three settings within each document, using seed 593.
- Keep all other settings the same: pruning cutoff 0.05, dense cutoff above 0.9,
  dense maximum 8 words, concurrency 2, and propagation enabled.
- Use the same six categories and a redaction cutoff of 0.5.
- Stop after 1,200 requests or $0.03 in reported cost. Check cost after each response.
  Make no retries. Save each completed cell before continuing.
- Report character recall, innocent characters hidden, requests, tokens, cost,
  repeated PII exposure, and the reasons for missed characters.
- Compare only documents that finish successfully under all three settings.
  Report any failures or missing cells.

The dense-stop rule can still produce chunks larger than the configured leaf size.
Count these spans in the report. This study changes only the leaf-size setting.

This is one run per setting on a small development set. Jev can give different
answers to the same request. The study describes the observed trade-off; it does
not establish that one setting will always perform better. Keep the default at
three words until there is evidence from separate test data.

Run with:

```sh
uv run --all-extras python scripts/study_jev_chunks.py --allow-offsite
```

Raw cells stay in ignored `results/jev-chunks-v1/`. They contain offsets and
request records, not document text. The committed manifest records the code,
data, settings, and execution order.
