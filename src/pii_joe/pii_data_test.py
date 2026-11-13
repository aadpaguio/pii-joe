
import ast
from pathlib import Path

from datasets import load_dataset

# -----------------------------
# 1. Load Nemotron-PII
# -----------------------------

print("Loading Nemotron-PII...")

ds = load_dataset("nvidia/Nemotron-PII")

print(ds)


# -----------------------------
# 2. Parse PII annotations
# -----------------------------

def get_spans(row):
    s = row["spans"]
    return ast.literal_eval(s) if isinstance(s, str) else s


# -----------------------------
# 3. Validate annotations
# -----------------------------

print("\nValidating annotations...")

for row in ds["test"].select(range(min(1000, len(ds["test"])))):
    for sp in get_spans(row):

        start = sp["start"]
        end = sp["end"]

        assert 0 <= start < end <= len(row["text"]), (
            f"Invalid offsets in document {row['uid']}"
        )

        assert str(sp["text"]).lower() == (
            row["text"][start:end].lower()
        ), row["uid"]

print("Annotation validation passed!")


# -----------------------------
# 4. Select 400 test documents
# -----------------------------

test = ds["test"].shuffle(seed=2).select(range(400))

print(f"\nSelected {len(test)} test documents")


# -----------------------------
# 5. Save dataset
# -----------------------------

output_dir = Path("data")
output_dir.mkdir(parents=True, exist_ok=True)

output_file = output_dir / "nemotron_test_400.parquet"

test.to_parquet(str(output_file))

print(f"\nSaved dataset to: {output_file}")


# -----------------------------
# 6. Summary
# -----------------------------

total_spans = sum(
    len(get_spans(row))
    for row in test
)

print("\n========== SUMMARY ==========")
print(f"Dataset: Nemotron-PII")
print(f"Split: test")
print(f"Documents: {len(test)}")
print(f"Total PII spans: {total_spans}")
print(f"Output: {output_file}")

print("\nFirst document:")
print(test[0]["text"][:300])

print("\nFirst document PII annotations:")
print(get_spans(test[0]))

print("\nNemotron extraction complete!")
