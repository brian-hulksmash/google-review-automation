"""Verify the proxy exit country before submission. Only the configured country is allowed."""
import requests

GEO_URL = "http://ip-api.com/json/?fields=countryCode"

def exit_country(proxy_url):
    """Return the exit IP's ISO country code, or None if it could not be verified."""
    session = requests.Session()
    session.trust_env = False  # never route the check through ambient env proxies
    try:
        response = session.get(GEO_URL,
                               proxies={"http": proxy_url, "https": proxy_url},
                               timeout=(5, 15),
                               headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        code = str(response.json().get("countryCode", "")).upper()
        return code or None
    except Exception:
        return None

def country_for(settings, job):
    """Resolve the account's named proxy from the OS vault and check its exit country."""
    try:
        from vault import Vault, proxy_for_account
        proxy = proxy_for_account(Vault(settings), job["proxy_name"])
        if not proxy: return None
        return exit_country(proxy)
    except Exception:
        return None
