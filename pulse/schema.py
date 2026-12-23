"""테이블 구조와 이전(migration).

- 처음 만들 때는 CREATE TABLE IF NOT EXISTS.
- 예전 DB에 없는 열은 COLUMNS 에서 찾아 ALTER TABLE 로 붙인다 (기존 데이터는 그대로).
- 한 번만 해야 하는 데이터 정리는 MIGRATIONS 에 이름을 붙여 settings('migrations')에 기록한다.
"""
import json

from .db import db

TABLES = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS agencies (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
  status TEXT NOT NULL DEFAULT 'active', banned_at REAL, ban_reason TEXT);
CREATE TABLE IF NOT EXISTS idols (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, agency_id INTEGER,
  price INTEGER NOT NULL DEFAULT 4500, color TEXT NOT NULL DEFAULT '#8b5cf6',
  joined_at REAL NOT NULL, status TEXT NOT NULL DEFAULT 'active', banned_at REAL, ban_reason TEXT);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
  pw_salt TEXT NOT NULL, pw_hash TEXT NOT NULL, created_at REAL NOT NULL,
  display_name TEXT, provider TEXT NOT NULL DEFAULT 'local',
  role TEXT NOT NULL DEFAULT 'fan', idol_id INTEGER);
CREATE TABLE IF NOT EXISTS auth_sessions (
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, scope TEXT NOT NULL DEFAULT 'full',
  created_at REAL NOT NULL, expires_at REAL NOT NULL, last_seen_at REAL NOT NULL,
  ip TEXT, user_agent TEXT, acting_user_id INTEGER);
CREATE TABLE IF NOT EXISTS social_accounts (
  provider TEXT NOT NULL, provider_uid TEXT NOT NULL, user_id INTEGER NOT NULL,
  PRIMARY KEY (provider, provider_uid));
CREATE TABLE IF NOT EXISTS subscriptions (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, idol_id INTEGER NOT NULL,
  amount INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'active',
  started_at REAL NOT NULL, expires_at REAL NOT NULL, ended_at REAL);
CREATE TABLE IF NOT EXISTS payments (
  id INTEGER PRIMARY KEY, subscription_id INTEGER NOT NULL, user_id INTEGER NOT NULL, idol_id INTEGER NOT NULL,
  amount INTEGER NOT NULL, method TEXT NOT NULL DEFAULT 'test', status TEXT NOT NULL DEFAULT 'paid',
  refunded_amount INTEGER NOT NULL DEFAULT 0, paid_at REAL NOT NULL, updated_at REAL NOT NULL, provider_ref TEXT);
CREATE TABLE IF NOT EXISTS refunds (
  id INTEGER PRIMARY KEY, subscription_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
  idol_id INTEGER NOT NULL, amount INTEGER NOT NULL, reason TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sanctions (
  id INTEGER PRIMARY KEY, target_type TEXT NOT NULL, target_id INTEGER NOT NULL, target_name TEXT NOT NULL,
  kind TEXT NOT NULL, reason TEXT NOT NULL, created_at REAL NOT NULL, actor_id INTEGER, parent_id INTEGER,
  refund_count INTEGER NOT NULL DEFAULT 0, refund_amount INTEGER NOT NULL DEFAULT 0,
  lifted_at REAL, lifted_by INTEGER, lift_reason TEXT);
CREATE TABLE IF NOT EXISTS appeals (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, target TEXT NOT NULL, idol_id INTEGER, sanction_id INTEGER,
  message TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', admin_note TEXT,
  created_at REAL NOT NULL, decided_at REAL, decided_by INTEGER);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY, idol_id INTEGER NOT NULL, sender TEXT NOT NULL, user_id INTEGER,
  kind TEXT NOT NULL DEFAULT 'text', content TEXT NOT NULL DEFAULT '', emoticon_id INTEGER,
  char_count INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS media (
  id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL, kind TEXT NOT NULL, mime TEXT NOT NULL,
  size INTEGER NOT NULL, data BLOB NOT NULL, duration REAL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS reactions (
  message_id INTEGER NOT NULL, user_id INTEGER NOT NULL, kind TEXT NOT NULL, created_at REAL NOT NULL,
  PRIMARY KEY (message_id, user_id));
CREATE TABLE IF NOT EXISTS pins (
  user_id INTEGER NOT NULL, message_id INTEGER NOT NULL, created_at REAL NOT NULL,
  PRIMARY KEY (user_id, message_id));
CREATE TABLE IF NOT EXISTS room_state (
  user_id INTEGER NOT NULL, idol_id INTEGER NOT NULL, last_read_id INTEGER NOT NULL DEFAULT 0,
  muted INTEGER NOT NULL DEFAULT 0, favorite INTEGER NOT NULL DEFAULT 0, pinned INTEGER NOT NULL DEFAULT 0,
  updated_at REAL NOT NULL DEFAULT 0, PRIMARY KEY (user_id, idol_id));
CREATE TABLE IF NOT EXISTS emoticons (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, name TEXT NOT NULL,
  image BLOB NOT NULL, created_at REAL NOT NULL, deleted INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, text TEXT NOT NULL,
  created_at REAL NOT NULL, read INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, text TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS fan_profiles (
  user_id INTEGER NOT NULL, idol_id INTEGER NOT NULL, nickname TEXT NOT NULL,
  PRIMARY KEY (user_id, idol_id));
CREATE TABLE IF NOT EXISTS profanity_log (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, idol_id INTEGER, created_at REAL NOT NULL)
"""

# 예전 DB에 없을 수 있는 열 (없으면 붙인다)
COLUMNS = {
    "users": [("avatar", "BLOB"), ("bio", "TEXT"), ("avatar_ver", "INTEGER NOT NULL DEFAULT 0"),
              ("muted_until", "REAL"), ("pw_iter", "INTEGER NOT NULL DEFAULT 120000"),
              ("is_demo", "INTEGER NOT NULL DEFAULT 0"), ("notify_prefs", "TEXT"), ("last_login_at", "REAL")],
    "idols": [("avatar", "BLOB"), ("bio", "TEXT"), ("avatar_ver", "INTEGER NOT NULL DEFAULT 0"),
              ("is_demo", "INTEGER NOT NULL DEFAULT 0"), ("pinned_message_id", "INTEGER")],
    "agencies": [("is_demo", "INTEGER NOT NULL DEFAULT 0")],
    "messages": [("edited_at", "REAL"), ("deleted", "INTEGER NOT NULL DEFAULT 0"), ("media_id", "INTEGER"),
                 ("reply_to", "INTEGER"), ("client_id", "TEXT"), ("rev", "INTEGER NOT NULL DEFAULT 0"),
                 ("deleted_by", "TEXT"), ("auto", "INTEGER NOT NULL DEFAULT 0")],
    "subscriptions": [("renewed_from", "INTEGER")],
    "refunds": [("payment_id", "INTEGER"), ("sanction_id", "INTEGER"), ("status", "TEXT NOT NULL DEFAULT 'completed'"),
                ("completed_at", "REAL")],
    "notifications": [("kind", "TEXT NOT NULL DEFAULT 'info'"), ("link", "TEXT"), ("dedupe_key", "TEXT")],
    "audit": [("actor_id", "INTEGER"), ("action", "TEXT"), ("target_type", "TEXT"), ("target_id", "INTEGER"),
              ("ip", "TEXT")],
}

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_msg_idol ON messages(idol_id, created_at);
CREATE INDEX IF NOT EXISTS idx_msg_idol_id ON messages(idol_id, id);
CREATE INDEX IF NOT EXISTS idx_msg_rev ON messages(idol_id, rev);
CREATE INDEX IF NOT EXISTS idx_msg_user ON messages(user_id, sender);
CREATE UNIQUE INDEX IF NOT EXISTS ux_msg_client ON messages(user_id, client_id) WHERE client_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_sub_user ON subscriptions(user_id, idol_id);
CREATE INDEX IF NOT EXISTS idx_sub_idol ON subscriptions(idol_id, status);
CREATE INDEX IF NOT EXISTS idx_pay_sub ON payments(subscription_id);
CREATE INDEX IF NOT EXISTS idx_refund_user ON refunds(user_id);
CREATE INDEX IF NOT EXISTS idx_refund_idol ON refunds(idol_id);
CREATE INDEX IF NOT EXISTS idx_noti_user ON notifications(user_id, id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_noti_dedupe ON notifications(user_id, dedupe_key) WHERE dedupe_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_session_user ON auth_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_reaction_msg ON reactions(message_id);
CREATE INDEX IF NOT EXISTS idx_media_owner ON media(owner_id);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit(created_at);
CREATE INDEX IF NOT EXISTS idx_profanity_user ON profanity_log(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_appeal_user ON appeals(user_id, status);
CREATE INDEX IF NOT EXISTS idx_sanction_target ON sanctions(target_type, target_id)
"""


def _done():
    row = db.one("SELECT value FROM settings WHERE key='migrations'")
    return set(json.loads(row["value"])) if row else set()


def _mark(names):
    db.execute("INSERT INTO settings(key,value) VALUES ('migrations',?) "
               "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(sorted(names)),))


# ───────────── 한 번만 하는 데이터 정리 ─────────────
def m_payments():
    """예전 구독마다 결제 기록을 만든다 (결제 상태와 환불 상태를 따로 관리하기 위해)"""
    for s in db.all("SELECT s.* FROM subscriptions s WHERE NOT EXISTS "
                    "(SELECT 1 FROM payments p WHERE p.subscription_id=s.id)"):
        refunded = db.val("SELECT COALESCE(SUM(amount),0) FROM refunds WHERE subscription_id=?", s["id"])
        status = "refunded" if refunded >= s["amount"] and refunded else ("partially_refunded" if refunded else "paid")
        db.insert("INSERT INTO payments(subscription_id,user_id,idol_id,amount,method,status,refunded_amount,paid_at,updated_at) "
                  "VALUES (?,?,?,?,?,?,?,?,?)", s["id"], s["user_id"], s["idol_id"], s["amount"], "test", status,
                  refunded, s["started_at"], s["ended_at"] or s["started_at"])
    for r in db.all("SELECT id, subscription_id, created_at FROM refunds WHERE payment_id IS NULL"):
        pid = db.val("SELECT id FROM payments WHERE subscription_id=? ORDER BY id LIMIT 1", r["subscription_id"])
        db.run("UPDATE refunds SET payment_id=?, completed_at=COALESCE(completed_at, created_at) WHERE id=?", pid, r["id"])


def m_sanctions():
    """예전에 정지된 아티스트·소속사에 정지 기록을 만든다"""
    for a in db.all("SELECT * FROM agencies WHERE status='banned'"):
        if not db.val("SELECT 1 FROM sanctions WHERE target_type='agency' AND target_id=?", a["id"]):
            db.insert("INSERT INTO sanctions(target_type,target_id,target_name,kind,reason,created_at) VALUES (?,?,?,?,?,?)",
                      "agency", a["id"], a["name"], "manual" if (a["ban_reason"] or "").startswith("관리자") else "cascade",
                      a["ban_reason"] or "", a["banned_at"] or 0)
    for i in db.all("SELECT * FROM idols WHERE status='banned'"):
        if db.val("SELECT 1 FROM sanctions WHERE target_type='idol' AND target_id=?", i["id"]):
            continue
        reason = i["ban_reason"] or ""
        kind = "manual" if reason.startswith("관리자") else "auto" if "활동 기준" in reason and "소속" not in reason else "cascade"
        rows = db.all("SELECT id, amount FROM refunds WHERE idol_id=? AND sanction_id IS NULL", i["id"])
        sid = db.insert("INSERT INTO sanctions(target_type,target_id,target_name,kind,reason,created_at,refund_count,refund_amount) "
                        "VALUES (?,?,?,?,?,?,?,?)", "idol", i["id"], i["name"], kind, reason, i["banned_at"] or 0,
                        len(rows), sum(r["amount"] for r in rows))
        db.run("UPDATE refunds SET sanction_id=? WHERE idol_id=? AND sanction_id IS NULL", sid, i["id"])


def m_rev():
    db.run("UPDATE messages SET rev=id WHERE rev=0")


def m_drop_plain_sessions():
    """예전 sessions 표는 로그인 값을 그대로 저장했다. 해시로 저장하는 auth_sessions 로 바꾸고 지운다."""
    if "sessions" in db.tables():
        db.execute("DROP TABLE sessions")


def m_auto_flag():
    """시연 자동 답장(활동 글자 수 0)을 구분해 둔다"""
    db.run("UPDATE messages SET auto=1 WHERE sender='idol' AND char_count=0 AND kind='text' AND content<>''")


def m_demo_flags():
    from . import demo
    names = list(demo.DEMO_LOGINS)
    q = ",".join("?" * len(names))
    db.run(f"UPDATE users SET is_demo=1 WHERE username IN ({q})", *names)
    db.run(f"UPDATE idols SET is_demo=1 WHERE id IN (SELECT idol_id FROM users WHERE is_demo=1 AND idol_id IS NOT NULL)")
    db.run("UPDATE agencies SET is_demo=1 WHERE name IN ('스타라이트 엔터','블루문 레이블','잠수 엔터')")


MIGRATIONS = [("payments_v1", m_payments), ("sanctions_v1", m_sanctions), ("rev_v1", m_rev),
              ("auto_flag_v1", m_auto_flag), ("drop_plain_sessions_v1", m_drop_plain_sessions),
              ("demo_flags_v1", m_demo_flags)]


def migrate():
    db.script(TABLES)
    for table, cols in COLUMNS.items():
        have = db.columns(table)
        for col, typ in cols:
            if col not in have:
                db.execute(db.ddl(f"ALTER TABLE {table} ADD COLUMN {col} {typ}"))
    db.script(INDEXES)
    db.commit()
    done = _done()
    for name, fn in MIGRATIONS:
        if name not in done:
            fn()
            done.add(name)
            _mark(done)
            db.commit()


# 백업·이전 순서 (참조되는 표가 먼저)
TABLE_ORDER = ["settings", "agencies", "idols", "users", "social_accounts", "subscriptions", "payments",
               "sanctions", "refunds", "appeals", "media", "emoticons", "messages", "reactions", "pins",
               "room_state", "notifications", "audit", "fan_profiles", "profanity_log", "auth_sessions"]
