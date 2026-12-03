import json
import sys
from pathlib import Path
import pytest
from browser_config import SecureConfig, ProxyFiles
from vault import validate_proxy,proxy_for_account

def test_tls_safebrowsing_and_os_password_storage_retained(tmp_path):
    config=SecureConfig(user_data_dir=str(tmp_path),browser_executable_path=sys.executable,
                        proxy="http://proxy.example:8080",headless=True)
    args=config()
    joined=" ".join(args)
    assert "--proxy-server=http://proxy.example:8080" in args
    assert "--ignore-certificate-errors" not in joined
    assert "--ignore-ssl-errors" not in joined
    assert "--password-store=basic" not in joined
    assert "--disable-web-security" not in joined
    assert "--safebrowsing-disable-download-protection" not in joined
    assert "IsolateOrigins" not in joined and "site-per-process" not in joined
    assert "--headless=new" in args

def test_proxy_credentials_are_json_encoded_and_confined(tmp_path):
    files=ProxyFiles(tmp_path)
    proxy={"host":"proxy.example","port":8080,"username":"test","password":'quote"\\end'}
    directory=Path(files.create(proxy))
    assert directory.resolve().parent==tmp_path.resolve()
    script=(directory/"background.js").read_text()
    values=json.loads(script.split("const endpoint=",1)[1].split(";\n",1)[0])
    assert values["password"]==proxy["password"]
    assert "details.isProxy" in script and "details.challenger.host" in script
    files.clean()
    assert not directory.exists()

def test_proxy_round_trip_keeps_reserved_characters(vault):
    raw="http://user:my%23password%3F@proxy.example:8080"
    vault.set("proxy:test",raw)
    restored=validate_proxy(proxy_for_account(vault,"test"))
    assert restored["password"]=="my#password?"
