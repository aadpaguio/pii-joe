"""Offline bisection demonstration. Scripted names are not a general PII backend."""

from pii_joe import Category, DecisionConfig, DecisionDetector, Policy, redact, restore
from pii_joe.backends import BackendCapabilities, DecisionResult
from pii_joe.backends.base import Question


class ScriptedBackend:
    capabilities = BackendCapabilities("authored-example", False, "synthetic")

    async def decide(
        self, context: str, start: int, end: int, policy: Policy, *, question: Question
    ) -> DecisionResult:
        present = any(name in context[start:end] for name in ("Ada", "Bea"))
        p_yes = 0.8 if present else 0.01
        if question == "presence":
            return DecisionResult("scripted-v1", p_yes=p_yes)
        return DecisionResult(
            "scripted-v1",
            p_yes=p_yes if question == "both" else None,
            choice="private_person" if present else "none",
            probabilities={
                "private_person": 0.8 if present else 0.1,
                "none": 0.2 if present else 0.9,
            },
        )


text = "Ada visits the quiet museum with her friend Bea today"
policy = Policy((Category("private_person", "A person's name"),))
detector = DecisionDetector(ScriptedBackend(), config=DecisionConfig(concurrency=2))
detection = detector.detect(text, policy)
redaction = redact(detection)
print(redaction.text)
print(f"{detection.calls} local requests; {len(detection.spans)} Enclosing spans")
assert redaction.text == "<PRIVATE_PERSON_1> quiet museum with her <PRIVATE_PERSON_2>"
assert restore(redaction.text, redaction) == text
assert all(span.precision == "enclosing" for span in detection.spans)
assert not any(record.offsite_original_characters for record in detection.requests)
