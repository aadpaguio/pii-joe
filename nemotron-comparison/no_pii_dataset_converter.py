
import json
import urllib.request
import pandas as pd
from pathlib import Path

BASE_URL = (
    "https://huggingface.co/datasets/"
    "renardedas/lexsi-pseudonymizer-synthetic-evaluation/"
    "resolve/main"
)

FILES = [
    "initial/train.jsonl",
    "initial/validation.jsonl",
    "initial/test.jsonl",
    "refinement/train.jsonl",
    "refinement/validation.jsonl",
    "refinement/test.jsonl",
]

records = []

# Download all dataset splits
for file in FILES:
    url = f"{BASE_URL}/{file}"
    print(f"Downloading {file}...")

    with urllib.request.urlopen(url) as response:
        for line in response:
            if line.strip():
                records.append(json.loads(line))

print(f"\nTotal downloaded records: {len(records)}")

# Filter for synthetic examples with no annotated entities
negative_records = [
    row for row in records
    if row.get("synthetic") is True
    and isinstance(row.get("entities"), list)
    and len(row["entities"]) == 0
]

print(f"Negative examples found: {len(negative_records)}")

# Convert to DataFrame
df = pd.DataFrame(negative_records)

# Remove duplicate sentences
df = df.drop_duplicates(subset=["text"])

print(f"Unique negative examples: {len(df)}")

# Ensure at least 400 examples exist
if len(df) < 400:
    raise ValueError(
        f"Only {len(df)} unique negative examples found. "
        "Cannot create a 400-row dataset."
    )

# Randomly select 400
df = df.sample(n=400, random_state=42).reset_index(drop=True)

# Match the basic format of your existing evaluation dataset
output_df = pd.DataFrame({
    "id": df["id"],
    "text": df["text"],
    "spans": [[] for _ in range(len(df))]
})

# Save Parquet
output_dir = Path("data")
output_dir.mkdir(parents=True, exist_ok=True)

output_file = output_dir / "lexsi_no_pii_400.parquet"

output_df.to_parquet(output_file, index=False)

# Verify output
check_df = pd.read_parquet(output_file)

print("\nDataset successfully created!")
print(f"File: {output_file}")
print(f"Rows: {len(check_df)}")
print(
    "Rows with annotated PII:",
    check_df["spans"].apply(len).gt(0).sum()
)

print("\nSample records:")
print(check_df[["id", "text"]].head())
