"""Review records per business and account, with a permanent per-account ledger."""
import random
import sqlite3
import time
import uuid
from contextlib import contextmanager

class Store:
    def __init__(self, path): self.path = str(path)

    @contextmanager
    def transaction(self, write=False):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=10000")
        try:
            if write: c.execute("BEGIN IMMEDIATE")
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    def initialize(self):
        with self.transaction() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript("""
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,email TEXT UNIQUE,label TEXT NOT NULL,
                proxy_name TEXT NOT NULL DEFAULT '',connection_state TEXT NOT NULL DEFAULT 'new',
                active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)));
            CREATE TABLE IF NOT EXISTS businesses (
                id INTEGER PRIMARY KEY,cid TEXT NOT NULL UNIQUE,name TEXT NOT NULL,
                url TEXT NOT NULL,archived INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY,business_id INTEGER NOT NULL REFERENCES businesses(id),
                account_id TEXT NOT NULL REFERENCES accounts(id),stars INTEGER NOT NULL CHECK(stars BETWEEN 1 AND 5),
                notes TEXT NOT NULL DEFAULT '',text TEXT NOT NULL DEFAULT '',
                state TEXT NOT NULL DEFAULT 'draft' CHECK(state IN
                ('draft','queued','preparing','submitting','submitted','uncertain','needs_action','cancelled')),
                message TEXT NOT NULL DEFAULT '',created REAL NOT NULL,updated REAL NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,submitted_at REAL,version INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS connections (
                id INTEGER PRIMARY KEY,account_id TEXT NOT NULL REFERENCES accounts(id),
                state TEXT NOT NULL DEFAULT 'queued',message TEXT NOT NULL DEFAULT '');
            CREATE UNIQUE INDEX IF NOT EXISTS one_connection ON connections(account_id)
                WHERE state IN ('queued','running');
            CREATE TABLE IF NOT EXISTS login_attempts (
                address TEXT PRIMARY KEY,failures INTEGER NOT NULL,window_start REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS worker_health (id INTEGER PRIMARY KEY CHECK(id=1),heartbeat REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY,review_id INTEGER,action TEXT NOT NULL,created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS proxy_pacing (
                proxy_name TEXT PRIMARY KEY,last_submitted REAL,next_allowed REAL);
            """)
            self._migrate_reviews(c)
            c.execute("CREATE INDEX IF NOT EXISTS idx_reviews_business ON reviews(business_id)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_reviews_account_business ON reviews(account_id,business_id)")

    def _migrate_reviews(self, c):
        """Legacy databases allowed only one review per business (UNIQUE business_id).
        Rebuild the table without that restriction, preserving every existing record."""
        row = c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='reviews'").fetchone()
        if not row or "UNIQUE REFERENCES businesses" not in row[0]:
            return
        c.executescript("""
        CREATE TABLE reviews_v2 (
            id INTEGER PRIMARY KEY,business_id INTEGER NOT NULL REFERENCES businesses(id),
            account_id TEXT NOT NULL REFERENCES accounts(id),stars INTEGER NOT NULL CHECK(stars BETWEEN 1 AND 5),
            notes TEXT NOT NULL DEFAULT '',text TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL DEFAULT 'draft' CHECK(state IN
            ('draft','queued','preparing','submitting','submitted','uncertain','needs_action','cancelled')),
            message TEXT NOT NULL DEFAULT '',created REAL NOT NULL,updated REAL NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,submitted_at REAL,version INTEGER NOT NULL DEFAULT 0);
        INSERT INTO reviews_v2 SELECT id,business_id,account_id,stars,notes,text,state,message,
            created,updated,attempts,submitted_at,version FROM reviews;
        DROP TABLE reviews;
        ALTER TABLE reviews_v2 RENAME TO reviews;
        """)

    def all(self, table):
        if table not in ("accounts","businesses","reviews","connections"):
            raise ValueError("Invalid table.")
        with self.transaction() as c:
            return [dict(r) for r in c.execute("SELECT * FROM " + table + " ORDER BY id")]

    def account(self, account_id, active=True):
        with self.transaction() as c:
            r = c.execute("SELECT * FROM accounts WHERE id=? AND (?=0 OR active=1)",
                          (account_id,int(active))).fetchone()
            return dict(r) if r else None

    def add_account(self, email, label, proxy_name=""):
        aid = uuid.uuid4().hex
        with self.transaction(True) as c:
            c.execute("INSERT INTO accounts(id,email,label,proxy_name) VALUES(?,?,?,?)",
                      (aid,email,label,proxy_name))
        return aid

    def delete_account(self, aid):
        with self.transaction(True) as c:
            if c.execute("SELECT 1 FROM reviews WHERE account_id=? AND state IN ('preparing','submitting')",(aid,)).fetchone():
                raise ValueError("Account is in use.")
            c.execute("UPDATE reviews SET state='needs_action',message='Choose another account.',version=version+1 WHERE account_id=? AND state IN ('draft','queued')",(aid,))
            c.execute("UPDATE connections SET state='cancelled' WHERE account_id=? AND state='queued'",(aid,))
            c.execute("UPDATE accounts SET active=0,email=NULL,label='Removed account',proxy_name='',connection_state='removed' WHERE id=?",(aid,))

    def add_business(self, name, cid, url):
        with self.transaction(True) as c:
            return c.execute("INSERT INTO businesses(name,cid,url) VALUES(?,?,?)",(name,cid,url)).lastrowid

    def business(self, bid):
        with self.transaction() as c:
            r=c.execute("SELECT * FROM businesses WHERE id=?",(bid,)).fetchone()
            return dict(r) if r else None

    def review(self, bid):
        """Most recently updated review record for a business (convenience/compatibility)."""
        with self.transaction() as c:
            r=c.execute("SELECT * FROM reviews WHERE business_id=? ORDER BY updated DESC LIMIT 1",(bid,)).fetchone()
            return dict(r) if r else None

    def reviews_for_business(self, bid):
        with self.transaction() as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM reviews WHERE business_id=? ORDER BY updated DESC",(bid,))]

    def review_by_id(self, rid):
        with self.transaction() as c:
            r=c.execute("SELECT * FROM reviews WHERE id=?",(rid,)).fetchone()
            return dict(r) if r else None

    def has_reviewed(self, aid, bid):
        """Permanent per-account ledger: has this account already submitted for this business?"""
        with self.transaction() as c:
            return bool(c.execute(
                "SELECT 1 FROM reviews WHERE account_id=? AND business_id=? AND state='submitted'",
                (aid,bid)).fetchone())

    def save_review(self, rid, bid, aid, stars, notes, text, version):
        with self.transaction(True) as c:
            if not c.execute("SELECT 1 FROM accounts WHERE id=? AND active=1",(aid,)).fetchone():
                raise ValueError("Select an active account.")
            if rid:
                r = c.execute("SELECT * FROM reviews WHERE id=?",(rid,)).fetchone()
                if not r or r["business_id"] != bid:
                    raise ValueError("Refresh the page and try again.")
                if r["state"] not in ("draft","needs_action","cancelled"):
                    raise ValueError("This review cannot be edited in its current state.")
                if r["version"] != version:
                    raise ValueError("This review changed in another window. Refresh and try again.")
                c.execute("UPDATE reviews SET account_id=?,stars=?,notes=?,text=?,state='draft',message='',updated=?,version=version+1 WHERE id=?",
                          (aid,stars,notes,text,time.time(),r["id"]))
                return r["id"]
            if version != -1: raise ValueError("Refresh before creating this review.")
            return c.execute("INSERT INTO reviews(business_id,account_id,stars,notes,text,created,updated) VALUES(?,?,?,?,?,?,?)",
                             (bid,aid,stars,notes,text,time.time(),time.time())).lastrowid

    def queue(self, rid, version):
        with self.transaction(True) as c:
            r=c.execute("SELECT r.*,a.connection_state,a.active FROM reviews r JOIN accounts a ON a.id=r.account_id WHERE r.id=?",(rid,)).fetchone()
            if not r or r["state"]!="draft" or r["version"]!=version:
                raise ValueError("Save the current draft before queuing.")
            if not r["active"] or r["connection_state"]!="connected":
                raise ValueError("Connect the selected Google account first.")
            if not r["text"].strip(): raise ValueError("Write or generate your review first.")
            if c.execute("SELECT 1 FROM reviews WHERE account_id=? AND business_id=? AND state='submitted'",
                         (r["account_id"],r["business_id"])).fetchone():
                raise ValueError("This account has already submitted a review for this business. Choose another account.")
            c.execute("UPDATE reviews SET state='queued',message='',updated=?,version=version+1 WHERE id=?",(time.time(),r["id"]))

    def transition(self, rid, expected, state, message=""):
        with self.transaction(True) as c:
            r=c.execute("SELECT state FROM reviews WHERE id=?",(rid,)).fetchone()
            if not r or r["state"] not in expected:
                raise ValueError("Review state changed. Refresh and try again.")
            c.execute("UPDATE reviews SET state=?,message=?,updated=?,version=version+1,submitted_at=CASE WHEN ?='submitted' THEN ? ELSE submitted_at END WHERE id=?",
                      (state,message,time.time(),state,time.time(),rid))
            c.execute("INSERT INTO events(review_id,action,created) VALUES(?,?,?)",(rid,state,time.time()))

    def record_submission(self, proxy_name, min_delay_minutes, max_delay_minutes):
        """Book the per-proxy random cooldown after a successful submission.
        Accounts without a named proxy share the direct home connection as ''."""
        with self.transaction(True) as c:
            now=time.time()
            delay=random.uniform(min_delay_minutes,max_delay_minutes)*60
            c.execute("INSERT INTO proxy_pacing VALUES(?,?,?) ON CONFLICT(proxy_name) DO UPDATE SET last_submitted=excluded.last_submitted,next_allowed=excluded.next_allowed",
                      (proxy_name,now,now+delay))

    def claim(self, now=None, proxy_cap=3, account_cap=2):
        now = time.time() if now is None else now
        day = now - 86400
        with self.transaction(True) as c:
            r=c.execute("""SELECT r.*,b.name,b.url,b.cid,a.email,a.proxy_name
                FROM reviews r JOIN businesses b ON b.id=r.business_id
                JOIN accounts a ON a.id=r.account_id
                LEFT JOIN proxy_pacing p ON p.proxy_name=a.proxy_name
                WHERE r.state='queued' AND a.active=1
                AND (p.next_allowed IS NULL OR p.next_allowed<=?)
                AND NOT EXISTS (SELECT 1 FROM reviews s WHERE s.account_id=r.account_id
                    AND s.business_id=r.business_id AND s.state='submitted')
                AND NOT EXISTS (SELECT 1 FROM reviews s2 WHERE s2.account_id=r.account_id
                    AND s2.business_id=r.business_id AND s2.state IN ('preparing','submitting'))
                AND (SELECT COUNT(*) FROM reviews r2 JOIN accounts a2 ON a2.id=r2.account_id
                    WHERE a2.proxy_name=a.proxy_name AND r2.state='submitted' AND r2.submitted_at>?) < ?
                AND (SELECT COUNT(*) FROM reviews r3 WHERE r3.account_id=r.account_id
                    AND r3.state='submitted' AND r3.submitted_at>?) < ?
                ORDER BY r.created LIMIT 1""",
                (now,day,proxy_cap,day,account_cap)).fetchone()
            if not r: return None
            c.execute("UPDATE reviews SET state='preparing',attempts=attempts+1,updated=?,version=version+1 WHERE id=?",(time.time(),r["id"]))
            return dict(r)

    def recover(self):
        # Only called while holding the exclusive worker-process lock.
        with self.transaction(True) as c:
            c.execute("UPDATE reviews SET state='uncertain',message='Worker stopped during submission. Check Google before deciding what happened.',version=version+1 WHERE state='submitting'")
            c.execute("UPDATE reviews SET state='needs_action',message='Worker stopped before submission. Inspect and requeue the draft.',version=version+1 WHERE state='preparing'")
            c.execute("UPDATE connections SET state='failed',message='Connection interrupted. Connect again.' WHERE state='running'")
            c.execute("UPDATE accounts SET connection_state='new' WHERE connection_state='connecting'")

    def connect(self, aid):
        with self.transaction(True) as c:
            c.execute("INSERT INTO connections(account_id) VALUES(?)",(aid,))

    def claim_connection(self):
        with self.transaction(True) as c:
            r=c.execute("SELECT q.id AS connection_id,a.* FROM connections q JOIN accounts a ON a.id=q.account_id WHERE q.state='queued' AND a.active=1 ORDER BY q.id LIMIT 1").fetchone()
            if not r: return None
            c.execute("UPDATE connections SET state='running' WHERE id=?",(r["connection_id"],))
            c.execute("UPDATE accounts SET connection_state='connecting' WHERE id=?",(r["id"],))
            return dict(r)

    def connection_done(self, qid, aid, connected):
        with self.transaction(True) as c:
            c.execute("UPDATE connections SET state=?,message=? WHERE id=?",
                      ("done" if connected else "failed","" if connected else "Sign-in was not confirmed. Try Connect again.",qid))
            c.execute("UPDATE accounts SET connection_state=? WHERE id=? AND active=1",("connected" if connected else "new",aid))

    def heartbeat(self):
        with self.transaction(True) as c:
            c.execute("INSERT INTO worker_health VALUES(1,?) ON CONFLICT(id) DO UPDATE SET heartbeat=excluded.heartbeat",(time.time(),))

    def health(self):
        with self.transaction() as c:
            r=c.execute("SELECT heartbeat FROM worker_health WHERE id=1").fetchone()
            return bool(r and time.time()-r[0]<60)

    def login_blocked(self, address, now=None):
        now=time.time() if now is None else now
        with self.transaction() as c:
            r=c.execute("SELECT * FROM login_attempts WHERE address=?",(address,)).fetchone()
            return bool(r and r["failures"]>=5 and now-r["window_start"]<900)

    def failed_login(self, address, now=None):
        now=time.time() if now is None else now
        with self.transaction(True) as c:
            r=c.execute("SELECT * FROM login_attempts WHERE address=?",(address,)).fetchone()
            current=r and now-r["window_start"]<900
            count=r["failures"]+1 if current else 1
            start=r["window_start"] if current else now
            c.execute("INSERT INTO login_attempts VALUES(?,?,?) ON CONFLICT(address) DO UPDATE SET failures=excluded.failures,window_start=excluded.window_start",(address,count,start))

    def clear_login(self, address):
        with self.transaction(True) as c:
            c.execute("DELETE FROM login_attempts WHERE address=?",(address,))
