"""API keys: kept in the OS key store (Windows Credential Manager etc.), never in a file.

When the computer has no key store, the key stays in memory until the program ends.
"""
from __future__ import annotations

_SERVICE = "genba-ai-lab"
_memory: dict[str, str] = {}


def _keyring():
    try:
        import keyring
        from keyring.backends import fail
        return None if isinstance(keyring.get_keyring(), fail.Keyring) else keyring
    except Exception:  # noqa: BLE001 - no usable key store
        return None


def save(provider: str, key: str) -> str:
    """Returns where the key went: ``keystore`` or ``memory``."""
    ring = _keyring()
    if ring:
        try:
            ring.set_password(_SERVICE, provider, key)
            _memory.pop(provider, None)
            return "keystore"
        except Exception:  # noqa: BLE001
            pass
    _memory[provider] = key
    return "memory"


def load(provider: str) -> str:
    if provider in _memory:
        return _memory[provider]
    ring = _keyring()
    if ring:
        try:
            return ring.get_password(_SERVICE, provider) or ""
        except Exception:  # noqa: BLE001
            return ""
    return ""


def delete(provider: str) -> None:
    _memory.pop(provider, None)
    ring = _keyring()
    if ring:
        try:
            ring.delete_password(_SERVICE, provider)
        except Exception:  # noqa: BLE001 - it was not there
            pass
