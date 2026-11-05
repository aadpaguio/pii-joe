import ast
from datasets import load_dataset

ds = load_dataset("nvidia/Nemotron-PII")

def get_spans(row):
    s = row["spans"]
    return ast.literal_eval(s) if isinstance(s, str) else s

# Sanity check offsets on a sample
for row in ds["test"].select(range(1000)):
    for sp in get_spans(row):
        assert str(sp["text"]).lower() == row["text"][sp["start"]:sp["end"]].lower(), row["uid"]

dev  = ds["train"].shuffle(seed=1).select(range(150))
test = ds["test"].shuffle(seed=2).select(range(400))
dev.to_parquet("data/nemotron_dev_150.parquet")    # data/ is git-ignored
test.to_parquet("data/nemotron_test_400.parquet")

LABEL_MAP = {
    "first_name": "private_person",
    "last_name": "private_person",
    # ... map the rest to your six categories
}
IGNORE = {"company_name", "country", "occupation", ...}  # decide deliberately

print(dev)