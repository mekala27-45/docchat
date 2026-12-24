from __future__ import annotations

import copy
import re

_PATTERNS = [
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{8,}"), "Bearer <redacted>"),
    (re.compile(r"(?i)\bBasic\s+[A-Za-z0-9+/=]{8,}"), "Basic <redacted>"),
    (re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"), "<redacted>"),
    (re.compile(r"\bghp_[A-Za-z0-9]{16,}\b"), "<redacted>"),
    (re.compile(r"\bAKIA[A-Z0-9]{16}\b"), "<redacted>"),
    (re.compile(r"(?i)\b(api[_-]?key|access[_-]?token|client[_-]?secret|password|passwd|secret)\b(\s*[:=]\s*)[^\s,;\"']+"), r"\1\2<redacted>"),
    (re.compile(r"(?i)([?&](?:api[_-]?key|access[_-]?token|token|secret|password)=)[^&\s]+"), r"\1<redacted>"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}\b"), "<redacted>"),
]

_SENSITIVE_KEYS = {"password", "passwd", "secret", "client_secret", "api_key", "apikey",
                   "access_token", "refresh_token", "token", "authorization", "private_key"}


def redact_text(text):
    out = str(text)
    for pattern, repl in _PATTERNS:
        out = pattern.sub(repl, out)
    return out


def redact_value(value):
    """Deep copy with sensitive keys and secret shaped strings masked."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if str(key).lower().replace("-", "_") in _SENSITIVE_KEYS:
                result[key] = "<redacted>"
            else:
                result[key] = redact_value(item)
        return result
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return copy.deepcopy(value)


def contains_secret(text):
    return redact_text(text) != str(text)
