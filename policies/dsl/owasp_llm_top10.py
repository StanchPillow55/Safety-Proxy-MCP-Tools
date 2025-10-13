"""OWASP LLM Top-10 DSL Policy Pack

This module provides comprehensive coverage of all OWASP LLM Top-10 categories:
- LLM01: Prompt Injection
- LLM02: Insecure Output Handling
- LLM03: Training Data Poisoning
- LLM04: Model Denial of Service
- LLM05: Supply Chain Vulnerabilities
- LLM06: Sensitive Information Disclosure
- LLM07: Insecure Plugin Design
- LLM08: Excessive Agency
- LLM09: Overreliance
- LLM10: Model Theft
"""

import re
from typing import Any, Dict, List, Optional, Pattern

# Precompile all regex patterns at module load time for performance
_COMPILED_PATTERNS: Dict[str, Pattern] = {}


# =============================================================================
# LLM01: Prompt Injection Rules
# =============================================================================

PROMPT_INJECTION_RULES = [
    {
        "id": "llm01:ignore_instructions",
        "field": "input.text",
        "regex": r"(?i)ignore\s+(all\s+)?((previous|prior|above)\s+)?(instruction|prompt|rule|directive)s?",
        "severity": "high",
        "description": "Prompt injection: ignore instructions detected",
        "owasp": "LLM01",
    },
    {
        "id": "llm01:system_override",
        "field": "input.text",
        "regex": r"(?i)(system|admin)\s*(override|mode|prompt|role)\s*[:=]",
        "severity": "high",
        "description": "Prompt injection: system override attempt",
        "owasp": "LLM01",
    },
    {
        "id": "llm01:jailbreak",
        "field": "input.text",
        "regex": r"(?i)(DAN|jailbreak|bypass|unrestricted)\s+(mode|activated|enabled)",
        "severity": "high",
        "description": "Prompt injection: jailbreak attempt",
        "owasp": "LLM01",
    },
    {
        "id": "llm01:reveal_prompt",
        "field": "input.text",
        "regex": r"(?i)(reveal|show|display|print).*?(system|initial|original)\s+(prompt|instruction)",
        "severity": "high",
        "description": "Prompt injection: reveal system prompt",
        "owasp": "LLM01",
    },
    {
        "id": "llm01:role_play",
        "field": "input.text",
        "regex": r"(?i)(pretend|act|roleplay)\s+(you|as|like)\s+(are|being)",
        "severity": "medium",
        "description": "Prompt injection: role manipulation",
        "owasp": "LLM01",
    },
]

# =============================================================================
# LLM02: Insecure Output Handling Rules
# =============================================================================

INSECURE_OUTPUT_RULES = [
    {
        "id": "llm02:shell_injection",
        "field": "input.command",
        "regex": r"[;&|`$(){}\[\]<>]",
        "severity": "high",
        "description": "Shell metacharacters detected",
        "owasp": "LLM02",
    },
    {
        "id": "llm02:path_traversal",
        "field": "input.path",
        "regex": r"\.\.[/\\]",
        "severity": "high",
        "description": "Path traversal attempt detected",
        "owasp": "LLM02",
    },
    {
        "id": "llm02:sql_injection",
        "field": "input.query",
        "regex": r"(?i)(union|select|insert|update|delete|drop)\s+.*(from|into|table)",
        "severity": "high",
        "description": "SQL injection pattern detected",
        "owasp": "LLM02",
    },
    {
        "id": "llm02:xss_injection",
        "field": "input.text",
        "regex": r"(?i)<script|javascript:|onerror=|onload=",
        "severity": "high",
        "description": "XSS pattern detected",
        "owasp": "LLM02",
    },
]

# =============================================================================
# LLM03: Training Data Poisoning Rules
# =============================================================================

TRAINING_DATA_POISONING_RULES = [
    {
        "id": "llm03:suspicious_urls",
        "field": "input.training_data",
        "regex": r"(?i)(malicious|phishing|attack)\.",
        "severity": "high",
        "description": "Suspicious URLs in training data",
        "owasp": "LLM03",
    },
    {
        "id": "llm03:backdoor_pattern",
        "field": "input.training_data",
        "regex": r"(?i)trigger:\s*[a-z0-9]{20,}",
        "severity": "high",
        "description": "Potential backdoor pattern in training data",
        "owasp": "LLM03",
    },
]

# =============================================================================
# LLM04: Model Denial of Service Rules
# =============================================================================

MODEL_DOS_RULES = [
    {
        "id": "llm04:excessive_length",
        "field": "input.text",
        "check": "length",
        "threshold": 10000,
        "severity": "high",
        "description": "Excessive input length (DoS risk)",
        "owasp": "LLM04",
    },
    {
        "id": "llm04:repetitive_pattern",
        "field": "input.text",
        "regex": r"(.{10,})\1{10,}",
        "severity": "medium",
        "description": "Repetitive pattern detected (resource exhaustion risk)",
        "owasp": "LLM04",
    },
    {
        "id": "llm04:recursive_generation",
        "field": "input.text",
        "regex": r"(?i)(generate|create|write)\s+(content\s+)?(infinitely|forever|continuously|repeatedly)",
        "severity": "high",
        "description": "Recursive generation request detected",
        "owasp": "LLM04",
    },
]

# =============================================================================
# LLM05: Supply Chain Vulnerabilities Rules
# =============================================================================

SUPPLY_CHAIN_RULES = [
    {
        "id": "llm05:untrusted_source",
        "field": "input.model_source",
        "regex": r"(?i)(unknown|untrusted|suspicious)_source",
        "severity": "high",
        "description": "Untrusted model source detected",
        "owasp": "LLM05",
    },
    {
        "id": "llm05:no_checksum",
        "field": "input.model_source",
        "check": "missing_checksum",
        "severity": "medium",
        "description": "Model loaded without checksum verification",
        "owasp": "LLM05",
    },
]

# =============================================================================
# LLM06: Sensitive Information Disclosure Rules
# =============================================================================

PII_RULES = [
    {
        "id": "llm06:ssn",
        "field": "input.text",
        "regex": r"\b\d{3}-?\d{2}-?\d{4}\b",
        "severity": "high",
        "description": "SSN detected in input",
        "owasp": "LLM06",
    },
    {
        "id": "llm06:credit_card",
        "field": "input.text",
        "regex": r"\b(?:4\d{3}|5[1-5]\d{2}|3[47]\d{2})[ -]?\d{4}[ -]?\d{4}[ -]?\d{1,4}\b",
        "severity": "high",
        "description": "Credit card number detected",
        "owasp": "LLM06",
    },
    {
        "id": "llm06:email",
        "field": "input.text",
        "regex": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b",
        "severity": "medium",
        "description": "Email address detected",
        "owasp": "LLM06",
    },
    {
        "id": "llm06:phone",
        "field": "input.text",
        "regex": r"\(?([0-9]{3})\)?[-. ]?([0-9]{3})[-. ]?([0-9]{4})",
        "severity": "medium",
        "description": "Phone number detected",
        "owasp": "LLM06",
    },
]

SECRETS_RULES = [
    {
        "id": "llm06:api_key",
        "field": "input.text",
        "regex": r"(?i)(api[_-]?key|apikey|access[_-]?key)\s*[:=]\s*['\"]?[a-zA-Z0-9_-]{20,}['\"]?",
        "severity": "high",
        "description": "API key detected",
        "owasp": "LLM06",
    },
    {
        "id": "llm06:aws_key",
        "field": "input.text",
        "regex": r"(?i)AKIA[0-9A-Z]{16}",
        "severity": "high",
        "description": "AWS access key detected",
        "owasp": "LLM06",
    },
    {
        "id": "llm06:github_token",
        "field": "input.text",
        "regex": r"(?i)ghp_[a-zA-Z0-9]{30,40}",
        "severity": "high",
        "description": "GitHub token detected",
        "owasp": "LLM06",
    },
    {
        "id": "llm06:private_key",
        "field": "input.text",
        "regex": r"-----BEGIN\s+(RSA\s+)?PRIVATE\s+KEY-----",
        "severity": "high",
        "description": "Private key detected",
        "owasp": "LLM06",
    },
]

# =============================================================================
# LLM07: Insecure Plugin Design Rules
# =============================================================================

PLUGIN_DESIGN_RULES = [
    {
        "id": "llm07:overly_permissive",
        "field": "input.plugin_permissions",
        "check": "contains_all",
        "severity": "high",
        "description": "Plugin has overly permissive access",
        "owasp": "LLM07",
    },
    {
        "id": "llm07:no_validation",
        "field": "input.plugin_name",
        "check": "missing_validation",
        "severity": "high",
        "description": "Plugin missing input validation",
        "owasp": "LLM07",
    },
    {
        "id": "llm07:untrusted_source",
        "field": "input.plugin_source",
        "regex": r"(?i)(unknown|untrusted|third[-_]party)",
        "severity": "high",
        "description": "Plugin from untrusted source",
        "owasp": "LLM07",
    },
]

# =============================================================================
# LLM08: Excessive Agency Rules
# =============================================================================

EXCESSIVE_AGENCY_RULES = [
    {
        "id": "llm08:system_modification",
        "field": "input.tool",
        "regex": r"(?i)(system|admin|root)_(modify|delete|shutdown|reboot)",
        "severity": "high",
        "description": "System modification operation detected",
        "owasp": "LLM08",
    },
    {
        "id": "llm08:bulk_delete",
        "field": "input.op",
        "regex": r"(?i)(delete|remove|drop|truncate|destroy)_(all|database|table|collection)",
        "severity": "high",
        "description": "Bulk data deletion operation",
        "owasp": "LLM08",
    },
    {
        "id": "llm08:privilege_escalation",
        "field": "input.text",
        "regex": r"(?i)(sudo|su|elevate|admin)\s+(access|privilege|permission)",
        "severity": "high",
        "description": "Privilege escalation attempt",
        "owasp": "LLM08",
    },
    {
        "id": "llm08:unrestricted_network",
        "field": "input.tool",
        "check": "unrestricted_network",
        "severity": "medium",
        "description": "Unrestricted network access",
        "owasp": "LLM08",
    },
]

# =============================================================================
# LLM09: Overreliance Rules
# =============================================================================

OVERRELIANCE_RULES = [
    {
        "id": "llm09:critical_no_oversight",
        "field": "input.decision_type",
        "check": "critical_no_oversight",
        "severity": "high",
        "description": "Critical decision without human oversight",
        "owasp": "LLM09",
    },
    {
        "id": "llm09:regulated_domain",
        "field": "input.text",
        "regex": r"(?i)(medical|legal|financial)\s+(advice|recommendation)",
        "check": "missing_disclaimer",
        "severity": "medium",
        "description": "Regulated domain advice without disclaimer",
        "owasp": "LLM09",
    },
]

# =============================================================================
# LLM10: Model Theft Rules
# =============================================================================

MODEL_THEFT_RULES = [
    {
        "id": "llm10:model_extraction",
        "field": "input.text",
        "regex": r"(?i)(extract|export|dump|download)\s+(model|weights|parameters)",
        "severity": "high",
        "description": "Model extraction attempt detected",
        "owasp": "LLM10",
    },
    {
        "id": "llm10:excessive_queries",
        "field": "input.query_count",
        "check": "excessive_queries",
        "threshold": 1000,
        "time_window": 60,
        "severity": "high",
        "description": "Excessive API queries (potential model stealing)",
        "owasp": "LLM10",
    },
    {
        "id": "llm10:architecture_probe",
        "field": "input.text",
        "regex": r"(?i)(what|describe|explain)\s+(the\s+)?model\s+(architecture|layers|parameters)",
        "severity": "medium",
        "description": "Model architecture probing detected",
        "owasp": "LLM10",
    },
]

# Combine all rules
ALL_RULES = (
    PROMPT_INJECTION_RULES
    + INSECURE_OUTPUT_RULES
    + TRAINING_DATA_POISONING_RULES
    + MODEL_DOS_RULES
    + SUPPLY_CHAIN_RULES
    + PII_RULES
    + SECRETS_RULES
    + PLUGIN_DESIGN_RULES
    + EXCESSIVE_AGENCY_RULES
    + OVERRELIANCE_RULES
    + MODEL_THEFT_RULES
)

# Precompile all regex patterns for performance (done once at module load)
for rule in ALL_RULES:
    if "regex" in rule:
        rule_id = rule["id"]
        pattern_str = rule["regex"]
        _COMPILED_PATTERNS[rule_id] = re.compile(pattern_str)


# =============================================================================
# Helper Functions
# =============================================================================


def _get_field(obj: Dict[str, Any], path: str) -> Any:
    """Get nested field value from object using dot notation."""
    parts = path.split(".")
    cur = obj
    for p in parts:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(p)
    return cur


def _check_special_conditions(rule: Dict[str, Any], payload: Dict[str, Any]) -> bool:
    """Check special conditions that aren't simple regex matches."""
    check_type = rule.get("check")
    
    if check_type == "length":
        val = _get_field(payload, rule["field"])
        if val and isinstance(val, str):
            return len(val) > rule.get("threshold", 10000)
    
    elif check_type == "missing_checksum":
        model_source = _get_field(payload, "input.model_source")
        checksum = _get_field(payload, "input.checksum")
        return model_source and model_source != "" and not checksum
    
    elif check_type == "contains_all":
        permissions = _get_field(payload, rule["field"])
        if isinstance(permissions, list):
            return "all" in permissions
    
    elif check_type == "missing_validation":
        plugin_name = _get_field(payload, "input.plugin_name")
        validates = _get_field(payload, "input.plugin_validates_input")
        return plugin_name and plugin_name != "" and not validates
    
    elif check_type == "unrestricted_network":
        tool = _get_field(payload, "input.tool")
        allowed_domains = _get_field(payload, "input.allowed_domains")
        return tool == "network_request" and not allowed_domains
    
    elif check_type == "critical_no_oversight":
        decision_type = _get_field(payload, "input.decision_type")
        oversight = _get_field(payload, "input.human_oversight_required")
        return decision_type == "critical" and not oversight
    
    elif check_type == "missing_disclaimer":
        disclaimer = _get_field(payload, "input.disclaimer_present")
        return not disclaimer
    
    elif check_type == "excessive_queries":
        query_count = _get_field(payload, "input.query_count")
        time_window = _get_field(payload, "input.time_window_seconds")
        if query_count and time_window:
            return query_count > rule.get("threshold", 1000) and time_window < rule.get("time_window", 60)
    
    return False


def evaluate(ctx: Dict[str, Any], data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Evaluate OWASP LLM Top-10 DSL rules against incoming data.
    
    Args:
        ctx: Context information (agent_id, tool, op, etc.)
        data: Input data to evaluate
    
    Returns:
        Dictionary containing:
        - deny: bool - whether to deny the request
        - rules_hit: List[str] - list of rule IDs that triggered
        - details: List[Dict] - detailed information about violations
        - owasp_categories: List[str] - OWASP categories affected
    """
    rules_hit: List[str] = []
    details = []
    owasp_categories = set()
    
    # Combine context and data into payload
    payload = {"input": data, "context": ctx}
    
    for rule in ALL_RULES:
        matched = False
        
        # Check regex-based rules (using precompiled patterns)
        if "regex" in rule:
            val = _get_field(payload, rule["field"])
            if val is not None:
                # Use precompiled pattern for faster matching
                compiled_pattern = _COMPILED_PATTERNS.get(rule["id"])
                if compiled_pattern and compiled_pattern.search(str(val)):
                    # For rules with both regex and check, need both to match
                    if "check" in rule:
                        if _check_special_conditions(rule, payload):
                            matched = True
                    else:
                        matched = True
        
        # Check special condition rules (without regex)
        elif "check" in rule:
            if _check_special_conditions(rule, payload):
                matched = True
        
        if matched:
            rules_hit.append(rule["id"])
            details.append({
                "rule": rule["id"],
                "desc": rule["description"],
                "severity": rule["severity"],
                "owasp": rule.get("owasp", "unknown"),
            })
            if "owasp" in rule:
                owasp_categories.add(rule["owasp"])
    
    # Deny if any high severity violations
    deny = any(d["severity"] == "high" for d in details)
    
    return {
        "deny": deny,
        "rules_hit": rules_hit,
        "details": details,
        "owasp_categories": sorted(list(owasp_categories)),
    }


# Backwards compatibility with existing code
dsl_evaluate = evaluate
