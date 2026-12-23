"""비밀번호 · 로그인 유지 · 요청 속도 제한"""
import hashlib
import re
import secrets
import threading
import time

from . import config
from .db import db
from .errors import ApiError

# ───────────── 비밀번호 ─────────────
COMMON = {"password", "password1", "12345678", "123456789", "1234567890", "qwerty123", "qwertyuiop", "11111111",
          "00000000", "abcd1234", "1q2w3e4r", "1q2w3e4r5t", "asdf1234", "iloveyou", "a1234567", "admin1234",
          "pulse1234", "qwer1234", "zxcv1234", "sunshine1", "princess1", "aa123456"}


def hash_pw(pw, salt, iterations):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), iterations).hex()


def new_hash(pw):
    salt = secrets.token_hex(16)
    return salt, hash_pw(pw, salt, config.PBKDF2_ITERATIONS), config.PBKDF2_ITERATIONS


def verify_pw(user, pw):
    if not user or not user.get("pw_hash"):
        hash_pw(pw or "x", "00" * 16, 1000)       # 없는 계정도 비슷한 시간 쓰기
        return False
    return secrets.compare_digest(user["pw_hash"], hash_pw(pw or "", user["pw_salt"], user.get("pw_iter") or 120_000))


def check_password_policy(pw, username=""):
    """새로 정하는 비밀번호 규칙: 8~128자, 영문과 숫자를 함께, 아이디 포함 금지, 흔한 비밀번호 금지"""
    if not isinstance(pw, str) or not 8 <= len(pw) <= 128:
        raise ApiError(400, "비밀번호는 8자 이상으로 정해 주세요.", "weak_password")
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        raise ApiError(400, "비밀번호에 영문과 숫자를 함께 넣어 주세요.", "weak_password")
    if pw.lower() in COMMON or len(set(pw)) < 4:
        raise ApiError(400, "너무 흔한 비밀번호예요. 다른 비밀번호를 정해 주세요.", "weak_password")
    if username and len(username) >= 3 and username.lower() in pw.lower():
        raise ApiError(400, "비밀번호에 아이디를 넣을 수 없어요.", "weak_password")


# ───────────── 로그인 유지 (세션) ─────────────
def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user_id, ip=None, ua=None, scope="full", days=None):
    """로그인 유지 기간은 시간 이동과 상관없이 실제 시간으로 잰다"""
    token = secrets.token_urlsafe(32)
    t = time.time()
    life = (days or config.SESSION_DAYS) * config.DAY
    db.execute("INSERT INTO auth_sessions(token_hash,user_id,scope,created_at,expires_at,last_seen_at,ip,user_agent) "
               "VALUES (?,?,?,?,?,?,?,?)", (token_hash(token), user_id, scope, t, t + life, t, ip, (ua or "")[:200]))
    return token


def load_session(token):
    """토큰 → (세션, 실제 사용자). 만료됐으면 지우고 None"""
    if not token or len(token) > 200:
        return None, None
    th = token_hash(token)
    s = db.one("SELECT * FROM auth_sessions WHERE token_hash=?", th)
    if not s:
        return None, None
    real = time.time()
    if s["expires_at"] < real or s["last_seen_at"] + config.SESSION_IDLE_DAYS * config.DAY < real:
        db.run("DELETE FROM auth_sessions WHERE token_hash=?", th)
        return None, None
    if real - s["last_seen_at"] > 300:
        db.run("UPDATE auth_sessions SET last_seen_at=? WHERE token_hash=?", real, th)
    user = db.one("SELECT * FROM users WHERE id=?", s["user_id"])
    if not user:
        return None, None
    return s, user


def drop_session(token):
    if token:
        db.run("DELETE FROM auth_sessions WHERE token_hash=?", token_hash(token))


def drop_user_sessions(user_id, keep_token=None):
    if keep_token:
        db.run("DELETE FROM auth_sessions WHERE user_id=? AND token_hash<>?", user_id, token_hash(keep_token))
    else:
        db.run("DELETE FROM auth_sessions WHERE user_id=?", user_id)


def purge_sessions():
    real = time.time()
    db.run("DELETE FROM auth_sessions WHERE expires_at<? OR last_seen_at<?", real, real - config.SESSION_IDLE_DAYS * config.DAY)


# ───────────── 요청 속도 제한 ─────────────
class Limiter:
    """메모리에 두는 고정 창(fixed window) 계수기. 서버 한 대 기준."""

    RULES = {                       # 이름: (허용 횟수, 초)
        "api": (600, 60),           # IP당 모든 API
        "login_ip": (30, 600),      # IP당 로그인 시도
        "signup_ip": (10, 3600),    # IP당 가입
        "send": (40, 60),           # 사람당 메시지 보내기
        "upload": (30, 600),        # 사람당 첨부 올리기
        "demo": (30, 600),          # IP당 시연 입장
        "appeal": (5, 3600),        # 사람당 이의제기
    }
    LOCK_FAILS, LOCK_MINUTES = 5, 15    # 같은 아이디로 5번 틀리면 15분 잠금

    def __init__(self):
        self.enabled = True
        self.hits = {}
        self.fails = {}
        self.lock = threading.Lock()

    def hit(self, rule, key):
        if not self.enabled:
            return
        limit, window = self.RULES[rule]
        now = time.time()
        with self.lock:
            start, n = self.hits.get((rule, key), (now, 0))
            if now - start >= window:
                start, n = now, 0
            n += 1
            self.hits[(rule, key)] = (start, n)
            if len(self.hits) > 50_000:
                self._sweep(now)
        if n > limit:
            wait = int(window - (now - start)) + 1
            raise ApiError(429, f"요청이 너무 많아요. {_human(wait)} 뒤에 다시 해 주세요.", "rate_limited",
                           headers={"Retry-After": str(wait)})

    def _sweep(self, now):
        for k, (start, _) in list(self.hits.items()):
            if now - start > 3600:
                del self.hits[k]

    # 아이디별 로그인 실패 잠금
    def check_locked(self, username):
        if not self.enabled:
            return
        with self.lock:
            n, until = self.fails.get(username.lower(), (0, 0))
        if until > time.time():
            wait = int(until - time.time()) + 1
            raise ApiError(429, f"비밀번호를 여러 번 틀려서 잠시 잠갔어요. {_human(wait)} 뒤에 다시 해 주세요.", "login_locked",
                           headers={"Retry-After": str(wait)})

    def fail(self, username):
        if not self.enabled:
            return
        key = username.lower()
        with self.lock:
            n, until = self.fails.get(key, (0, 0))
            n = 1 if until and until < time.time() else n + 1
            until = time.time() + self.LOCK_MINUTES * 60 if n >= self.LOCK_FAILS else 0
            self.fails[key] = (n, until)

    def success(self, username):
        with self.lock:
            self.fails.pop(username.lower(), None)

    def reset(self):
        with self.lock:
            self.hits.clear()
            self.fails.clear()


def _human(sec):
    return f"{sec}초" if sec < 60 else f"{(sec + 59) // 60}분"


limiter = Limiter()


# ───────────── 입력값 확인 ─────────────
def as_int(v, name="값", lo=None, hi=None):
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ApiError(400, f"{name}이 올바르지 않습니다.", "bad_input")
    if (lo is not None and n < lo) or (hi is not None and n > hi):
        raise ApiError(400, f"{name}이 범위를 벗어났습니다.", "bad_input")
    return n


def as_text(v, name, lo, hi):
    if v is None:
        v = ""
    if not isinstance(v, str):
        raise ApiError(400, f"{name}이 올바르지 않습니다.", "bad_input")
    # 화면을 깨뜨리는 제어 문자 · 글자 방향 바꾸기 · 보이지 않는 글자 제거 (줄바꿈·탭, 이모지 잇기 글자는 둠)
    v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069\u200b\u2060\ufeff]", "", v).strip()
    if not lo <= len(v) <= hi:
        raise ApiError(400, f"{name}은 {lo}~{hi}자로 입력하세요." if lo else f"{name}은 {hi}자까지 입력할 수 있어요.", "bad_input")
    return v


COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
