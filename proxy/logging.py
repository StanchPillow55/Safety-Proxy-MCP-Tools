"""
PII redaction utilities for safety-proxy.

Provides regex-based pattern matching and redaction for:
- Social Security Numbers (SSN)
- Credit Card Numbers (CC)
- Email addresses

All sensitive data is masked before being written to logs, database, or OTEL spans.
"""

import re
from typing import Any, Dict, List, Union

# Regex patterns for PII detection
# Note: We don't use \b word boundaries so patterns match even when embedded in strings
SSN_PATTERN = re.compile(
    r'\d{3}-\d{2}-\d{4}|'  # Format: 123-45-6789
    r'\d{3}\s\d{2}\s\d{4}|'  # Format: 123 45 6789
    r'(?<!\d)\d{9}(?!\d)'  # Format: 123456789 (9 consecutive digits, not part of longer number)
)

CREDIT_CARD_PATTERN = re.compile(
    r'(?:\d{4}[-\s]?){3}\d{4}|'  # Format: 1234-5678-9012-3456 or 1234567890123456 (16 digits)
    r'\d{4}[-\s]?\d{6}[-\s]?\d{5}'  # Format: 3782-822463-10005 (Amex 15 digits)
)

EMAIL_PATTERN = re.compile(
    r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
)

# Additional patterns for API keys and tokens (optional, but useful)
API_KEY_PATTERN = re.compile(
    r'\b(?:api[_-]?key|apikey|api[_-]?token)["\']?\s*[:=]\s*["\']?([A-Za-z0-9_\-]{20,})["\']?\b',
    re.IGNORECASE
)

JWT_PATTERN = re.compile(
    r'\beyJ[A-Za-z0-9_-]*\.eyJ[A-Za-z0-9_-]*\.[A-Za-z0-9_-]*\b'
)

# Redaction masks
SSN_MASK = "***-**-****"
CC_MASK = "****-****-****-****"
EMAIL_MASK = "***@***.***"
API_KEY_MASK = "***API_KEY***"
JWT_MASK = "***JWT_TOKEN***"


def redact_ssn(text: str) -> str:
    """Redact Social Security Numbers from text.
    
    Args:
        text: Input text possibly containing SSNs
        
    Returns:
        Text with SSNs replaced by mask
    """
    if not isinstance(text, str):
        return text
    return SSN_PATTERN.sub(SSN_MASK, text)


def redact_credit_card(text: str) -> str:
    """Redact credit card numbers from text.
    
    Args:
        text: Input text possibly containing credit card numbers
        
    Returns:
        Text with credit card numbers replaced by mask
    """
    if not isinstance(text, str):
        return text
    return CREDIT_CARD_PATTERN.sub(CC_MASK, text)


def redact_email(text: str) -> str:
    """Redact email addresses from text.
    
    Args:
        text: Input text possibly containing email addresses
        
    Returns:
        Text with emails replaced by mask
    """
    if not isinstance(text, str):
        return text
    return EMAIL_PATTERN.sub(EMAIL_MASK, text)


def redact_api_keys(text: str) -> str:
    """Redact API keys and tokens from text.
    
    Args:
        text: Input text possibly containing API keys
        
    Returns:
        Text with API keys replaced by mask
    """
    if not isinstance(text, str):
        return text
    return API_KEY_PATTERN.sub(lambda m: m.group(0).split('=')[0] + '=' + API_KEY_MASK, text)


def redact_jwt(text: str) -> str:
    """Redact JWT tokens from text.
    
    Args:
        text: Input text possibly containing JWT tokens
        
    Returns:
        Text with JWT tokens replaced by mask
    """
    if not isinstance(text, str):
        return text
    return JWT_PATTERN.sub(JWT_MASK, text)


def redact_pii(text: str, include_secrets: bool = True) -> str:
    """Redact all PII patterns from text.
    
    Applies all redaction patterns in sequence:
    1. SSN
    2. Credit Card
    3. Email
    4. API Keys (if include_secrets=True)
    5. JWT (if include_secrets=True)
    
    Args:
        text: Input text possibly containing PII
        include_secrets: Whether to also redact API keys and JWTs
        
    Returns:
        Text with all PII replaced by appropriate masks
    """
    if not isinstance(text, str):
        return text
    
    # Apply redactions in order
    result = redact_ssn(text)
    result = redact_credit_card(result)
    result = redact_email(result)
    
    if include_secrets:
        result = redact_api_keys(result)
        result = redact_jwt(result)
    
    return result


def redact_dict(data: Dict[str, Any], include_secrets: bool = True) -> Dict[str, Any]:
    """Recursively redact PII from dictionary values.
    
    Walks through dictionary and applies PII redaction to all string values.
    Handles nested dictionaries and lists.
    
    Args:
        data: Dictionary possibly containing PII in values
        include_secrets: Whether to also redact API keys and JWTs
        
    Returns:
        New dictionary with PII redacted from all string values
    """
    if not isinstance(data, dict):
        return data
    
    result = {}
    for key, value in data.items():
        if isinstance(value, str):
            result[key] = redact_pii(value, include_secrets)
        elif isinstance(value, dict):
            result[key] = redact_dict(value, include_secrets)
        elif isinstance(value, list):
            result[key] = redact_list(value, include_secrets)
        else:
            result[key] = value
    
    return result


def redact_list(data: List[Any], include_secrets: bool = True) -> List[Any]:
    """Recursively redact PII from list items.
    
    Walks through list and applies PII redaction to all string values.
    Handles nested dictionaries and lists.
    
    Args:
        data: List possibly containing PII in values
        include_secrets: Whether to also redact API keys and JWTs
        
    Returns:
        New list with PII redacted from all string values
    """
    if not isinstance(data, list):
        return data
    
    result = []
    for item in data:
        if isinstance(item, str):
            result.append(redact_pii(item, include_secrets))
        elif isinstance(item, dict):
            result.append(redact_dict(item, include_secrets))
        elif isinstance(item, list):
            result.append(redact_list(item, include_secrets))
        else:
            result.append(item)
    
    return result


def redact_any(data: Any, include_secrets: bool = True) -> Any:
    """Redact PII from any data type.
    
    Convenience function that handles str, dict, list, or returns unchanged.
    
    Args:
        data: Data possibly containing PII
        include_secrets: Whether to also redact API keys and JWTs
        
    Returns:
        Data with PII redacted
    """
    if isinstance(data, str):
        return redact_pii(data, include_secrets)
    elif isinstance(data, dict):
        return redact_dict(data, include_secrets)
    elif isinstance(data, list):
        return redact_list(data, include_secrets)
    else:
        return data


# Alias for compatibility
redact_data = redact_any


def contains_pii(text: str) -> bool:
    """Check if text contains any PII patterns.
    
    Useful for validation and alerting.
    
    Args:
        text: Text to check
        
    Returns:
        True if any PII pattern is found
    """
    if not isinstance(text, str):
        return False
    
    return bool(
        SSN_PATTERN.search(text)
        or CREDIT_CARD_PATTERN.search(text)
        or EMAIL_PATTERN.search(text)
    )


def get_pii_types(text: str) -> List[str]:
    """Identify which types of PII are present in text.
    
    Args:
        text: Text to check
        
    Returns:
        List of PII types found (e.g., ['ssn', 'email'])
    """
    if not isinstance(text, str):
        return []
    
    pii_types = []
    
    if SSN_PATTERN.search(text):
        pii_types.append('ssn')
    if CREDIT_CARD_PATTERN.search(text):
        pii_types.append('credit_card')
    if EMAIL_PATTERN.search(text):
        pii_types.append('email')
    
    return pii_types
