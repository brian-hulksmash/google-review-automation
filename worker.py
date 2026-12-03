"""Single worker with a durable boundary before any Post click, pacing and proxy gating."""
import argparse
import logging
import threading
import time
from filelock import FileLock, Timeout

from bot import GoogleBrowser, NeedsAction
from db import Store
from geo import country_for
from profiles import profile_lock
from settings import load

log=logging.getLogger("review_manager")

def process_review(store, settings, job, browser_factory=GoogleBrowser, cancelled=lambda:False):
    browser=None
    lock=profile_lock(settings,job["account_id"])
    state="preparing"
    try:
        lock.acquire()
        if not store.account(job["account_id"]):
            raise NeedsAction("The selected account was removed.")
        if cancelled(): raise NeedsAction("Stopped before submission.")
        if job.get("proxy_name"):
            country=country_for(settings,job)
            if country is None:
                raise NeedsAction("The proxy exit country could not be verified. Check the proxy connection, then inspect the draft.")
            if country != settings.proxy_country:
                raise NeedsAction("The proxy exit IP is outside the %s (%s). Submission skipped and flagged."%(settings.proxy_country,country))
        browser=browser_factory(settings,job)
        browser.cancelled=cancelled
        browser.prepare(job)
        if cancelled(): raise NeedsAction("Stopped before submission.")
        store.transition(job["id"],{"preparing"},"submitting")
        state="submitting"
        browser.submit()
        if not browser.confirmed():
            raise NeedsAction("Google did not return a clear submission confirmation.")
        store.transition(job["id"],{"submitting"},"submitted",
                         "Google displayed a submission confirmation. Public visibility is not independently verified.")
        state="submitted"
        store.record_submission(job.get("proxy_name",""),
                                settings.min_delay_minutes,settings.max_delay_minutes)
    except Exception as exc:
        if state=="submitting":
            store.transition(job["id"],{"submitting"},"uncertain",
                             "Submission may have occurred. Check your Google contributions; there will be no automatic retry.")
        elif state=="preparing":
            if (not isinstance(exc,NeedsAction) and job["attempts"]<=settings.max_attempts):
                store.transition(job["id"],{"preparing"},"queued",
                                 "Attempt %d failed before Post was clicked; retrying automatically."%job["attempts"])
            else:
                message=str(exc) if isinstance(exc,NeedsAction) else "Preparation failed before Post was clicked. Check the account, browser and proxy, then inspect the draft."
                store.transition(job["id"],{"preparing"},"needs_action",message)
        log.warning("Review %s requires attention (%s).",job["id"],type(exc).__name__)
    finally:
        if browser is not None:
            try: browser.close()
            except Exception: pass
        if lock.is_locked: lock.release()

def process_connection(store,settings,account,browser_factory=GoogleBrowser,cancelled=lambda:False):
    browser=None
    connected=False
    lock=profile_lock(settings,account["id"])
    try:
        lock.acquire()
        if not store.account(account["id"]): return
        browser=browser_factory(settings,account)
        browser.cancelled=cancelled
        connected=browser.connect()
    except Exception as exc:
        log.warning("Account connection requires attention (%s).",type(exc).__name__)
    finally:
        if browser is not None:
            try: browser.close()
            except Exception: pass
        try:
            store.connection_done(account["connection_id"],account["id"],connected)
        finally:
            if lock.is_locked: lock.release()

def _seconds_until_window(settings,now=None):
    start=settings.post_window_start_hour*3600
    end=settings.post_window_end_hour*3600
    t=time.localtime(now)
    current=t.tm_hour*3600+t.tm_min*60+t.tm_sec
    if start<=current<end: return 0
    if current<start: return start-current
    return 86400-current+start

def run(settings,once=False,stop_file=None):
    store=Store(settings.database)
    store.initialize()
    try:
        with FileLock(str(settings.data_dir/"worker.lock"),timeout=0):
            store.recover()
            stop=threading.Event()
            def heartbeat():
                while not stop.is_set():
                    try: store.heartbeat()
                    except Exception: pass
                    stop.wait(5)
            thread=threading.Thread(target=heartbeat,daemon=True)
            thread.start()
            try:
                cancelled=lambda: bool(stop_file and stop_file.exists())
                while not cancelled():
                    wait=_seconds_until_window(settings)
                    if wait>0 and not once:
                        log.warning("Outside posting window (%02d:00-%02d:00 local); sleeping.",
                                    settings.post_window_start_hour,settings.post_window_end_hour)
                        deadline=time.monotonic()+wait
                        while time.monotonic()<deadline and not cancelled():
                            time.sleep(min(60,max(1,deadline-time.monotonic())))
                        continue
                    account=store.claim_connection()
                    if account:
                        process_connection(store,settings,account,cancelled=cancelled)
                    else:
                        job=store.claim(proxy_cap=settings.max_reviews_per_proxy_per_day,
                                        account_cap=settings.max_reviews_per_account_per_day)
                        if job:
                            process_review(store,settings,job,cancelled=cancelled)
                            time.sleep(settings.retry_backoff_seconds)
                    if once: break
                    time.sleep(2)
            finally:
                stop.set()
                thread.join(timeout=6)
    except Timeout:
        raise ValueError("Another worker is already running.") from None

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--data-dir")
    parser.add_argument("--once",action="store_true")
    parser.add_argument("--stop-file")
    args=parser.parse_args()
    logging.basicConfig(level=logging.WARNING,format="%(levelname)s %(message)s")
    from pathlib import Path
    try: run(load(args.data_dir),once=args.once,stop_file=Path(args.stop_file) if args.stop_file else None)
    except (ValueError,KeyboardInterrupt) as exc:
        if isinstance(exc,ValueError): print(str(exc))
