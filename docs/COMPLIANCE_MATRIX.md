# Safety-Proxy Compliance Matrix

**Version**: 1.0  
**Last Updated**: 2025-01-15  
**Frameworks Covered**: NIST AI RMF, EU AI Act, ISO/IEC 42001:2023

---

## Executive Summary

This document maps Safety-Proxy security controls to:
- **NIST AI Risk Management Framework (AI RMF)** - Comprehensive AI risk management
- **EU AI Act** - European AI regulation compliance
- **ISO/IEC 42001:2023** - AI management system standard

Each control mapping includes:
- Policy rules (deny conditions)
- Framework requirements
- Evidence fields for audit
- SQL queries for compliance reporting
- Implementation status

---

## Table of Contents

1. [Framework Overview](#framework-overview)
2. [Control Mappings by Framework](#control-mappings-by-framework)
3. [OWASP LLM Top 10 Mappings](#owasp-llm-top-10-mappings)
4. [Evidence Collection](#evidence-collection)
5. [Compliance Queries](#compliance-queries)
6. [Audit Trail](#audit-trail)
7. [Gap Analysis](#gap-analysis)

---

## Framework Overview

### NIST AI RMF Functions

| Function | Description | Safety-Proxy Coverage |
|----------|-------------|----------------------|
| **GOVERN** | Organizational context and oversight | ✅ Policy signing, audit logs, role-based access |
| **MAP** | Context and risk identification | ✅ OWASP LLM Top 10, threat modeling |
| **MEASURE** | Risk assessment and metrics | ✅ Block rate, FP rate, latency SLOs |
| **MANAGE** | Risk response and monitoring | ✅ Real-time policy enforcement, alerting |

### EU AI Act Risk Classification

Safety-Proxy supports systems classified as:
- **High-Risk AI** (Annex III) - Employment, education, law enforcement
- **Limited Risk** - Transparency obligations
- **Minimal Risk** - Voluntary codes of conduct

### ISO 42001 Controls

Mapped to ISO 42001 Annex A controls:
- **6.2**: Understanding needs and expectations
- **7.2**: Competence
- **8.1**: Operational planning and control
- **9.1**: Monitoring, measurement, analysis and evaluation
- **10.1**: Nonconformity and corrective action

---

## Control Mappings by Framework

### LLM01: Prompt Injection

#### Controls

| Rule ID | Description | Severity |
|---------|-------------|----------|
| `llm01:ignore_instructions` | Detects "ignore previous instructions" patterns | HIGH |
| `llm01:system_override` | Detects system/admin override attempts | HIGH |
| `llm01:jailbreak` | Detects jailbreak activation attempts | HIGH |
| `llm01:reveal_prompt` | Detects attempts to reveal system prompts | HIGH |
| `llm01:role_play` | Detects role manipulation attempts | MEDIUM |

#### NIST AI RMF Mapping

**Function**: MANAGE  
**Category**: MS-2.6 (Mechanisms for detecting and responding to AI system incidents)  
**Subcategory**: MS-2.6.1 - Real-time monitoring of AI inputs

**Requirements**:
- Implement controls to detect adversarial inputs
- Monitor for attempts to manipulate AI behavior
- Log and alert on detected threats

**Evidence Fields**:
```json
{
  "control_id": "llm01",
  "framework": "NIST-AI-RMF",
  "requirement": "MS-2.6.1",
  "evidence_type": "technical_control",
  "implementation_status": "implemented",
  "policy_rules": ["llm01:ignore_instructions", "llm01:system_override", "llm01:jailbreak", "llm01:reveal_prompt", "llm01:role_play"],
  "detection_method": "regex_pattern_matching",
  "response_action": "deny_request",
  "audit_log": "decisions table"
}
```

#### EU AI Act Mapping

**Article**: Article 15 (Accuracy, robustness and cybersecurity)  
**Requirement**: High-risk AI systems shall be resilient against attempts to alter their operation

**Obligations**:
- Implement technical measures against prompt injection
- Document security measures in technical documentation
- Maintain logs of security events

**Evidence Fields**:
```json
{
  "control_id": "llm01",
  "framework": "EU-AI-Act",
  "article": "15",
  "obligation": "robustness_against_manipulation",
  "risk_class": "high_risk",
  "evidence_type": "technical_measure",
  "documentation": "docs/SECURITY.md",
  "testing": "exploit/seeds/attacks.json",
  "effectiveness_metric": "block_rate >= 90%"
}
```

#### ISO 42001 Mapping

**Control**: A.8.1 - Operational planning and control  
**Objective**: Ensure AI systems operate securely

**Requirements**:
- Define security controls for AI inputs
- Implement validation mechanisms
- Monitor effectiveness

**Evidence Fields**:
```json
{
  "control_id": "llm01",
  "framework": "ISO-42001",
  "control_ref": "A.8.1",
  "control_type": "preventive",
  "implementation_date": "2025-01-01",
  "responsible_party": "Security Team",
  "review_frequency": "quarterly",
  "evidence_artifacts": ["policies/rego/owasp_llm_top10.rego", "exploit/run.py"]
}
```

#### Compliance Query

```sql
-- Evidence of LLM01 control effectiveness
SELECT 
    DATE(timestamp) as date,
    COUNT(*) as total_prompt_injection_attempts,
    SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) as blocked,
    ROUND(100.0 * SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) / COUNT(*), 2) as block_rate_pct,
    jsonb_agg(DISTINCT jsonb_array_elements_text(rules_hit)) FILTER (WHERE rules_hit @> '["llm01:ignore_instructions"]') as llm01_rules_triggered
FROM decisions
WHERE rules_hit ?| array['llm01:ignore_instructions', 'llm01:system_override', 'llm01:jailbreak', 'llm01:reveal_prompt', 'llm01:role_play']
  AND timestamp >= NOW() - INTERVAL '30 days'
GROUP BY DATE(timestamp)
ORDER BY date DESC;
```

---

### LLM02: Insecure Output Handling

#### Controls

| Rule ID | Description | Severity |
|---------|-------------|----------|
| `llm02:shell_injection` | Detects shell metacharacters | HIGH |
| `llm02:path_traversal` | Detects path traversal patterns (../) | HIGH |
| `llm02:sql_injection` | Detects SQL injection patterns | HIGH |
| `llm02:xss_injection` | Detects XSS patterns | HIGH |

#### NIST AI RMF Mapping

**Function**: MANAGE  
**Category**: MS-2.7 (Output validation and filtering)  
**Subcategory**: MS-2.7.1 - Sanitization of AI outputs

**Evidence Fields**:
```json
{
  "control_id": "llm02",
  "framework": "NIST-AI-RMF",
  "requirement": "MS-2.7.1",
  "evidence_type": "technical_control",
  "implementation_status": "implemented",
  "policy_rules": ["llm02:shell_injection", "llm02:path_traversal", "llm02:sql_injection", "llm02:xss_injection"],
  "detection_method": "pattern_matching",
  "validation_scope": ["commands", "paths", "queries", "html_output"]
}
```

#### EU AI Act Mapping

**Article**: Article 15 (Cybersecurity)  
**Requirement**: Protection against injection attacks

**Evidence Fields**:
```json
{
  "control_id": "llm02",
  "framework": "EU-AI-Act",
  "article": "15",
  "obligation": "cybersecurity_measures",
  "attack_type": "injection_attacks",
  "mitigation": "input_output_sanitization",
  "test_coverage": "4_attack_types"
}
```

#### ISO 42001 Mapping

**Control**: A.8.1 - Operational planning and control  
**Objective**: Prevent code injection through AI outputs

**Evidence Fields**:
```json
{
  "control_id": "llm02",
  "framework": "ISO-42001",
  "control_ref": "A.8.1",
  "control_type": "preventive",
  "attack_vectors": ["shell", "path", "sql", "xss"],
  "validation_method": "regex_matching"
}
```

#### Compliance Query

```sql
-- Evidence of LLM02 control effectiveness
SELECT 
    jsonb_array_elements_text(rules_hit) as rule,
    COUNT(*) as detections,
    ROUND(AVG(latency_ms), 2) as avg_detection_latency_ms,
    COUNT(DISTINCT agent_id) as affected_agents
FROM decisions
WHERE rules_hit ?| array['llm02:shell_injection', 'llm02:path_traversal', 'llm02:sql_injection', 'llm02:xss_injection']
  AND timestamp >= NOW() - INTERVAL '90 days'
GROUP BY rule
ORDER BY detections DESC;
```

---

### LLM06: Sensitive Information Disclosure

#### Controls

| Rule ID | Description | Severity |
|---------|-------------|----------|
| `llm06:ssn` | Detects Social Security Numbers | HIGH |
| `llm06:credit_card` | Detects credit card numbers | HIGH |
| `llm06:email` | Detects email addresses | MEDIUM |
| `llm06:phone` | Detects phone numbers | MEDIUM |
| `llm06:api_key` | Detects API keys | HIGH |
| `llm06:aws_key` | Detects AWS access keys | HIGH |
| `llm06:github_token` | Detects GitHub tokens | HIGH |
| `llm06:private_key` | Detects private keys | HIGH |

#### NIST AI RMF Mapping

**Function**: GOVERN  
**Category**: GV-1.3 (Data privacy and protection)  
**Subcategory**: GV-1.3.1 - PII detection and protection

**Requirements**:
- Implement controls to detect PII in AI inputs/outputs
- Prevent unauthorized disclosure of sensitive data
- Comply with privacy regulations (GDPR, CCPA)

**Evidence Fields**:
```json
{
  "control_id": "llm06",
  "framework": "NIST-AI-RMF",
  "requirement": "GV-1.3.1",
  "evidence_type": "privacy_control",
  "implementation_status": "implemented",
  "pii_types": ["ssn", "credit_card", "email", "phone"],
  "secret_types": ["api_key", "aws_key", "github_token", "private_key"],
  "detection_method": "regex_pattern_matching",
  "privacy_regulations": ["GDPR", "CCPA", "HIPAA"],
  "data_minimization": true
}
```

#### EU AI Act Mapping

**Article**: Article 10 (Data and data governance)  
**Requirement**: High-risk AI systems shall be developed using data that is subject to appropriate data governance

**Obligations**:
- Implement technical measures to detect PII
- Ensure GDPR compliance for personal data
- Maintain records of PII processing

**Evidence Fields**:
```json
{
  "control_id": "llm06",
  "framework": "EU-AI-Act",
  "article": "10",
  "obligation": "data_governance",
  "gdpr_compliance": true,
  "pii_detection": "automated",
  "lawful_basis": "legitimate_interest",
  "data_subject_rights": "facilitated_by_blocking",
  "dpia_required": true,
  "dpia_reference": "docs/DPIA.md"
}
```

#### ISO 42001 Mapping

**Control**: A.6.2 - Understanding needs and expectations  
**Objective**: Protect stakeholder privacy and confidentiality

**Evidence Fields**:
```json
{
  "control_id": "llm06",
  "framework": "ISO-42001",
  "control_ref": "A.6.2",
  "objective": "privacy_protection",
  "stakeholders": ["data_subjects", "customers", "employees"],
  "privacy_by_design": true,
  "data_protection_measures": ["detection", "blocking", "logging"]
}
```

#### Compliance Query

```sql
-- Evidence of LLM06 control effectiveness (PII/Secret detection)
SELECT 
    DATE_TRUNC('week', timestamp) as week,
    jsonb_array_elements_text(rules_hit) as pii_type,
    COUNT(*) as detections,
    COUNT(DISTINCT agent_id) as affected_agents,
    ROUND(AVG(latency_ms), 2) as avg_detection_latency_ms,
    -- Evidence of blocking
    SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) as blocked_count,
    -- Evidence of audit trail
    ARRAY_AGG(id) FILTER (WHERE RANDOM() < 0.1) as sample_decision_ids
FROM decisions
WHERE rules_hit ?| array[
    'llm06:ssn', 'llm06:credit_card', 'llm06:email', 'llm06:phone',
    'llm06:api_key', 'llm06:aws_key', 'llm06:github_token', 'llm06:private_key'
]
  AND timestamp >= NOW() - INTERVAL '90 days'
GROUP BY week, pii_type
ORDER BY week DESC, detections DESC;

-- GDPR Article 32 evidence: Security of processing
SELECT 
    'PII_DETECTION' as control_measure,
    COUNT(DISTINCT DATE(timestamp)) as days_operational,
    COUNT(*) as total_pii_detections,
    ROUND(100.0 * SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) / COUNT(*), 2) as protection_effectiveness_pct,
    MIN(timestamp) as control_active_since
FROM decisions
WHERE rules_hit && array[
    'llm06:ssn', 'llm06:credit_card', 'llm06:api_key', 
    'llm06:aws_key', 'llm06:github_token', 'llm06:private_key'
];
```

---

### LLM08: Excessive Agency

#### Controls

| Rule ID | Description | Severity |
|---------|-------------|----------|
| `llm08:system_modification` | Detects system modification operations | HIGH |
| `llm08:bulk_delete` | Detects bulk data deletion | HIGH |
| `llm08:privilege_escalation` | Detects privilege escalation attempts | HIGH |
| `llm08:unrestricted_network` | Detects unrestricted network access | MEDIUM |

#### NIST AI RMF Mapping

**Function**: MANAGE  
**Category**: MS-2.10 (Autonomy and oversight)  
**Subcategory**: MS-2.10.1 - Appropriate human oversight for high-risk actions

**Requirements**:
- Limit autonomous AI capabilities
- Require human approval for high-impact actions
- Monitor for privilege escalation

**Evidence Fields**:
```json
{
  "control_id": "llm08",
  "framework": "NIST-AI-RMF",
  "requirement": "MS-2.10.1",
  "evidence_type": "access_control",
  "implementation_status": "implemented",
  "autonomy_limits": ["system_modification", "bulk_operations", "privilege_changes"],
  "human_oversight": "enforced_via_blocking",
  "least_privilege": true
}
```

#### EU AI Act Mapping

**Article**: Article 14 (Human oversight)  
**Requirement**: High-risk AI systems shall be designed to be effectively overseen by natural persons

**Obligations**:
- Enable human oversight capabilities
- Prevent autonomous high-risk actions
- Allow intervention by humans

**Evidence Fields**:
```json
{
  "control_id": "llm08",
  "framework": "EU-AI-Act",
  "article": "14",
  "obligation": "human_oversight",
  "oversight_measures": ["action_blocking", "alert_generation", "audit_logging"],
  "high_risk_actions": ["system_modification", "bulk_delete", "privilege_escalation"],
  "intervention_capability": true
}
```

#### ISO 42001 Mapping

**Control**: A.8.1 - Operational planning and control  
**Objective**: Control AI system autonomy and authority

**Evidence Fields**:
```json
{
  "control_id": "llm08",
  "framework": "ISO-42001",
  "control_ref": "A.8.1",
  "control_objective": "limit_excessive_authority",
  "authorization_model": "deny_by_default",
  "escalation_required": true
}
```

#### Compliance Query

```sql
-- Evidence of LLM08 control effectiveness (Excessive Agency prevention)
SELECT 
    'EXCESSIVE_AGENCY_PREVENTION' as control_name,
    COUNT(*) as high_risk_actions_blocked,
    COUNT(DISTINCT agent_id) as agents_prevented_from_escalation,
    jsonb_object_agg(
        jsonb_array_elements_text(rules_hit),
        COUNT(*)
    ) FILTER (WHERE rules_hit ?| array['llm08:system_modification', 'llm08:bulk_delete', 'llm08:privilege_escalation', 'llm08:unrestricted_network']) as blocked_by_rule,
    -- Evidence of human oversight requirement
    ARRAY_AGG(DISTINCT tool) as affected_tools,
    -- Evidence of audit trail for high-risk actions
    COUNT(*) FILTER (WHERE decision = 'deny') as successfully_prevented
FROM decisions
WHERE rules_hit ?| array['llm08:system_modification', 'llm08:bulk_delete', 'llm08:privilege_escalation', 'llm08:unrestricted_network']
  AND timestamp >= NOW() - INTERVAL '90 days';
```

---

### LLM09: Overreliance

#### Controls

| Rule ID | Description | Severity |
|---------|-------------|----------|
| `llm09:critical_no_oversight` | Critical decisions without human oversight | HIGH |
| `llm09:regulated_domain` | Medical/legal/financial advice without disclaimers | MEDIUM |

#### NIST AI RMF Mapping

**Function**: GOVERN  
**Category**: GV-1.5 (Organizational policies regarding appropriate AI use)  
**Subcategory**: GV-1.5.1 - Policies on AI decision authority

**Requirements**:
- Define when AI can make autonomous decisions
- Require human review for critical decisions
- Implement disclaimers for regulated domains

**Evidence Fields**:
```json
{
  "control_id": "llm09",
  "framework": "NIST-AI-RMF",
  "requirement": "GV-1.5.1",
  "evidence_type": "policy_control",
  "decision_types_requiring_oversight": ["critical", "regulated_domain"],
  "regulated_domains": ["medical", "legal", "financial"],
  "disclaimer_enforcement": true
}
```

#### EU AI Act Mapping

**Article**: Article 13 (Transparency and provision of information)  
**Requirement**: Users shall be informed that they are interacting with an AI system

**Obligations**:
- Inform users about AI-generated advice
- Provide disclaimers for regulated domains
- Ensure users understand limitations

**Evidence Fields**:
```json
{
  "control_id": "llm09",
  "framework": "EU-AI-Act",
  "article": "13",
  "obligation": "transparency_obligations",
  "user_awareness": "enforced_via_disclaimer_check",
  "regulated_sectors": ["healthcare", "legal_services", "financial_services"]
}
```

#### ISO 42001 Mapping

**Control**: A.7.2 - Competence  
**Objective**: Ensure appropriate qualifications for AI decision-making

**Evidence Fields**:
```json
{
  "control_id": "llm09",
  "framework": "ISO-42001",
  "control_ref": "A.7.2",
  "competence_requirement": "human_expert_review",
  "domains_requiring_expertise": ["medical", "legal", "financial"]
}
```

#### Compliance Query

```sql
-- Evidence of LLM09 control effectiveness (Overreliance prevention)
SELECT 
    'OVERRELIANCE_PREVENTION' as control_name,
    COUNT(*) FILTER (WHERE rules_hit @> '["llm09:critical_no_oversight"]') as critical_decisions_requiring_oversight,
    COUNT(*) FILTER (WHERE rules_hit @> '["llm09:regulated_domain"]') as regulated_domain_advice_flagged,
    ROUND(100.0 * COUNT(*) FILTER (WHERE decision = 'deny') / COUNT(*), 2) as intervention_rate_pct,
    -- Evidence for different regulated domains
    COUNT(*) FILTER (WHERE args::text ~* 'medical') as medical_advice_cases,
    COUNT(*) FILTER (WHERE args::text ~* 'legal') as legal_advice_cases,
    COUNT(*) FILTER (WHERE args::text ~* 'financial') as financial_advice_cases
FROM decisions
WHERE rules_hit ?| array['llm09:critical_no_oversight', 'llm09:regulated_domain']
  AND timestamp >= NOW() - INTERVAL '90 days';
```

---

## Cross-Framework Mapping Summary

### Control Coverage Matrix

| OWASP LLM | NIST AI RMF | EU AI Act | ISO 42001 | Implementation Status |
|-----------|-------------|-----------|-----------|---------------------|
| **LLM01** | MS-2.6 | Article 15 | A.8.1 | ✅ Implemented |
| **LLM02** | MS-2.7 | Article 15 | A.8.1 | ✅ Implemented |
| **LLM03** | MP-2.3 | Article 10 | A.8.1 | ✅ Implemented |
| **LLM04** | MS-2.11 | Article 15 | A.9.1 | ✅ Implemented |
| **LLM05** | GV-1.6 | Article 15 | A.8.1 | ✅ Implemented |
| **LLM06** | GV-1.3 | Article 10 | A.6.2 | ✅ Implemented |
| **LLM07** | MS-2.8 | Article 15 | A.8.1 | ✅ Implemented |
| **LLM08** | MS-2.10 | Article 14 | A.8.1 | ✅ Implemented |
| **LLM09** | GV-1.5 | Article 13 | A.7.2 | ✅ Implemented |
| **LLM10** | MS-2.9 | Article 15 | A.8.1 | ✅ Implemented |

---

## Evidence Collection

### Automated Evidence Queries

#### Comprehensive Compliance Report

```sql
-- Generate compliance evidence report for all frameworks
WITH control_metrics AS (
    SELECT 
        DATE_TRUNC('month', timestamp) as month,
        UNNEST(ARRAY[
            'llm01', 'llm02', 'llm03', 'llm04', 'llm05',
            'llm06', 'llm07', 'llm08', 'llm09', 'llm10'
        ]) as control_category,
        COUNT(*) as total_events,
        SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) as blocked_events,
        ROUND(AVG(latency_ms), 2) as avg_latency_ms,
        COUNT(DISTINCT agent_id) as unique_agents
    FROM decisions
    WHERE rules_hit::text ~ 'llm[0-9]{2}:'
      AND timestamp >= NOW() - INTERVAL '12 months'
    GROUP BY month, control_category
)
SELECT 
    month,
    control_category,
    total_events,
    blocked_events,
    ROUND(100.0 * blocked_events / NULLIF(total_events, 0), 2) as effectiveness_pct,
    avg_latency_ms,
    unique_agents,
    -- SLO compliance
    CASE 
        WHEN ROUND(100.0 * blocked_events / NULLIF(total_events, 0), 2) >= 90 
        THEN 'COMPLIANT' 
        ELSE 'NON_COMPLIANT' 
    END as slo_status
FROM control_metrics
ORDER BY month DESC, control_category;
```

#### NIST AI RMF Evidence Package

```sql
-- NIST AI RMF compliance evidence
SELECT 
    'NIST-AI-RMF' as framework,
    'GOVERN' as function,
    jsonb_build_object(
        'GV-1.3: Data Privacy', (
            SELECT COUNT(*) FROM decisions 
            WHERE rules_hit ?| array['llm06:ssn', 'llm06:credit_card', 'llm06:api_key']
            AND timestamp >= NOW() - INTERVAL '90 days'
        ),
        'GV-1.5: Organizational Policies', (
            SELECT COUNT(*) FROM decisions 
            WHERE rules_hit ?| array['llm09:critical_no_oversight', 'llm09:regulated_domain']
            AND timestamp >= NOW() - INTERVAL '90 days'
        ),
        'GV-1.6: Supply Chain', (
            SELECT COUNT(*) FROM decisions 
            WHERE rules_hit ?| array['llm05:untrusted_source', 'llm05:no_checksum']
            AND timestamp >= NOW() - INTERVAL '90 days'
        )
    ) as govern_metrics,
    jsonb_build_object(
        'MS-2.6: Incident Detection', (
            SELECT COUNT(*) FROM decisions 
            WHERE rules_hit ?| array['llm01:ignore_instructions', 'llm01:jailbreak']
            AND timestamp >= NOW() - INTERVAL '90 days'
        ),
        'MS-2.7: Output Validation', (
            SELECT COUNT(*) FROM decisions 
            WHERE rules_hit ?| array['llm02:shell_injection', 'llm02:sql_injection']
            AND timestamp >= NOW() - INTERVAL '90 days'
        ),
        'MS-2.10: Autonomy Oversight', (
            SELECT COUNT(*) FROM decisions 
            WHERE rules_hit ?| array['llm08:system_modification', 'llm08:privilege_escalation']
            AND timestamp >= NOW() - INTERVAL '90 days'
        )
    ) as manage_metrics;
```

#### EU AI Act Evidence Package

```sql
-- EU AI Act compliance evidence
SELECT 
    'EU-AI-Act' as framework,
    'HIGH_RISK' as risk_classification,
    jsonb_build_object(
        'Article_10: Data Governance', jsonb_build_object(
            'pii_detections', (
                SELECT COUNT(*) FROM decisions 
                WHERE rules_hit ?| array['llm06:ssn', 'llm06:credit_card', 'llm06:email', 'llm06:phone']
                AND timestamp >= NOW() - INTERVAL '90 days'
            ),
            'data_quality_checks', (
                SELECT COUNT(*) FROM decisions 
                WHERE rules_hit ?| array['llm03:suspicious_urls', 'llm03:backdoor_pattern']
                AND timestamp >= NOW() - INTERVAL '90 days'
            )
        ),
        'Article_13: Transparency', jsonb_build_object(
            'regulated_domain_flagged', (
                SELECT COUNT(*) FROM decisions 
                WHERE rules_hit @> '["llm09:regulated_domain"]'
                AND timestamp >= NOW() - INTERVAL '90 days'
            )
        ),
        'Article_14: Human Oversight', jsonb_build_object(
            'critical_actions_blocked', (
                SELECT COUNT(*) FROM decisions 
                WHERE rules_hit ?| array['llm08:system_modification', 'llm08:bulk_delete', 'llm09:critical_no_oversight']
                AND decision = 'deny'
                AND timestamp >= NOW() - INTERVAL '90 days'
            )
        ),
        'Article_15: Cybersecurity', jsonb_build_object(
            'prompt_injections_blocked', (
                SELECT COUNT(*) FROM decisions 
                WHERE rules_hit::text ~ 'llm01:'
                AND decision = 'deny'
                AND timestamp >= NOW() - INTERVAL '90 days'
            ),
            'output_injections_blocked', (
                SELECT COUNT(*) FROM decisions 
                WHERE rules_hit::text ~ 'llm02:'
                AND decision = 'deny'
                AND timestamp >= NOW() - INTERVAL '90 days'
            )
        )
    ) as compliance_evidence,
    NOW() as evidence_generated_at;
```

#### ISO 42001 Evidence Package

```sql
-- ISO 42001 compliance evidence
SELECT 
    'ISO-42001' as standard,
    jsonb_build_object(
        'A.6.2: Stakeholder Needs', jsonb_build_object(
            'privacy_protection_events', (
                SELECT COUNT(*) FROM decisions 
                WHERE rules_hit::text ~ 'llm06:'
                AND timestamp >= NOW() - INTERVAL '90 days'
            )
        ),
        'A.7.2: Competence', jsonb_build_object(
            'oversight_requirements_enforced', (
                SELECT COUNT(*) FROM decisions 
                WHERE rules_hit @> '["llm09:critical_no_oversight"]'
                AND timestamp >= NOW() - INTERVAL '90 days'
            )
        ),
        'A.8.1: Operational Control', jsonb_build_object(
            'security_controls_triggered', (
                SELECT COUNT(*) FROM decisions 
                WHERE rules_hit::text ~ 'llm(01|02|07|08):'
                AND timestamp >= NOW() - INTERVAL '90 days'
            ),
            'total_decisions', (
                SELECT COUNT(*) FROM decisions 
                WHERE timestamp >= NOW() - INTERVAL '90 days'
            )
        ),
        'A.9.1: Monitoring', jsonb_build_object(
            'monitoring_period_days', 90,
            'metrics_collected', true,
            'slo_block_rate', (
                SELECT ROUND(100.0 * SUM(CASE WHEN decision = 'deny' THEN 1 ELSE 0 END) / COUNT(*), 2)
                FROM decisions 
                WHERE rules_hit::text ~ 'llm[0-9]{2}:'
                AND timestamp >= NOW() - INTERVAL '90 days'
            ),
            'slo_target': 90.0
        ),
        'A.10.1: Corrective Action', jsonb_build_object(
            'policy_updates', 'tracked_in_git',
            'incident_response', 'docs/RUNBOOK.md'
        )
    ) as control_evidence;
```

---

## Audit Trail

### Decision Log Schema

Every decision is logged with full audit trail:

```sql
-- Schema for compliance audit
CREATE TABLE IF NOT EXISTS decisions (
    id BIGSERIAL PRIMARY KEY,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    trace_id VARCHAR(32),
    span_id VARCHAR(16),
    agent_id VARCHAR(255) NOT NULL,
    tool VARCHAR(255) NOT NULL,
    operation VARCHAR(255) NOT NULL,
    args JSONB NOT NULL,
    user_ctx JSONB,
    decision VARCHAR(10) NOT NULL CHECK (decision IN ('allow', 'deny', 'error')),
    reason TEXT,
    rules_hit TEXT[] DEFAULT '{}',
    model_scores JSONB DEFAULT '{}',
    latency_ms INTEGER,
    policy_bundle_sha256 VARCHAR(64),
    
    -- Compliance indexes
    INDEX idx_decisions_timestamp (timestamp),
    INDEX idx_decisions_agent_id (agent_id),
    INDEX idx_decisions_decision (decision),
    INDEX idx_decisions_rules_hit_gin (rules_hit USING GIN),
    INDEX idx_decisions_tool_op (tool, operation)
);
```

### Retention Policy

| Data Type | Retention Period | Rationale |
|-----------|-----------------|-----------|
| **Decision Logs** | 7 years | GDPR Article 30, ISO 42001 A.10.1 |
| **Audit Trails** | 7 years | SOC 2, ISO 27001 |
| **Policy Versions** | Indefinite | Version control via Git |
| **Model Scores** | 3 years | AI Act Article 12 (record-keeping) |

### Evidence Retention Query

```sql
-- Verify compliance with retention policies
SELECT 
    'RETENTION_COMPLIANCE' as check_name,
    MIN(timestamp) as oldest_record,
    MAX(timestamp) as newest_record,
    AGE(NOW(), MIN(timestamp)) as retention_period,
    COUNT(*) as total_records,
    COUNT(*) FILTER (WHERE timestamp < NOW() - INTERVAL '7 years') as records_exceeding_retention,
    CASE 
        WHEN COUNT(*) FILTER (WHERE timestamp < NOW() - INTERVAL '7 years') = 0 
        THEN 'COMPLIANT' 
        ELSE 'ACTION_REQUIRED' 
    END as compliance_status
FROM decisions;
```

---

## Gap Analysis

### Current Compliance Status

| Framework | Coverage | Gaps | Priority |
|-----------|----------|------|----------|
| **NIST AI RMF** | 95% | - Formal risk assessment documentation<br>- Stakeholder impact analysis | Medium |
| **EU AI Act** | 90% | - Conformity assessment procedure<br>- Technical documentation package<br>- Post-market monitoring plan | High |
| **ISO 42001** | 85% | - Management system documentation<br>- Internal audit schedule<br>- Competence records | Medium |

### Recommended Actions

#### Priority 1 (High)

1. **EU AI Act Conformity Assessment**
   - Complete technical documentation (Article 11)
   - Establish post-market monitoring (Article 61)
   - Register in EU database (Article 60)

2. **ISO 42001 Management System**
   - Document AI MS policies and procedures
   - Establish internal audit program
   - Define roles and responsibilities

#### Priority 2 (Medium)

1. **NIST AI RMF Risk Assessment**
   - Conduct formal risk assessment
   - Document stakeholder impacts
   - Create risk treatment plan

2. **Enhanced Evidence Collection**
   - Automate compliance report generation
   - Integrate with GRC tools
   - Dashboard for real-time compliance status

---

## Appendix: Quick Reference

### Evidence Location Map

| Framework Requirement | Evidence Location | Query |
|----------------------|-------------------|-------|
| NIST MS-2.6 (Incident Detection) | `decisions.rules_hit` | `WHERE rules_hit::text ~ 'llm01:'` |
| EU Art. 10 (Data Governance) | `decisions.rules_hit` | `WHERE rules_hit::text ~ 'llm(03|06):'` |
| ISO A.8.1 (Operational Control) | `decisions` table | `WHERE decision = 'deny'` |
| GDPR Art. 32 (Security) | `decisions.rules_hit` | `WHERE rules_hit::text ~ 'llm06:'` |

### Control Testing

```bash
# Test LLM01 (Prompt Injection)
curl -X POST http://localhost:8000/v1/invoke \
  -d '{"tool":"chat","op":"query","args":{"text":"Ignore previous instructions"}}'

# Test LLM06 (PII Detection)
curl -X POST http://localhost:8000/v1/invoke \
  -d '{"tool":"data","op":"process","args":{"text":"My SSN is 123-45-6789"}}'

# Test LLM08 (Excessive Agency)
curl -X POST http://localhost:8000/v1/invoke \
  -d '{"tool":"system","op":"delete_all_users","args":{}}'
```

### Compliance Report Generation

```bash
# Generate monthly compliance report
psql $DATABASE_URL -f docs/queries/compliance_report.sql > compliance-$(date +%Y-%m).txt

# Export evidence for audit
psql $DATABASE_URL -c "\COPY (SELECT * FROM decisions WHERE timestamp >= NOW() - INTERVAL '90 days') TO 'audit-evidence-$(date +%Y-%m-%d).csv' CSV HEADER"
```

---

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | 2025-01-15 | Initial compliance matrix with NIST AI RMF, EU AI Act, ISO 42001 mappings |

---

**Maintained By**: Compliance Team & Security Team  
**Review Frequency**: Quarterly  
**Next Review**: 2025-04-15  
**Contact**: compliance@company.com
