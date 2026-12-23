"""계정 만들기 · 관리자 계정 준비"""
import secrets

from . import config
from .core import audit, now
from .db import db
from .security import new_hash


def make_user(username, pw, role="fan", idol_id=None, display=None, provider="local", t=None, is_demo=0):
    """pw 가 None 이면 비밀번호로 로그인할 수 없는 계정 (소셜 로그인·시연 방문자)"""
    salt, ph, it = new_hash(pw) if pw else ("", "", config.PBKDF2_ITERATIONS)
    return db.insert("INSERT INTO users(username,pw_salt,pw_hash,pw_iter,created_at,display_name,provider,role,idol_id,is_demo) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?)", username, salt, ph, it, t or now(), display, provider, role,
                     idol_id, is_demo)


def set_password(user_id, pw):
    salt, ph, it = new_hash(pw)
    db.run("UPDATE users SET pw_salt=?, pw_hash=?, pw_iter=? WHERE id=?", salt, ph, it, user_id)


def ensure_admin(t):
    """관리자 계정: 비밀번호는 ADMIN_PASSWORD 환경변수로만 정한다 (기본값 없음).
    값이 없으면(시연 서버) 비밀번호 로그인을 막고 구글 로그인만 쓸 수 있다."""
    row = db.one("SELECT * FROM users WHERE username=?", config.ADMIN_EMAIL)
    if not row:
        uid = make_user(config.ADMIN_EMAIL, config.ADMIN_PASSWORD, role="admin", display="관리자", t=t)
        audit("[관리자 계정] 처음 만듦", t, action="admin_create", target_type="user", target_id=uid)
        return
    if row["role"] != "admin":
        db.run("UPDATE users SET role='admin' WHERE id=?", row["id"])
    from .security import verify_pw
    if config.ADMIN_PASSWORD:
        if not verify_pw(row, config.ADMIN_PASSWORD) or (row.get("pw_iter") or 0) != config.PBKDF2_ITERATIONS:
            set_password(row["id"], config.ADMIN_PASSWORD)     # 환경변수를 바꾸면 그대로 따라감
    elif row["pw_hash"]:
        db.run("UPDATE users SET pw_hash='', pw_salt='' WHERE id=?", row["id"])
        db.run("DELETE FROM auth_sessions WHERE user_id=?", row["id"])


def admin_fan_name():
    return config.ADMIN_EMAIL.split("@")[0] + "_fan"


def random_username(prefix):
    return f"{prefix}_{secrets.token_hex(4)}"
