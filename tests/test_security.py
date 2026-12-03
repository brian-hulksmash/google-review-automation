import io
import json
from pathlib import Path
import pytest
from filelock import Timeout
from conftest import token, saved
from settings import load, setup
from profiles import profile_path, profile_lock
from vault import validate_proxy, Vault

def test_unconfigured_refuses(tmp_path):
    with pytest.raises(ValueError,match="setup"): load(tmp_path)

def test_weak_setup_refuses(tmp_path):
    with pytest.raises(ValueError,match="14"): setup(tmp_path,"changeme")

def test_dashboard_needs_login(client):
    assert client.get("/dashboard").status_code==302

def test_default_password_rejected(client):
    result=client.post("/",data={"csrf_token":token(client),"password":"changeme"})
    assert b"Incorrect password" in result.data
    assert client.get("/dashboard").status_code==302

def test_csrf_required(logged):
    assert logged.post("/accounts",data={"email":"a@example.invalid","label":"a"}).status_code==400

def test_untrusted_origin_rejected(logged):
    result=logged.post("/accounts",data={"csrf_token":token(logged,"/dashboard")},
                       headers={"Origin":"https://attacker.invalid"})
    assert result.status_code==403

def test_untrusted_host_rejected(client):
    assert client.get("/",headers={"Host":"attacker.invalid"}).status_code==400

def test_login_rate_limit(client):
    for _ in range(5):
        assert client.post("/",data={"csrf_token":token(client),"password":"wrong"}).status_code==200
    assert client.post("/",data={"csrf_token":token(client),"password":"wrong"}).status_code==429

def test_rate_limit_expires(store):
    for _ in range(5): store.failed_login("local",now=100)
    assert store.login_blocked("local",now=200)
    assert not store.login_blocked("local",now=1001)

def test_cookie_and_security_headers(client):
    response=client.get("/")
    cookie=response.headers.get("Set-Cookie","")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert "script-src 'self'" in response.headers["Content-Security-Policy"]
    assert "unsafe-inline" not in response.headers["Content-Security-Policy"]
    assert response.headers["X-Frame-Options"]=="DENY"

def test_stored_name_does_not_execute(logged,store):
    payload="Audit'+(globalThis.auditMarker=1)+'<script>alert(1)</script>"
    store.add_business(payload,"14","https://www.google.com/maps?cid=14")
    html=logged.get("/dashboard").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
    assert "onsubmit=" not in html and "onclick=" not in html

def test_database_has_no_google_secret_columns(store):
    with store.transaction() as c:
        columns={r[1] for r in c.execute("PRAGMA table_info(accounts)")}
    assert not columns & {"password","totp_secret","recovery_email"}

@pytest.mark.parametrize("header",["email,password","email,totp_secret","User ID / Email Address,Password"])
def test_credential_csv_rejected(logged,store,header):
    response=logged.post("/accounts/import",data={"csrf_token":token(logged,"/dashboard"),
        "csv_file":(io.BytesIO((header+"\na@example.invalid,secret\n").encode()),"accounts.csv")})
    assert response.status_code==400
    assert not store.all("accounts")

def test_csv_is_atomic(logged,store):
    content=b"email,label\na@example.invalid,Good\ninvalid,Bad\n"
    result=logged.post("/accounts/import",data={"csrf_token":token(logged,"/dashboard"),"csv_file":(io.BytesIO(content),"accounts.csv")})
    assert result.status_code==400 and not store.all("accounts")

def test_csv_import_and_duplicate(logged,store):
    content=b"email,label\nfirst@example.invalid,First\nsecond@example.invalid,Second\n"
    result=logged.post("/accounts/import",data={"csrf_token":token(logged,"/dashboard"),"csv_file":(io.BytesIO(content),"accounts.csv")})
    assert result.status_code==302 and len(store.all("accounts"))==2
    result=logged.post("/accounts",data={"csrf_token":token(logged,"/dashboard"),"email":"first@example.invalid","label":"Again"})
    assert result.status_code==409

def test_upload_limit(logged):
    result=logged.post("/accounts/import",data={"csrf_token":token(logged,"/dashboard"),
                       "csv_file":(io.BytesIO(b"x"*1100000),"accounts.csv")})
    assert result.status_code==413

def test_secret_only_goes_to_vault(logged,vault,settings):
    key="synthetic-secret-key-value"
    result=logged.post("/settings",data={"csrf_token":token(logged,"/settings"),"kind":"gemini","api_key":key})
    assert result.status_code==302
    assert vault.get("gemini-api-key")==key
    assert key not in logged.get("/settings").get_data(as_text=True)
    assert key.encode() not in settings.database.read_bytes()

def test_proxy_validation_sanitizes_error():
    with pytest.raises(ValueError) as error:
        validate_proxy("http://user:DO-NOT-LEAK@bad:wrong")
    assert "DO-NOT-LEAK" not in str(error.value)

@pytest.mark.parametrize("raw",["file:///secret","http://host","http://user:p%40ss@host:80","http://host:80/path","socks5://host:1080"])
def test_bad_proxies_rejected(raw):
    with pytest.raises(ValueError): validate_proxy(raw)

def test_valid_proxy():
    p=validate_proxy("http://user:password@proxy.example:8080")
    assert p["host"]=="proxy.example" and p["port"]==8080

def test_plaintext_keyring_backend_rejected(monkeypatch,settings):
    import keyring
    class Plain: pass
    monkeypatch.setattr(keyring,"get_keyring",lambda:Plain())
    with pytest.raises(ValueError,match="vault"): Vault(settings).set("key","value")

@pytest.mark.parametrize("value",["../outside","C:\\outside","a"*31,"Z"*32,"a"*32+"/.."])
def test_profile_paths_confined(settings,value):
    with pytest.raises(ValueError): profile_path(settings,value)

def test_profile_root_junction_rejected(settings,monkeypatch):
    monkeypatch.setattr(Path,"is_junction",lambda p:p==settings.profiles,raising=False)
    with pytest.raises(ValueError,match="directory links"):
        profile_path(settings,"a"*32)

def test_profile_deleted_and_ledger_retained(logged,store,settings,sample):
    aid,bid=sample
    saved(store,sample)
    directory=profile_path(settings,aid)
    directory.mkdir(parents=True)
    (directory/"session").write_text("dummy")
    response=logged.post("/accounts/"+aid+"/delete",data={"csrf_token":token(logged,"/dashboard")})
    assert response.status_code==302 and not directory.exists()
    assert not store.account(aid)
    assert store.review(bid) is not None

def test_busy_profile_not_deleted(logged,store,settings,sample):
    aid,bid=sample
    with profile_lock(settings,aid):
        result=logged.post("/accounts/"+aid+"/delete",data={"csrf_token":token(logged,"/dashboard")})
    assert result.status_code==400 and store.account(aid)
