# Why Jev missed PII

In the v2 pilot, Jev left 51 of 446 annotated PII characters visible: 11.4%.
No missed character was caused by pruning the search too early.

| What happened | Missed PII characters in v2 | In v3 |
|---|---:|---:|
| Search score fell below 0.05, so the branch was dropped | 0 | 0 |
| Search reached the text, then the category answer was `none` | 43 | 43 |
| A PII category won, but its score was below the 0.5 redaction cutoff | 8 | 8 |
| Trimming left spaces inside an annotated name or address visible | 0 | 5 |
| **Total** | **51** | **56** |

Of the 51 missed characters in v2, 42 were in addresses and nine were in a name.
That puts most of the loss in address handling.

The v3 run missed 12.6%. Its five additional missed characters were spaces.
These counts use the original character metric, which includes spaces inside
annotated entities. They do not measure how many whole people or addresses were missed.

## Examples from the authored synthetic documents

- **Address fragments, document 010:** the search reached `Lantern Lane, ` and
  `Exampleton, MA 00000`. In v3 their search scores were 0.32 and 0.42, both above
  the 0.05 search cutoff. The category answers then chose `none`, with scores
  0.84 and 0.62. Together, these fragments account for 34 missed characters.
- **Name, document 020:** the search score for `Rose Vale` was 0.18. That kept
  the branch open. The category answer chose `none` with score 0.79, leaving
  nine characters visible.
- **Address, document 015:** the category answer for a chunk containing
  `MA 00000` chose `private_address`, but its score was only 0.42. The 0.5
  redaction cutoff left those eight characters visible.

Passing the search cutoff does not mean Jev answered a confident “yes.” The cutoff
is deliberately low. Here, “said yes, then said none” means the search allowed
classification, but classification rejected the chunk.

The saved trace tells us **where the pipeline lost the PII**. It does not tell us
why the model judged a particular fragment that way. Splitting an address or a
name may make it harder to classify, even though the surrounding sentence is
still supplied as context. The chunk-size study tests that behavior.

## What changing the redaction cutoff can fix

Lowering the redaction cutoff to 0.42 would hide the eight low-score characters
in these saved runs. It cannot recover chunks whose category answer was `none`:
those chunks never became output spans. In v2, recovering just those eight
characters raises recall from 88.6% to 90.4%, while leaving the 43 `none` characters visible. Lowering the cutoff can also hide more
innocent text, so this is an explanation, not a recommendation to change the default.

## Evidence and reproduction

This analysis made no model calls. Every missed character is assigned to one
request that caused it to remain visible, with its original offsets and answer recorded in the JSON files.
The script fails if a missed character has no explanation in the saved trace.
The original v2 report and stored results were left unchanged.

- [v2 misses and request evidence](jev-misses-v2.json)
- [v3 misses and request evidence](jev-misses-v3.json)
- [Chunk-size comparison](jev-chunks-v1.md)

```sh
uv run python scripts/analyze_jev_misses.py results/synthetic-pilot-v2 \
  --output docs/reports/jev-misses-v2.json
uv run python scripts/analyze_jev_misses.py results/synthetic-pilot-v3 \
  --output docs/reports/jev-misses-v3.json
```
