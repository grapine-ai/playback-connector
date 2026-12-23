"""Mask obvious secrets in console output before it leaves the machine. Standard library only.

This is a safety net, not a guarantee: it recognises common key shapes. Use `--no-output` to send no output at all."""
from __future__ import annotations

import re

MASK = "[REDACTED]"
_PATTERNS = [
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{8,}"),                       # Anthropic keys
    re.compile(r"\bsk-(?:proj-|or-)?[A-Za-z0-9_\-]{16,}"),            # OpenAI / OpenRouter style keys
    re.compile(r"\bpb_[A-Za-z0-9]{1,8}_[A-Za-z0-9]{16,}"),           # Playback project keys
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),                              # AWS access key id
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}"),  # GitHub tokens
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),                   # Slack tokens
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),                         # Google API keys
]
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{12,}")
_HEADER = re.compile(r"(?i)\b(authorization|x-api-key|x-playback-key|api[_-]?key|secret|password|passwd|token)(\s*[:=]\s*)(?!\[REDACTED\])([^\s\"',;]+)")
_URL_CRED = re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://)([^/\s:@]+):([^/\s@]+)@")


def scrub(text: str) -> str:
    """Mask common credential shapes before console text leaves the machine.

    Args:
        text: One console line or serialized request body to mask before upload.

    Returns:
        Text with recognized credentials replaced by `[REDACTED]`.

    Example:
        ```python
        safe = scrub("Authorization: Bearer abcdefghijklmnop")
        print(safe)
        ```
    """
    for p in _PATTERNS:
        text = p.sub(MASK, text)
    text = _BEARER.sub(lambda m: f"{m.group(1)} {MASK}", text)
    text = _URL_CRED.sub(lambda m: f"{m.group(1)}{m.group(2)}:{MASK}@", text)
    text = _HEADER.sub(lambda m: f"{m.group(1)}{m.group(2)}{MASK}", text)
    return text
