"""여러 곳에서 쓰는 공통 함수"""
import base64
import json
import re
import time
from datetime import datetime, timedelta, timezone

from . import config
from .db import db, LOCK
from .errors import ApiError
from .events import emit

KST = timezone(timedelta(hours=9))
DAY = config.DAY
NICK_TOKEN = "{닉네임}"


# ───────────── 설정 · 시간 ─────────────
def setting(key, default=None):
    with LOCK:                     # 요청 시작(시간 계산)처럼 잠금 밖에서 불릴 때도 연결을 혼자 쓰게
        row = db.one("SELECT value FROM settings WHERE key=?", key)
    return row["value"] if row else default


def set_setting(key, value):
    db.execute("INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, str(value)))


def policy():
    return {k: int(setting(k, v)) for k, v in config.DEFAULT_POLICY.items()}


def time_offset():
    return float(setting("time_offset", 0)) if config.DEV_TOOLS else 0.0


def now():
    return time.time() + time_offset()


def fmt_time(ts):
    lt = datetime.fromtimestamp(ts, KST)
    return f"{'오전' if lt.hour < 12 else '오후'} {lt.hour % 12 or 12}:{lt.minute:02d}"


def fmt_date(ts):
    lt = datetime.fromtimestamp(ts, KST)
    return f"{lt.month}월 {lt.day}일 {fmt_time(ts)}"


def day_key(ts):
    return datetime.fromtimestamp(ts, KST).strftime("%Y-%m-%d")


def count_chars(text):
    return len(re.sub(r"\s", "", text or ""))


def display(u):
    return u["display_name"] or u["username"]


def avatar_url(kind, row):
    has = row.get("has_avatar") if "has_avatar" in row else row.get("avatar")
    return f"/img/{kind}/{row['id']}?v={row['avatar_ver']}" if has else None


# ───────────── 메시지 버전 번호 (바뀐 것만 다시 받기) ─────────────
_rev = {"v": None}


def next_rev():
    with LOCK:
        if _rev["v"] is None:
            _rev["v"] = db.val("SELECT COALESCE(MAX(rev),0) FROM messages") or 0
        _rev["v"] += 1
        return _rev["v"]


def reset_rev():
    _rev["v"] = None


def bump(message_id):
    db.run("UPDATE messages SET rev=? WHERE id=?", next_rev(), message_id)


# ───────────── 감사 기록 ─────────────
def audit(text, t, actor=None, action=None, target_type=None, target_id=None, ip=None):
    """관리자 작업·자동 제재 기록. actor 가 없으면 시스템이 한 일"""
    db.execute("INSERT INTO audit(text,created_at,actor_id,action,target_type,target_id,ip) VALUES (?,?,?,?,?,?,?)",
               (text, t, actor["id"] if actor else None, action, target_type, target_id, ip))


# ───────────── 알림 ─────────────
DEFAULT_PREFS = {"messages": True, "warnings": True, "expiry": True, "sound": False, "browser": False}
PREF_KIND = {"expiry": "expiry", "warning": "warnings"}   # 끌 수 있는 알림 종류 → 설정 이름


def prefs_of(u):
    try:
        p = json.loads(u.get("notify_prefs") or "{}")
    except ValueError:
        p = {}
    return {k: bool(p.get(k, v)) for k, v in DEFAULT_PREFS.items()}


def notify(user_id, text, t, kind="info", link=None, dedupe=None):
    """알림 저장 + 실시간 전달. 같은 dedupe 값은 한 번만. 환불·정지 알림은 끌 수 없다."""
    pref = PREF_KIND.get(kind)
    if pref:
        u = db.one("SELECT notify_prefs FROM users WHERE id=?", user_id)
        if u and not prefs_of(u)[pref]:
            return False
    if dedupe and db.val("SELECT 1 FROM notifications WHERE user_id=? AND dedupe_key=?", user_id, dedupe):
        return False
    db.execute("INSERT INTO notifications(user_id,text,created_at,kind,link,dedupe_key) VALUES (?,?,?,?,?,?)",
               (user_id, text, t, kind, link, dedupe))
    emit([f"user:{user_id}"], {"type": "notification", "kind": kind, "text": text, "link": link})
    return True


# ───────────── 이미지 ─────────────
PNG_SIG, JPG_SIG = bytes.fromhex("89504e47"), bytes.fromhex("ffd8ff")


def decode_image(data_url, max_bytes=800_000):
    """프로필 사진 dataURL(JPEG/PNG) -> bytes"""
    m = re.fullmatch(r"data:image/(?:png|jpeg);base64,([A-Za-z0-9+/=]+)", data_url or "")
    if not m:
        raise ApiError(400, "이미지 형식이 올바르지 않습니다.")
    try:
        img = base64.b64decode(m.group(1), validate=True)
    except ValueError:
        raise ApiError(400, "이미지 형식이 올바르지 않습니다.")
    if len(img) > max_bytes or not (img[:4] == PNG_SIG or img[:3] == JPG_SIG):
        raise ApiError(400, "이미지가 너무 크거나 지원하지 않는 형식입니다.")
    return img
