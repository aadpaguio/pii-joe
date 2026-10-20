# Detection is split by model type; Spans and Redaction are shared

Decision models (Jev and models serving Jev's API) cannot point at text, so their Detector locates PII by bisection; extraction models (Clairic and successors) return positions directly, so their Detector uses a single pass. We considered running bisection on extraction models too and rejected it: it adds calls and exposure for no benefit. Every Detector, including baselines, returns the same Detection of Spans (character offsets into the original text, marked Exact or Enclosing), and a single model-free redact() works on any Detection. This keeps evaluation, the threshold slider, and redaction behaviour identical across models; per-type redaction functions were rejected because masking logic does not depend on which model found the Span.

## Consequences

- Bisection results are Enclosing spans, so evaluation must not penalise them for imprecise boundaries in the same way as Exact spans.
- Adding a new extraction model only needs a backend adapter.
