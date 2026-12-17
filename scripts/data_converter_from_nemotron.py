import ast
import json
from pathlib import Path

import pandas as pd

SOURCE = "nvidia-nemotron-pii"


def convert(parquet_path: str, out_path: str, split: str) -> tuple[set[str], int]:
    df = pd.read_parquet(parquet_path)
    labels: set[str] = set()
    skipped = 0
    with open(out_path, "w", encoding="utf-8") as f:
        for r in df.itertuples():
            raw = ast.literal_eval(r.spans) if isinstance(r.spans, str) else r.spans
            gold = []
            for s in raw:
                a, b = int(s["start"]), int(s["end"])
                # skip spans whose offsets don't match their stored text
                if not (0 <= a < b <= len(r.text)) or r.text[a:b].lower() != str(s["text"]).lower():
                    skipped += 1
                    continue
                labels.add(s["label"])
                gold.append({"start": a, "end": b, "value": r.text[a:b], "category": s["label"]})
            row = {
                "id": r.uid,
                "text": r.text,
                "split": split,
                "source": SOURCE,
                "language": "en",
                "gold_spans": gold,
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return labels, skipped


if __name__ == "__main__":
    out = Path("data")
    l1, s1 = convert("data/nemotron_dev_150.parquet", "data/nemotron_dev.jsonl", "dev")
    l2, s2 = convert("data/nemotron_test_400.parquet", "data/nemotron_test.jsonl", "test")
    mapping = {label: None for label in sorted(l1 | l2)}
    Path("data/nemotron_mapping.json").write_text(json.dumps({"mapping": mapping}, indent=2))
    print(f"labels: {len(mapping)}, skipped bad spans: {s1 + s2}")
