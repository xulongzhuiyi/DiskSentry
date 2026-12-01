from __future__ import annotations

import os

SENSITIVE_EXACT_NAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".htpasswd",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    "authorized_keys",
    "shadow",
    "shadow-",
    "passwd",
    "sudoers",
    "wp-config.php",
    "credentials",
    "credentials.json",
    "secrets",
    "secrets.yaml",
    "secrets.yml",
    "secrets.json",
}

SENSITIVE_SUFFIXES = (
    ".key",
    ".pem",
    ".crt",
    ".cer",
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
    ".gpg",
    ".kdbx",
    ".sql",
    ".dump",
    ".bak",
    ".swp",
)

SECRET_HINTS = ("password", "passwd", "secret", "token", "credential", "private_key", "access_key")


def is_sensitive_name(name: str) -> bool:
    lower = name.lower()
    if lower in SENSITIVE_EXACT_NAMES:
        return True
    if lower.endswith(SENSITIVE_SUFFIXES):
        return True
    return any(hint in lower for hint in SECRET_HINTS)


def redact_path(path: str) -> str:
    """Mask user names and sensitive file names in AI-facing output."""
    if not path:
        return path
    parts = path.split("/")
    if len(parts) > 2 and parts[1] == "home":
        parts[2] = "<user>"
    redacted = "/".join(parts)
    name = os.path.basename(redacted)
    if name and is_sensitive_name(name):
        parent = os.path.dirname(redacted)
        suffix = os.path.splitext(name)[1]
        redacted = f"{parent}/<redacted>{suffix}".replace("//", "/")
    return redacted
