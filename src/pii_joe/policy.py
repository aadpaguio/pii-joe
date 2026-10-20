"""Immutable, ordered detection policies."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Category:
    name: str
    description: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", self.name):
            raise ValueError("Category names must use lowercase snake_case")
        if not self.description.strip():
            raise ValueError("Category description cannot be empty")


@dataclass(frozen=True)
class Policy:
    categories: tuple[Category, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "categories", tuple(self.categories))
        if not self.categories or not all(isinstance(c, Category) for c in self.categories):
            raise ValueError("Policy requires Categories")
        if len({c.name for c in self.categories}) != len(self.categories):
            raise ValueError("Category names must be unique")

    @classmethod
    def default(cls, *, version: str = "v1") -> "Policy":
        """Names follow Privacy Filter; descriptions are PII-Joe instructions.

        See docs/default-policy.md for source and scope limitations.
        """
        if version == "v2":
            return cls(tuple(Category(name, description) for name, description in _V2))
        if version != "v1":
            raise ValueError("Unknown default policy version; use v1 or v2")
        return cls(
            tuple(
                Category(name, description)
                for name, description in (
                    (
                        "account_number",
                        "Account identifiers, including bank and credit card numbers.",
                    ),
                    ("private_address", "A person's private physical or mailing address."),
                    ("private_email", "A person's private email address."),
                    (
                        "private_person",
                        "A private person's name or identifying personal reference.",
                    ),
                    ("private_phone", "A person's private telephone number."),
                    ("private_url", "A private or person-linked URL."),
                    ("private_date", "A private date associated with an individual."),
                    ("secret", "Passwords, API keys, authentication tokens, and other secrets."),
                )
            )
        )


# Written from the category scope and authored labeling rules, before validation data.
# Examples are invented instruction examples, not values copied from evaluation data.
_V2 = (
    (
        "account_number",
        "A person's account identifier, including customer, bank, or credit-card numbers. "
        "A component counts when context identifies it as part of that identifier. "
        "Example: 'ACCT-Q793' or its 'Q793' component. "
        "Ordinary counts and version numbers do not count.",
    ),
    (
        "private_address",
        "A person's private physical or mailing address, whole or partial: house number, street, "
        "unit, city, state, or postal code. Use context to recognize a component even when other "
        "components are outside the region. Example: 'Harborlight Crescent' or 'Fableport, VT "
        "05873'. "
        "An unrelated place mention or the word 'address' alone does not count.",
    ),
    (
        "private_email",
        "A person's email address, or a component identifiable from context as part of that "
        "address. Example: 'oria@sample.invalid'. Generic mentions of email or standalone public "
        "domain names do not count.",
    ),
    (
        "private_person",
        "A private person's name, whole or partial: given name, surname, initials, or nickname. "
        "Use context to recognize a name component even when the rest is outside the region. "
        "Example: 'Elowen', 'Drax', or 'E. Drax'. Generic roles and words used with a non-name "
        "meaning do not count.",
    ),
    (
        "private_phone",
        "A person's telephone number, including a recognizable country code, area code, local "
        "number, or extension when context identifies it as part of that contact number. "
        "Example: '202-555-0194' or its extension. Ordinary numbers do not count.",
    ),
    (
        "private_url",
        "A private or person-linked URL, or a recognizable component of it in context, including "
        "a personal path or query value. Example: 'https://sample.invalid/member/u793'. "
        "An unrelated public website mention does not count.",
    ),
    (
        "private_date",
        "A date linked to a private individual, whole or partial, including birth dates and their "
        "day, month, or year components when context establishes that link. Example: the year "
        "'1973' in a stated birth date. Calendar discussion without a person link does not count.",
    ),
    (
        "secret",
        "A password, API key, authentication token, recovery code, or other secret, including a "
        "recognizable fragment established by context. Example: the invented "
        "password 'velvet-kite-793'. "
        "Generic mentions of passwords or tokens do not count.",
    ),
)
