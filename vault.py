"""OS credential storage only. Google passwords are never collected."""
from urllib.parse import urlsplit, unquote, quote
import re
import keyring

class Vault:
    def __init__(self, settings): self.service = settings.vault_service
    def _backend(self):
        backend = keyring.get_keyring()
        allowed = ("keyring.backends.Windows", "keyring.backends.macOS",
                   "keyring.backends.SecretService", "keyring.backends.kwallet")
        if not type(backend).__module__.startswith(allowed):
            raise ValueError("An OS credential vault is required for API keys and proxy passwords.")
        return backend
    def get(self, name):
        try: return self._backend().get_password(self.service, name)
        except Exception:
            raise ValueError("Could not read the OS credential vault. Unlock or configure your OS vault first.") from None
    def set(self, name, value):
        try: self._backend().set_password(self.service, name, value)
        except Exception:
            raise ValueError("Could not save to the OS credential vault. No plaintext fallback was used.") from None

def validate_proxy(raw):
    raw = raw.strip()
    if not raw or len(raw) > 2048 or any(ord(c) < 32 for c in raw):
        raise ValueError("Enter a valid proxy endpoint.")
    p = urlsplit(raw if "://" in raw else "http://" + raw)
    try: port = p.port
    except ValueError: raise ValueError("Invalid proxy port.") from None
    if (p.scheme not in ("http", "https") or not p.hostname or not port
            or p.path not in ("", "/") or p.query or p.fragment):
        raise ValueError("Use an HTTP(S) proxy endpoint with an explicit port.")
    if not re.fullmatch(r"[a-zA-Z0-9.-]+", p.hostname):
        raise ValueError("Invalid proxy host.")
    user, password = unquote(p.username or ""), unquote(p.password or "")
    if bool(user) != bool(password) or any(c in user + password for c in "@:\r\n"):
        raise ValueError("Proxy credentials cannot contain @, colon, or line breaks.")
    return {"scheme": p.scheme, "host": p.hostname, "port": port,
            "username": user, "password": password}

def proxy_for_account(vault, name):
    if not name: return None
    raw = vault.get("proxy:" + name)
    if not raw: raise ValueError("The selected proxy is not configured in the OS vault.")
    c = validate_proxy(raw)
    auth = quote(c["username"],safe="") + ":" + quote(c["password"],safe="") + "@" if c["username"] else ""
    return c["scheme"] + "://" + auth + c["host"] + ":" + str(c["port"])
