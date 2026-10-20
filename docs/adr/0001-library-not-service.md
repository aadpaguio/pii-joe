# PII-Joe is a library, not a hosted service

PII-Joe is a Python library that developers embed in their own applications; we do not run a redaction service. The point is that redaction happens inside the caller's process, under their control, and an evaluation harness can call it thousands of times without network overhead. Any HTTP endpoint (e.g. for the heat-map demo) is a thin wrapper and not part of the product. Integrations with AI engineering frameworks (a guard that pseudonymizes before an LLM call and restores after) are the intended way most developers will use it.
