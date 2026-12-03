"""SeleniumBase Pure CDP browser adapter with persistent account profiles."""
import random
import re
import time
from contextlib import suppress
from urllib.parse import urlencode

from places import extract_cid
from profiles import profile_path
from vault import Vault, proxy_for_account, validate_proxy

IFRAME = "iframe[name='goog-reviews-write-widget']"
ACCOUNT_LABELS = """Array.from(document.querySelectorAll('[aria-label]'))
.map(e=>e.getAttribute('aria-label')).filter(v=>v && v.startsWith('Google Account:')).join('\\n')"""

class NeedsAction(Exception):
    """Safe message suitable for display; never include credentials."""

class GoogleBrowser:
    def __init__(self, settings, account, headless=False):
        self.sb = None
        self.post_button = None
        self.proxy_files = None
        self.cancelled = lambda: False
        self.settings = settings
        self.account = account
        path = profile_path(settings, account.get("account_id") or account["id"])
        path.mkdir(parents=True,exist_ok=True)
        proxy = proxy_for_account(Vault(settings), account.get("proxy_name",""))
        try:
            from seleniumbase import sb_cdp
            from browser_config import SecureConfig, ProxyFiles, bounded_startup
            self.proxy_files=ProxyFiles(path)
            self.proxy_files.clean()
            endpoint=None
            extension=None
            if proxy:
                parsed=validate_proxy(proxy)
                endpoint=parsed['scheme']+'://'+parsed['host']+':'+str(parsed['port'])
                if parsed['username']: extension=self.proxy_files.create(parsed)
            config=SecureConfig(user_data_dir=str(path),headless=headless,lang='en-US',
                                host='127.0.0.1',proxy=endpoint,extension_dir=extension,
                                browser_args=['--disable-sync','--no-first-run','--no-default-browser-check'])
            # Preserve upstream's SeleniumBase Pure CDP automation.
            # Keep the installed browser's real UA, avoiding obsolete spoofed versions.
            with bounded_startup(path):
                self.sb = sb_cdp.Chrome('about:blank',config=config,lang='en-US')
        except Exception:
            self.close()
            raise NeedsAction("Chrome could not start. Check Chrome installation, the profile and any configured proxy.") from None

    def close(self):
        if self.sb is not None:
            with suppress(Exception):
                self.sb.driver.stop()
            self.sb = None
        if self.proxy_files is not None:
            self.proxy_files.clean()
            self.proxy_files = None

    def _nap(self, low, high):
        """Randomized pause so automated timing is never perfectly repeatable."""
        time.sleep(random.uniform(low, high))

    def identity_matches(self):
        try:
            labels = self.sb.evaluate(ACCOUNT_LABELS) or ""
            emails = re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}",labels)
            return len(set(e.lower() for e in emails))==1 and emails[0].lower()==self.account["email"].lower()
        except Exception:
            return False

    def connect(self, timeout=300):
        self.sb.get("https://www.google.com/?hl=en")
        self._nap(1.5, 2.5)
        if self.identity_matches(): return True
        self.sb.get("https://accounts.google.com/ServiceLogin?" + urlencode({"continue":"https://www.google.com/?hl=en","hl":"en"}))
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if self.cancelled(): return False
            if self.identity_matches(): return True
            self._nap(1.5, 2.5)
        return False

    def _nested(self, selector, timeout=25):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if self.cancelled(): raise NeedsAction("Stopped before submission completed.")
            try:
                item=self.sb.get_nested_element(IFRAME,selector)
                if item is not None: return item
            except Exception:
                pass
            self._nap(.3, .8)
        raise NeedsAction("Google's review editor was not available. Open Maps to check sign-in or any verification prompt.")

    def prepare(self, job):
        self.sb.get(job["url"])
        deadline=time.monotonic()+20
        while time.monotonic()<deadline and not self.identity_matches():
            if self.cancelled(): raise NeedsAction("Stopped before submission.")
            time.sleep(1)
        if not self.identity_matches():
            raise NeedsAction("The active Google account could not be verified. Use Connect for the selected account.")
        actual=extract_cid(self.sb.get_current_url())
        if actual != job["cid"]:
            raise NeedsAction("The Maps listing identity did not match. Check the saved listing.")
        try:
            self.sb.click('button[aria-label*="Reviews"]',timeout=20)
            self._nap(.8, 1.6)
            if self.sb.is_text_visible("Edit your review"):
                raise NeedsAction("This Google account already has a review here. Check your existing review in Maps.")
            self.sb.click('button[aria-label="Write a review"]',timeout=20)
        except NeedsAction:
            raise
        except Exception:
            raise NeedsAction("Could not open a new review. Check for an existing review, verification prompt, or changed Google page.") from None
        self.fill_form(job)
        # Recheck selected identity immediately before the durable submission boundary.
        if not self.identity_matches():
            raise NeedsAction("Google account identity changed before submission.")

    def fill_form(self, job):
        area=self._nested('textarea[aria-label="Enter review"]')
        star_selector="div[data-rating='" + str(job["stars"]) + "'][role='radio']"
        self._nested(star_selector).mouse_click()
        self._nap(.2, .5)
        if self._nested(star_selector).get_attribute("aria-checked")!="true":
            raise NeedsAction("The selected star rating could not be verified.")
        area.clear_input()
        # Human-like typing: per-character delays with longer pauses at punctuation.
        for ch in job["text"]:
            area.type(ch)
            time.sleep(random.uniform(.2, .55) if ch in ".!?\n" else random.uniform(.03, .15))
        self._nap(.2, .5)
        attrs=self._nested('textarea[aria-label="Enter review"]').get_js_attributes()
        if not isinstance(attrs,dict) or attrs.get("value")!=job["text"]:
            raise NeedsAction("The review text did not match the saved draft.")
        frame=self.sb.find_element(IFRAME,timeout=20)
        matches=[b for b in frame.query_selector_all("button") if b.text_all.strip()=="Post"]
        if len(matches)!=1:
            raise NeedsAction("A unique Post button was not found.")
        self.post_button=matches[0]

    def submit(self):
        if self.post_button is None:
            raise NeedsAction("The review was not prepared.")
        self.post_button.mouse_click()

    def confirmed(self, timeout=25):
        try:
            self._nested('button[aria-label="Done"]',timeout=timeout)
            return True
        except NeedsAction:
            return False
