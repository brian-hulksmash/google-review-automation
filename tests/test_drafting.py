from types import SimpleNamespace
import pytest
from conftest import token
from drafting import generate_draft, too_similar

def test_ai_needs_firsthand_notes(settings,vault):
    with pytest.raises(ValueError,match="experience"):
        generate_draft(settings,vault,"Example","great",5)

def test_ai_needs_configured_key(settings,vault):
    with pytest.raises(ValueError,match="API key"):
        generate_draft(settings,vault,"Example","I bought a part and it arrived promptly.",4)

def test_ai_uses_selected_model_notes_and_rating(settings,vault,monkeypatch):
    from google import genai
    captured={}
    class Client:
        def __init__(self,**kw): captured.update(kw);self.models=self
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def generate_content(self,**kw): captured.update(kw);return SimpleNamespace(text="My edited experience.")
    monkeypatch.setattr(genai,"Client",Client)
    vault.set("gemini-api-key","synthetic-test-secret")
    result=generate_draft(settings,vault,"Example","I bought a part and it arrived promptly.",2)
    assert result=="My edited experience."
    assert captured["model"]==settings.model
    assert "Rating I chose: 2/5" in captured["contents"]
    assert "I bought a part" in captured["contents"]
    assert captured["http_options"].timeout==45000

def test_ai_failure_keeps_saved_draft_without_leaking_secret(logged,store,sample,monkeypatch):
    import app as web
    def fail(*a):
        raise ValueError("Draft generation failed. Check the API key, available model and quota in Google AI Studio.")
    monkeypatch.setattr(web,"generate_draft",fail)
    response=logged.post(f"/business/{sample[1]}/reviews/0/save",data={
        "csrf_token":token(logged,f"/business/{sample[1]}"),"account_id":sample[0],
        "stars":"3","notes":"My own test notes about a service.","text":"Original text",
        "version":"-1","action":"generate"})
    assert response.status_code==400
    record=store.review(sample[1])
    assert record["text"]=="Original text" and record["stars"]==3 and record["state"]=="draft"

def test_api_exception_is_sanitized(settings,vault,monkeypatch):
    from google import genai
    def fail(**kw): raise RuntimeError("synthetic-secret-must-not-leak")
    monkeypatch.setattr(genai,"Client",fail)
    vault.set("gemini-api-key","synthetic-secret-must-not-leak")
    with pytest.raises(ValueError) as result:
        generate_draft(settings,vault,"Example","My own account of the service.",4)
    assert "synthetic-secret" not in str(result.value)

def test_too_similar_rejects_matching_text():
    assert too_similar("Great service and fast shipping.",["Great service and fast shipping!"])
    assert too_similar("Great service and fast shipping.",["Totally different words about another visit."]) is False
    assert too_similar("",["Some existing text."]) is False
