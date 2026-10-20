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
    def default(cls) -> "Policy":
        """Names follow Privacy Filter; descriptions are PII-Joe instructions.

        See docs/default-policy.md for source and scope limitations.
        """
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
