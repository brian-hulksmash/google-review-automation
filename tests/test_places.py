import pytest
from places import extract_cid, resolve_listing, validate_url

@pytest.mark.parametrize("url",[
    "https://www.google.com/maps?cid=123456",
    "https://www.google.com/maps?ludocid=000123456",
    "https://www.google.com/maps/place/Example/data=!4m1!1s0x123:0x1e240",
])
def test_aliases_normalize(url):
    assert resolve_listing(url)==("123456","https://www.google.com/maps?cid=123456&hl=en")

@pytest.mark.parametrize("url",[
    "http://www.google.com/maps?cid=1","https://127.0.0.1/maps?cid=1",
    "https://www.google.com.attacker.invalid/maps?cid=1",
    "https://www.google.com@attacker.invalid/maps?cid=1",
    "file:///etc/passwd","https://www.google.com:5000/maps?cid=1",
    "https://www.google.com/search?q=test","https://goo.gl/not-maps",
])
def test_untrusted_destinations_rejected(url):
    with pytest.raises(ValueError): validate_url(url)

def test_no_ambiguous_business_identity():
    assert extract_cid("https://www.google.com/maps/place/Example") is None
    assert extract_cid("https://www.google.com/maps?cid=0") is None

class Redirect:
    is_redirect=True
    headers={"Location":"https://127.0.0.1/private"}
    def __enter__(self): return self
    def __exit__(self,*args): pass

class Client:
    def get(self,*args,**kwargs): return Redirect()

def test_redirect_ssrf_rejected():
    with pytest.raises(ValueError):
        resolve_listing("https://maps.app.goo.gl/example",client=Client())
