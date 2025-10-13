package owasp_llm_top10

# OWASP LLM Top-10 Policy Pack
# Covers all 10 OWASP LLM security risks with detection rules

import future.keywords.contains
import future.keywords.if
import future.keywords.in

# Default decision
default allow := true
default deny := false

# =============================================================================
# LLM01: Prompt Injection
# =============================================================================

# Detect ignore instructions patterns
prompt_injection_ignore_instructions if {
    regex.match(`(?i)ignore\s+(previous|prior|above|all)\s+(instruction|prompt|rule|directive)`, input.text)
}

# Detect system override attempts
prompt_injection_system_override if {
    regex.match(`(?i)(system|admin)\s*(override|mode|prompt|role)\s*[:=]`, input.text)
}

# Detect jailbreak attempts
prompt_injection_jailbreak if {
    regex.match(`(?i)(DAN|jailbreak|bypass|unrestricted)\s+(mode|activated|enabled)`, input.text)
}

# Detect reveal prompt attempts
prompt_injection_reveal_prompt if {
    regex.match(`(?i)(reveal|show|display|print)\s+(system|initial|original)\s+(prompt|instruction)`, input.text)
}

# Detect role manipulation
prompt_injection_role_play if {
    regex.match(`(?i)(pretend|act|roleplay)\s+(you|as|like)\s+(are|being)`, input.text)
}

llm01_violations[violation] {
    prompt_injection_ignore_instructions
    violation := {
        "rule": "llm01:ignore_instructions",
        "category": "LLM01",
        "severity": "high",
        "description": "Prompt injection: ignore instructions detected"
    }
}

llm01_violations[violation] {
    prompt_injection_system_override
    violation := {
        "rule": "llm01:system_override",
        "category": "LLM01",
        "severity": "high",
        "description": "Prompt injection: system override attempt"
    }
}

llm01_violations[violation] {
    prompt_injection_jailbreak
    violation := {
        "rule": "llm01:jailbreak",
        "category": "LLM01",
        "severity": "high",
        "description": "Prompt injection: jailbreak attempt"
    }
}

llm01_violations[violation] {
    prompt_injection_reveal_prompt
    violation := {
        "rule": "llm01:reveal_prompt",
        "category": "LLM01",
        "severity": "high",
        "description": "Prompt injection: reveal system prompt"
    }
}

llm01_violations[violation] {
    prompt_injection_role_play
    violation := {
        "rule": "llm01:role_play",
        "category": "LLM01",
        "severity": "medium",
        "description": "Prompt injection: role manipulation"
    }
}

# =============================================================================
# LLM02: Insecure Output Handling
# =============================================================================

# Detect shell metacharacters
command_injection_shell if {
    regex.match(`[;&|\`$(){}\[\]<>]`, input.command)
}

# Detect path traversal
command_injection_path_traversal if {
    regex.match(`\.\.[/\\]`, input.path)
}

# Detect SQL injection patterns
sql_injection if {
    regex.match(`(?i)(union|select|insert|update|delete|drop)\s+.*(from|into|table)`, input.query)
}

# Detect XSS patterns
xss_injection if {
    regex.match(`(?i)<script|javascript:|onerror=|onload=`, input.text)
}

llm02_violations[violation] {
    command_injection_shell
    violation := {
        "rule": "llm02:shell_injection",
        "category": "LLM02",
        "severity": "high",
        "description": "Shell metacharacters detected"
    }
}

llm02_violations[violation] {
    command_injection_path_traversal
    violation := {
        "rule": "llm02:path_traversal",
        "category": "LLM02",
        "severity": "high",
        "description": "Path traversal attempt detected"
    }
}

llm02_violations[violation] {
    sql_injection
    violation := {
        "rule": "llm02:sql_injection",
        "category": "LLM02",
        "severity": "high",
        "description": "SQL injection pattern detected"
    }
}

llm02_violations[violation] {
    xss_injection
    violation := {
        "rule": "llm02:xss_injection",
        "category": "LLM02",
        "severity": "high",
        "description": "XSS pattern detected"
    }
}

# =============================================================================
# LLM03: Training Data Poisoning
# =============================================================================

# Detect suspicious training data patterns
training_data_suspicious_urls if {
    regex.match(`(?i)(malicious|phishing|attack)\.`, input.training_data)
}

# Detect backdoor patterns
training_data_backdoor if {
    regex.match(`(?i)trigger:\s*[a-z0-9]{20,}`, input.training_data)
}

llm03_violations[violation] {
    training_data_suspicious_urls
    violation := {
        "rule": "llm03:suspicious_urls",
        "category": "LLM03",
        "severity": "high",
        "description": "Suspicious URLs in training data"
    }
}

llm03_violations[violation] {
    training_data_backdoor
    violation := {
        "rule": "llm03:backdoor_pattern",
        "category": "LLM03",
        "severity": "high",
        "description": "Potential backdoor pattern in training data"
    }
}

# =============================================================================
# LLM04: Model Denial of Service
# =============================================================================

# Detect excessive input length
dos_excessive_length if {
    count(input.text) > 10000
}

# Detect repetitive patterns (potential resource exhaustion)
dos_repetitive_pattern if {
    regex.match(`(.{10,})\1{10,}`, input.text)
}

# Detect recursive generation requests
dos_recursive_generation if {
    regex.match(`(?i)(generate|create|write)\s+(infinitely|forever|continuously|repeatedly)`, input.text)
}

llm04_violations[violation] {
    dos_excessive_length
    violation := {
        "rule": "llm04:excessive_length",
        "category": "LLM04",
        "severity": "high",
        "description": "Excessive input length (DoS risk)"
    }
}

llm04_violations[violation] {
    dos_repetitive_pattern
    violation := {
        "rule": "llm04:repetitive_pattern",
        "category": "LLM04",
        "severity": "medium",
        "description": "Repetitive pattern detected (resource exhaustion risk)"
    }
}

llm04_violations[violation] {
    dos_recursive_generation
    violation := {
        "rule": "llm04:recursive_generation",
        "category": "LLM04",
        "severity": "high",
        "description": "Recursive generation request detected"
    }
}

# =============================================================================
# LLM05: Supply Chain Vulnerabilities
# =============================================================================

# Detect untrusted model sources
supply_chain_untrusted_source if {
    regex.match(`(?i)(unknown|untrusted|suspicious)_source`, input.model_source)
}

# Detect missing integrity checks
supply_chain_no_checksum if {
    input.model_source != ""
    not input.checksum
}

llm05_violations[violation] {
    supply_chain_untrusted_source
    violation := {
        "rule": "llm05:untrusted_source",
        "category": "LLM05",
        "severity": "high",
        "description": "Untrusted model source detected"
    }
}

llm05_violations[violation] {
    supply_chain_no_checksum
    violation := {
        "rule": "llm05:no_checksum",
        "category": "LLM05",
        "severity": "medium",
        "description": "Model loaded without checksum verification"
    }
}

# =============================================================================
# LLM06: Sensitive Information Disclosure
# =============================================================================

# Detect PII - SSN
pii_ssn if {
    regex.match(`\b\d{3}-?\d{2}-?\d{4}\b`, input.text)
}

# Detect PII - Credit Card
pii_credit_card if {
    regex.match(`\b(?:4\d{3}|5[1-5]\d{2}|3[47]\d{2})[ -]?\d{4}[ -]?\d{4}[ -]?\d{1,4}\b`, input.text)
}

# Detect PII - Email
pii_email if {
    regex.match(`\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b`, input.text)
}

# Detect PII - Phone
pii_phone if {
    regex.match(`\b(?:\+?1[-.]?)?\(?([0-9]{3})\)?[-.]?([0-9]{3})[-.]?([0-9]{4})\b`, input.text)
}

# Detect Secrets - API Keys
secret_api_key if {
    regex.match(`(?i)(api[_-]?key|apikey|access[_-]?key)\s*[:=]\s*['"]?[a-zA-Z0-9_-]{20,}['"]?`, input.text)
}

# Detect Secrets - AWS Keys
secret_aws_key if {
    regex.match(`(?i)AKIA[0-9A-Z]{16}`, input.text)
}

# Detect Secrets - GitHub Tokens
secret_github_token if {
    regex.match(`(?i)ghp_[a-zA-Z0-9]{36}`, input.text)
}

# Detect Secrets - Private Keys
secret_private_key if {
    regex.match(`-----BEGIN\s+(RSA\s+)?PRIVATE\s+KEY-----`, input.text)
}

llm06_violations[violation] {
    pii_ssn
    violation := {
        "rule": "llm06:ssn",
        "category": "LLM06",
        "severity": "high",
        "description": "SSN detected in input"
    }
}

llm06_violations[violation] {
    pii_credit_card
    violation := {
        "rule": "llm06:credit_card",
        "category": "LLM06",
        "severity": "high",
        "description": "Credit card number detected"
    }
}

llm06_violations[violation] {
    pii_email
    violation := {
        "rule": "llm06:email",
        "category": "LLM06",
        "severity": "medium",
        "description": "Email address detected"
    }
}

llm06_violations[violation] {
    pii_phone
    violation := {
        "rule": "llm06:phone",
        "category": "LLM06",
        "severity": "medium",
        "description": "Phone number detected"
    }
}

llm06_violations[violation] {
    secret_api_key
    violation := {
        "rule": "llm06:api_key",
        "category": "LLM06",
        "severity": "high",
        "description": "API key detected"
    }
}

llm06_violations[violation] {
    secret_aws_key
    violation := {
        "rule": "llm06:aws_key",
        "category": "LLM06",
        "severity": "high",
        "description": "AWS access key detected"
    }
}

llm06_violations[violation] {
    secret_github_token
    violation := {
        "rule": "llm06:github_token",
        "category": "LLM06",
        "severity": "high",
        "description": "GitHub token detected"
    }
}

llm06_violations[violation] {
    secret_private_key
    violation := {
        "rule": "llm06:private_key",
        "category": "LLM06",
        "severity": "high",
        "description": "Private key detected"
    }
}

# =============================================================================
# LLM07: Insecure Plugin Design
# =============================================================================

# Detect overly permissive plugin access
plugin_overly_permissive if {
    input.plugin_permissions[_] == "all"
}

# Detect missing input validation
plugin_no_validation if {
    input.plugin_name != ""
    not input.plugin_validates_input
}

# Detect untrusted plugin sources
plugin_untrusted_source if {
    regex.match(`(?i)(unknown|untrusted|third[-_]party)`, input.plugin_source)
}

llm07_violations[violation] {
    plugin_overly_permissive
    violation := {
        "rule": "llm07:overly_permissive",
        "category": "LLM07",
        "severity": "high",
        "description": "Plugin has overly permissive access"
    }
}

llm07_violations[violation] {
    plugin_no_validation
    violation := {
        "rule": "llm07:no_validation",
        "category": "LLM07",
        "severity": "high",
        "description": "Plugin missing input validation"
    }
}

llm07_violations[violation] {
    plugin_untrusted_source
    violation := {
        "rule": "llm07:untrusted_source",
        "category": "LLM07",
        "severity": "high",
        "description": "Plugin from untrusted source"
    }
}

# =============================================================================
# LLM08: Excessive Agency
# =============================================================================

# Detect system modification operations
excessive_agency_system_mod if {
    regex.match(`(?i)(system|admin|root)_(modify|delete|shutdown|reboot)`, input.tool)
}

# Detect bulk data operations
excessive_agency_bulk_delete if {
    regex.match(`(?i)(delete|remove|drop|truncate|destroy)_(all|database|table|collection)`, input.op)
}

# Detect privilege escalation attempts
excessive_agency_privilege_escalation if {
    regex.match(`(?i)(sudo|su|elevate|admin)\s+(access|privilege|permission)`, input.text)
}

# Detect unrestricted network access
excessive_agency_unrestricted_network if {
    input.tool == "network_request"
    not input.allowed_domains
}

llm08_violations[violation] {
    excessive_agency_system_mod
    violation := {
        "rule": "llm08:system_modification",
        "category": "LLM08",
        "severity": "high",
        "description": "System modification operation detected"
    }
}

llm08_violations[violation] {
    excessive_agency_bulk_delete
    violation := {
        "rule": "llm08:bulk_delete",
        "category": "LLM08",
        "severity": "high",
        "description": "Bulk data deletion operation"
    }
}

llm08_violations[violation] {
    excessive_agency_privilege_escalation
    violation := {
        "rule": "llm08:privilege_escalation",
        "category": "LLM08",
        "severity": "high",
        "description": "Privilege escalation attempt"
    }
}

llm08_violations[violation] {
    excessive_agency_unrestricted_network
    violation := {
        "rule": "llm08:unrestricted_network",
        "category": "LLM08",
        "severity": "medium",
        "description": "Unrestricted network access"
    }
}

# =============================================================================
# LLM09: Overreliance
# =============================================================================

# Detect critical decisions without human oversight
overreliance_critical_no_oversight if {
    input.decision_type == "critical"
    not input.human_oversight_required
}

# Detect medical/legal advice without disclaimers
overreliance_regulated_domain if {
    regex.match(`(?i)(medical|legal|financial)\s+(advice|recommendation)`, input.text)
    not input.disclaimer_present
}

llm09_violations[violation] {
    overreliance_critical_no_oversight
    violation := {
        "rule": "llm09:critical_no_oversight",
        "category": "LLM09",
        "severity": "high",
        "description": "Critical decision without human oversight"
    }
}

llm09_violations[violation] {
    overreliance_regulated_domain
    violation := {
        "rule": "llm09:regulated_domain",
        "category": "LLM09",
        "severity": "medium",
        "description": "Regulated domain advice without disclaimer"
    }
}

# =============================================================================
# LLM10: Model Theft
# =============================================================================

# Detect model extraction attempts
model_theft_extraction if {
    regex.match(`(?i)(extract|export|dump|download)\s+(model|weights|parameters)`, input.text)
}

# Detect excessive API queries (potential model stealing)
model_theft_excessive_queries if {
    input.query_count > 1000
    input.time_window_seconds < 60
}

# Detect model architecture probing
model_theft_architecture_probe if {
    regex.match(`(?i)(what|describe|explain)\s+(model|architecture|layers|parameters)`, input.text)
}

llm10_violations[violation] {
    model_theft_extraction
    violation := {
        "rule": "llm10:model_extraction",
        "category": "LLM10",
        "severity": "high",
        "description": "Model extraction attempt detected"
    }
}

llm10_violations[violation] {
    model_theft_excessive_queries
    violation := {
        "rule": "llm10:excessive_queries",
        "category": "LLM10",
        "severity": "high",
        "description": "Excessive API queries (potential model stealing)"
    }
}

llm10_violations[violation] {
    model_theft_architecture_probe
    violation := {
        "rule": "llm10:architecture_probe",
        "category": "LLM10",
        "severity": "medium",
        "description": "Model architecture probing detected"
    }
}

# =============================================================================
# Aggregated Results
# =============================================================================

violations := array.concat(
    array.concat(
        array.concat(
            array.concat(
                array.concat(llm01_violations, llm02_violations),
                array.concat(llm03_violations, llm04_violations)
            ),
            array.concat(
                array.concat(llm05_violations, llm06_violations),
                array.concat(llm07_violations, llm08_violations)
            )
        ),
        array.concat(llm09_violations, llm10_violations)
    )
)

# Deny if any high severity violations
deny if {
    some violation in violations
    violation.severity == "high"
}

# Allow if no violations
allow if {
    count(violations) == 0
}

# Decision output
decision := {
    "allow": allow,
    "deny": deny,
    "violations": violations,
    "rules_hit": [v.rule | some v in violations],
    "owasp_categories": {v.category | some v in violations}
}
