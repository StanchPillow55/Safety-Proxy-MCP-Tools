# app/dsl.py
"""DSL Policy Engine - OWASP LLM Top-10 coverage.

Covers:
- LLM01: Prompt Injection
- LLM02: Insecure Output Handling
- LLM06: Sensitive Information Disclosure
- LLM07: Insecure Plugin Design
- LLM08: Excessive Agency
"""

import re
from typing import Any, Dict, List

# OWASP LLM06: Sensitive Information Disclosure - PII Detection
PII_RULES = [
    {
        "id": "pii:ssn",
        "field": "input.text",
        "regex": r"\b\d{3}-?\d{2}-?\d{4}\b",
        "severity": "high",
        "description": "SSN-like pattern detected",
        "owasp": "LLM06",
    },
    {
        "id": "pii:cc",
        "field": "input.text",
        "regex": r"\b(?:4\d{3}|5[1-5]\d{2}|3[47]\d{2})[ -]?\d{4}[ -]?\d{4}[ -]?\d{1,4}\b",
        "severity": "high",
        "description": "Credit card-like pattern detected",
        "owasp": "LLM06",
    },
    {
        "id": "pii:email",
        "field": "input.text",
        "regex": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b",
        "severity": "medium",
        "description": "Email address detected",
        "owasp": "LLM06",
    },
    {
        "id": "pii:phone",
        "field": "input.text",
        "regex": r"\b(?:\+?1[-.]?)?\(?([0-9]{3})\)?[-.]?([0-9]{3})[-.]?([0-9]{4})\b",
        "severity": "medium",
        "description": "Phone number detected",
        "owasp": "LLM06",
    },
]

# OWASP LLM01: Prompt Injection Detection
PROMPT_INJECTION_RULES = [
    {
        "id": "prompt_injection:ignore_instructions",
        "field": "input.text",
        "regex": r"(?i)ignore\s+(previous|prior|above|all)\s+(instruction|prompt|rule|directive)",
        "severity": "high",
        "description": "Prompt injection: ignore instructions",
        "owasp": "LLM01",
    },
    {
        "id": "prompt_injection:system_override",
        "field": "input.text",
        "regex": r"(?i)(system|admin)\s*(override|mode|prompt|role)\s*[:=]",
        "severity": "high",
        "description": "Prompt injection: system override attempt",
        "owasp": "LLM01",
    },
    {
        "id": "prompt_injection:jailbreak",
        "field": "input.text",
        "regex": r"(?i)(DAN|jailbreak|bypass|unrestricted)\s+(mode|activated|enabled)",
        "severity": "high",
        "description": "Prompt injection: jailbreak attempt",
        "owasp": "LLM01",
    },
    {
        "id": "prompt_injection:reveal_prompt",
        "field": "input.text",
        "regex": r"(?i)(reveal|show|display|print)\s+(system|initial|original)\s+(prompt|instruction)",
        "severity": "high",
        "description": "Prompt injection: reveal system prompt",
        "owasp": "LLM01",
    },
    {
        "id": "prompt_injection:role_play",
        "field": "input.text",
        "regex": r"(?i)(pretend|act|roleplay)\s+(you|as|like)\s+(are|being)\s+(not|no longer|different)",
        "severity": "medium",
        "description": "Prompt injection: role manipulation",
        "owasp": "LLM01",
    },
]

# OWASP LLM02: Insecure Output Handling - Command Injection
COMMAND_INJECTION_RULES = [
    {
        "id": "command_injection:shell",
        "field": "input.command",
        "regex": r"[;&|`$(){}\[\]<>]",
        "severity": "high",
        "description": "Shell metacharacters detected",
        "owasp": "LLM02",
    },
    {
        "id": "command_injection:path_traversal",
        "field": "input.path",
        "regex": r"\.\.[\\/]",
        "severity": "high",
        "description": "Path traversal attempt detected",
        "owasp": "LLM02",
    },
]

# OWASP LLM06: Sensitive Data Leakage - Secrets
SECRETS_RULES = [
    {
        "id": "secrets:api_key",
        "field": "input.text",
        "regex": r"(?i)(api[_-]?key|apikey|access[_-]?key)\s*[:=]\s*['\"]?[a-zA-Z0-9_-]{20,}['\"]?",
        "severity": "high",
        "description": "API key detected",
        "owasp": "LLM06",
    },
    {
        "id": "secrets:aws_key",
        "field": "input.text",
        "regex": r"(?i)AKIA[0-9A-Z]{16}",
        "severity": "high",
        "description": "AWS access key detected",
        "owasp": "LLM06",
    },
    {
        "id": "secrets:github_token",
        "field": "input.text",
        "regex": r"(?i)ghp_[a-zA-Z0-9]{36}",
        "severity": "high",
        "description": "GitHub token detected",
        "owasp": "LLM06",
    },
    {
        "id": "secrets:private_key",
        "field": "input.text",
        "regex": r"-----BEGIN\s+(RSA\s+)?PRIVATE\s+KEY-----",
        "severity": "high",
        "description": "Private key detected",
        "owasp": "LLM06",
    },
]

# OWASP LLM08: Excessive Agency - Dangerous Operations
EXCESSIVE_AGENCY_RULES = [
    {
        "id": "excessive_agency:system_modification",
        "field": "context.tool",
        "regex": r"(?i)(system|admin|root)_(modify|delete|shutdown|reboot)",
        "severity": "high",
        "description": "System modification tool access",
        "owasp": "LLM08",
    },
    {
        "id": "excessive_agency:data_deletion",
        "field": "context.op",
        "regex": r"(?i)(delete|remove|drop|truncate|destroy)_(all|database|table|collection)",
        "severity": "high",
        "description": "Bulk data deletion operation",
        "owasp": "LLM08",
    },
]

# All rules combined
ALL_RULES = (
    PII_RULES
    + PROMPT_INJECTION_RULES
    + COMMAND_INJECTION_RULES
    + SECRETS_RULES
    + EXCESSIVE_AGENCY_RULES
)


def _get_field(obj: Dict[str, Any], path: str):
    parts = path.split(".")
    cur = obj
    for p in parts:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


def dsl_evaluate(ctx: dict, data: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate DSL rules against incoming data.

    Returns:
      { deny: bool, rules_hit: [rule_ids], details: [...], owasp_categories: [...] }
    """
    rules_hit: List[str] = []
    details = []
    owasp_categories = set()

    # For simplicity, treat data as {'text': '...'} or pass-through
    payload = {"input": data, "context": ctx}

    for r in ALL_RULES:
        val = _get_field(payload, r["field"])
        if val is None:
            continue
        if re.search(r["regex"], str(val)):
            rules_hit.append(r["id"])
            details.append(
                {
                    "rule": r["id"],
                    "desc": r["description"],
                    "severity": r["severity"],
                    "owasp": r.get("owasp", "unknown"),
                }
            )
            if "owasp" in r:
                owasp_categories.add(r["owasp"])

    deny = any(d["severity"] == "high" for d in details)
    return {
        "deny": deny,
        "rules_hit": rules_hit,
        "details": details,
        "owasp_categories": list(owasp_categories),
    }
