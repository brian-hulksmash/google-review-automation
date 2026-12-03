"""Local, fail-closed configuration."""
import json
import os
import secrets
import subprocess
from dataclasses import dataclass
from pathlib import Path
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parent

def private_directory(path):
    path = Path(path).resolve()
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import csv, io
        result = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"],
                                check=True, capture_output=True, text=True)
        sid = next(csv.reader(io.StringIO(result.stdout)))[1]
        subprocess.run(["icacls", str(path), "/inheritance:r",
                        "/grant:r", "*" + sid + ":(OI)(CI)F",
                        "*S-1-5-18:(OI)(CI)F"],
                       check=True, capture_output=True, text=True)
    else:
        path.chmod(0o700)
    return path

@dataclass(frozen=True)
class Settings:
    data_dir: Path
    password_hash: str
    secret_key: str
    instance_id: str
    model: str = "gemini-4-hydrogen"
    # Submission pacing. All values are tunable in data/settings.json.
    min_delay_minutes: int = 15
    max_delay_minutes: int = 90
    max_reviews_per_proxy_per_day: int = 3
    max_reviews_per_account_per_day: int = 2
    post_window_start_hour: int = 8
    post_window_end_hour: int = 22
    proxy_country: str = "US"
    max_attempts: int = 2
    retry_backoff_seconds: int = 60
    @property
    def database(self): return self.data_dir / "manager.sqlite3"
    @property
    def profiles(self): return self.data_dir / "profiles"
    @property
    def vault_service(self): return "PersonalReviewManager:" + self.instance_id

def _bounded_int(config, key, default, low, high):
    try:
        value = int(config.get(key, default))
    except (TypeError, ValueError):
        value = default
    return max(low, min(high, value))

def _pacing(config):
    return dict(
        min_delay_minutes=_bounded_int(config, "min_delay_minutes", 15, 1, 24 * 60),
        max_delay_minutes=_bounded_int(config, "max_delay_minutes", 90, 1, 24 * 60),
        max_reviews_per_proxy_per_day=_bounded_int(config, "max_reviews_per_proxy_per_day", 3, 1, 100),
        max_reviews_per_account_per_day=_bounded_int(config, "max_reviews_per_account_per_day", 2, 1, 50),
        post_window_start_hour=_bounded_int(config, "post_window_start_hour", 8, 0, 23),
        post_window_end_hour=_bounded_int(config, "post_window_end_hour", 22, 1, 24),
        max_attempts=_bounded_int(config, "max_attempts", 2, 1, 10),
        retry_backoff_seconds=_bounded_int(config, "retry_backoff_seconds", 60, 5, 3600),
    )

def setup(data_dir, password):
    if len(password) < 14:
        raise ValueError("Choose a dashboard password with at least 14 characters.")
    path = private_directory(data_dir)
    target = path / "settings.json"
    if target.exists():
        raise ValueError("Already configured. Use change-password instead.")
    config = {"password_hash": generate_password_hash(password),
              "secret_key": secrets.token_urlsafe(48),
              "instance_id": secrets.token_hex(16), "model": "gemini-4-hydrogen"}
    with target.open("x", encoding="utf-8") as output:
        json.dump(config, output, indent=2)
    if os.name != "nt": target.chmod(0o600)
    return load(path)

def load(data_dir=None):
    path = Path(data_dir or ROOT / "data").resolve()
    try:
        config = json.loads((path / "settings.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError("Run python manage.py setup before starting the app.") from None
    required = ("password_hash", "secret_key", "instance_id")
    if any(not isinstance(config.get(k), str) or not config[k] for k in required):
        raise ValueError("Incomplete configuration; refusing to start.")
    country = str(config.get("proxy_country", "US")).strip().upper() or "US"
    return Settings(path, **{k: config[k] for k in required},
                    model=config.get("model", "gemini-4-hydrogen"),
                    proxy_country=country[:2], **_pacing(config))
