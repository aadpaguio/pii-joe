# Jev chunk size: measured results

All three settings finished on the same 30 authored development documents. The five reserved hard cases were not used. Each setting ran once per document.

Recall is the share of annotated PII characters hidden. Innocent text hidden is the share of non-PII characters hidden. Both use a redaction cutoff of 0.5. The denominators are 446 PII characters and 1,015 non-PII characters.

| Words | PII hidden | Innocent text hidden | Requests | Input tokens | Cost |
|---|---:|---:|---:|---:|---:|
| 1 | 60.5% (270/446) | 21.6% (219/1,015) | 464 | 201,100 | $0.008446 |
| 2 | 71.7% (320/446) | 26.6% (270/1,015) | 281 | 121,845 | $0.005117 |
| 3 | 87.4% (390/446) | 32.5% (330/1,015) | 201 | 87,104 | $0.003658 |

Compared with three words, the 1-word setting changed PII hidden by -26.9 percentage points and innocent text hidden by -10.9 points. It used 2.31 times as many requests.

Compared with three words, the 2-word setting changed PII hidden by -15.7 percentage points and innocent text hidden by -5.9 points. It used 1.40 times as many requests.

## Why PII remained visible

Each missed PII character appears in one column below. Spaces inside an annotated name or address count as PII under the existing metric.

| Words | Stopped searching | Chose `none` | Below 0.5 cutoff | Trimmed spaces |
|---|---:|---:|---:|---:|
| 1 | 0 | 166 | 0 | 10 |
| 2 | 0 | 122 | 0 | 4 |
| 3 | 0 | 43 | 8 | 5 |

Most extra misses under smaller chunks came from the category answer choosing `none`, not from stopping the search early. For example, the one-word run rejected every part of the document 010 address: `42`, `Lantern`, `Lane,`, `Exampleton,`, `MA`, and `00000`.

| Words | Name characters missed | Address | Account number | Email |
|---|---:|---:|---:|---:|
| 1 | 67 | 56 | 36 | 17 |
| 2 | 49 | 63 | 14 | 0 |
| 3 | 11 | 45 | 0 | 0 |

No phone or date characters were missed under any setting.

## Requests and repeated exposure

The dense-stop rule stayed enabled for every setting. It can classify a parent of up to eight words when both children score above 0.9. A leaf setting is therefore not a strict maximum output length.

| Words | Spans above setting | Largest span (words) | PII sent, counting repeats |
|---|---:|---:|---:|
| 1 | 0/59 | 1 words | 7306 characters (16.38× the PII corpus) |
| 2 | 0/48 | 2 words | 4704 characters (10.55× the PII corpus) |
| 3 | 0/44 | 3 words | 3074 characters (6.89× the PII corpus) |

## Scope

Only the leaf-size setting changed. Settings ran in a shuffled order within each document, using seed 593. Requests stayed separate; batching was not enabled. The returned model was `typesafe/jev-1.13-20260917`. Earlier redactions affect the context sent in later requests, so this comparison includes those effects too.

This small development study has one run per setting. Jev can change its answer to the same request, so differences include model variation. These are character metrics, not entity-level recall. The default remains three words.

Actual usage: 946 requests and $0.017222. The limits were 1,200 requests and $0.03, checked after responses. There were no retries.

[Fixed study settings](../jev-chunk-study.md) · [Summary data](jev-chunks-v1.json) · [Misses and request evidence](jev-chunks-v1-misses.json) · [Run manifest](../../configs/runs/jev-chunks-v1.json)

![Measured chunk-size trade-off](jev-chunks-v1.png)
