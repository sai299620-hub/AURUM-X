from flask import Flask, request, session, redirect, url_for, render_template, flash, jsonify, abort, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from pathlib import Path
from functools import wraps
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
import sqlite3, os, time, secrets, math, uuid, logging
from datetime import datetime, timezone
import requests
BASE = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE / "data"))
UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR", DATA_DIR / "kyc_uploads"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "gobal_trading_pro.sqlite3"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,
)
logging.basicConfig(level=logging.INFO)

# This starter project is intentionally DEMO / PAPER TRADING ONLY.
# Prices are generated locally and are NOT exchange prices or investment quotes.
ASSETS = {"XAUUSD": {"name": "Gold Spot / USD", "base": 3750.0},
          "BTCUSD": {"name": "Bitcoin / USD", "base": 47600.0},
          "ETHUSD": {"name": "Ethereum / USD", "base": 1460.0},
          "WTI": {"name": "WTI Oil", "base": 81.8}}
ALLOWED_EXT = {"jpg", "jpeg", "png", "webp"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

@contextmanager
def db():
    con = sqlite3.connect(DB_PATH, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys=ON")
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          username TEXT UNIQUE NOT NULL,
          pin_hash TEXT NOT NULL,
          role TEXT NOT NULL DEFAULT 'customer',
          balance_cents INTEGER NOT NULL DEFAULT 1000000,
          active INTEGER NOT NULL DEFAULT 1,
          membership_level TEXT NOT NULL DEFAULT 'Standard',
          account_type TEXT NOT NULL DEFAULT 'member',
          mm_uid TEXT,
          created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS login_attempts(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          username TEXT NOT NULL,
          attempted_at INTEGER NOT NULL,
          success INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS kyc(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
          legal_name TEXT NOT NULL,
          id_number TEXT NOT NULL,
          phone_number TEXT NOT NULL DEFAULT '',
          date_of_birth TEXT NOT NULL,
          front_file TEXT NOT NULL,
          back_file TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending',
          submitted_at INTEGER NOT NULL,
          reviewed_at INTEGER,
          reviewer_note TEXT
        );
        CREATE TABLE IF NOT EXISTS trades(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id),
          symbol TEXT NOT NULL,
          side TEXT NOT NULL,
          quantity REAL NOT NULL,
          entry_price REAL NOT NULL,
          exit_price REAL,
          pnl_cents INTEGER,
          status TEXT NOT NULL DEFAULT 'open',
          opened_at INTEGER NOT NULL,
          closed_at INTEGER,
          price_mode TEXT NOT NULL DEFAULT 'market',
          price_scenario TEXT NOT NULL DEFAULT 'baseline',
          scenario_started_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS ledger(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id),
          admin_id INTEGER REFERENCES users(id),
          kind TEXT NOT NULL,
          amount_cents INTEGER NOT NULL,
          note TEXT,
          created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS market_ticks(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          symbol TEXT NOT NULL,
          price REAL NOT NULL,
          tick_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS wallet_requests(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id),
          request_type TEXT NOT NULL CHECK(request_type IN ('deposit','withdraw')),
          amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
          channel TEXT NOT NULL CHECK(channel IN ('K Pay','KBZ','AYA','MM QR')),
          status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
          created_at INTEGER NOT NULL,
          reviewed_at INTEGER,
          reviewer_note TEXT
        );
        CREATE TABLE IF NOT EXISTS wallet_messages(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id),
          sender_id INTEGER NOT NULL REFERENCES users(id),
          body TEXT NOT NULL,
          created_at INTEGER NOT NULL,
          read_at INTEGER,
          attachment_file TEXT
        );
        CREATE TABLE IF NOT EXISTS platform_settings(
          setting_key TEXT PRIMARY KEY,
          setting_value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS admin_audit_log(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          admin_id INTEGER NOT NULL,
          action TEXT NOT NULL,
          details TEXT,
          created_at INTEGER NOT NULL
        );
        """)
        defaults = {
            "trading_enabled": "1",
            "deposit_enabled": "1",
            "withdrawal_enabled": "1",
            "demo_scenario": "baseline",
            "demo_scenario_started_at": str(int(time.time())),
        }

        for key, value in defaults.items():
            c.execute(
                "INSERT OR IGNORE INTO platform_settings "
                "(setting_key, setting_value) VALUES (?, ?)",
                (key, value)
            )
        # Safe schema migration for databases created by an earlier version.
        kyc_columns = {row["name"] for row in c.execute("PRAGMA table_info(kyc)").fetchall()}
        if "phone_number" not in kyc_columns:
            c.execute("ALTER TABLE kyc ADD COLUMN phone_number TEXT NOT NULL DEFAULT ''")
        user_columns = {row["name"] for row in c.execute("PRAGMA table_info(users)").fetchall()}
        if "membership_level" not in user_columns:
            c.execute("ALTER TABLE users ADD COLUMN membership_level TEXT NOT NULL DEFAULT 'Standard'")
        if "account_type" not in user_columns:
            c.execute("ALTER TABLE users ADD COLUMN account_type TEXT NOT NULL DEFAULT 'member'")
        if "mm_uid" not in user_columns:
            c.execute("ALTER TABLE users ADD COLUMN mm_uid TEXT")
        if "display_name" not in user_columns:
            c.execute("ALTER TABLE users ADD COLUMN display_name TEXT")
        trade_columns = {row["name"] for row in c.execute("PRAGMA table_info(trades)").fetchall()}
        for column, declaration in {
            "stake_cents": "INTEGER NOT NULL DEFAULT 0",
            "duration_seconds": "INTEGER NOT NULL DEFAULT 0",
            "payout_percent": "INTEGER NOT NULL DEFAULT 0",
            "expires_at": "INTEGER",
            "price_mode": "TEXT NOT NULL DEFAULT 'market'",
            "price_scenario": "TEXT NOT NULL DEFAULT 'baseline'",
            "scenario_started_at": "INTEGER",
            "balance_after_cents": "INTEGER",  # Receipt snapshot; older trades remain NULL.
        }.items():
            if column not in trade_columns:
                c.execute(f"ALTER TABLE trades ADD COLUMN {column} {declaration}")
        # Assign every existing account a unique four-digit member code.
        used_uids = {r["mm_uid"] for r in c.execute("SELECT mm_uid FROM users WHERE mm_uid IS NOT NULL")}
        for account in c.execute("SELECT id FROM users WHERE mm_uid IS NULL OR mm_uid='' ORDER BY id").fetchall():
            available = [f"{n:04d}" for n in range(1000, 10000) if f"{n:04d}" not in used_uids]
            if not available:
                raise RuntimeError("No four-digit member UIDs remain.")
            member_uid = secrets.choice(available)
            c.execute("UPDATE users SET mm_uid=? WHERE id=?", (member_uid, account["id"]))
            used_uids.add(member_uid)
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_mm_uid ON users(mm_uid)")
        message_columns = {row["name"] for row in c.execute("PRAGMA table_info(wallet_messages)").fetchall()}
        if "read_at" not in message_columns:
            c.execute("ALTER TABLE wallet_messages ADD COLUMN read_at INTEGER")
        if "attachment_file" not in message_columns:
            c.execute("ALTER TABLE wallet_messages ADD COLUMN attachment_file TEXT")

# Initialize/migrate the database when imported by Gunicorn on Render.
init_db()

def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]

@app.context_processor
def inject_globals():
    return {"csrf": csrf_token(), "money": money, "now_utc": datetime.now(timezone.utc), "current_user": current_user}

@app.before_request
def csrf_protect():
    if request.method == "POST":
        sent = request.form.get("csrf") or request.headers.get("X-CSRF-Token")
        expected = session.get("csrf", "")
        if not sent or not expected or not secrets.compare_digest(sent, expected):
            abort(403, "Security token expired. Refresh and try again.")

def money(cents):
    return f"${cents / 100:,.2f}"

def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    with db() as c:
        return c.execute("SELECT * FROM users WHERE id=? AND active=1", (uid,)).fetchone()

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        u = current_user()
        if not u:
            return redirect(url_for("login"))
        if u["role"] != "admin":
            abort(403)
        return fn(*args, **kwargs)
    return wrapped

def customer_can_trade(u):
    if u["role"] == "admin":
        return True
    with db() as c:
        row = c.execute("SELECT status FROM kyc WHERE user_id=?", (u["id"],)).fetchone()
    return bool(row and row["status"] == "approved")

TRADE_PLANS = {30: 15, 60: 20, 90: 25, 120: 30, 180: 50}

def get_setting(key, default=""):
    with db() as c:
        row = c.execute("SELECT setting_value FROM platform_settings WHERE setting_key=?", (key,)).fetchone()
    return row["setting_value"] if row else default

def market_is_open():
    return get_setting("trading_enabled", "1") == "1"

def settle_one_trade(c, trade, now=None):
    """Settle an expired paper trade from the published simulated price feed."""
    now = int(time.time() if now is None else now)
    if trade["status"] != "open" or not trade["expires_at"] or trade["expires_at"] > now:
        return False
    if trade["price_mode"] == "test":
        exit_price = demo_test_price(
            trade["symbol"], trade["expires_at"],
            trade["price_scenario"], trade["scenario_started_at"]
        )
    else:
        exit_price = demo_price(trade["symbol"], trade["expires_at"])
    if trade["side"] == "BUY":
        won = exit_price > trade["entry_price"]
    else:
        won = exit_price < trade["entry_price"]
    stake = int(trade["stake_cents"] or 0)
    if exit_price == trade["entry_price"]:
        pnl = 0
    elif won:
        pnl = round(stake * int(trade["payout_percent"]) / 100)
    else:
        pnl = -stake
    returned = max(0, stake + pnl)
    updated = c.execute("""UPDATE trades SET exit_price=?,pnl_cents=?,status='closed',closed_at=?
                 WHERE id=? AND status='open'""",
              (exit_price, pnl, trade["expires_at"], trade["id"]))
    if updated.rowcount != 1:
        return False
    c.execute("UPDATE users SET balance_cents=balance_cents+? WHERE id=?", (returned, trade["user_id"]))
    save_receipt_balance(c, trade["id"], trade["user_id"])
    c.execute("""INSERT INTO ledger(user_id,kind,amount_cents,note,created_at)
                 VALUES(?,?,?,?,?)""",
              (trade["user_id"], "Timed trade settlement", returned,
               f"Trade #{trade['id']} · {trade['duration_seconds']}s · P/L {money(pnl)}",
               now))
    return True

def save_receipt_balance(c, trade_id, user_id):
    """Record the virtual balance after a settlement, within its transaction."""
    c.execute("""UPDATE trades SET balance_after_cents=
                 (SELECT balance_cents FROM users WHERE id=?)
                 WHERE id=? AND user_id=? AND status='closed'""",
              (user_id, trade_id, user_id))


def settle_expired_for_user(user_id):
    now = int(time.time())
    settled_ids = []
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        rows = c.execute("""SELECT * FROM trades WHERE user_id=? AND status='open'
                            AND expires_at IS NOT NULL AND expires_at<=?
                            ORDER BY expires_at, id""", (user_id, now)).fetchall()
        for trade in rows:
            if settle_one_trade(c, trade, now):
                settled_ids.append(trade["id"])
    return settled_ids


def get_trade_receipts(c, user_id, receipt_ids):
    """Get only this account's settled receipts; never trust client-supplied amounts."""
    receipts = []
    unique_ids = list(dict.fromkeys(i for i in receipt_ids if isinstance(i, int) and 0 < i <= 2**63-1))
    for trade_id in unique_ids[:100]:
        row = c.execute("""SELECT * FROM trades WHERE id=? AND user_id=?
                           AND status='closed'""", (trade_id, user_id)).fetchone()
        if row is None:
            continue
        receipt = dict(row)
        receipt["receipt_code"] = f"AX-PT-{trade_id:08d}"
        stamp = row["closed_at"]
        receipt["settled_at"] = (datetime.fromtimestamp(stamp, timezone.utc).strftime("%d %b %Y · %H:%M:%S UTC")
                                  if stamp is not None else "Not recorded")
        receipts.append(receipt)
    return receipts

def metals_gold_quote():
    api_key = os.environ.get("METALS_API_KEY", "")
    now = int(time.time())
    month = datetime.now(timezone.utc).strftime("%Y-%m")

    with db() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS gold_cache (
                id INTEGER PRIMARY KEY,
                price REAL,
                fetched_at INTEGER DEFAULT 0,
                last_attempt INTEGER DEFAULT 0,
                month TEXT,
                requests_used INTEGER DEFAULT 0
            )
        """)
        c.execute("BEGIN IMMEDIATE")
        c.execute("INSERT OR IGNORE INTO gold_cache(id) VALUES(1)")
        row = c.execute(
            "SELECT * FROM gold_cache WHERE id=1"
        ).fetchone()

        used = row["requests_used"] if row["month"] == month else 0

        if (
            not api_key
            or used >= 93
            or now - row["last_attempt"] < 28800
        ):
            return row["price"], row["fetched_at"]

        c.execute("""
            UPDATE gold_cache
            SET last_attempt=?, month=?, requests_used=?
            WHERE id=1
        """, (now, month, used + 1))

    try:
        response = requests.get(
            "https://api.metals.dev/v1/latest",
            params={
                "api_key": api_key,
                "currency": "USD",
                "unit": "toz"
            },
            timeout=10,
            allow_redirects=False
        )
        response.raise_for_status()
        data = response.json()

        if data["status"] != "success":
            raise ValueError("API failed")

        price = float(data["metals"]["gold"])

        if not math.isfinite(price) or price <= 0:
            raise ValueError("Invalid price")

        fetched_at = int(time.time())

        with db() as c:
            c.execute("""
                UPDATE gold_cache
                SET price=?, fetched_at=?
                WHERE id=1
            """, (price, fetched_at))

        return price, fetched_at

    except Exception:
        logging.warning("Metals.Dev update failed")
        return row["price"], row["fetched_at"]
def demo_price(symbol, ts=None):
    """Baseline synthetic paper quote. It is not a live exchange price."""
    if symbol not in ASSETS:
        raise ValueError("Unknown symbol")
    t = (time.time() if ts is None else ts)
    base = ASSETS[symbol]["base"]
    # The baseline paper feed is independent of the Demo/Test scenario controls.
    wave = 0.006 * math.sin(t / 31.0) + 0.0025 * math.sin(t / 7.3) + 0.0012 * math.sin(t / 2.1)
    return round(base * (1 + wave), 2)


def get_demo_scenario():
    """Return the Admin-selected scenario for Demo/Test accounts only."""
    scenario = get_setting("demo_scenario", "baseline")
    if scenario not in ("rising", "sideways", "falling", "baseline"):
        scenario = "baseline"
    try:
        started_at = int(get_setting("demo_scenario_started_at", "0") or 0)
    except (TypeError, ValueError):
        started_at = 0
    return scenario, started_at or int(time.time())


def demo_test_price(symbol, ts=None, scenario=None, started_at=None):
    """Scenario-driven synthetic quote restricted to accounts marked Demo/Test."""
    if symbol not in ASSETS:
        raise ValueError("Unknown symbol")
    t = float(time.time() if ts is None else ts)
    if scenario is None or started_at is None:
        current_scenario, current_start = get_demo_scenario()
        scenario = current_scenario if scenario is None else scenario
        started_at = current_start if started_at is None else started_at
    if scenario not in ("rising", "sideways", "falling", "baseline"):
        scenario = "baseline"
    if scenario == "baseline":
        return demo_price(symbol, t)

    base = ASSETS[symbol]["base"]
    direction = 1 if scenario == "rising" else (-1 if scenario == "falling" else 0)
    elapsed_minutes = max(0.0, (t - float(started_at)) / 60.0)
    # A restrained trend plus small noise makes the selected scenario visible
    # without hard-coding a trade result or payout outcome.
    noise = 0.00035 * math.sin(t / 29.0) + 0.00018 * math.sin(t / 8.1)
    trend = direction * 0.0025 * elapsed_minutes
    return round(base * (1 + noise + trend), 2)

def record_tick(symbol, ts=None):
    ts = int(time.time() if ts is None else ts)
    p = demo_price(symbol, ts)
    with db() as c:
        c.execute("INSERT INTO market_ticks(symbol,price,tick_at) VALUES(?,?,?)", (symbol, p, ts))
        c.execute("DELETE FROM market_ticks WHERE tick_at < ?", (ts - 86400,))
    return p

def get_candles(symbol, timeframe=60, limit=80, price_fn=None):
    now = time.time()
    end = int(now) // timeframe * timeframe
    rows = []
    price_fn = price_fn or demo_price

    for start in range(end - (limit - 1) * timeframe, end + 1, timeframe):
        stop = min(start + timeframe, now)
        vals = [
            price_fn(symbol, t)
            for t in range(start, int(stop) + 1)
            if t < start + timeframe
        ]

        if not vals:
            vals = [price_fn(symbol, start)]

        if start == end:
            vals.append(price_fn(symbol, now))

        rows.append({
            "time": start,
            "open": vals[0],
            "high": max(vals),
            "low": min(vals),
            "close": vals[-1]
        })

    return rows
def cents(value):
    try:
        d = Decimal(str(value))
        if not d.is_finite():
            raise ValueError()
        return int((d * 100).quantize(Decimal("1")))
    except (InvalidOperation, ValueError):
        raise ValueError("Invalid amount")

def save_upload(file, user_id, side):
    if not file or not file.filename:
        raise ValueError(f"Please upload the ID {side} image.")
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_EXT:
        raise ValueError("Only JPG, PNG or WEBP images are accepted.")
    data = file.read(MAX_UPLOAD_BYTES + 1)
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("Each image must be smaller than 5 MB.")
    # Basic signature check to reject files that merely have an image extension.
    signatures = (data.startswith(b"\xff\xd8\xff"), data.startswith(b"\x89PNG\r\n\x1a\n"),
                  data.startswith(b"RIFF") and data[8:12] == b"WEBP")
    if not any(signatures):
        raise ValueError("The uploaded file does not appear to be a supported image.")
    name = f"user{user_id}_{side}_{uuid.uuid4().hex}.{ext}"
    (UPLOAD_DIR / name).write_bytes(data)
    return name


def save_chat_image(file, user_id):
    """Save an optional private chat image; images only, maximum 5 MB."""
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_EXT:
        raise ValueError("Chat attachment must be JPG, PNG or WEBP.")
    data = file.read(MAX_UPLOAD_BYTES + 1)
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("Chat image must be smaller than 5 MB.")
    valid = (data.startswith(b"\xff\xd8\xff"),
             data.startswith(b"\x89PNG\r\n\x1a\n"),
             data.startswith(b"RIFF") and data[8:12] == b"WEBP")
    if not valid[{"jpg": 0, "jpeg": 0, "png": 1, "webp": 2}[ext]]:
        raise ValueError("The attachment is not a valid image.")
    name = f"chat_{user_id}_{uuid.uuid4().hex}.{ext}"
    (UPLOAD_DIR / name).write_bytes(data)
    return name

@app.get("/service-worker.js")
def service_worker():
    response = send_from_directory(app.root_path, "service-worker.js", mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/healthz")
def healthz():
    """Render health check endpoint; must return HTTP 200 without login."""
    return jsonify({"status": "ok"}), 200


@app.route("/")
def index():
    return redirect(url_for("dashboard") if current_user() else url_for("login"))

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        pin = request.form.get("pin", "")

        if not 3 <= len(username) <= 32 or not all(ch.isalnum() or ch in "._-" for ch in username):
            flash("Username must be 3-32 characters.", "error")

        elif len(pin) != 6 or not pin.isdigit():
            flash("PIN must contain exactly 6 digits.", "error")

        else:
            try:
                with db() as c:
                    used = {r["mm_uid"] for r in c.execute("SELECT mm_uid FROM users WHERE mm_uid IS NOT NULL")}
                    candidates = [f"{n:04d}" for n in range(1000, 10000) if f"{n:04d}" not in used]
                    if not candidates:
                        raise ValueError("Member UID capacity reached. Contact support.")
                    member_uid = secrets.choice(candidates)
                    c.execute(
                        "INSERT INTO users(username,pin_hash,balance_cents,mm_uid,created_at) VALUES(?,?,0,?,?)",
                        (username, generate_password_hash(pin), member_uid, int(time.time()))
                    )

                flash("Account created. Please log in.", "success")
                return redirect(url_for("login"))

            except sqlite3.IntegrityError:
                flash("That username is already taken.", "error")

    return render_template("auth.html", mode="register")
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        pin = request.form.get("pin", "")
        now = int(time.time())
        with db() as c:
            recent = c.execute("SELECT COUNT(*) n FROM login_attempts WHERE username=? AND attempted_at>?",
                               (username, now - 900)).fetchone()["n"]
            u = c.execute("SELECT * FROM users WHERE username=? AND active=1", (username,)).fetchone()
            ok = bool(u and recent < 8 and check_password_hash(u["pin_hash"], pin))
            c.execute("INSERT INTO login_attempts(username,attempted_at,success) VALUES(?,?,?)",
                      (username, now, int(ok)))
            c.execute("DELETE FROM login_attempts WHERE attempted_at<?", (now - 86400,))
        if ok:
            session.clear()
            session["uid"] = u["id"]
            session["csrf"] = secrets.token_urlsafe(32)
            return redirect(url_for("dashboard"))
        flash("Login failed. Check username/PIN or wait 15 minutes after too many attempts.", "error")
    return render_template("auth.html", mode="login")

@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/dashboard")
@login_required
def dashboard():
    u = current_user()
    if u["role"] == "admin":
        return redirect(url_for("admin"))
    with db() as c:
        trades = c.execute("SELECT * FROM trades WHERE user_id=? ORDER BY id DESC LIMIT 30", (u["id"],)).fetchall()
        kyc = c.execute("SELECT * FROM kyc WHERE user_id=?", (u["id"],)).fetchone()
        ledger = c.execute("SELECT * FROM ledger WHERE user_id=? ORDER BY id DESC LIMIT 8", (u["id"],)).fetchall()
        wallet_requests = c.execute("SELECT * FROM wallet_requests WHERE user_id=? ORDER BY id DESC LIMIT 10", (u["id"],)).fetchall()
    return render_template("dashboard.html", u=u, trades=trades, kyc=kyc, ledger=ledger,
                           wallet_requests=wallet_requests,
                           can_trade=customer_can_trade(u), assets=ASSETS,
                           market_open=market_is_open())

@app.route("/me")
@login_required
def me():
    u = current_user()
    with db() as c:
        kyc = c.execute("SELECT * FROM kyc WHERE user_id=?", (u["id"],)).fetchone()
    return render_template("profile.html", u=u, kyc=kyc,
                           can_trade=customer_can_trade(u))


@app.route("/about")
@login_required
def about():
    return render_template("about.html")


@app.route("/wallet")
@login_required
def wallet():
    u = current_user()
    if u["role"] == "admin":
        return redirect(url_for("admin"))
    with db() as c:
        kyc = c.execute("SELECT * FROM kyc WHERE user_id=?", (u["id"],)).fetchone()
        wallet_requests = c.execute("SELECT * FROM wallet_requests WHERE user_id=? ORDER BY id DESC LIMIT 20",
                                    (u["id"],)).fetchall()
        ledger = c.execute("SELECT * FROM ledger WHERE user_id=? ORDER BY id DESC LIMIT 20",
                           (u["id"],)).fetchall()
        c.execute("UPDATE wallet_messages SET read_at=? WHERE user_id=? AND sender_id!=? AND read_at IS NULL", (int(time.time()), u["id"], u["id"]))
        messages = c.execute("""SELECT m.*,u.username AS sender_name,u.role AS sender_role
                                FROM wallet_messages m JOIN users u ON u.id=m.sender_id
                                WHERE m.user_id=? ORDER BY m.id ASC LIMIT 100""",
                             (u["id"],)).fetchall()
    return render_template("wallet.html", u=u, kyc=kyc, wallet_requests=wallet_requests,
                           ledger=ledger, messages=messages,
                           can_trade=customer_can_trade(u))


@app.post("/wallet/request")
@login_required
def wallet_request():
    u = current_user()
    if u["role"] == "admin":
        flash("Admin accounts cannot submit customer wallet requests.", "error")
        return redirect(url_for("dashboard"))
    if not customer_can_trade(u):
        flash("KYC must be approved before using wallet requests.", "error")
        return redirect(url_for("dashboard"))
    request_type = request.form.get("request_type", "")
    channel = request.form.get("channel", "")
    try:
        amount = cents(request.form.get("amount", ""))
        if request_type not in ("deposit", "withdraw"):
            raise ValueError()
        if channel not in ("K Pay", "KBZ", "AYA", "MM QR"):
            raise ValueError()
        if amount <= 0 or amount > 10000000000:
            raise ValueError()
        if request_type == "withdraw":
            with db() as c:
                fresh = c.execute("SELECT balance_cents FROM users WHERE id=?", (u["id"],)).fetchone()
                if not fresh or fresh["balance_cents"] < amount:
                    raise ValueError("Insufficient virtual balance for this withdrawal request.")
        with db() as c:
            cur = c.execute("""INSERT INTO wallet_requests
                         (user_id,request_type,amount_cents,channel,status,created_at)
                         VALUES(?,?,?,?, 'pending', ?)""",
                      (u["id"], request_type, amount, channel, int(time.time())))
            request_id = cur.lastrowid
            # Put the request into the private chat so Admin can discuss it before approval.
            c.execute("INSERT INTO wallet_messages(user_id,sender_id,body,created_at) VALUES(?,?,?,?)",
                      (u["id"], u["id"], f"{request_type.title()} request #{request_id}: {money(amount)} via {channel}. Please discuss before approval.", int(time.time())))
        flash("Wallet request submitted. Owner Admin can discuss it with you before approving.", "success")
    except (ValueError, InvalidOperation):
        flash("Please enter a valid amount and choose a transfer channel.", "error")
    return redirect(url_for("wallet") + "#wallet-chat")


@app.post("/wallet/chat")
@login_required
def wallet_chat():
    u = current_user()
    if u["role"] != "customer":
        abort(403)
    body = request.form.get("body", "").strip()
    try:
        attachment = save_chat_image(request.files.get("image"), u["id"])
        if (not body and not attachment) or len(body) > 1000:
            raise ValueError("စာတို ၁ မှ ၁၀၀၀ လုံးအတွင်း ရေးပါ၊ သို့မဟုတ် ပုံတစ်ပုံရွေးပါ။")
        with db() as c:
            c.execute("INSERT INTO wallet_messages(user_id,sender_id,body,created_at,attachment_file) VALUES(?,?,?,?,?)",
                      (u["id"], u["id"], body, int(time.time()), attachment))
        if request.accept_mimetypes.best == "application/json":
            return jsonify({"ok": True, "message": "Message sent."})
        flash("Owner Admin ထံ ပို့ပြီးပါပြီ။", "success")
    except ValueError as e:
        if request.accept_mimetypes.best == "application/json":
            return jsonify({"ok": False, "error": str(e)}), 400
        flash(str(e), "error")
    return redirect(url_for("wallet") + "#wallet-chat")


@app.post("/admin/wallet-chat/<int:user_id>")
@admin_required
def admin_wallet_chat(user_id):
    body = request.form.get("body", "").strip()
    try:
        with db() as c:
            target = c.execute("SELECT id FROM users WHERE id=? AND role='customer'", (user_id,)).fetchone()
        if not target:
            abort(404)
        attachment = save_chat_image(request.files.get("image"), user_id)
        if (not body and not attachment) or len(body) > 1000:
            raise ValueError("စာတိုရေးပါ သို့မဟုတ် ပုံတစ်ပုံရွေးပါ။")
        with db() as c:
            c.execute("UPDATE wallet_messages SET read_at=? WHERE user_id=? AND sender_id!=? AND read_at IS NULL",
                      (int(time.time()), user_id, current_user()["id"]))
            c.execute("INSERT INTO wallet_messages(user_id,sender_id,body,created_at,attachment_file) VALUES(?,?,?,?,?)",
                      (user_id, current_user()["id"], body, int(time.time()), attachment))
        if request.accept_mimetypes.best == "application/json":
            return jsonify({"ok": True, "message": "Reply sent."})
        flash("Customer ထံ စာပြန်ပြီးပါပြီ။", "success")
    except ValueError as e:
        if request.accept_mimetypes.best == "application/json":
            return jsonify({"ok": False, "error": str(e)}), 400
        flash(str(e), "error")
    return redirect(url_for("admin") + "#wallet-chat")




@app.get("/api/chat/messages")
@login_required
def chat_messages_api():
    """Return the current user's chat, or one customer thread for an admin."""
    u = current_user()
    try:
        after_id = max(0, int(request.args.get("after", "0")))
    except (TypeError, ValueError):
        after_id = 0

    with db() as c:
        if u["role"] == "admin":
            try:
                target_id = int(request.args.get("user_id", "0"))
            except (TypeError, ValueError):
                abort(400)
            target = c.execute(
                "SELECT id FROM users WHERE id=? AND role='customer'", (target_id,)
            ).fetchone()
            if not target:
                abort(404)
            rows = c.execute(
                """SELECT m.id,m.user_id,m.sender_id,m.body,m.created_at,m.attachment_file,
                          sender.username AS sender_name,sender.role AS sender_role
                   FROM wallet_messages m JOIN users sender ON sender.id=m.sender_id
                   WHERE m.user_id=? AND m.id>? ORDER BY m.id ASC LIMIT 100""",
                (target_id, after_id)
            ).fetchall()
            c.execute(
                "UPDATE wallet_messages SET read_at=? WHERE user_id=? AND sender_id!=? AND read_at IS NULL",
                (int(time.time()), target_id, u["id"])
            )
        else:
            rows = c.execute(
                """SELECT m.id,m.user_id,m.sender_id,m.body,m.created_at,m.attachment_file,
                          sender.username AS sender_name,sender.role AS sender_role
                   FROM wallet_messages m JOIN users sender ON sender.id=m.sender_id
                   WHERE m.user_id=? AND m.id>? ORDER BY m.id ASC LIMIT 100""",
                (u["id"], after_id)
            ).fetchall()
            c.execute(
                "UPDATE wallet_messages SET read_at=? WHERE user_id=? AND sender_id!=? AND read_at IS NULL",
                (int(time.time()), u["id"], u["id"])
            )

    return jsonify({"messages": [{
        "id": r["id"],
        "sender_id": r["sender_id"],
        "sender_name": r["sender_name"],
        "sender_role": r["sender_role"],
        "body": r["body"] or "",
        "created_at": r["created_at"],
        "attachment_url": url_for("chat_media", filename=r["attachment_file"]) if r["attachment_file"] else None
    } for r in rows]})

@app.get("/api/chat/unread")
@login_required
def chat_unread():
    u = current_user()
    with db() as c:
        if u["role"] == "admin":
            count = c.execute("SELECT COUNT(*) n FROM wallet_messages m JOIN users u ON u.id=m.sender_id WHERE u.role='customer' AND m.read_at IS NULL").fetchone()["n"]
        else:
            count = c.execute("SELECT COUNT(*) n FROM wallet_messages WHERE user_id=? AND sender_id!=? AND read_at IS NULL", (u["id"], u["id"])).fetchone()["n"]
    return jsonify({"unread": count})

@app.post("/me/password")
@login_required
def change_password():
    u = current_user()
    old_pin = request.form.get("old_pin", "")
    new_pin = request.form.get("new_pin", "")
    confirm = request.form.get("confirm_pin", "")
    if not check_password_hash(u["pin_hash"], old_pin):
        flash("လက်ရှိ PIN မှားနေပါတယ်။", "error")
    elif len(new_pin) != 6 or not new_pin.isdigit():
        flash("PIN အသစ်သည် ဂဏန်း ၆ လုံး ဖြစ်ရပါမယ်။", "error")
    elif new_pin != confirm:
        flash("PIN အသစ်နှစ်ခု မတူပါ။", "error")
    else:
        with db() as c:
            c.execute("UPDATE users SET pin_hash=? WHERE id=?", (generate_password_hash(new_pin), u["id"]))
        flash("PIN ပြောင်းပြီးပါပြီ။", "success")
    return redirect(url_for("me") + "#password")

@app.post("/admin/customer/<int:user_id>/level")
@admin_required
def customer_level(user_id):
    level = request.form.get("level", "")
    if level not in ("Standard", "Silver", "Gold", "VIP", "VIP Pro"):
        abort(400)
    with db() as c:
        cur = c.execute("UPDATE users SET membership_level=? WHERE id=? AND role='customer'", (level, user_id))
        if cur.rowcount != 1:
            abort(404)
    flash("Customer membership level updated.", "success")
    return redirect(url_for("admin") + "#customers")

@app.route("/trade", methods=["GET", "POST"])
@login_required
def trade():
    u = current_user()
    can_trade = customer_can_trade(u)
    newly_settled = settle_expired_for_user(u["id"])
    # Receipt IDs are only a navigation hint; ownership and closed status are checked below.
    receipt_ids = request.args.getlist("receipt", type=int) + newly_settled
    is_open = market_is_open()
    if request.method == "POST":
        if not can_trade:
            flash("Trading is locked until an administrator approves your KYC submission.", "error")
            return redirect(url_for("kyc"))
        if not is_open:
            flash("Gold market is currently CLOSED. New paper trades are disabled.", "error")
            return redirect(url_for("trade"))
        symbol = request.form.get("symbol", "XAUUSD")
        side = request.form.get("side", "")
        try:
            stake = cents(request.form.get("amount", ""))
            duration = int(request.form.get("duration", ""))
            if symbol not in ASSETS or side not in ("BUY", "SELL") or duration not in TRADE_PLANS:
                raise ValueError()
            if stake < 100 or stake > 100000000:
                raise ValueError()
            now = int(time.time())
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                market_row = c.execute("SELECT setting_value FROM platform_settings WHERE setting_key='trading_enabled'").fetchone()
                if not market_row or market_row["setting_value"] != "1":
                    raise ValueError("Market has just been closed by Admin. No new trade was opened.")
                fresh = c.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()
                if not fresh or fresh["balance_cents"] < stake:
                    raise ValueError("Insufficient virtual wallet balance.")
                price_mode = "test" if fresh["account_type"] == "test" else "market"
                if price_mode == "test":
                    scenario_row = c.execute("SELECT setting_value FROM platform_settings WHERE setting_key='demo_scenario'").fetchone()
                    start_row = c.execute("SELECT setting_value FROM platform_settings WHERE setting_key='demo_scenario_started_at'").fetchone()
                    price_scenario = scenario_row["setting_value"] if scenario_row else "baseline"
                    scenario_started_at = int(start_row["setting_value"]) if start_row else now
                    if price_scenario not in ("rising", "sideways", "falling", "baseline"):
                        price_scenario = "baseline"
                    price = demo_test_price(symbol, now, price_scenario, scenario_started_at)
                else:
                    price_scenario = "baseline"
                    scenario_started_at = None
                    price = demo_price(symbol, now)
                c.execute("UPDATE users SET balance_cents=balance_cents-? WHERE id=?", (stake, u["id"]))
                cur = c.execute("""INSERT INTO trades
                    (user_id,symbol,side,quantity,entry_price,stake_cents,duration_seconds,
                     payout_percent,expires_at,opened_at,status,price_mode,price_scenario,scenario_started_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?, 'open',?,?,?)""",
                    (u["id"], symbol, side, stake / 100, price, stake, duration,
                     TRADE_PLANS[duration], now + duration, now,
                     price_mode, price_scenario, scenario_started_at))
                trade_id = cur.lastrowid
                c.execute("INSERT INTO ledger(user_id,kind,amount_cents,note,created_at) VALUES(?,?,?,?,?)",
                          (u["id"], "Trade stake", -stake,
                           f"{side} {symbol} · {duration}s · payout {TRADE_PLANS[duration]}% · Trade #{trade_id}", now))
            source_label = "Demo/Test scenario" if price_mode == "test" else "baseline paper feed"
            flash(f"{side} paper trade opened for {duration}s at {price:,.2f} using the {source_label}. Result follows that feed at expiry.", "success")
            return redirect(url_for("trade", receipt=newly_settled) if newly_settled else url_for("trade"))
        except (ValueError, InvalidOperation):
            flash("Enter a valid stake, market, side and timer. Check your virtual balance.", "error")
    with db() as c:
        open_trades = c.execute("SELECT * FROM trades WHERE user_id=? AND status='open' ORDER BY id DESC", (u["id"],)).fetchall()
        recent_trades = c.execute("SELECT * FROM trades WHERE user_id=? AND status='closed' ORDER BY id DESC LIMIT 100", (u["id"],)).fetchall()
        receipts = get_trade_receipts(c, u["id"], receipt_ids)
    demo_scenario, demo_scenario_started_at = get_demo_scenario()
    current_price = (demo_test_price("XAUUSD", scenario=demo_scenario,
                                     started_at=demo_scenario_started_at)
                     if u["account_type"] == "test" else demo_price("XAUUSD"))
    return render_template("trade.html", assets=ASSETS, plans=TRADE_PLANS,
                           can_trade=can_trade, market_open=is_open, current_price=current_price,
                           open_trades=open_trades, recent_trades=recent_trades, server_now=time.time(),
                           account_type=u["account_type"], demo_scenario=demo_scenario,
                           receipts=receipts, receipt_trader=u["username"], receipt_uid=u["mm_uid"])

@app.post("/trade/settle/<int:trade_id>")
@login_required
def settle_trade(trade_id):
    u = current_user()
    now = int(time.time())
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        trade = c.execute("SELECT * FROM trades WHERE id=? AND user_id=?",
                          (trade_id, u["id"])).fetchone()
        if not trade:
            abort(404)
        if trade["status"] == "open":
            if not trade["expires_at"] or trade["expires_at"] > now:
                flash("This trade timer has not expired yet.", "error")
                return redirect(url_for("trade"))
            if settle_one_trade(c, trade, now):
                flash("Trade settled using the paper-market price at expiry.", "success")
    return redirect(url_for("trade", receipt=trade_id))

@app.post("/trade/<int:trade_id>/close")
@login_required
def close_trade(trade_id):
    u = current_user()
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        trade = c.execute("SELECT * FROM trades WHERE id=? AND user_id=? AND status='open'",
                          (trade_id, u["id"])).fetchone()
        if not trade:
            abort(404)
        if trade["expires_at"]:
            flash("Timed paper trades settle automatically when their selected timer expires.", "error")
            return redirect(url_for("trade"))
        # Compatibility for open positions created by older versions of the app.
        exit_price = demo_price(trade["symbol"])
        direction = 1 if trade["side"] == "BUY" else -1
        pnl_cents = round((exit_price - trade["entry_price"]) * trade["quantity"] * direction * 100)
        reserve = cents(Decimal(str(trade["entry_price"])) * Decimal(str(trade["quantity"])))
        returned = max(0, reserve + pnl_cents)
        c.execute("UPDATE users SET balance_cents=balance_cents+? WHERE id=?", (returned, u["id"]))
        c.execute("UPDATE trades SET exit_price=?,pnl_cents=?,status='closed',closed_at=? WHERE id=?",
                  (exit_price, pnl_cents, int(time.time()), trade_id))
        save_receipt_balance(c, trade_id, u["id"])
        c.execute("INSERT INTO ledger(user_id,kind,amount_cents,note,created_at) VALUES(?,?,?,?,?)",
                  (u["id"], "Legacy trade settlement", returned, f"Trade #{trade_id}; P/L {money(pnl_cents)}", int(time.time())))
    flash(f"Legacy position closed. Virtual P/L: {money(pnl_cents)}.", "success")
    return redirect(url_for("trade", receipt=trade_id))

@app.route("/record")
@login_required
def record():
    # Keep old bookmarks working; results now live in the Trade tab.
    return redirect(url_for("admin") if current_user()["role"] == "admin" else url_for("trade"))

@app.route("/kyc", methods=["GET", "POST"])
@login_required
def kyc():
    u = current_user()
    if request.method == "POST":
        try:
            legal_name = request.form.get("legal_name", "").strip()
            id_number = request.form.get("id_number", "").strip()
            phone_number = request.form.get("phone_number", "").strip()
            dob = request.form.get("dob", "")
            if (not legal_name or len(legal_name) > 100 or not id_number or len(id_number) > 60
                    or not phone_number or len(phone_number) > 25 or not dob):
                raise ValueError("Complete all identity fields, including your phone number.")
            # Only genuine identity documents may be submitted for real verification.
            front = save_upload(request.files.get("front"), u["id"], "front")
            back = save_upload(request.files.get("back"), u["id"], "back")
            with db() as c:
                existing = c.execute("SELECT status FROM kyc WHERE user_id=?", (u["id"],)).fetchone()
                if existing and existing["status"] == "approved":
                    raise ValueError("Your identity verification is already approved.")
                c.execute("""INSERT INTO kyc(user_id,legal_name,id_number,phone_number,date_of_birth,front_file,back_file,status,submitted_at)
                             VALUES(?,?,?,?,?,?,?, 'pending',?)
                             ON CONFLICT(user_id) DO UPDATE SET legal_name=excluded.legal_name,
                             id_number=excluded.id_number,phone_number=excluded.phone_number,
                             date_of_birth=excluded.date_of_birth,
                             front_file=excluded.front_file,back_file=excluded.back_file,
                             status='pending',submitted_at=excluded.submitted_at,reviewed_at=NULL,reviewer_note=NULL""",
                          (u["id"], legal_name, id_number, phone_number, dob, front, back, int(time.time())))
            flash("KYC submitted. Trading remains locked until admin review.", "success")
            return redirect(url_for("dashboard"))
        except ValueError as e:
            flash(str(e), "error")
    with db() as c:
        row = c.execute("SELECT * FROM kyc WHERE user_id=?", (u["id"],)).fetchone()
    return render_template("kyc.html", kyc=row)

@app.route("/admin")
@admin_required
def admin():
    with db() as c:
        users = c.execute("SELECT id,username,role,active,balance_cents,membership_level,account_type,mm_uid,created_at FROM users ORDER BY id").fetchall()
        pending = c.execute("""SELECT k.*,u.username FROM kyc k JOIN users u ON u.id=k.user_id
                               WHERE k.status='pending' ORDER BY k.submitted_at""").fetchall()
        ledger = c.execute("""SELECT l.*,u.username FROM ledger l JOIN users u ON u.id=l.user_id
                              ORDER BY l.id DESC LIMIT 25""").fetchall()
        wallet_pending = c.execute("""SELECT wr.*,u.username FROM wallet_requests wr
                                      JOIN users u ON u.id=wr.user_id
                                      WHERE wr.status='pending' ORDER BY wr.created_at""").fetchall()
        chat_threads = c.execute("""SELECT u.id AS customer_id, u.username,
                                           MAX(m.id) AS latest_message_id,
                                           MAX(m.created_at) AS latest_message_at
                                    FROM users u
                                    LEFT JOIN wallet_messages m ON m.user_id=u.id
                                    WHERE u.role='customer'
                                    GROUP BY u.id, u.username
                                    ORDER BY COALESCE(MAX(m.created_at), u.created_at) DESC""").fetchall()
        # Opening the inbox marks incoming customer messages as read.
        c.execute("""UPDATE wallet_messages SET read_at=?
                     WHERE sender_id IN (SELECT id FROM users WHERE role='customer')
                       AND read_at IS NULL""", (int(time.time()),))
        chat_messages = {}
        for thread in chat_threads:
            chat_messages[thread["customer_id"]] = c.execute(
                """SELECT m.*,sender.username AS sender_name,sender.role AS sender_role
                   FROM wallet_messages m JOIN users sender ON sender.id=m.sender_id
                   WHERE m.user_id=? ORDER BY m.id DESC LIMIT 30""",
                (thread["customer_id"],)).fetchall()
    demo_scenario, demo_scenario_started_at = get_demo_scenario()
    return render_template("admin.html", users=users, pending=pending, ledger=ledger,
                           wallet_pending=wallet_pending, chat_threads=chat_threads,
                           chat_messages=chat_messages, market_open=market_is_open(),
                           demo_scenario=demo_scenario,
                           demo_scenario_started_at=demo_scenario_started_at)
@app.post("/admin/market")
@admin_required
def admin_market():
    action = request.form.get("action")
    if action not in ("open", "close"):
        abort(400)
    value = "1" if action == "open" else "0"
    now = int(time.time())
    with db() as c:
        c.execute("""INSERT INTO platform_settings(setting_key,setting_value)
                     VALUES('trading_enabled',?)
                     ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value""", (value,))
        c.execute("""INSERT INTO admin_audit_log(admin_id,action,details,created_at)
                     VALUES(?,?,?,?)""",
                  (current_user()["id"], "market_" + action,
                   "New paper trades " + ("enabled" if action == "open" else "disabled"),
                   now))
    flash("Market is now " + ("OPEN. New paper trades are allowed." if action == "open" else "CLOSED. New paper trades are blocked."), "success")
    return redirect(url_for("admin") + "#market-control")


@app.post("/admin/demo-scenario")
@admin_required
def admin_demo_scenario():
    action = request.form.get("action", "")
    if action not in ("rising", "sideways", "falling", "reset"):
        abort(400)
    scenario = "baseline" if action == "reset" else action
    now = int(time.time())
    with db() as c:
        for key, value in (("demo_scenario", scenario), ("demo_scenario_started_at", str(now))):
            c.execute("""INSERT INTO platform_settings(setting_key,setting_value)
                         VALUES(?,?) ON CONFLICT(setting_key)
                         DO UPDATE SET setting_value=excluded.setting_value""", (key, value))
        c.execute("""INSERT INTO admin_audit_log(admin_id,action,details,created_at)
                     VALUES(?,?,?,?)""",
                  (current_user()["id"], "demo_scenario_" + action,
                   "Demo/Test accounts only; scenario=" + scenario, now))
    label = "BASELINE PAPER FEED" if scenario == "baseline" else scenario.upper()
    flash(f"Demo/Test simulator set to {label}. Normal Member accounts are not affected.", "success")
    return redirect(url_for("admin") + "#demo-market-simulator")


@app.post("/admin/customer/<int:user_id>/account-type")
@admin_required
def customer_account_type(user_id):
    account_type = request.form.get("account_type", "")
    if account_type not in ("member", "test"):
        abort(400)
    with db() as c:
        customer = c.execute("SELECT id,role,username FROM users WHERE id=?", (user_id,)).fetchone()
        if not customer or customer["role"] != "customer":
            abort(404)
        c.execute("UPDATE users SET account_type=? WHERE id=?", (account_type, user_id))
        c.execute("""INSERT INTO admin_audit_log(admin_id,action,details,created_at)
                     VALUES(?,?,?,?)""",
                  (current_user()["id"], "customer_account_type",
                   f"{customer['username']} set to {account_type}", int(time.time())))
    flash(f"{customer['username']} account type updated to {'Demo/Test' if account_type == 'test' else 'Member'}.", "success")
    return redirect(url_for("admin") + "#customers")


@app.post("/me/profile")
@login_required
def update_profile():
    u = current_user()
    display_name = request.form.get("display_name", "").strip()
    if not 2 <= len(display_name) <= 40:
        flash("Display name must be between 2 and 40 characters.", "error")
    else:
        with db() as c:
            c.execute("UPDATE users SET display_name=? WHERE id=?", (display_name, u["id"]))
        flash("Profile display name updated.", "success")
    return redirect(url_for("me"))


@app.post("/admin/customer/<int:user_id>/status")
@admin_required
def customer_status(user_id):
    action = request.form.get("action")

    if action not in ("block", "unblock"):
        abort(400)

    with db() as c:
        user = c.execute(
            "SELECT * FROM users WHERE id=? AND role='customer'",
            (user_id,)
        ).fetchone()

        if not user:
            abort(404)

        active = 0 if action == "block" else 1

        c.execute(
            "UPDATE users SET active=? WHERE id=?",
            (active, user_id)
        )

        c.execute(
            """INSERT INTO admin_audit_log
            (admin_id, action, details, created_at)
            VALUES (?, ?, ?, ?)""",
            (current_user()["id"], action,
             user["username"], int(time.time()))
        )

    flash(f"Customer {action} successful.", "success")
    return redirect(url_for("admin"))


@app.post("/admin/customer/<int:user_id>/delete")
@admin_required
def delete_customer(user_id):
    files_to_delete = []

    with db() as c:
        user = c.execute(
            "SELECT * FROM users WHERE id=? AND role='customer'",
            (user_id,)
        ).fetchone()

        if not user:
            abort(404)

        kyc = c.execute(
            "SELECT front_file, back_file FROM kyc WHERE user_id=?",
            (user_id,)
        ).fetchone()

        if kyc:
            files_to_delete = [
                UPLOAD_DIR / Path(kyc["front_file"]).name,
                UPLOAD_DIR / Path(kyc["back_file"]).name
            ]

        username = user["username"]

        # Remove dependent customer records
        c.execute("DELETE FROM wallet_messages WHERE user_id=? OR sender_id=?",
                  (user_id, user_id))
        c.execute("DELETE FROM wallet_requests WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM ledger WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM trades WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM kyc WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM login_attempts WHERE username=?", (username,))

        c.execute(
            """INSERT INTO admin_audit_log
            (admin_id, action, details, created_at)
            VALUES (?, ?, ?, ?)""",
            (current_user()["id"], "delete_customer",
             username, int(time.time()))
        )

        c.execute("DELETE FROM users WHERE id=?", (user_id,))

    for file_path in files_to_delete:
        if file_path.is_file():
            file_path.unlink()

    flash(f"Customer {username} deleted.", "success")
    return redirect(url_for("admin"))
@app.post("/admin/balance")
@admin_required
def admin_balance():
    member_uid = request.form.get("customer_uid", "").strip()
    action = request.form.get("action")
    note = request.form.get("note", "").strip()[:160]
    try:
        if len(member_uid) != 4 or not member_uid.isascii() or not member_uid.isdigit():
            raise ValueError("Enter the customer's four-digit UID.")
        amount = cents(request.form.get("amount", ""))
        if amount <= 0 or amount > 10000000000 or action not in ("credit", "debit"):
            raise ValueError("Invalid amount or adjustment.")
        delta = amount if action == "credit" else -amount
        admin_id = current_user()["id"]
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            target = c.execute("SELECT * FROM users WHERE mm_uid=? AND role='customer'", (member_uid,)).fetchone()
            if not target:
                raise ValueError("Customer UID not found.")
            if target["balance_cents"] + delta < 0:
                raise ValueError("Cannot make virtual balance negative.")
            c.execute("UPDATE users SET balance_cents=balance_cents+? WHERE id=?", (delta, target["id"]))
            c.execute("INSERT INTO ledger(user_id,admin_id,kind,amount_cents,note,created_at) VALUES(?,?,?,?,?,?)",
                      (target["id"], admin_id, "Admin " + action, delta,
                       f"UID {member_uid} · {note or 'Virtual balance adjustment'}", int(time.time())))
        flash(f"Virtual balance updated for UID {member_uid}.", "success")
    except ValueError as e:
        flash(str(e) or "Invalid amount.", "error")
    return redirect(url_for("admin"))

@app.post("/admin/wallet/<int:request_id>")
@admin_required
def review_wallet_request(request_id):
    decision = request.form.get("decision")
    note = request.form.get("note", "").strip()[:250]
    if decision not in ("approved", "rejected"):
        abort(400)
    with db() as c:
        req = c.execute("SELECT * FROM wallet_requests WHERE id=? AND status='pending'",
                        (request_id,)).fetchone()
        if not req:
            abort(404)
        user = c.execute("SELECT * FROM users WHERE id=?", (req["user_id"],)).fetchone()
        if not user:
            abort(404)
        if decision == "approved":
            delta = req["amount_cents"] if req["request_type"] == "deposit" else -req["amount_cents"]
            if user["balance_cents"] + delta < 0:
                flash("Cannot approve withdrawal: customer virtual balance is now insufficient.", "error")
                return redirect(url_for("admin"))
            c.execute("UPDATE users SET balance_cents=balance_cents+? WHERE id=?",
                      (delta, req["user_id"]))
            c.execute("""INSERT INTO ledger(user_id,admin_id,kind,amount_cents,note,created_at)
                         VALUES(?,?,?,?,?,?)""",
                      (req["user_id"], current_user()["id"],
                       "Virtual " + req["request_type"].title(),
                       delta, f"{req['channel']} · Request #{request_id}", int(time.time())))
        c.execute("""UPDATE wallet_requests SET status=?,reviewed_at=?,reviewer_note=?
                     WHERE id=?""",
                  (decision, int(time.time()), note, request_id))
        admin_id = current_user()["id"]
        message = f"{req['request_type'].title()} request #{request_id} was {decision.upper()}."
        if note:
            message += f" Admin note: {note}"
        c.execute("INSERT INTO wallet_messages(user_id,sender_id,body,created_at) VALUES(?,?,?,?)",
                  (req["user_id"], admin_id, message, int(time.time())))
    flash(f"Wallet request #{request_id} {decision}.", "success")
    return redirect(url_for("admin"))


@app.post("/admin/kyc/<int:kyc_id>")
@admin_required
def review_kyc(kyc_id):
    decision = request.form.get("decision")
    note = request.form.get("note", "").strip()[:250]
    if decision not in ("approved", "rejected"):
        abort(400)
    with db() as c:
        row = c.execute("SELECT * FROM kyc WHERE id=?", (kyc_id,)).fetchone()
        if not row:
            abort(404)
        c.execute("UPDATE kyc SET status=?,reviewed_at=?,reviewer_note=? WHERE id=?",
                  (decision, int(time.time()), note, kyc_id))
    flash(f"KYC marked {decision}.", "success")
    return redirect(url_for("admin"))

@app.route("/admin/kyc-file/<int:kyc_id>/<side>")
@admin_required
def kyc_file(kyc_id, side):
    if side not in ("front", "back"):
        abort(404)
    with db() as c:
        row = c.execute(f"SELECT {side}_file FROM kyc WHERE id=?", (kyc_id,)).fetchone()
    if not row:
        abort(404)
    return send_from_directory(UPLOAD_DIR, row[0], as_attachment=False)

@app.get("/chat-media/<path:filename>")
@login_required
def chat_media(filename):
    user = current_user()
    with db() as c:
        row = c.execute("SELECT user_id FROM wallet_messages WHERE attachment_file=?", (filename,)).fetchone()
    if not row:
        abort(404)
    if user["role"] != "admin" and row["user_id"] != user["id"]:
        abort(404)
    response = send_from_directory(UPLOAD_DIR, filename, as_attachment=False)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.get("/api/market")
@login_required
def market_api():
    symbol = request.args.get("symbol", "XAUUSD")
    tf = request.args.get("tf", "60")

    if symbol not in ASSETS or tf not in ("15", "60", "300"):
        abort(400)

    u = current_user()
    is_test_account = bool(u and u["account_type"] == "test")
    if is_test_account:
        scenario, started_at = get_demo_scenario()
        price_fn = lambda sym, stamp=None: demo_test_price(sym, stamp, scenario, started_at)
        feed = f"DEMO/TEST SIMULATOR · {scenario.upper()} · NOT LIVE"
    else:
        # Admin scenario controls are never read for normal Member accounts.
        price_fn = demo_price
        feed = "BASELINE SIMULATED PAPER FEED · NOT LIVE"
    price = price_fn(symbol)

    return jsonify({
        "symbol": symbol,
        "price": price,
        "candles": get_candles(symbol, int(tf), 80, price_fn=price_fn),
        "feed": feed,
        "account_type": "test" if is_test_account else "member",
        "market_open": market_is_open()
    })

def create_admin():
    import getpass
    username = input("Admin username (3-32 chars): ").strip()
    pin = getpass.getpass("Admin 6-digit PIN (hidden): ")
    if not 3 <= len(username) <= 32 or not all(ch.isalnum() or ch in "._-" for ch in username) or not pin.isdigit() or len(pin) != 6:
        raise SystemExit("Username or PIN format invalid.")
    try:
        with db() as c:
            c.execute("INSERT INTO users(username,pin_hash,role,created_at) VALUES(?,?, 'admin',?)",
                      (username, generate_password_hash(pin), int(time.time())))
        print("Admin account created.")
    except sqlite3.IntegrityError:
        print("Username already exists.")

if __name__ == "__main__":
    init_db()
    if os.environ.get("CREATE_ADMIN") == "1":
        create_admin()
    else:
        app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5004")), debug=False)
