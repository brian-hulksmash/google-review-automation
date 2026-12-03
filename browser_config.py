"""Keep CDP automation while retaining TLS checks and private proxy files."""
import asyncio
import json
import shutil
from contextlib import contextmanager, suppress
from pathlib import Path
from seleniumbase.undetected.cdp_driver.config import Config

class SecureConfig(Config):
    def __call__(self):
        unsafe={
            "--ignore-certificate-errors","--ignore-ssl-errors=yes",
            "--disable-web-security","--disable-site-isolation-trials",
            "--safebrowsing-disable-download-protection",
            "--disable-client-side-phishing-detection",
            "--password-store=basic","--use-mock-keychain",
            "--enable-unsafe-extension-debugging",
        }
        keep_security={"IsolateOrigins","site-per-process","InsecureDownloadWarnings",
                       "ComponentUpdater","WebAuthentication","PasskeyAuth"}
        result=[]
        for arg in super().__call__():
            if arg in unsafe or arg.startswith("--simulate-outdated-no-au="): continue
            if arg.startswith("--disable-features="):
                features=[f for f in arg.split("=",1)[1].split(",") if f not in keep_security]
                arg="--disable-features="+",".join(features)
            result.append(arg)
        return result

class ProxyFiles:
    def __init__(self, profile):
        self.profile=Path(profile).resolve()
        self.path=self.profile/"_proxy_auth"
    def clean(self):
        path=self.path
        if path.is_symlink() or (hasattr(path,"is_junction") and path.is_junction()):
            raise ValueError("Proxy helper links are not supported.")
        if path.resolve().parent!=self.profile:
            raise ValueError("Invalid proxy helper path.")
        if path.exists(): shutil.rmtree(path)
    def create(self, proxy):
        self.clean()
        self.path.mkdir()
        manifest={"manifest_version":3,"name":"Personal Review Proxy Authentication",
                  "version":"1.0.0","permissions":["webRequest","webRequestAuthProvider"],
                  "host_permissions":["<all_urls>"],
                  "background":{"service_worker":"background.js"}}
        # JSON serialization prevents credentials from becoming JavaScript.
        values=json.dumps({"host":proxy["host"],"port":proxy["port"],
                           "username":proxy["username"],"password":proxy["password"]})
        script="const endpoint="+values+";\n"+"""
chrome.webRequest.onAuthRequired.addListener((details, callback) => {
  if (details.isProxy && details.challenger.host === endpoint.host &&
      details.challenger.port === endpoint.port) {
    callback({authCredentials:{username:endpoint.username,password:endpoint.password}});
  } else {
    callback({});
  }
}, {urls:["<all_urls>"]}, ["asyncBlocking"]);
"""
        (self.path/"manifest.json").write_text(json.dumps(manifest),encoding="utf-8")
        (self.path/"background.js").write_text(script,encoding="utf-8")
        return str(self.path)

@contextmanager
def bounded_startup(profile, timeout=45):
    """A worker owns one browser; restore the library hook after construction."""
    from seleniumbase.undetected.cdp_driver import cdp_util
    from seleniumbase.undetected.cdp_driver.browser import get_registered_instances
    original=cdp_util.start_sync
    def start(*args,**kwargs):
        loop=kwargs.pop("loop",None) or asyncio.new_event_loop()
        return loop.run_until_complete(asyncio.wait_for(cdp_util.start(*args,**kwargs),timeout))
    cdp_util.start_sync=start
    try:
        yield
    except BaseException:
        for browser in list(get_registered_instances()):
            if Path(browser.config.user_data_dir).resolve()==Path(profile).resolve():
                with suppress(Exception): browser.stop()
        raise
    finally:
        cdp_util.start_sync=original
