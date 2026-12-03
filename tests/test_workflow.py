from concurrent.futures import ThreadPoolExecutor
import pytest
from filelock import Timeout
from conftest import token, saved, queued
from profiles import profile_lock
from worker import process_review
from bot import NeedsAction

def test_queue_needs_attestation(logged,store,sample):
    r=saved(store,sample)
    response=logged.post(f"/business/{sample[1]}/reviews/{r['id']}/queue",
                         data={"csrf_token":token(logged),"version":r["version"]})
    assert response.status_code==400 and store.review(sample[1])["state"]=="draft"

def test_queue_needs_connected_account(store,sample):
    r=saved(store,sample)
    with store.transaction(True) as c: c.execute("UPDATE accounts SET connection_state='new'")
    with pytest.raises(ValueError,match="Connect"): store.queue(r["id"],r["version"])

def test_duplicate_business_id_rejected(store,sample):
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        store.add_business("Same business","123456","https://www.google.com/maps?cid=123456")

def test_rating_survives_retry(store,sample):
    job=queued(store,sample,stars=2)
    store.transition(job["id"],{"preparing"},"needs_action")
    store.transition(job["id"],{"needs_action"},"draft")
    assert store.review(sample[1])["stars"]==2
    assert store.review(sample[1])["text"]=="Saved test review"

def test_only_one_claim_across_threads(store,sample):
    r=saved(store,sample)
    store.queue(r["id"],r["version"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:store.claim(),range(2)))
    assert sum(r is not None for r in results)==1

def test_stale_editor_cannot_overwrite(store,sample):
    r=saved(store,sample)
    store.save_review(r["id"],sample[1],sample[0],3,"notes","Updated",r["version"])
    with pytest.raises(ValueError,match="another window"):
        store.save_review(r["id"],sample[1],sample[0],5,"notes","Stale",r["version"])
    assert store.review(sample[1])["stars"]==3

def test_recovery_is_conservative(store,sample):
    job=queued(store,sample)
    store.transition(job["id"],{"preparing"},"submitting")
    store.recover()
    assert store.review(sample[1])["state"]=="uncertain"
    assert store.claim() is None
    assert store.review(sample[1])["stars"]==2

def test_preparing_recovery_does_not_autoretry(store,sample):
    queued(store,sample)
    store.recover()
    assert store.review(sample[1])["state"]=="needs_action"
    assert store.claim() is None

def test_multiple_accounts_can_review_one_business(store,sample):
    aid,bid=sample
    other=store.add_account("second@example.invalid","Second")
    with store.transaction(True) as c:
        c.execute("UPDATE accounts SET connection_state='connected' WHERE id=?",(other,))
    rid1=saved(store,sample)["id"]
    rid2=store.save_review(0,bid,other,5,"A different firsthand experience.","Second account review",-1)
    assert rid1!=rid2
    store.transition(rid1,{"draft"},"submitted")
    r=store.review_by_id(rid2)
    store.queue(rid2,r["version"])
    claimed=store.claim()
    assert claimed is not None and claimed["id"]==rid2
    with pytest.raises(ValueError,match="already submitted"):
        r=store.review_by_id(rid1)
        store.queue(rid1,1)

class FakeBrowser:
    created=[]
    def __init__(self,settings,job):
        self.settings,self.job=settings,job
        self.closed=False
        self.clicked=False
        self.created.append(self)
    def prepare(self,job): pass
    def submit(self): self.clicked=True
    def confirmed(self): return True
    def close(self): self.closed=True

def test_success_stays_submitted(store,settings,sample):
    job=queued(store,sample)
    process_review(store,settings,job,FakeBrowser)
    r=store.review(sample[1])
    assert r["state"]=="submitted"
    assert FakeBrowser.created[-1].clicked and FakeBrowser.created[-1].closed
    with pytest.raises(ValueError): store.queue(r["id"],r["version"])
    with pytest.raises(ValueError): store.save_review(r["id"],sample[1],sample[0],5,"notes","again",r["version"])

def test_startup_failure_is_sanitized(store,settings,sample):
    job=queued(store,sample)
    def broken(*args): raise RuntimeError("sensitive-proxy-password")
    process_review(store,settings,job,broken)
    r=store.review(sample[1])
    # First unexpected pre-click failure is requeued for an automatic retry, not flagged.
    assert r["state"]=="queued"
    assert "sensitive-proxy-password" not in r["message"]

def test_prepare_failure_never_clicks(store,settings,sample):
    class Failed(FakeBrowser):
        def prepare(self,job): raise NeedsAction("Sign in again.")
    process_review(store,settings,queued(store,sample),Failed)
    assert store.review(sample[1])["state"]=="needs_action"
    assert not Failed.created[-1].clicked and Failed.created[-1].closed

@pytest.mark.parametrize("failure",["click","confirmation"])
def test_ambiguous_post_not_retried(store,settings,sample,failure):
    class Failed(FakeBrowser):
        def submit(self):
            self.clicked=True
            if failure=="click": raise RuntimeError("lost connection")
        def confirmed(self): return False
    process_review(store,settings,queued(store,sample),Failed)
    assert store.review(sample[1])["state"]=="uncertain"
    assert store.claim() is None

def test_profile_lock_held_until_browser_closed(store,settings,sample):
    class Checked(FakeBrowser):
        def close(self):
            with pytest.raises(Timeout):
                with profile_lock(self.settings,self.job["account_id"]): pass
            self.closed=True
    process_review(store,settings,queued(store,sample),Checked)
    assert Checked.created[-1].closed

def test_shutdown_before_click_stops(store,settings,sample):
    process_review(store,settings,queued(store,sample),FakeBrowser,cancelled=lambda:True)
    assert store.review(sample[1])["state"]=="needs_action"

def test_uncertain_resolution_requires_check(logged,store,sample):
    job=queued(store,sample)
    store.transition(job["id"],{"preparing"},"submitting")
    store.recover()
    url=f"/business/{sample[1]}/reviews/{job['id']}/action"
    data={"csrf_token":token(logged,"/dashboard"),"action":"confirmed_not_submitted"}
    assert logged.post(url,data=data).status_code==400
    data["checked_google"]="yes"
    assert logged.post(url,data=data).status_code==302
    r=store.review(sample[1])
    assert r["state"]=="draft" and r["stars"]==2

def test_queue_cancel_preserves_draft(logged,store,sample):
    r=saved(store,sample)
    store.queue(r["id"],r["version"])
    response=logged.post(f"/business/{sample[1]}/reviews/{r['id']}/action",
                        data={"csrf_token":token(logged,"/dashboard"),"action":"cancel"})
    assert response.status_code==302
    assert store.review(sample[1])["state"]=="draft"
    assert store.review(sample[1])["stars"]==2
