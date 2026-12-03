import csv
import io
import re
import sqlite3
from datetime import timedelta
from functools import wraps
from urllib.parse import urlsplit

from filelock import Timeout
from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import check_password_hash

from db import Store
from drafting import generate_draft, too_similar
from places import resolve_listing
from profiles import profile_lock, remove_profile
from settings import load
from vault import Vault, validate_proxy

def valid_account(email, label, proxy_name):
    email, label, proxy_name = email.strip().lower(), label.strip(), proxy_name.strip()
    if not re.fullmatch(r"[a-z0-9._%+-]{1,64}@[a-z0-9.-]{1,190}\.[a-z]{2,24}", email):
        raise ValueError("Enter a valid Google account email.")
    if not label or len(label)>100:
        raise ValueError("Use an account label of 1 to 100 characters.")
    if proxy_name and not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", proxy_name):
        raise ValueError("Proxy names use letters, numbers, underscores or hyphens.")
    return email, label, proxy_name

def create_app(settings=None, vault=None):
    settings = settings or load()
    store = Store(settings.database)
    store.initialize()
    vault = vault or Vault(settings)
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=settings.secret_key,
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=False, PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=1024*1024, MAX_FORM_MEMORY_SIZE=64*1024,
        TRUSTED_HOSTS=["localhost","127.0.0.1"], WTF_CSRF_TIME_LIMIT=8*60*60,
    )
    CSRFProtect(app)
    app.extensions["store"] = store
    app.extensions["manager_settings"] = settings

    def require_login(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if not session.get("logged_in"):
                return redirect(url_for("login"))
            return fn(*args, **kwargs)
        return wrapped

    @app.before_request
    def origin_check():
        if request.method in {"POST","PUT","PATCH","DELETE"}:
            origin = request.headers.get("Origin")
            if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
                abort(403)
            if request.headers.get("Sec-Fetch-Site") == "cross-site":
                abort(403)

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(ValueError)
    def bad_value(error):
        return render_template("error.html", message=str(error)), 400

    @app.errorhandler(sqlite3.IntegrityError)
    def duplicate(error):
        return render_template("error.html", message="That account, business, or active request already exists. Refresh the page."), 409

    @app.errorhandler(500)
    def internal_error(error):
        return render_template("error.html", message="The operation failed. No automatic publication retry was made."), 500

    @app.route("/", methods=["GET","POST"])
    def login():
        if session.get("logged_in"):
            return redirect(url_for("dashboard"))
        error = ""
        if request.method=="POST":
            address = request.remote_addr or "local"
            if store.login_blocked(address):
                return render_template("login.html", error="Too many attempts. Try again in 15 minutes."), 429
            if check_password_hash(settings.password_hash, request.form.get("password","")):
                store.clear_login(address)
                session.clear()
                session["logged_in"] = True
                session.permanent = True
                return redirect(url_for("dashboard"))
            store.failed_login(address)
            error = "Incorrect password."
        return render_template("login.html", error=error)

    @app.post("/logout")
    @require_login
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/dashboard")
    @require_login
    def dashboard():
        grouped = {}
        for r in store.all("reviews"):
            grouped.setdefault(r["business_id"], []).append(r)
        return render_template("dashboard.html", accounts=store.all("accounts"),
            businesses=store.all("businesses"), reviews=grouped,
            connections=store.all("connections"), worker_online=store.health())

    @app.get("/status")
    @require_login
    def status():
        return jsonify(worker_online=store.health(),
                       reviews=[{"id":r["id"],"state":r["state"],"version":r["version"]} for r in store.all("reviews")],
                       accounts=[{"id":a["id"],"state":a["connection_state"]} for a in store.all("accounts")])

    @app.post("/accounts")
    @require_login
    def add_account():
        values = valid_account(request.form.get("email",""),request.form.get("label",""),request.form.get("proxy_name",""))
        if values[2] and not vault.get("proxy:"+values[2]):
            raise ValueError("Add this proxy in Settings first.")
        store.add_account(*values)
        return redirect(url_for("dashboard"))

    @app.post("/accounts/import")
    @require_login
    def import_accounts():
        upload = request.files.get("csv_file")
        if not upload: raise ValueError("Choose an accounts CSV.")
        try:
            reader = csv.DictReader(io.StringIO(upload.read().decode("utf-8-sig")))
            fields = reader.fieldnames or []
            if not set(fields) <= {"email","label","proxy_name"} or "email" not in fields:
                raise ValueError("CSV columns: email,label,proxy_name. Password and authenticator columns are not accepted.")
            values=[]
            for row in reader:
                if len(values)>=100: raise ValueError("Import at most 100 accounts at once.")
                if None in row: raise ValueError("Invalid CSV row.")
                value=valid_account(row.get("email") or "",row.get("label") or row.get("email") or "",row.get("proxy_name") or "")
                if value[2] and not vault.get("proxy:"+value[2]):
                    raise ValueError("Configure the named proxies in Settings before importing.")
                values.append(value)
        except UnicodeDecodeError:
            raise ValueError("Use a UTF-8 CSV.") from None
        import uuid
        with store.transaction(True) as c:
            for email,label,proxy in values:
                c.execute("INSERT INTO accounts(id,email,label,proxy_name) VALUES(?,?,?,?)",(uuid.uuid4().hex,email,label,proxy))
        flash("Imported " + str(len(values)) + " accounts.")
        return redirect(url_for("dashboard"))

    @app.post("/accounts/<account_id>/connect")
    @require_login
    def connect_account(account_id):
        if not store.account(account_id): abort(404)
        store.connect(account_id)
        flash("Sign in directly in the Chrome window when it opens. The app does not collect your Google password.")
        return redirect(url_for("dashboard"))

    @app.post("/accounts/<account_id>/delete")
    @require_login
    def delete_account(account_id):
        if not store.account(account_id,active=False): abort(404)
        try:
            with profile_lock(settings,account_id):
                store.delete_account(account_id)
                remove_profile(settings,account_id)
        except Timeout:
            raise ValueError("This account's browser is in use. Close it or wait for the current job.") from None
        except OSError:
            raise ValueError("Account disabled, but profile cleanup failed. Close its Chrome windows, then choose Remove again.") from None
        flash("Account disabled and its local browser profile removed. Review history is retained.")
        return redirect(url_for("dashboard"))

    @app.post("/businesses")
    @require_login
    def add_business():
        name=request.form.get("name","").strip()
        if not name or len(name)>200: raise ValueError("Enter a business name of 1 to 200 characters.")
        try:
            cid,url=resolve_listing(request.form.get("url",""))
        except ValueError: raise
        except Exception:
            raise ValueError("Could not resolve that Maps link. Open it and copy the full listing URL.") from None
        bid=store.add_business(name,cid,url)
        return redirect(url_for("business",business_id=bid))

    @app.get("/business/<int:business_id>")
    @require_login
    def business(business_id):
        biz=store.business(business_id)
        if not biz: abort(404)
        return render_template("business.html",business=biz,
                               reviews=store.reviews_for_business(business_id),
                               accounts=[a for a in store.all("accounts") if a["active"]])

    @app.post("/business/<int:business_id>/reviews/<int:review_id>/save")
    @require_login
    def save_review(business_id,review_id):
        biz=store.business(business_id)
        if not biz: abort(404)
        try:
            stars=int(request.form.get("stars",""))
            version=int(request.form.get("version","-1"))
        except ValueError: raise ValueError("Select a rating and refresh the draft.") from None
        notes=request.form.get("notes","").strip()
        text=request.form.get("text","").strip()
        if not 1<=stars<=5 or len(notes)>8000 or len(text)>4000:
            raise ValueError("Rating must be 1 to 5; notes at most 8,000 and review at most 4,000 characters.")
        # Save first to validate the state/version before spending an API call.
        rid=store.save_review(review_id,business_id,request.form.get("account_id",""),stars,notes,text,version)
        if text and review_id:
            others=[r["text"] for r in store.reviews_for_business(business_id)
                    if r["id"]!=rid and r["text"].strip()]
            if too_similar(text,others):
                raise ValueError("This review text is too similar to another saved review for this business. Vary the wording.")
        if request.form.get("action")=="generate":
            current=store.review_by_id(rid)
            text=generate_draft(settings,vault,biz["name"],notes,stars)
            store.save_review(rid,business_id,current["account_id"],stars,notes,text,current["version"])
        return redirect(url_for("business",business_id=business_id))

    @app.post("/business/<int:business_id>/reviews/<int:review_id>/queue")
    @require_login
    def queue_review(business_id,review_id):
        if request.form.get("firsthand")!="yes":
            raise ValueError("Confirm that this is your own experience and this account has not already reviewed this business.")
        store.queue(review_id,int(request.form.get("version","-2")))
        flash("Queued for automatic submission.")
        return redirect(url_for("business",business_id=business_id))

    @app.post("/business/<int:business_id>/reviews/<int:review_id>/action")
    @require_login
    def review_action(business_id,review_id):
        r=store.review_by_id(review_id)
        if not r or r["business_id"]!=business_id: abort(404)
        action=request.form.get("action")
        if action=="cancel":
            store.transition(r["id"],{"queued"},"draft","Queue cancelled.")
        elif action=="reset":
            store.transition(r["id"],{"needs_action","cancelled"},"draft","")
        elif action in {"confirmed_submitted","confirmed_not_submitted"}:
            if request.form.get("checked_google")!="yes":
                raise ValueError("Check your Google contributions before resolving an uncertain submission.")
            store.transition(r["id"],{"uncertain"},"submitted" if action=="confirmed_submitted" else "draft",
                             "Outcome manually verified by the account owner.")
        else: raise ValueError("Invalid action.")
        return redirect(url_for("business",business_id=business_id))

    @app.route("/settings",methods=["GET","POST"])
    @require_login
    def app_settings():
        if request.method=="POST":
            kind=request.form.get("kind")
            if kind=="gemini":
                key=request.form.get("api_key","").strip()
                if not key or len(key)>512: raise ValueError("Enter a valid API key.")
                vault.set("gemini-api-key",key)
            elif kind=="proxy":
                name=request.form.get("name","").strip()
                if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}",name): raise ValueError("Use a short proxy name with letters, numbers, underscores or hyphens.")
                endpoint=request.form.get("endpoint","").strip()
                validate_proxy(endpoint)
                vault.set("proxy:"+name,endpoint)
            else: raise ValueError("Invalid setting.")
            flash("Saved to your OS credential vault.")
            return redirect(url_for("app_settings"))
        return render_template("settings.html",model=settings.model)
    return app

if __name__=="__main__":
    from waitress import serve
    serve(create_app(),host="127.0.0.1",port=5000)
