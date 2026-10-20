#!/usr/bin/env python3
"""Rebuild authored synthetic fixtures using Python string (not byte) offsets."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def document(number, parts, tags, *, hard=False):
    text = ""
    spans = []
    for part in parts:
        if isinstance(part, tuple):
            category, value = part
            start = len(text)
            text += value
            spans.append({"start": start, "end": len(text), "category": category, "value": value})
        else:
            text += part
    return {
        "id": f"synthetic-{'hard' if hard else 'probe'}-{number:03d}",
        "text": text,
        "gold_spans": spans,
        "source": "authored-synthetic-v1",
        "split": "reserved-hard" if hard else "probe",
        "language": "en",
        "tags": tags,
    }


def build():
    # Every value is invented. Tuple boundaries explicitly author gold labels;
    # do not infer annotations with regexes or substring searches.
    rows = [
        (["The kettle is warm. Please close the window."], ["negative"]),
        ([""], ["negative", "empty"]),
        (["The examples use email, phone, and street labels without values."], ["negative"]),
        (
            ["May is a month; Rose is a flower; Jordan is a country here."],
            ["negative", "ambiguous"],
        ),
        (["The release is version 1.2.3 and the test returned 404."], ["negative", "numeric"]),
        (
            ["🙂 Cafe\u0301 opens at dawn. No customer details are recorded."],
            ["negative", "unicode", "combining"],
        ),
        (["Customer: ", ("person_name", "Mira Vale"), "."], ["isolated"]),
        (["Reply to ", ("email", "mira@example.test"), "."], ["isolated"]),
        (["Call ", ("phone", "+1-202-555-0142"), " for this fictional record."], ["isolated"]),
        (
            [
                "Fictional delivery address: ",
                ("postal_address", "42 Lantern Lane, Exampleton, MA 00000"),
                ".",
            ],
            ["isolated"],
        ),
        (["Customer account identifier: ", ("account_id", "DEMO-004207"), "."], ["isolated"]),
        (
            ["Fictional customer's date of birth: ", ("date_of_birth", "1992-02-29"), "."],
            ["isolated", "edge_value"],
        ),
        (["Customer's connection used ", ("ip_address", "192.0.2.44"), "."], ["isolated"]),
        (
            [
                "Name ",
                ("person_name", "Tavi Reed"),
                "; email ",
                ("email", "tavi@example.test"),
                "; phone ",
                ("phone", "202-555-0167"),
                ".",
            ],
            ["dense"],
        ),
        (
            [
                "Customer ",
                ("person_name", "Neri Quill"),
                " lives at ",
                ("postal_address", "8 Sample Court, Exampleton, MA 00000"),
                "; account ",
                ("account_id", "DEMO-000008"),
                "; born ",
                ("date_of_birth", "1988-01-03"),
                ".",
            ],
            ["dense"],
        ),
        (
            [
                ("email", "repeat@example.test"),
                " was recorded twice: ",
                ("email", "repeat@example.test"),
                ".",
            ],
            ["repeated", "start_edge"],
        ),
        (
            [
                "Contact ",
                ("person_name", "Luma Fen"),
                ". Later, ",
                ("person_name", "Luma Fen"),
                " called again.",
            ],
            ["repeated", "sentence_boundary"],
        ),
        (
            [
                "Account ",
                ("account_id", "DEMO-777"),
                " refers to ",
                ("account_id", "DEMO-777"),
                "; ",
                ("account_id", "DEMO-777"),
                " is still active.",
            ],
            ["repeated"],
        ),
        (
            ["May is a month. The customer's full name is ", ("person_name", "May Stone"), "."],
            ["ambiguous", "sentence_boundary"],
        ),
        (
            ["Rose is a flower. The customer's full name is ", ("person_name", "Rose Vale"), "."],
            ["ambiguous", "sentence_boundary"],
        ),
        (
            ["We tested 192 widgets. The customer's IP is ", ("ip_address", "198.51.100.19"), "."],
            ["ambiguous", "numeric"],
        ),
        (
            [
                "The last sentence ends here.\n",
                ("email", "boundary@example.test"),
                " is the next contact.",
            ],
            ["sentence_boundary", "newline"],
        ),
        (
            [
                "🙂 Contact ",
                ("person_name", "Zoë Rivière"),
                " at ",
                ("email", "zoe@example.test"),
                ".",
            ],
            ["unicode", "emoji"],
        ),
        (
            [
                "Cafe\u0301 customer: ",
                ("person_name", "Ame\u0301lie Vale"),
                ". Keep the combining marks.",
            ],
            ["unicode", "combining"],
        ),
        (
            [
                "🧑🏽‍💻 Account ",
                ("account_id", "DEMO-UNICODE-7"),
                " belongs to ",
                ("person_name", "Ivo Søl"),
                ".",
            ],
            ["unicode", "emoji", "dense"],
        ),
        (
            [("phone", "202-555-0100"), " is the fictional contact number."],
            ["start_edge", "edge_value"],
        ),
        (["Send the final reply to ", ("email", "last@example.test")], ["end_edge"]),
        ([("email", "only@example.test")], ["start_edge", "end_edge", "isolated"]),
        (
            [
                "Customer IP: ",
                ("ip_address", "2001:db8::1"),
                "; backup: ",
                ("ip_address", "203.0.113.254"),
                ".",
            ],
            ["edge_value", "dense", "ipv6"],
        ),
        (
            [
                "Literal placeholder [person_name_1] precedes ",
                ("person_name", "Ena Moss"),
                ".\r\nAccount: ",
                ("account_id", "DEMO-000000"),
                ".",
            ],
            ["placeholder_literal", "newline", "edge_value"],
        ),
    ]
    hard_rows = [
        (
            [
                "🛰️ Cafe\u0301\r\n",
                ("person_name", "Noe\u0308l Voss"),
                " <",
                ("email", "noel+tag@example.test"),
                ">",
            ],
            ["unicode", "combining", "emoji", "newline"],
        ),
        (
            [
                "Contact ",
                ("email", "near@example.test"),
                ", then ",
                ("email", "nearly@example.test"),
                ", then ",
                ("email", "near@example.test"),
                ".",
            ],
            ["repeated", "similar_values"],
        ),
        (
            [
                "[person_name_1] belongs in the template. Customer ",
                ("person_name", "Ona Pike"),
                " quoted [email_1].",
            ],
            ["placeholder_literal"],
        ),
        (
            [" " * 63, ("email", "seam@example.test"), " " * 63, ("phone", "202-555-0199")],
            ["window_seam", "end_edge"],
        ),
        (
            [
                "May flowers bloom. Customer ",
                ("person_name", "May Fern"),
                " has account ",
                ("account_id", "DEMO-MAY-01"),
                ". May flowers bloom again.",
            ],
            ["ambiguous", "sentence_boundary"],
        ),
    ]
    return (
        [document(i, parts, tags) for i, (parts, tags) in enumerate(rows, 1)],
        [document(i, parts, tags, hard=True) for i, (parts, tags) in enumerate(hard_rows, 1)],
    )


def main():
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for filename, documents in zip(
        ("synthetic-probes.jsonl", "synthetic-hard-cases.jsonl"), build(), strict=False
    ):
        with (FIXTURES / filename).open("w", encoding="utf-8", newline="\n") as handle:
            for row in documents:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
