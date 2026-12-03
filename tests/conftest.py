import re
import socket
import sys
from pathlib import Path
import pytest
from werkzeug.security import generate_password_hash

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import create_app
from settings import Settings

class MemoryVault:
    def __init__(self): self.values={}
    def get(self,name): return self.values.get(name)
    def set(self,name,value): self.values[name]=value

@pytest.fixture(autouse=True)
def no_network(monkeypatch,request):
    if request.node.get_closest_marker("browser"): return
    def blocked(*a,**kw): raise AssertionError("Network not allowed in unit tests")
    monkeypatch.setattr(socket.socket,"connect",blocked)

@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path,generate_password_hash("test-password-with-length"),
                    "a"*48,"b"*32)

@pytest.fixture
def vault(): return MemoryVault()

@pytest.fixture
def app(settings,vault):
    app=create_app(settings,vault)
    app.config["TESTING"]=True
    return app

@pytest.fixture
def client(app):
    client=app.test_client()
    return client

def token(client,path="/"):
    html=client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"',html)[1]

@pytest.fixture
def logged(client):
    client.post("/",data={"csrf_token":token(client),"password":"test-password-with-length"})
    return client

@pytest.fixture
def store(app): return app.extensions["store"]

@pytest.fixture
def sample(store):
    aid=store.add_account("owner@example.invalid","Personal")
    with store.transaction(True) as c:
        c.execute("UPDATE accounts SET connection_state='connected' WHERE id=?",(aid,))
    bid=store.add_business("Example business","123456","https://www.google.com/maps?cid=123456&hl=en")
    return aid,bid

def saved(store,sample,stars=2):
    aid,bid=sample
    rid=store.save_review(0,bid,aid,stars,"A real synthetic test experience.","Saved test review",-1)
    return store.review_by_id(rid)

def queued(store,sample,stars=2):
    r=saved(store,sample,stars)
    store.queue(r["id"],r["version"])
    return store.claim()
