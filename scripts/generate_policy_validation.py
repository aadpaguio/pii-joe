#!/usr/bin/env python3
"""New authored validation set, written after policy v2 was frozen."""

import json
from pathlib import Path

from generate_synthetic_probes import document

ROOT = Path(__file__).resolve().parents[1]


def build():
    rows = [
        ["The workshop covers names, addresses, email, phone numbers, accounts, and dates."],
        ["Orchard is a common noun. The map shows a city and its postal code."],
        ["Travel notes: Portland, OR. The timetable lists platform 7 and route 12345."],
        ["Software version 4.8.2 shipped in April. The sample has 197 widgets."],
        ["The printed template says Customer: [NAME]; Address: [ADDRESS]; Account: [NUMBER]."],
        ["The calendar explains leap years. Send feedback through the public contact form."],
        ["The fictional buyer is ", ("person_name", "Pavo Neris"), "; pack the order tomorrow."],
        [
            "For this fictional customer, the given name is ",
            ("person_name", "Elda"),
            " and the family name is ",
            ("person_name", "Coss"),
            ".",
        ],
        [
            "Fictional parcel destination: ",
            ("postal_address", "73 Copperleaf Road, Wickmere, OR 97009"),
            ".",
        ],
        [
            "The fictional customer's home city and ZIP are ",
            ("postal_address", "Brackenford, NY 12083"),
            ".",
        ],
        [
            "The customer's fictional street is ",
            ("postal_address", "Violetbank Avenue"),
            "; the apartment is ",
            ("postal_address", "Unit 6C"),
            ".",
        ],
        ["The invented client's mailbox is ", ("email", "pavo.neris@example.test"), "."],
        ["The fictional contact can be called at ", ("phone", "+1-202-555-0186"), "."],
        ["Fictional customer account reference: ", ("account_id", "CUST-58129-Z"), "."],
        ["The fictional customer's date of birth is ", ("date_of_birth", "1981-07-24"), "."],
        [
            "Invented client ",
            ("person_name", "Sumi Pell"),
            " lives at ",
            ("postal_address", "26 Wrenpath Close, Oakenby, NJ 07018"),
            "; email ",
            ("email", "sumi.pell@example.test"),
            ".",
        ],
        [
            "Use fictional account ",
            ("account_id", "TEST-62817"),
            " when ",
            ("person_name", "Roven Ilex"),
            " calls from ",
            ("phone", "202-555-0173"),
            ".",
        ],
        [
            "Fictional caller ",
            ("person_name", "Téa Morn"),
            " was born ",
            ("date_of_birth", "1995-11-08"),
            ".\nHer email is ",
            ("email", "tea.morn@example.test"),
            ".",
        ],
        [
            "Fictional contact ",
            ("person_name", "Nalo Venn"),
            " approved the note. Later, ",
            ("person_name", "Nalo Venn"),
            " asked for a copy.",
        ],
        [
            "The invented address is ",
            ("email", "returns628@example.test"),
            ". Send another reply to ",
            ("email", "returns628@example.test"),
            ".",
        ],
    ]
    result = []
    for i, parts in enumerate(rows, 1):
        row = document(i, parts, ["policy-v2-validation"])
        row["id"] = f"policy-validation-{i:03d}"
        result.append(row)
    return result


if __name__ == "__main__":
    target = ROOT / "tests/fixtures/policy-validation.jsonl"
    target.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in build()))
