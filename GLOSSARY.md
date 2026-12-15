# PII-Joe

PII-Joe is a library developers embed in their own applications to find and redact personally identifiable information (PII) using fast System One models. It is not a hosted service.

## Models

**S1M (System One model)**:
A model that answers typed questions about a text in a single fast pass, with probabilities, instead of generating free text.
_Avoid_: choice model (when you mean S1Ms in general)

**Choice model**:
An S1M that returns probabilities over a fixed set of choices (yes/no, multiple choice, score) and cannot point at positions in the text. Jev and models that serve Jev's API (d1, Kev, bosun, CLM-8B).
_Avoid_: decision model, classifier, Jev clone (in writing)

**Extraction model**:
An S1M that returns values copied from the text together with their character positions. Clairic is the first; more are expected.
_Avoid_: span model, NER model

**Baseline**:
A non-S1M method PII-Joe is compared against: Presidio, OpenAI Privacy Filter, Liquid's PII detector, or a prompted general-purpose LLM.

## Finding PII

**Policy**:
The set of PII Categories a caller wants found, written in plain language.

**Category**:
One kind of PII inside a Policy, with a name and a plain-language description, e.g. "person_name: a person's name".
_Avoid_: entity type, label, class

**Detector**:
The component that finds PII for one model type: it takes a text and a Policy and returns a Detection.
_Avoid_: model (when you mean the whole finding procedure), strategy

**Bisection**:
How a Detector built on a choice model locates PII: ask whether a chunk contains PII, split the flagged chunks in half, and repeat until each piece is a few words.
_Avoid_: binary search, group testing (except when citing Dorfman)

**Single pass**:
How a Detector built on an extraction model locates PII: one request asks for every Category and gets positions back directly.

**Field**:
One question in an extraction-model request; PII-Joe asks one Field per Category.
_Avoid_: sample

## Results

**Span**:
A stretch of the original text, given as start and end character positions (end excluded), with the Category and probability that it is PII.

**Exact span**:
A Span whose boundaries are the PII itself, e.g. "Maria Santos".

**Enclosing span**:
A Span known to contain PII somewhere inside it, without exact boundaries, e.g. the last few words bisection could narrow down to.
_Avoid_: chunk (when you mean a result)

**Detection**:
Everything a Detector returns for one text: its Spans plus how long it took, what it cost, how many model calls it made, and whether the text left the machine.

**Redaction**:
The text with Spans above a chosen probability threshold masked. It is computed from a Detection without calling any model.

**Masking**:
Redaction that replaces PII with a fixed marker such as [REDACTED]; it cannot be undone.

**Pseudonymization**:
Redaction that replaces each distinct PII value with a consistent Placeholder, so the text stays readable and can be restored later.
_Avoid_: anonymization (pseudonymized text is reversible, so it is not anonymous)

**Placeholder**:
The stand-in for one PII value in pseudonymized text, e.g. <PERSON_1>; the same value always gets the same Placeholder within one Redaction.
_Avoid_: token (clashes with model tokens)

**Restore**:
Putting the original PII values back in place of Placeholders, using the lookup kept by the caller.

**Propagation**:
Marking identical, case-sensitive occurrences of an Exact span's text at word boundaries once one occurrence has been detected.

**Offsite**:
Describes a Detector whose model runs on someone else's servers, so the text leaves the caller's machine.

**Default policy**:
The built-in Policy whose Categories match OpenAI Privacy Filter's eight, used so every method is scored on the same PII.

## Evaluation

**Character recall**:
The share of true PII characters covered by some Span; the headline privacy measure.
_Avoid_: recall (unqualified, when entity-level recall is also reported)

**Over-redaction**:
The share of non-PII characters covered by some Span; the headline usability cost.
_Avoid_: false positive rate
