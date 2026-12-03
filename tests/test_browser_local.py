"""Optional real Chrome integration tests. All navigation is to local fixtures."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import pytest
from werkzeug.serving import make_server
from bot import GoogleBrowser

pytestmark = pytest.mark.browser


@pytest.fixture
def servers():
    running=[]
    def start(handler):
        server=ThreadingHTTPServer(("127.0.0.1",0),handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        running.append((server,thread))
        return server.server_address[1]
    yield start
    for server,thread in running:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

def test_cdp_form_in_cross_origin_frame(settings,servers):
    class Frame(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            html="""<!doctype html><html><body>
            <div data-rating="2" role="radio" aria-checked="false"
                 onclick="this.setAttribute('aria-checked','true')">Two stars</div>
            <textarea aria-label="Enter review">old text</textarea>
            <button onclick="this.textContent='Done';this.setAttribute('aria-label','Done')">Post</button>
            </body></html>"""
            self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
            self.end_headers();self.wfile.write(html.encode())
    frame_port=servers(Frame)
    class Main(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            html=f"""<!doctype html><html><body>
            <button aria-label="Google Account: Test Owner (owner@example.invalid)">Account</button>
            <iframe name="goog-reviews-write-widget" width="700" height="500"
                    src="http://127.0.0.1:{frame_port}/"></iframe></body></html>"""
            self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
            self.end_headers();self.wfile.write(html.encode())
    port=servers(Main)
    browser=GoogleBrowser(settings,{"id":"a"*32,"email":"owner@example.invalid"},headless=True)
    try:
        browser.sb.get(f"http://127.0.0.1:{port}/")
        assert browser.identity_matches()
        browser.account["email"]="different@example.invalid"
        assert not browser.identity_matches()
        browser.account["email"]="owner@example.invalid"
        browser.fill_form({"stars":2,"text":"A local test only. Café service.\nSecond line."})
        browser.submit()
        assert browser.confirmed(timeout=5)
    finally:
        browser.close()

def test_dashboard_in_chrome(app,settings,sample):
    server=make_server("127.0.0.1",0,app,threaded=True)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    browser=None
    try:
        browser=GoogleBrowser(settings,{"id":"c"*32,"email":"owner@example.invalid"},headless=True)
        browser.sb.get(f"http://127.0.0.1:{server.server_port}/")
        browser.sb.type('input[name="password"]',"test-password-with-length")
        browser.sb.click('button[type="submit"]')
        assert browser.sb.is_text_visible("Example business")
        browser.sb.click('a[href="/business/'+str(sample[1])+'"]')
        assert browser.sb.is_text_visible("Example business")
        build=Path(__file__).resolve().parents[1]/".build"
        build.mkdir(exist_ok=True)
        browser.sb.save_screenshot(str(build/"review-editor.png"))
    finally:
        if browser: browser.close()
        server.shutdown();server.server_close();thread.join(timeout=3)
