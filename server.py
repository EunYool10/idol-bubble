"""
Pulse - 아이돌 프라이빗 메시지 서비스 (팬 / 아이돌 / 관리자)
- 표준 라이브러리만 사용: python server.py  (또는 실행.bat 더블클릭)
- 핵심 정책: 아이돌이 최근 N일 동안 M자 이상 쓰지 않으면
  -> 아이돌 영구 정지 + 구독자 전액 환불
  -> 소속사가 있으면 소속사 + 소속 아이돌 전원 정지 + 전원 구독자 환불
"""
import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode, urlparse, parse_qs, quote

PORT = int(os.environ.get("PORT", "8000"))
DEV_MODE = os.environ.get("DEV_MODE", "1") == "1"   # 시간 이동/초기화/시연 모드/자동 답장
LOGIN_TEST = os.environ.get("LOGIN_TEST", "1" if DEV_MODE else "0") == "1"   # 키 없는 소셜 로그인 → 테스트 계정, '둘러보기'

DAY = 86400
KST = timezone(timedelta(hours=9))   # 서버가 어느 나라에 있든 한국 시간으로 표시
BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH") or os.path.join(BASE, "data.db")
STATIC = os.path.join(BASE, "static")
DEFAULT_POLICY = {"window_days": 7, "min_chars": 100, "sub_days": 30}
REPLY_BASE, REPLY_STEP, REPLY_MAX = 20, 2, 100   # 팬 답장 글자수: 첫날 20자, 하루 +2자, 최대 100자
REPLIES_PER_MSG = 3
PROFANITY_LIMIT, PROFANITY_WINDOW_H, MUTE_HOURS = 3, 24, 5   # 24시간 안에 욕설 3회 → 5시간 채팅 제한                               # 아티스트 메시지 1개당 팬 답장 가능 횟수

lock = threading.RLock()
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row

SCHEMA = """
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
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS social_accounts (
  provider TEXT NOT NULL, provider_uid TEXT NOT NULL, user_id INTEGER NOT NULL,
  PRIMARY KEY (provider, provider_uid));
CREATE TABLE IF NOT EXISTS subscriptions (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, idol_id INTEGER NOT NULL,
  amount INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'active',
  started_at REAL NOT NULL, expires_at REAL NOT NULL, ended_at REAL);
CREATE TABLE IF NOT EXISTS refunds (
  id INTEGER PRIMARY KEY, subscription_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
  idol_id INTEGER NOT NULL, amount INTEGER NOT NULL, reason TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY, idol_id INTEGER NOT NULL, sender TEXT NOT NULL, user_id INTEGER,
  kind TEXT NOT NULL DEFAULT 'text', content TEXT NOT NULL DEFAULT '', emoticon_id INTEGER,
  char_count INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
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
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, idol_id INTEGER, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_msg_idol ON messages(idol_id, created_at);
"""

# ───────────── 소셜 로그인 설정 (config.json) ─────────────
CONFIG_PATH = os.path.join(BASE, "config.json")
CONFIG = {}
if os.path.isfile(CONFIG_PATH):
    with open(CONFIG_PATH, encoding="utf-8") as _f:
        CONFIG = json.load(_f)
# 환경변수로도 설정 가능 (Render 등 호스팅: config.json 없이 사용)
for _p in ("google", "kakao", "naver"):
    _id, _sec = os.environ.get(f"{_p.upper()}_CLIENT_ID"), os.environ.get(f"{_p.upper()}_CLIENT_SECRET")
    if _id:
        CONFIG[_p] = {"client_id": _id, "client_secret": _sec or ""}
BASE_URL = (os.environ.get("BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL")
            or CONFIG.get("base_url") or f"http://localhost:{PORT}").rstrip("/")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD") or "admin1234"   # 호스팅 시 반드시 환경변수로 변경
ADMIN_EMAIL = (CONFIG.get("admin_email") or "eunyool100208@gmail.com").lower()

OAUTH = {
    "google": {"auth": "https://accounts.google.com/o/oauth2/v2/auth",
               "token": "https://oauth2.googleapis.com/token",
               "me": "https://openidconnect.googleapis.com/v1/userinfo", "scope": "openid email profile"},
    "kakao": {"auth": "https://kauth.kakao.com/oauth/authorize",
              "token": "https://kauth.kakao.com/oauth/token",
              "me": "https://kapi.kakao.com/v2/user/me", "scope": ""},
    "naver": {"auth": "https://nid.naver.com/oauth2.0/authorize",
              "token": "https://nid.naver.com/oauth2.0/token",
              "me": "https://openapi.naver.com/v1/nid/me", "scope": ""},
}
PROVIDER_NAMES = {"google": "구글", "kakao": "카카오", "naver": "네이버"}
oauth_states = {}


class ApiError(Exception):
    def __init__(self, code, msg):
        self.code, self.msg = code, msg


def provider_ready(p):
    c = CONFIG.get(p) or {}
    return bool(c.get("client_id")) and (p == "kakao" or bool(c.get("client_secret")))


def http_json(url, data=None, headers=None):
    body = urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers=headers or {})
    if body is not None:
        req.add_header("Content-Type", "application/x-www-form-urlencoded;charset=utf-8")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def oauth_profile(provider, code, state):
    c = CONFIG[provider]
    data = {"grant_type": "authorization_code", "client_id": c["client_id"], "code": code,
            "redirect_uri": f"{BASE_URL}/auth/{provider}/callback"}
    if c.get("client_secret"):
        data["client_secret"] = c["client_secret"]
    if provider == "naver":
        data["state"] = state
    tok = http_json(OAUTH[provider]["token"], data)
    if "access_token" not in tok:
        raise ApiError(400, "토큰 발급 실패")
    me = http_json(OAUTH[provider]["me"], headers={"Authorization": "Bearer " + tok["access_token"]})
    if provider == "google":
        if me.get("email_verified") and (me.get("email") or "").lower() == ADMIN_EMAIL:
            return "__admin__", "관리자"
        return me["sub"], me.get("name") or me.get("email") or "구글 사용자"
    if provider == "kakao":
        nick = (me.get("properties") or {}).get("nickname") or \
               ((me.get("kakao_account") or {}).get("profile") or {}).get("nickname")
        return str(me["id"]), nick or "카카오 사용자"
    r = me.get("response") or {}
    return r["id"], r.get("nickname") or r.get("name") or "네이버 사용자"


# ───────────── 공통 유틸 ─────────────
def setting(key, default=None):
    row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key, value):
    db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", (key, str(value)))


def policy():
    return {k: int(setting(k, v)) for k, v in DEFAULT_POLICY.items()}


def now():
    return time.time() + float(setting("time_offset", 0))


# ───────────── 비속어 · 성적 표현 마스킹 ─────────────
_SEP = r"[\s0-9_.,!?~*^'\"`-]*"   # 글자 사이 끼워 넣는 우회 문자 (공백·숫자·기호)
BAD_WORDS = [
    # 욕설
    "씨발", "시발", "씨빨", "씨바", "씨팔", "시팔", "쓰발", "ㅅㅂ", "ㅆㅂ", "ㅅㅂㄹㅁ", "ㅂㅅ", "ㅄ", "ㅈㄴ", "ㅈㄹ",
    "병신", "븅신", "빙신", "개새끼", "개새기", "개색기", "개색히", "개세끼", "새끼", "쓰레기", "왜사냐", "닥쳐", "꺼져",
    "뒤져", "뒤질래", "좆", "좃같", "존나", "존니",
    "지랄", "염병", "엠창", "썅", "쌍년", "개년", "미친년", "미친놈", "미친새끼", "느금마", "니애미", "니미럴", "애미뒤",
    "엿같", "개같은", "개소리", "ㅈ같", "좆같", "ㅈㄹ하", "ㅁㅊ", "ㄲㅈ", "fuck", "shit", "bitch", "asshole", "motherfucker", "dick",
    # 성적 표현
    "섹스", "쎅스", "섹스해", "야동", "야사", "성기", "강간", "자위", "딸딸이", "꼴려", "꼴린", "따먹", "떡치", "애무",
    "오르가즘", "porn", "sex", "pussy", "nude",
    # 성적 비하 · 성매매
    "창녀", "창년", "창놈", "걸레년", "매춘", "원조교제", "몸팔", "섹파", "후장", "발정", "보빨", "보슬", "젖탱", "똥꼬충",
    # 기타 욕설 · 비하
    "씹새", "씹년", "씹창", "씹할", "씹덕", "좆밥", "호로새끼", "호로자식", "니애비", "느금애비", "느금", "찐따", "애자", "병신새끼",
    # 혐오 표현
    "한남충", "김치녀", "된장녀", "맘충", "틀딱", "급식충", "급식새끼", "짱깨", "쪽바리", "흑형",
]
# '보지마', '자지 않아' 같은 일상 표현은 제외
_SPECIAL = [r"보" + _SEP + r"지(?!\s*(마|말|않|도|못|만|는|를|요|그|면|\?))",
            r"자" + _SEP + r"지(?!\s*(마|말|않|도|못|만|는|를|요|그|면|\?))"]
BAD_RE = re.compile("|".join([_SEP.join(re.escape(c) for c in w) for w in sorted(BAD_WORDS, key=len, reverse=True)]
                             + _SPECIAL), re.IGNORECASE)


# ── 한/영 전환 안 하고 친 욕설 잡기 (예: TLQKF → 씨발, tlqkf → 시발) ──
_KEY = {"q": "ㅂ", "w": "ㅈ", "e": "ㄷ", "r": "ㄱ", "t": "ㅅ", "y": "ㅛ", "u": "ㅕ", "i": "ㅑ", "o": "ㅐ", "p": "ㅔ",
        "a": "ㅁ", "s": "ㄴ", "d": "ㅇ", "f": "ㄹ", "g": "ㅎ", "h": "ㅗ", "j": "ㅓ", "k": "ㅏ", "l": "ㅣ",
        "z": "ㅋ", "x": "ㅌ", "c": "ㅊ", "v": "ㅍ", "b": "ㅠ", "n": "ㅜ", "m": "ㅡ",
        "Q": "ㅃ", "W": "ㅉ", "E": "ㄸ", "R": "ㄲ", "T": "ㅆ", "O": "ㅒ", "P": "ㅖ"}
_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_JUNG = ["ㅏ", "ㅐ", "ㅑ", "ㅒ", "ㅓ", "ㅔ", "ㅕ", "ㅖ", "ㅗ", "ㅘ", "ㅙ", "ㅚ", "ㅛ", "ㅜ", "ㅝ", "ㅞ", "ㅟ", "ㅠ", "ㅡ", "ㅢ", "ㅣ"]
_JONG = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ", "ㅁ", "ㅂ", "ㅄ",
         "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
_VCOMB = {("ㅗ", "ㅏ"): "ㅘ", ("ㅗ", "ㅐ"): "ㅙ", ("ㅗ", "ㅣ"): "ㅚ", ("ㅜ", "ㅓ"): "ㅝ", ("ㅜ", "ㅔ"): "ㅞ",
          ("ㅜ", "ㅣ"): "ㅟ", ("ㅡ", "ㅣ"): "ㅢ"}
_CCOMB = {("ㄱ", "ㅅ"): "ㄳ", ("ㄴ", "ㅈ"): "ㄵ", ("ㄴ", "ㅎ"): "ㄶ", ("ㄹ", "ㄱ"): "ㄺ", ("ㄹ", "ㅁ"): "ㄻ", ("ㄹ", "ㅂ"): "ㄼ",
          ("ㄹ", "ㅅ"): "ㄽ", ("ㄹ", "ㅌ"): "ㄾ", ("ㄹ", "ㅍ"): "ㄿ", ("ㄹ", "ㅎ"): "ㅀ", ("ㅂ", "ㅅ"): "ㅄ"}
_CSPLIT = {v: k for k, v in _CCOMB.items()}


def _compose(jamos):
    """두벌식 자모 나열 → 한글 음절 조합"""
    out, cho, jung, jong = [], None, None, ""

    def flush():
        nonlocal cho, jung, jong
        if cho and jung:
            out.append(chr(0xAC00 + (_CHO.index(cho) * 21 + _JUNG.index(jung)) * 28 + _JONG.index(jong)))
        else:
            out.extend(x for x in (cho, jung) if x)
        cho, jung, jong = None, None, ""

    for j in jamos:
        if j not in _JUNG and j not in _CHO and j not in _JONG:
            flush()
            out.append(j)
            continue
        if j in _JUNG:
            if cho and jung and jong:            # 받침이 다음 글자 초성으로 넘어감
                if jong in _CSPLIT:
                    a, b = _CSPLIT[jong]
                    jong = a
                    flush()
                    cho = b
                else:
                    nxt = jong
                    jong = ""
                    flush()
                    cho = nxt if nxt in _CHO else None
                jung = j
            elif cho and jung and (jung, j) in _VCOMB:
                jung = _VCOMB[(jung, j)]
            elif cho and not jung:
                jung = j
            else:
                flush()
                out.append(j)
        else:
            if cho and jung:
                if not jong and j in _JONG:
                    jong = j
                elif jong and (jong, j) in _CCOMB:
                    jong = _CCOMB[(jong, j)]
                else:
                    flush()
                    cho = j
            else:
                flush()
                cho = j
    flush()
    return "".join(out)


def eng_to_kor(word, shift=True):
    return _compose([_KEY.get(c if shift else c.lower(), _KEY.get(c.lower(), c)) for c in word])


def mask_bad(text):
    """욕설·성적 표현을 같은 길이의 *로 가림 (한/영 전환 안 하고 친 욕설 포함)"""
    if not text:
        return text
    text = BAD_RE.sub(lambda m: "*" * len(re.sub(r"\s", "", m.group(0))), text)

    if not re.search(r"[A-Za-z]", text):
        return text
    segs = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"[A-Za-z]+|[^A-Za-z]+", text)]
    hide = set()
    for shift in (True, False):
        kor, spans = "", []
        for a, b, seg in segs:
            k = eng_to_kor(seg, shift) if seg[0].isascii() and seg[0].isalpha() else seg
            spans.append((len(kor), len(kor) + len(k), a, b, seg[0].isascii() and seg[0].isalpha()))
            kor += k
        for m in BAD_RE.finditer(kor):
            for ks, ke, a, b, is_eng in spans:
                if is_eng and ks < m.end() and ke > m.start():
                    hide.add((a, b))
    if not hide:
        return text
    out = list(text)
    for a, b in hide:
        out[a:b] = "*" * (b - a)
    return "".join(out)


def has_bad(text):
    return bool(text) and mask_bad(text) != text


def fmt_time(ts):
    lt = datetime.fromtimestamp(ts, KST)
    return f"{'오전' if lt.hour < 12 else '오후'} {lt.hour % 12 or 12}:{lt.minute:02d}"


def profanity_strike(u, idol_id, t):
    """욕설 1회 기록 + 시스템 봇 안내. 기준 초과 시 5시간 채팅 제한. 반환: 이번 기간 누적 횟수"""
    db.execute("INSERT INTO profanity_log(user_id,idol_id,created_at) VALUES (?,?,?)", (u["id"], idol_id, t))
    since = max(t - PROFANITY_WINDOW_H * 3600, u["muted_until"] or 0)   # 제한이 풀린 뒤부터 다시 셈
    n = db.execute("SELECT COUNT(*) c FROM profanity_log WHERE user_id=? AND created_at>?", (u["id"], since)).fetchone()["c"]
    if n >= PROFANITY_LIMIT:
        until = t + MUTE_HOURS * 3600
        db.execute("UPDATE users SET muted_until=? WHERE id=?", (until, u["id"]))
        text = (f"[시스템] 욕설을 {n}회 사용했습니다. 운영정책에 따라 {MUTE_HOURS}시간 동안 채팅이 제한됩니다. "
                f"({fmt_time(until)}에 해제)")
        audit(f"[채팅 제한] {display(u)} - 욕설 {n}회, {MUTE_HOURS}시간", t)
    else:
        text = (f"[시스템] 욕설을 {n}회 사용했습니다. {PROFANITY_WINDOW_H}시간 안에 {PROFANITY_LIMIT}회 사용하면 "
                f"{MUTE_HOURS}시간 동안 채팅이 제한됩니다. (남은 기회 {PROFANITY_LIMIT - n}회)")
    db.execute("INSERT INTO messages(idol_id,sender,user_id,content,char_count,created_at) VALUES (?,?,?,?,?,?)",
               (idol_id, "system", u["id"], text, 0, t + 0.001))
    return n


def check_muted(u, t):
    if u["muted_until"] and u["muted_until"] > t:
        raise ApiError(403, f"욕설 사용으로 채팅이 제한된 상태예요. {fmt_time(u['muted_until'])}에 해제돼요.")


def count_chars(text):
    return len(re.sub(r"\s", "", text))


def hash_pw(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 120_000).hex()


def make_user(username, pw, role="fan", idol_id=None, display=None, provider="local", t=None):
    salt = secrets.token_hex(16) if pw else ""
    return db.execute("INSERT INTO users(username,pw_salt,pw_hash,created_at,display_name,provider,role,idol_id) "
                      "VALUES (?,?,?,?,?,?,?,?)",
                      (username, salt, hash_pw(pw, salt) if pw else "", t or now(), display, provider, role,
                       idol_id)).lastrowid


def new_session(user_id):
    token = secrets.token_hex(24)
    db.execute("INSERT INTO sessions(token,user_id) VALUES (?,?)", (token, user_id))
    return token


def audit(text, t):
    db.execute("INSERT INTO audit(text, created_at) VALUES (?,?)", (text, t))


def notify(user_id, text, t):
    db.execute("INSERT INTO notifications(user_id,text,created_at) VALUES (?,?,?)", (user_id, text, t))


PNG_SIG, JPG_SIG = bytes.fromhex("89504e47"), bytes.fromhex("ffd8")

def decode_image(data_url):
    """프로필 사진 dataURL(JPEG/PNG) -> bytes"""
    m = re.fullmatch(r"data:image/(?:png|jpeg);base64,([A-Za-z0-9+/=]+)", data_url or "")
    if not m:
        raise ApiError(400, "이미지 형식이 올바르지 않습니다.")
    img = base64.b64decode(m.group(1))
    if len(img) > 800_000 or not (img[:4] == PNG_SIG or img[:2] == JPG_SIG):
        raise ApiError(400, "이미지가 너무 크거나 지원하지 않는 형식입니다.")
    return img


def avatar_url(kind, row):
    return f"/img/{kind}/{row['id']}?v={row['avatar_ver']}" if row["avatar"] else None


def display(u):
    return u["display_name"] or u["username"]


def seed():
    t = now()
    if not db.execute("SELECT 1 FROM users WHERE username=?", (ADMIN_EMAIL,)).fetchone():
        make_user(ADMIN_EMAIL, ADMIN_PASSWORD, role="admin", display="관리자", t=t)
    if db.execute("SELECT COUNT(*) c FROM idols").fetchone()["c"]:
        seed_demo(t)
        db.commit()
        return
    for n in ("스타라이트 엔터", "블루문 레이블"):
        db.execute("INSERT OR IGNORE INTO agencies(name) VALUES (?)", (n,))
    ag = {r["name"]: r["id"] for r in db.execute("SELECT * FROM agencies")}
    for name, login, agency, price, color in [
        ("하린", "harin", "스타라이트 엔터", 4500, "#ff6b9a"),
        ("서준", "seojun", "스타라이트 엔터", 4500, "#4d8dff"),
        ("유나", "yuna", "블루문 레이블", 4500, "#22c39a"),
        ("지오", "gio", None, 3900, "#ffa53b"),
    ]:
        iid = db.execute("INSERT INTO idols(name,agency_id,price,color,joined_at) VALUES (?,?,?,?,?)",
                         (name, ag.get(agency), price, color, t)).lastrowid
        db.execute("DELETE FROM users WHERE username=?", (login,))
        make_user(login, "1234", role="idol", idol_id=iid, display=name, t=t)
    seed_demo(t)
    db.commit()


# ───────────── 시연용: 아이돌 '중순' 정상 방 + 정지된 방 ─────────────
DEMO_ACTIVE, DEMO_BANNED, DEMO_FAN = "jungsoon", "jungsoon_off", "demo"
DEMO_ACTIVE_MSGS = [  # (며칠 전, 보낸 사람, 내용)
    (5.0, "idol", "{닉네임} 안녕! 중순이야 ☺️ 드디어 여기서 만나네 반가워"),
    (4.98, "fan", "중순아 반가워!!"),
    (3.0, "idol", "오늘 안무 연습만 여섯 시간 했어… 다리가 후들후들한데 {닉네임} 생각하면서 버텼다 ㅎㅎ"),
    (2.97, "fan", "고생했어 푹 쉬어 ㅠㅠ"),
    (1.0, "idol", "내일 깜짝 라이브 할지도? 아직 비밀이야 {닉네임}한테만 말해주는 거야 🤫"),
    (0.25, "idol", "오늘 녹음 끝! 신곡 진짜 좋아서 빨리 들려주고 싶다 조금만 기다려줘"),
    (0.08, "idol", "{닉네임} 밥은 먹었어? 나는 방금 김치볶음밥 먹었어 오늘도 잘 버티자 우리"),
]
DEMO_BANNED_MSGS = [
    (18.0, "idol", "안녕 {닉네임}! 자주 올게 약속!"),
    (17.9, "fan", "약속이다!!"),
    (15.0, "idol", "요즘 바빠서 자주 못 와서 미안해 ㅠㅠ"),
    (9.0, "idol", "곧 올게…"),
    (6.0, "fan", "중순아 어디 갔어…?"),
]


# 추가 시연 아티스트 (채팅방): (로그인ID, 이름, 색, 상태메시지, 말투 꼬리, 대화)
DEMO_EXTRA = [
    ("eunyool", "은율", "#4d8dff", "밤하늘 보는 거 좋아해요 🌙", "", [
        (4.0, "idol", "{닉네임} 안녕! 은율이야 ☺️ 여기서 자주 얘기하자"),
        (3.98, "fan", "은율아 반가워!"),
        (2.0, "idol", "어제 바닷가 갔는데 밤하늘이 진짜 예뻤어. {닉네임}한테도 보여주고 싶었다 🌌"),
        (1.0, "idol", "요즘 새벽 감성 플레이리스트 만들고 있는데 {닉네임}이 좋아하는 노래도 넣고 싶어. 추천해 줄 수 있어?"),
        (0.5, "idol", "담요 두르고 바람 쐬는 중~ {닉네임}은 오늘 하루 어땠어? 나는 생각보다 괜찮았어"),
    ]),
    ("yechan", "예찬", "#22c39a", "사과밭에서 뛰어노는 중 🐶🍏", " 멍!", [
        (3.0, "idol", "멍멍! {닉네임} 안녕 나 예찬이야 🐶 오늘 처음 인사하는 거지?"),
        (2.98, "fan", "예찬아 너무 귀여워ㅠㅠ"),
        (1.5, "idol", "오늘 사과밭 잔디에서 신나게 뛰어놀았어! 사과는 아직 초록색이라 못 먹었어 🍏"),
        (0.8, "idol", "방금 귀 쫑긋 세우고 산책 나갈 준비 완료! {닉네임}이랑 같이 잔디밭 뛰어다니면 진짜 신날 것 같아 멍멍"),
        (0.3, "idol", "{닉네임} 간식 있어? 나 엎드려서 기다리는 중이야… 꼬리 살랑살랑 🐾"),
    ]),
]
DEMO_SUFFIX = {login: suffix for login, _, _, _, suffix, _ in DEMO_EXTRA}


def seed_demo_extra(t):
    for login, name, color, bio, _, msgs in DEMO_EXTRA:
        if db.execute("SELECT 1 FROM users WHERE username=?", (login,)).fetchone():
            continue
        iid = db.execute("INSERT INTO idols(name,agency_id,price,color,joined_at,bio) VALUES (?,?,?,?,?,?)",
                         (name, None, 4500, color, t - 8 * DAY, bio)).lastrowid
        uid = make_user(login, "1234", role="idol", idol_id=iid, display=name, t=t)
        for days, sender, text in msgs:
            if sender == "idol":
                db.execute("INSERT INTO messages(idol_id,sender,user_id,content,char_count,created_at) VALUES (?,?,?,?,?,?)",
                           (iid, "idol", uid, text, count_chars(text), t - days * DAY))


def seed_demo(t):
    p = policy()
    own = f"최근 {p['window_days']}일간 활동 기준({p['min_chars']}자) 미달 - 영구 정지"
    if not db.execute("SELECT 1 FROM users WHERE username=?", (DEMO_ACTIVE,)).fetchone():
        iid = db.execute("INSERT INTO idols(name,agency_id,price,color,joined_at,bio) VALUES (?,?,?,?,?,?)",
                         ("중순", None, 4500, "#7c6cff", t - 10 * DAY, "오늘도 중순이랑 대화해요 💜")).lastrowid
        uid = make_user(DEMO_ACTIVE, "1234", role="idol", idol_id=iid, display="중순", t=t)
        for days, sender, text in DEMO_ACTIVE_MSGS:
            if sender == "idol":
                db.execute("INSERT INTO messages(idol_id,sender,user_id,content,char_count,created_at) VALUES (?,?,?,?,?,?)",
                           (iid, "idol", uid, text, count_chars(text), t - days * DAY))
    if not db.execute("SELECT 1 FROM users WHERE username=?", (DEMO_BANNED,)).fetchone():
        db.execute("INSERT OR IGNORE INTO agencies(name) VALUES ('잠수 엔터')")
        ag = db.execute("SELECT id FROM agencies WHERE name='잠수 엔터'").fetchone()["id"]
        banned_at = t - 2 * DAY
        db.execute("UPDATE agencies SET status='banned', banned_at=?, ban_reason=? WHERE id=?",
                   (banned_at, "소속 아티스트 '중순 (정지 시연)' 활동 기준 미달로 소속사 전체 영구 정지", ag))
        iid = db.execute("INSERT INTO idols(name,agency_id,price,color,joined_at,status,banned_at,ban_reason,bio) "
                         "VALUES (?,?,?,?,?,?,?,?,?)", ("중순 (정지 시연)", ag, 4500, "#7c6cff", t - 20 * DAY,
                                                       "banned", banned_at, own, "자주 올게요!")).lastrowid
        uid = make_user(DEMO_BANNED, "1234", role="idol", idol_id=iid, display="중순 (정지 시연)", t=t)
        for days, sender, text in DEMO_BANNED_MSGS:
            if sender == "idol":
                db.execute("INSERT INTO messages(idol_id,sender,user_id,content,char_count,created_at) VALUES (?,?,?,?,?,?)",
                           (iid, "idol", uid, text, count_chars(text), t - days * DAY))
        audit("[시연] '중순 (정지 시연)' 활동 기준 미달로 정지 / 소속사 '잠수 엔터' 전체 정지", banned_at)
    if not db.execute("SELECT 1 FROM users WHERE username=?", (DEMO_FAN,)).fetchone():
        attach_demo(make_user(DEMO_FAN, "1234", display="시연 팬", t=t), t)
    seed_demo_extra(t)
    for uname in (DEMO_FAN, ADMIN_EMAIL.split("@")[0] + "_fan"):
        row = db.execute("SELECT id FROM users WHERE username=?", (uname,)).fetchone()
        if row:
            attach_demo(row["id"], t)
    apply_demo_avatar()


DEMO_AVATARS = {DEMO_ACTIVE: "jungsoon.png", DEMO_BANNED: "jungsoon.png", "eunyool": "eunyool.png", "yechan": "yechan.png"}


def apply_demo_avatar():
    """시연 아티스트 프로필 사진 적용 (중순=돼지 캐릭터, 은율·예찬=사진) — 사진이 없을 때만"""
    for login, fname in DEMO_AVATARS.items():
        path = os.path.join(STATIC, "demo", fname)
        u = db.execute("SELECT id, idol_id FROM users WHERE username=?", (login,)).fetchone()
        if not u or not os.path.isfile(path):
            continue
        with open(path, "rb") as f:
            img = f.read()
        db.execute("UPDATE idols SET avatar=?, avatar_ver=avatar_ver+1 WHERE id=? AND avatar IS NULL", (img, u["idol_id"]))
        db.execute("UPDATE users SET avatar=?, avatar_ver=avatar_ver+1 WHERE id=? AND avatar IS NULL", (img, u["id"]))


# ───────────── 시연용 자동 답장 (중순) ─────────────
AUTO_REPLY_DELAY = float(os.environ.get("AUTO_REPLY_DELAY", "1.5"))
AUTO_RULES = [  # (키워드들, 답장 후보들) — 위에서부터 먼저 걸리는 규칙 사용
    (("안녕", "하이", "hi", "hello", "반가", "왔어", "왔다"), [
        "{닉네임} 안녕~! 와줘서 고마워 ☺️ 오늘 하루는 어땠어?",
        "어 {닉네임}이다!! 기다리고 있었어 ㅎㅎ",
        "{닉네임} 하이하이 👋 오늘도 와줬네 너무 좋다",
        "안녕 {닉네임}! 방금 딱 {닉네임} 생각하고 있었는데 신기하다"]),
    (("사랑", "좋아해", "좋아함", "최고", "짱", "멋져", "귀여", "예뻐", "잘생"), [
        "나도 {닉네임} 진짜 많이 좋아해 💜 이렇게 말 걸어줘서 너무 고마워",
        "헉 갑자기 그러면 나 부끄러워… 🙈 {닉네임}이 더 최고야",
        "{닉네임}한테 그런 말 들으면 하루 종일 기분 좋아 ㅎㅎ",
        "고마워 {닉네임}! 그 말 저장해놓고 힘들 때마다 꺼내볼게 💌"]),
    (("밥", "먹었", "배고", "점심", "저녁", "아침", "간식", "맛있"), [
        "{닉네임}도 밥 꼭 챙겨 먹어야 해! 나는 방금 떡볶이 먹었어 ㅎㅎ",
        "오늘 메뉴 뭐였어? 나는 김치찌개 먹었는데 완전 맛있었어",
        "배고프면 안 돼 {닉네임}! 맛있는 거 먹고 힘내자 🍚",
        "나 요즘 마라탕에 빠졌어 ㅋㅋ {닉네임}은 최애 음식 뭐야?"]),
    (("힘들", "피곤", "우울", "슬퍼", "속상", "지쳐", "짜증", "울고", "ㅠㅠ", "ㅜㅜ"), [
        "{닉네임} 오늘 많이 힘들었구나… 토닥토닥. 내가 옆에서 계속 응원하고 있을게",
        "괜찮아 {닉네임}, 오늘은 그냥 푹 쉬어도 돼. 너무 잘하고 있어",
        "속상한 일 있으면 나한테 다 말해줘. 언제든 들어줄게 🫂",
        "{닉네임} 힘내! 내일은 분명 더 좋은 일 생길 거야 🍀"]),
    (("잘자", "잘 자", "굿밤", "졸려", "자야", "자러", "피곤해서"), [
        "{닉네임} 잘 자! 좋은 꿈 꾸고 내일 또 얘기하자 🌙",
        "벌써 잘 시간이야? 오늘도 수고 많았어 {닉네임} 💤",
        "꿈에서 만나 {닉네임} ㅎㅎ 따뜻하게 덮고 자!",
        "굿밤 {닉네임}~ 내일 아침에 또 메시지 보낼게 ☀️"]),
    (("노래", "신곡", "컴백", "앨범", "무대", "춤", "안무", "뮤비"), [
        "신곡 진짜 열심히 준비 중이야! {닉네임}한테 제일 먼저 들려주고 싶다 🎧",
        "이번 안무 진짜 어려운데 {닉네임} 보러 와줄 거지? 💃",
        "스포는 못 하지만… 이번 컨셉 진짜 좋아 ㅎㅎ 기대해줘 {닉네임}",
        "무대에서 {닉네임} 찾을 거야! 응원봉 꼭 흔들어줘 🎤"]),
    (("보고싶", "보고 싶", "만나", "팬싸", "콘서트", "공연"), [
        "나도 {닉네임} 보고 싶었어! 곧 만날 수 있을 거야 약속 🤙",
        "공연장에서 {닉네임} 얼굴 보면 진짜 행복할 것 같아",
        "조금만 기다려줘 {닉네임}! 꼭 만나러 갈게",
        "{닉네임} 보고 싶어서 사진 계속 보고 있었어 ㅎㅎ"]),
    (("고마", "감사", "땡큐", "thank"), [
        "내가 더 고마워 {닉네임}! 덕분에 오늘도 힘이 난다",
        "고맙긴~ 우리 사이에 ㅎㅎ 항상 고마워 {닉네임}",
        "{닉네임} 있어서 내가 더 든든해 💜"]),
    (("ㅋㅋ", "ㅎㅎ", "웃겨", "웃기", "재밌"), [
        "ㅋㅋㅋㅋ {닉네임} 웃으니까 나도 기분 좋아진다",
        "아 {닉네임} 진짜 웃겨 ㅋㅋㅋ 나 빵 터졌어",
        "{닉네임}이랑 얘기하면 시간 가는 줄 모르겠어 ㅋㅋ"]),
    (("날씨", "비 와", "비와", "눈 와", "춥", "더워", "덥"), [
        "오늘 날씨 진짜 변덕스럽다… {닉네임} 감기 조심해!",
        "추우면 따뜻하게 입고 나가 {닉네임} 🧣",
        "이런 날엔 집에서 노래 들으면서 쉬는 게 최고야 ㅎㅎ"]),
    (("학교", "시험", "공부", "숙제", "회사", "출근", "일하", "알바"), [
        "{닉네임} 오늘도 열심히 했구나! 진짜 대단해 👏",
        "시험 잘 볼 거야 {닉네임}! 내가 기도할게 🙏",
        "일하느라 고생 많았어. 끝나고 맛있는 거 먹자 {닉네임}",
        "{닉네임} 화이팅!! 끝나면 나한테 자랑하러 와야 해"]),
    (("뭐해", "뭐 해", "뭐하", "머해"), [
        "나 지금 연습 끝나고 쉬는 중이야 ㅎㅎ {닉네임}은 뭐 해?",
        "{닉네임}한테 메시지 보내고 있지 뭐해 ㅋㅋ",
        "방금 숙소 와서 누웠어~ {닉네임} 생각나서 들어왔어"]),
]
AUTO_EMOTICON = [
    "이모티콘 너무 귀엽다 ㅋㅋㅋ {닉네임}이 직접 만든 거야? 나도 갖고 싶다",
    "헉 이거 뭐야 ㅋㅋㅋㅋ 너무 귀여워서 캡처했어 📸",
    "{닉네임} 이모티콘 장인이다 ㅋㅋ 나도 하나 만들어줘!",
    "이거 보고 웃음 터졌어 ㅋㅋㅋ {닉네임} 센스 뭐야",
    "아 귀여워 🥹 이 이모티콘 우리 팬클럽 공식으로 하자",
    "{닉네임}이 보낸 이모티콘 보면 하루 피로가 싹 풀려 ㅎㅎ",
    "ㅋㅋㅋㅋㅋ 이거 나 닮았는데?! {닉네임} 혹시 나 그린 거야?",
    "이모티콘으로 대답하는 {닉네임} 너무 귀엽잖아 💜",
]
AUTO_QUESTION = [
    "음~ 좋은 질문이다! 나는 {닉네임} 생각이 더 궁금한데? ㅎㅎ",
    "그건 비밀~ 🤫 나중에 {닉네임}한테만 살짝 알려줄게",
    "오 그거 진짜 고민되는 질문이다 ㅋㅋ {닉네임}은 어떻게 생각해?",
    "답은… 다음 라이브에서 알려줄게! 꼭 와야 해 {닉네임}",
]
AUTO_DEFAULT = [
    "'{q}' 라니 ㅎㅎ {닉네임} 얘기 듣는 거 너무 좋아. 더 얘기해 줘!",
    "헉 진짜? {닉네임} 얘기 완전 궁금해 ㅎㅎ",
    "{닉네임} 덕분에 오늘도 힘이 난다 💜 계속 같이 있어 줘!",
    "오~ 그렇구나! {닉네임}이랑 얘기하는 시간이 제일 좋아",
    "ㅎㅎ {닉네임} 말투 너무 귀엽다. 계속 말 걸어줘!",
    "그랬구나~ 나도 오늘 비슷한 생각 했는데 신기하다 {닉네임}",
    "{닉네임} 메시지 올 때마다 폰 확인하게 돼 ㅋㅋ",
    "응응 다 듣고 있어 {닉네임}! 오늘 있었던 일 더 말해줘",
]
_last_auto = {"text": None}


DEMO_REPLY_LOGINS = (DEMO_ACTIVE,) + tuple(x[0] for x in DEMO_EXTRA)


AUTO_REPLY_ALL = DEV_MODE and os.environ.get("AUTO_REPLY_ALL", "1") == "1"   # 시연 모드: 모든 아티스트 자동 답장


def is_demo_idol(idol_id):
    if AUTO_REPLY_ALL:
        return True
    return bool(db.execute(f"SELECT 1 FROM users WHERE idol_id=? AND username IN ({','.join('?' * len(DEMO_REPLY_LOGINS))})",
                           (idol_id, *DEMO_REPLY_LOGINS)).fetchone())


def _pick(options):
    """같은 답장이 연달아 나오지 않게 고름"""
    pool = [o for o in options if o != _last_auto["text"]] or options
    choice = pool[secrets.randbelow(len(pool))]
    _last_auto["text"] = choice
    return choice


def auto_reply_text(kind, content):
    if kind == "emoticon":
        return _pick(AUTO_EMOTICON)
    low = content.lower()
    for keys, replies in AUTO_RULES:
        if any(k in low for k in keys):
            return _pick(replies)
    if content.rstrip().endswith("?"):
        return _pick(AUTO_QUESTION)
    q = content if len(content) <= 15 else content[:15] + "…"
    return _pick(AUTO_DEFAULT).replace("{q}", q)


def auto_reply(idol_id, kind, content):
    try:
        with lock:
            idol = db.execute("SELECT * FROM idols WHERE id=? AND status='active'", (idol_id,)).fetchone()
            acc = db.execute("SELECT id, username FROM users WHERE role='idol' AND idol_id=?", (idol_id,)).fetchone()
            if not idol or not acc:
                return
            text = auto_reply_text(kind, content) + DEMO_SUFFIX.get(acc["username"], "")
            # 자동 답장은 아티스트가 직접 쓴 글이 아니므로 활동 글자 수(char_count)에 포함하지 않음
            db.execute("INSERT INTO messages(idol_id,sender,user_id,content,char_count,created_at) VALUES (?,?,?,?,?,?)",
                       (idol_id, "idol", acc["id"], text, 0, now()))
            db.commit()
    except Exception as e:  # noqa
        print("auto_reply error:", e)


def attach_demo(user_id, t):
    """시연 팬 계정에 중순 정상 방(구독 중) + 정지 방(환불 완료)을 연결"""
    rooms = [(DEMO_ACTIVE, DEMO_ACTIVE_MSGS), (DEMO_BANNED, DEMO_BANNED_MSGS)] + [(x[0], x[5]) for x in DEMO_EXTRA]
    for login, msgs in rooms:
        idol = db.execute("SELECT i.* FROM idols i JOIN users u ON u.idol_id=i.id WHERE u.username=?", (login,)).fetchone()
        if not idol or db.execute("SELECT 1 FROM subscriptions WHERE user_id=? AND idol_id=?",
                                  (user_id, idol["id"])).fetchone():
            continue
        start = t - (msgs[0][0] + 0.01) * DAY
        if idol["status"] == "active":
            db.execute("INSERT INTO subscriptions(user_id,idol_id,amount,started_at,expires_at) VALUES (?,?,?,?,?)",
                       (user_id, idol["id"], idol["price"], start, t + 25 * DAY))
        else:
            sid = db.execute("INSERT INTO subscriptions(user_id,idol_id,amount,status,started_at,expires_at,ended_at) "
                             "VALUES (?,?,?,?,?,?,?)", (user_id, idol["id"], idol["price"], "refunded", start,
                                                        start + 30 * DAY, idol["banned_at"])).lastrowid
            db.execute("INSERT INTO refunds(subscription_id,user_id,idol_id,amount,reason,created_at) VALUES (?,?,?,?,?,?)",
                       (sid, user_id, idol["id"], idol["price"], idol["ban_reason"], idol["banned_at"]))
            notify(user_id, f"'{idol['name']}' 계정이 정지되어 구독료 {idol['price']:,}원이 전액 환불되었습니다.", idol["banned_at"])
        db.execute("INSERT OR REPLACE INTO fan_profiles(user_id,idol_id,nickname) VALUES (?,?,?)", (user_id, idol["id"], "별빛"))
        for days, sender, text in msgs:
            if sender == "fan":
                db.execute("INSERT INTO messages(idol_id,sender,user_id,content,char_count,created_at) VALUES (?,?,?,?,?,?)",
                           (idol["id"], "fan", user_id, text, 0, t - days * DAY))


def init_db():
    with lock:
        db.executescript(SCHEMA)
        migrations = {"users": [("display_name", "TEXT"), ("provider", "TEXT NOT NULL DEFAULT 'local'"),
                                ("role", "TEXT NOT NULL DEFAULT 'fan'"), ("idol_id", "INTEGER"),
                                ("avatar", "BLOB"), ("bio", "TEXT"), ("avatar_ver", "INTEGER NOT NULL DEFAULT 0"),
                                ("muted_until", "REAL")],
                      "idols": [("avatar", "BLOB"), ("bio", "TEXT"), ("avatar_ver", "INTEGER NOT NULL DEFAULT 0")],
                      "messages": [("kind", "TEXT NOT NULL DEFAULT 'text'"), ("emoticon_id", "INTEGER"),
                                   ("edited_at", "REAL"), ("deleted", "INTEGER NOT NULL DEFAULT 0")]}
        for table, cols in migrations.items():
            have = {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}
            for col, typ in cols:
                if col not in have:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        db.commit()
        seed()


# ───────────── 핵심: 잠수 감시 & 제재 ─────────────
def idol_activity(idol, t):
    p = policy()
    window, need = p["window_days"] * DAY, p["min_chars"]
    rows = db.execute("SELECT char_count, created_at FROM messages WHERE idol_id=? AND sender='idol' "
                      "AND created_at>? ORDER BY created_at DESC", (idol["id"], t - window)).fetchall()
    total = sum(r["char_count"] for r in rows)
    grace_end = idol["joined_at"] + window
    deadline = grace_end
    if total >= need:
        acc = 0
        for r in rows:
            acc += r["char_count"]
            if acc >= need:
                deadline = max(grace_end, r["created_at"] + window)
                break
    return {"chars_7d": total, "min_chars": need, "window_days": p["window_days"],
            "deadline": deadline, "in_grace": t < grace_end}


def ban_idols(targets, reasons, t):
    """targets 아이돌들을 정지하고 활성 구독자에게 전액 환불"""
    for target in targets:
        reason = reasons[target["id"]]
        db.execute("UPDATE idols SET status='banned', banned_at=?, ban_reason=? WHERE id=?",
                   (t, reason, target["id"]))
        db.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE idol_id=?)", (target["id"],))
        subs = db.execute("SELECT * FROM subscriptions WHERE idol_id=? AND status='active' AND expires_at>?",
                          (target["id"], t)).fetchall()
        for s in subs:
            db.execute("UPDATE subscriptions SET status='refunded', ended_at=? WHERE id=?", (t, s["id"]))
            db.execute("INSERT INTO refunds(subscription_id,user_id,idol_id,amount,reason,created_at) "
                       "VALUES (?,?,?,?,?,?)", (s["id"], s["user_id"], target["id"], s["amount"], reason, t))
            notify(s["user_id"], f"'{target['name']}' 계정이 정지되어 구독료 {s['amount']:,}원이 전액 환불되었습니다.", t)
        audit(f"[정지] {target['name']} - {reason} / 구독자 {len(subs)}명 환불", t)


def ban_agency(agency_id, reason, t, cause_idol=None, cause_reason=None):
    agency = db.execute("SELECT * FROM agencies WHERE id=?", (agency_id,)).fetchone()
    db.execute("UPDATE agencies SET status='banned', banned_at=?, ban_reason=? WHERE id=?", (t, reason, agency_id))
    audit(f"[소속사 정지] {agency['name']} - {reason}", t)
    targets = db.execute("SELECT * FROM idols WHERE agency_id=? AND status='active'", (agency_id,)).fetchall()
    ban_idols(targets, {i["id"]: (cause_reason if cause_idol and i["id"] == cause_idol["id"] else reason)
                        for i in targets}, t)


def punish_inactive(idol, t):
    p = policy()
    own = f"최근 {p['window_days']}일간 활동 기준({p['min_chars']}자) 미달 - 영구 정지"
    if idol["agency_id"]:
        ban_agency(idol["agency_id"], f"소속 아티스트 '{idol['name']}' 활동 기준 미달로 소속사 전체 영구 정지",
                   t, cause_idol=idol, cause_reason=own)
    else:
        ban_idols([idol], {idol["id"]: own}, t)


def enforce():
    with lock:
        t = now()
        punished = []
        for idol in db.execute("SELECT * FROM idols WHERE status='active' ORDER BY id").fetchall():
            if db.execute("SELECT status FROM idols WHERE id=?", (idol["id"],)).fetchone()["status"] != "active":
                continue
            act = idol_activity(idol, t)
            if not act["in_grace"] and act["chars_7d"] < act["min_chars"]:
                punish_inactive(idol, t)
                punished.append(idol["name"])
        db.execute("UPDATE subscriptions SET status='expired', ended_at=expires_at "
                   "WHERE status='active' AND expires_at<=?", (t,))
        db.commit()
        return punished


def enforcer_loop():
    while True:
        try:
            enforce()
        except Exception as e:  # noqa
            print("enforce error:", e)
        time.sleep(30)


# ───────────── 직렬화 ─────────────
def idol_view(idol, user_id, t):
    ag = db.execute("SELECT * FROM agencies WHERE id=?", (idol["agency_id"],)).fetchone() if idol["agency_id"] else None
    sub = db.execute("SELECT * FROM subscriptions WHERE user_id=? AND idol_id=? ORDER BY id DESC LIMIT 1",
                     (user_id, idol["id"])).fetchone() if user_id else None
    d = {"id": idol["id"], "name": idol["name"], "price": idol["price"], "color": idol["color"],
         "status": idol["status"], "ban_reason": idol["ban_reason"], "banned_at": idol["banned_at"],
         "joined_at": idol["joined_at"], "bio": idol["bio"] or "", "avatar": avatar_url("idol", idol),
         "agency": {"id": ag["id"], "name": ag["name"], "status": ag["status"]} if ag else None,
         "subscription": dict(sub) if sub else None,
         "subscribed": bool(sub and sub["status"] == "active" and sub["expires_at"] > t),
         "subscribers": db.execute("SELECT COUNT(*) c FROM subscriptions WHERE idol_id=? AND status='active'",
                                   (idol["id"],)).fetchone()["c"]}
    if idol["status"] == "active":
        d["activity"] = idol_activity(idol, t)
    last = db.execute("SELECT id, kind, content, created_at FROM messages WHERE idol_id=? AND sender='idol' "
                      "AND deleted=0 ORDER BY created_at DESC, id DESC LIMIT 1", (idol["id"],)).fetchone()
    if last:
        d["last_message"] = {"id": last["id"], "created_at": last["created_at"],
                             "content": (("(이모티콘)" if last["kind"] == "emoticon" else last["content"])
                                         if sub or user_id is None else None)}
    else:
        d["last_message"] = None
    return d


NICK_TOKEN = "{닉네임}"


def fan_room(u, idol, t):
    """버블식 팬 상태: 아티스트별 닉네임, 구독 N일째, 답장 글자수 한도(구독일수에 따라 증가), 남은 답장 수"""
    prof = db.execute("SELECT nickname FROM fan_profiles WHERE user_id=? AND idol_id=?",
                      (u["id"], idol["id"])).fetchone()
    first = db.execute("SELECT MIN(started_at) m FROM subscriptions WHERE user_id=? AND idol_id=?",
                       (u["id"], idol["id"])).fetchone()["m"]
    days = int((t - first) // DAY) + 1 if first else 0
    last_idol = db.execute("SELECT MAX(created_at) m FROM messages WHERE idol_id=? AND sender='idol'",
                           (idol["id"],)).fetchone()["m"]
    used = db.execute("SELECT COUNT(*) c FROM messages WHERE idol_id=? AND sender='fan' AND user_id=? AND created_at>?",
                      (idol["id"], u["id"], last_idol or 0)).fetchone()["c"]
    return {"nickname": prof["nickname"] if prof else display(u), "day_count": days,
            "reply_limit": min(REPLY_BASE + (days - 1) * REPLY_STEP, REPLY_MAX) if days else REPLY_BASE,
            "replies_left": max(0, REPLIES_PER_MSG - used) if last_idol else 0,
            "replies_per_msg": REPLIES_PER_MSG,
            "muted_until": u["muted_until"] if u["muted_until"] and u["muted_until"] > t else None}


def msg_view(r, nickname=None):
    content = r["content"].replace(NICK_TOKEN, nickname) if nickname and r["sender"] == "idol" else r["content"]
    deleted = bool(r["deleted"])
    return {"id": r["id"], "sender": r["sender"], "kind": "deleted" if deleted else r["kind"],
            "content": "" if deleted else content, "edited": bool(r["edited_at"]) and not deleted,
            "emoticon": f"/emo/{r['emoticon_id']}.png" if r["emoticon_id"] and not deleted else None,
            "created_at": r["created_at"], "user_id": r["user_id"],
            "fan_name": r["fan_name"] if "fan_name" in r.keys() else None,
            "fan_avatar": (f"/img/user/{r['user_id']}?v={r['fan_avatar_ver']}"
                           if "fan_has_avatar" in r.keys() and r["fan_has_avatar"] else None)}


def parse_message(b, u):
    """{content} 또는 {emoticon_id} -> (kind, content, emoticon_id)"""
    if b.get("emoticon_id"):
        e = db.execute("SELECT * FROM emoticons WHERE id=? AND user_id=? AND deleted=0",
                       (int(b["emoticon_id"]), u["id"])).fetchone()
        if not e:
            raise ApiError(404, "이모티콘을 찾을 수 없어요.")
        return "emoticon", "", e["id"]
    content = (b.get("content") or "").strip()
    limit = 2000 if u["role"] == "idol" else 300
    if not content or len(content) > limit:
        raise ApiError(400, f"메시지는 1~{limit}자로 입력하세요.")
    return "text", mask_bad(content), None


# ───────────── HTTP ─────────────
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, url):
        if "#error=" in url:
            head, msg = url.split("#error=", 1)
            url = head + "#error=" + quote(msg)
        self.send_response(302)
        self.send_header("Location", url)
        self.end_headers()

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 3_000_000:
            raise ApiError(413, "요청이 너무 큽니다.")
        if not n:
            return {}
        try:
            data = json.loads(self.rfile.read(n).decode())
        except ValueError:
            raise ApiError(400, "잘못된 요청 형식입니다.")
        if not isinstance(data, dict):
            raise ApiError(400, "잘못된 요청 형식입니다.")
        return data

    def user(self, role=None):
        auth = self.headers.get("Authorization", "")
        token = auth[7:] if auth.startswith("Bearer ") else ""
        u = db.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?",
                       (token,)).fetchone() if token else None
        if not u:
            raise ApiError(401, "로그인이 필요합니다.")
        if role and u["role"] != role:
            raise ApiError(403, "권한이 없습니다.")
        return u

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def route(self, method):
        url = urlparse(self.path)
        path = url.path
        try:
            if path.startswith("/auth/"):
                return self.oauth(path, parse_qs(url.query))
            m = re.fullmatch(r"/img/(user|idol)/(\d+)", path)
            if m:
                return self.profile_image(m.group(1), int(m.group(2)))
            m = re.fullmatch(r"/emo/(\d+)\.png", path)
            if m:
                return self.emoticon_image(int(m.group(1)))
            if not path.startswith("/api/"):
                return self.static(path)
            enforce()
            with lock:
                result = self.api(method, path)
                db.commit()
            self.send_json(200, result)
        except ApiError as e:
            db.rollback()
            self.send_json(e.code, {"error": e.msg})
        except (ValueError, TypeError, AttributeError):
            db.rollback()
            self.send_json(400, {"error": "요청 값이 올바르지 않습니다."})
        except Exception as e:  # noqa
            db.rollback()
            self.send_json(500, {"error": f"서버 오류: {e}"})

    def static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        full = os.path.normpath(os.path.join(STATIC, path.lstrip("/")))
        if os.path.commonpath([full, STATIC]) != STATIC or not os.path.isfile(full):
            full = os.path.join(STATIC, "index.html")
        ctype = {".html": "text/html; charset=utf-8", ".js": "application/javascript", ".css": "text/css",
                 ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}.get(
            os.path.splitext(full)[1], "application/octet-stream")
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def profile_image(self, kind, rid):
        table = "users" if kind == "user" else "idols"
        row = db.execute(f"SELECT avatar FROM {table} WHERE id=?", (rid,)).fetchone()
        if not row or not row["avatar"]:
            self.send_response(404)
            self.end_headers()
            return
        img = row["avatar"]
        self.send_response(200)
        self.send_header("Content-Type", "image/png" if img[:4] == PNG_SIG else "image/jpeg")
        self.send_header("Content-Length", str(len(img)))
        self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        self.end_headers()
        self.wfile.write(img)

    def emoticon_image(self, eid):
        row = db.execute("SELECT image FROM emoticons WHERE id=?", (eid,)).fetchone()
        if not row:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(row["image"])))
        self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        self.end_headers()
        self.wfile.write(row["image"])

    def oauth(self, path, q):
        parts = path.strip("/").split("/")  # auth/<provider>/<start|callback>
        if len(parts) != 3 or parts[1] not in OAUTH:
            return self.redirect("/")
        provider, step = parts[1], parts[2]
        if not provider_ready(provider):
            return self.redirect("/#error=" + PROVIDER_NAMES[provider] + " 로그인 키가 설정되지 않았습니다")
        c = CONFIG[provider]
        if step == "start":
            state = secrets.token_urlsafe(16)
            oauth_states[state] = (provider, time.time() + 600)
            params = {"response_type": "code", "client_id": c["client_id"], "state": state,
                      "redirect_uri": f"{BASE_URL}/auth/{provider}/callback"}
            if OAUTH[provider]["scope"]:
                params["scope"] = OAUTH[provider]["scope"]
            return self.redirect(OAUTH[provider]["auth"] + "?" + urlencode(params))
        if step == "callback":
            state = (q.get("state") or [""])[0]
            code = (q.get("code") or [""])[0]
            saved = oauth_states.pop(state, None)
            if not saved or saved[0] != provider or saved[1] < time.time() or not code:
                return self.redirect("/#error=로그인이 취소되었거나 만료되었습니다")
            try:
                uid, nick = oauth_profile(provider, code, state)
            except Exception:  # noqa
                return self.redirect("/#error=소셜 로그인에 실패했습니다")
            with lock:
                token = self.social_login(provider, uid, nick)
            return self.redirect("/#token=" + token)
        return self.redirect("/")

    @staticmethod
    def social_login(provider, uid, nickname):
        t = now()
        if provider == "google" and uid == "__admin__":
            admin = db.execute("SELECT id FROM users WHERE username=?", (ADMIN_EMAIL,)).fetchone()
            token = new_session(admin["id"])
            db.commit()
            return token
        row = db.execute("SELECT user_id FROM social_accounts WHERE provider=? AND provider_uid=?",
                         (provider, uid)).fetchone()
        if row:
            user_id = row["user_id"]
            db.execute("UPDATE users SET display_name=? WHERE id=?", (nickname, user_id))
        else:
            user_id = make_user(f"{provider}_{secrets.token_hex(4)}", None, display=nickname, provider=provider, t=t)
            db.execute("INSERT INTO social_accounts(provider,provider_uid,user_id) VALUES (?,?,?)",
                       (provider, uid, user_id))
        token = new_session(user_id)
        db.commit()
        return token

    # ---------- API ----------
    def api(self, method, path):
        t = now()
        parts = path.strip("/").split("/")[1:]
        P = method == "POST"
        b = self.body() if P else {}

        # ── 공통 / 인증 ──
        if parts == ["policy"]:
            return {**policy(), "dev_mode": DEV_MODE, "login_test": LOGIN_TEST, "now": t,
                    "providers": {p: provider_ready(p) for p in OAUTH}}

        if parts in (["signup"], ["login"]) and P:
            username = (b.get("username") or "").strip()
            pw = b.get("password") or ""
            max_len = 20 if parts == ["signup"] else 80
            if not (2 <= len(username) <= max_len) or len(pw) < 4:
                raise ApiError(400, "아이디 2~20자, 비밀번호 4자 이상으로 입력하세요.")
            if parts == ["signup"]:
                if not re.fullmatch(r"[A-Za-z0-9_가-힣]+", username):
                    raise ApiError(400, "아이디는 한글/영문/숫자/_ 만 사용할 수 있어요.")
                if db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
                    raise ApiError(409, "이미 사용 중인 아이디입니다.")
                uid = make_user(username, pw, display=mask_bad((b.get("nickname") or "").strip()) or None, t=t)
                role = "fan"
            else:
                u = db.execute("SELECT * FROM users WHERE username=? AND provider='local'", (username,)).fetchone()
                if not u or not u["pw_hash"] or not secrets.compare_digest(u["pw_hash"], hash_pw(pw, u["pw_salt"])):
                    raise ApiError(401, "아이디 또는 비밀번호가 올바르지 않습니다.")
                if u["role"] == "idol":
                    idol = db.execute("SELECT status FROM idols WHERE id=?", (u["idol_id"],)).fetchone()
                    if not idol or idol["status"] != "active":
                        raise ApiError(403, "영구 정지된 아티스트 계정입니다.")
                uid, role = u["id"], u["role"]
            return {"token": new_session(uid), "role": role}

        if parts == ["auth", "browse"] and P:
            # 로그인 화면 '둘러보기': 시연 팬 계정으로 바로 입장 (중순 정상 방 + 정지 방)
            row = db.execute("SELECT id FROM users WHERE username=?", (DEMO_FAN,)).fetchone()
            if not row:
                raise ApiError(404, "시연 계정이 없습니다.")
            return {"token": new_session(row["id"]), "role": "fan"}

        if parts == ["demo", "artists"]:
            # 시연 모드 아티스트 선택 목록 (시연 아티스트 먼저)
            if not DEV_MODE:
                raise ApiError(404, "not found")
            rows = db.execute("SELECT i.*, u.username login FROM idols i JOIN users u ON u.idol_id=i.id AND u.role='idol' "
                              "ORDER BY i.status='banned', i.id").fetchall()
            order = {login: k for k, login in enumerate(DEMO_REPLY_LOGINS)}
            out = [{"id": r["id"], "name": r["name"], "color": r["color"], "bio": r["bio"] or "", "status": r["status"],
                    "agency": None, "avatar": avatar_url("idol", r), "demo": AUTO_REPLY_ALL or r["login"] in order,
                    "subscribers": db.execute("SELECT COUNT(*) c FROM subscriptions WHERE idol_id=? AND status='active'",
                                              (r["id"],)).fetchone()["c"]} for r in rows]
            out.sort(key=lambda x: (x["status"] != "active", order.get(next((r["login"] for r in rows if r["id"] == x["id"]), ""), 99)))
            return {"artists": out}

        if parts == ["auth", "demo-as"] and P:
            # 시연 모드 역할 선택: 일반인(시연 팬) / 아티스트(중순) / 관리자
            if not DEV_MODE:
                raise ApiError(404, "not found")
            role = b.get("role")
            if role == "fan":
                row = db.execute("SELECT id FROM users WHERE username=?", (DEMO_FAN,)).fetchone()
            elif role == "idol":
                # idol_id를 주면 그 아티스트, 없으면 중순
                if b.get("idol_id"):
                    row = db.execute("SELECT u.id FROM users u JOIN idols i ON i.id=u.idol_id "
                                     "WHERE u.role='idol' AND i.id=? AND i.status='active'", (int(b["idol_id"]),)).fetchone()
                else:
                    row = db.execute("SELECT u.id FROM users u JOIN idols i ON i.id=u.idol_id "
                                     "WHERE u.username=? AND i.status='active'", (DEMO_ACTIVE,)).fetchone()
                if not row:
                    raise ApiError(403, "정지된 아티스트예요. 다른 아티스트를 고르거나 관리자 > 데이터 초기화 후 다시 시도하세요.")
            elif role == "admin":
                # 이 PC에서 직접 접속할 때만 허용 (터널/호스팅의 프록시 경유 접속은 차단)
                proxied = any(self.headers.get(k) for k in ("X-Forwarded-For", "X-Real-IP", "CF-Connecting-IP", "Forwarded"))
                if self.client_address[0] not in ("127.0.0.1", "::1") or proxied:
                    raise ApiError(403, "관리자 시연은 서버 PC에서만 가능해요. 다른 기기에서는 관리자 계정으로 로그인하세요.")
                row = db.execute("SELECT id FROM users WHERE username=?", (ADMIN_EMAIL,)).fetchone()
            else:
                raise ApiError(400, "역할을 선택하세요.")
            if not row:
                raise ApiError(404, "시연 계정이 없습니다.")
            return {"token": new_session(row["id"]), "role": role}

        if parts == ["auth", "demo"] and P:
            provider = b.get("provider")
            if not LOGIN_TEST or provider not in OAUTH:
                raise ApiError(404, "not found")
            token = self.social_login(provider, "demo", f"{PROVIDER_NAMES[provider]} 테스트 사용자")
            return {"token": token, "role": "fan"}

        if parts == ["logout"] and P:
            auth = self.headers.get("Authorization", "")
            db.execute("DELETE FROM sessions WHERE token=?", (auth[7:],))
            return {"ok": True}

        if parts == ["me"]:
            u = self.user()
            base = {"id": u["id"], "username": u["username"], "name": display(u), "role": u["role"],
                    "bio": u["bio"] or "", "avatar": avatar_url("user", u), "has_password": bool(u["pw_hash"]),
                    "provider": u["provider"], "now": t}
            if u["role"] != "fan":
                return base
            subs = db.execute("SELECT s.*, i.name idol_name, i.color FROM subscriptions s JOIN idols i ON i.id=s.idol_id "
                              "WHERE s.user_id=? ORDER BY s.id DESC", (u["id"],)).fetchall()
            refunds = db.execute("SELECT r.*, i.name idol_name FROM refunds r JOIN idols i ON i.id=r.idol_id "
                                 "WHERE r.user_id=? ORDER BY r.id DESC", (u["id"],)).fetchall()
            notis = db.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 50",
                               (u["id"],)).fetchall()
            return {**base, "subscriptions": [dict(r) for r in subs], "refunds": [dict(r) for r in refunds],
                    "notifications": [dict(r) for r in notis], "refund_total": sum(r["amount"] for r in refunds),
                    "unread": sum(1 for n in notis if not n["read"])}

        if parts == ["profile"] and P:
            u = self.user()
            name = mask_bad((b.get("name") or "").strip())
            bio = mask_bad((b.get("bio") or "").strip())
            if not 1 <= len(name) <= 12:
                raise ApiError(400, "이름은 1~12자로 입력하세요.")
            if len(bio) > 60:
                raise ApiError(400, "상태메시지는 60자까지 입력할 수 있어요.")
            img = decode_image(b["avatar"]) if b.get("avatar") else None
            remove = b.get("avatar") == ""
            if u["role"] == "idol":
                # 아티스트: 활동명은 관리자만 변경, 사진/상태메시지/테마색은 직접 변경
                name = u["display_name"]
                color = b.get("color") if re.fullmatch(r"#[0-9a-fA-F]{6}", b.get("color") or "") else None
                db.execute("UPDATE idols SET bio=?, color=COALESCE(?, color) WHERE id=?", (bio, color, u["idol_id"]))
                if img or remove:
                    db.execute("UPDATE idols SET avatar=?, avatar_ver=avatar_ver+1 WHERE id=?", (img, u["idol_id"]))
            db.execute("UPDATE users SET display_name=?, bio=? WHERE id=?", (name, bio, u["id"]))
            if img or remove:
                db.execute("UPDATE users SET avatar=?, avatar_ver=avatar_ver+1 WHERE id=?", (img, u["id"]))
            return {"ok": True}

        if parts == ["password"] and P:
            u = self.user()
            if not u["pw_hash"]:
                raise ApiError(400, "소셜 로그인 계정은 비밀번호가 없어요.")
            if not secrets.compare_digest(u["pw_hash"], hash_pw(b.get("current") or "", u["pw_salt"])):
                raise ApiError(400, "현재 비밀번호가 올바르지 않습니다.")
            new = b.get("new") or ""
            if len(new) < 6:
                raise ApiError(400, "새 비밀번호는 6자 이상으로 입력하세요.")
            salt = secrets.token_hex(16)
            db.execute("UPDATE users SET pw_salt=?, pw_hash=? WHERE id=?", (salt, hash_pw(new, salt), u["id"]))
            return {"ok": True}

        if len(parts) == 3 and parts[0] == "messages" and parts[1].isdigit() and parts[2] in ("edit", "delete") and P:
            # 길게 눌러 수정/삭제: 본인이 보낸 메시지만
            u = self.user()
            msg = db.execute("SELECT * FROM messages WHERE id=? AND deleted=0", (int(parts[1]),)).fetchone()
            if not msg or msg["user_id"] != u["id"] or msg["sender"] != ("idol" if u["role"] == "idol" else "fan"):
                raise ApiError(403, "내가 보낸 메시지만 수정·삭제할 수 있어요.")
            idol = db.execute("SELECT status FROM idols WHERE id=?", (msg["idol_id"],)).fetchone()
            if not idol or idol["status"] != "active":
                raise ApiError(403, "정지된 아티스트의 대화방은 수정할 수 없어요.")
            if parts[2] == "delete":
                # 삭제하면 활동 글자 수에서도 빠짐 (쓰고 지우기로 기준 회피 방지)
                db.execute("UPDATE messages SET deleted=1, char_count=0 WHERE id=?", (msg["id"],))
                return {"ok": True}
            if msg["kind"] != "text":
                raise ApiError(400, "텍스트 메시지만 수정할 수 있어요.")
            content = (b.get("content") or "").strip()
            if u["role"] == "idol":
                limit = 2000
            else:
                limit = fan_room(u, db.execute("SELECT * FROM idols WHERE id=?", (msg["idol_id"],)).fetchone(), t)["reply_limit"]
            if not content or len(content) > limit:
                raise ApiError(400, f"메시지는 1~{limit}자로 입력하세요.")
            if u["role"] == "fan":
                check_muted(u, t)
                if has_bad(content):
                    profanity_strike(u, msg["idol_id"], t)
            content = mask_bad(content)
            cc = count_chars(content) if msg["sender"] == "idol" else 0
            db.execute("UPDATE messages SET content=?, char_count=?, edited_at=? WHERE id=?", (content, cc, t, msg["id"]))
            return {"ok": True, "char_count": cc}

        if parts == ["notifications", "read"] and P:
            u = self.user()
            db.execute("UPDATE notifications SET read=1 WHERE user_id=?", (u["id"],))
            return {"ok": True}

        # ── 이모티콘 (팬/아이돌 공용) ──
        if parts == ["emoticons"]:
            u = self.user()
            if P:
                name = mask_bad((b.get("name") or "").strip()[:20]) or "이모티콘"
                m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=]+)", b.get("image") or "")
                if not m:
                    raise ApiError(400, "이미지 형식이 올바르지 않습니다.")
                img = base64.b64decode(m.group(1))
                if len(img) > 1_500_000 or not img.startswith(b"\x89PNG"):
                    raise ApiError(400, "이미지가 너무 크거나 PNG가 아닙니다.")
                if db.execute("SELECT COUNT(*) c FROM emoticons WHERE user_id=? AND deleted=0",
                              (u["id"],)).fetchone()["c"] >= 48:
                    raise ApiError(400, "이모티콘은 최대 48개까지 만들 수 있어요.")
                eid = db.execute("INSERT INTO emoticons(user_id,name,image,created_at) VALUES (?,?,?,?)",
                                 (u["id"], name, img, t)).lastrowid
                return {"id": eid, "url": f"/emo/{eid}.png"}
            rows = db.execute("SELECT id,name,created_at FROM emoticons WHERE user_id=? AND deleted=0 ORDER BY id DESC",
                              (u["id"],)).fetchall()
            return {"emoticons": [{**dict(r), "url": f"/emo/{r['id']}.png"} for r in rows]}

        if len(parts) == 3 and parts[0] == "emoticons" and parts[2] == "delete" and P:
            u = self.user()
            db.execute("UPDATE emoticons SET deleted=1 WHERE id=? AND user_id=?", (int(parts[1]), u["id"]))
            return {"ok": True}

        # ── 팬 ──
        if parts == ["idols"]:
            u = self.user()
            idols = db.execute("SELECT * FROM idols ORDER BY status='banned', id").fetchall()
            return {"idols": [idol_view(i, u["id"], t) for i in idols], "now": t}

        if len(parts) >= 2 and parts[0] == "idols" and parts[1].isdigit():
            u = self.user("fan")
            idol = db.execute("SELECT * FROM idols WHERE id=?", (int(parts[1]),)).fetchone()
            if not idol:
                raise ApiError(404, "존재하지 않는 아티스트입니다.")
            action = parts[2] if len(parts) > 2 else ""
            active_sub = db.execute("SELECT * FROM subscriptions WHERE user_id=? AND idol_id=? AND status='active' "
                                    "AND expires_at>?", (u["id"], idol["id"], t)).fetchone()

            if action == "":
                return {"idol": idol_view(idol, u["id"], t), "now": t}
            if action == "subscribe" and P:
                if idol["status"] != "active":
                    raise ApiError(403, "정지된 아티스트는 구독할 수 없습니다.")
                if active_sub:
                    raise ApiError(409, "이미 구독 중입니다.")
                days = policy()["sub_days"]
                # 실제 서비스: 여기서 PG 결제 승인 후 기록
                db.execute("INSERT INTO subscriptions(user_id,idol_id,amount,started_at,expires_at) VALUES (?,?,?,?,?)",
                           (u["id"], idol["id"], idol["price"], t, t + days * DAY))
                notify(u["id"], f"'{idol['name']}' 구독을 시작했어요. ({idol['price']:,}원 / {days}일)", t)
                return {"ok": True}
            if action == "unsubscribe" and P:
                db.execute("UPDATE subscriptions SET status='cancelled', ended_at=? WHERE user_id=? AND idol_id=? "
                           "AND status='active'", (t, u["id"], idol["id"]))
                return {"ok": True}
            if action == "messages":
                if not db.execute("SELECT 1 FROM subscriptions WHERE user_id=? AND idol_id=?",
                                  (u["id"], idol["id"])).fetchone():
                    raise ApiError(403, "구독 후 메시지를 볼 수 있습니다.")
                rows = db.execute("SELECT * FROM messages WHERE idol_id=? AND (sender='idol' OR (sender IN ('fan','system') AND user_id=?)) "
                                  "ORDER BY created_at, id", (idol["id"], u["id"])).fetchall()
                room = fan_room(u, idol, t)
                return {"messages": [msg_view(r, room["nickname"]) for r in rows], "room": room,
                        "idol": idol_view(idol, u["id"], t), "now": t}
            if action == "nickname" and P:
                nick = mask_bad((b.get("nickname") or "").strip())
                if not 1 <= len(nick) <= 10:
                    raise ApiError(400, "닉네임은 1~10자로 입력하세요.")
                db.execute("INSERT OR REPLACE INTO fan_profiles(user_id,idol_id,nickname) VALUES (?,?,?)",
                           (u["id"], idol["id"], nick))
                return {"ok": True}
            if action == "reply" and P:
                if idol["status"] != "active":
                    raise ApiError(403, "정지된 아티스트에게는 메시지를 보낼 수 없습니다.")
                if not active_sub:
                    raise ApiError(403, "구독 중일 때만 보낼 수 있어요.")
                check_muted(u, t)
                kind, content, eid = parse_message(b, u)
                bad = kind == "text" and has_bad(b.get("content"))
                room = fan_room(u, idol, t)
                if room["replies_left"] <= 0:
                    raise ApiError(429, "아티스트의 다음 메시지가 오면 다시 답장할 수 있어요.")
                if kind == "text" and len(content) > room["reply_limit"]:
                    raise ApiError(400, f"지금은 {room['reply_limit']}자까지 보낼 수 있어요. (구독일이 늘수록 늘어나요)")
                db.execute("INSERT INTO messages(idol_id,sender,user_id,kind,content,emoticon_id,char_count,created_at) "
                           "VALUES (?,?,?,?,?,?,?,?)", (idol["id"], "fan", u["id"], kind, content, eid, 0, t))
                if bad:
                    n = profanity_strike(u, idol["id"], t)
                    return {"ok": True, "profanity": n, "muted": n >= PROFANITY_LIMIT}
                if is_demo_idol(idol["id"]):
                    threading.Timer(AUTO_REPLY_DELAY + secrets.randbelow(15) / 10, auto_reply,
                                    args=(idol["id"], kind, content)).start()
                return {"ok": True}

        # ── 아이돌 ──
        if parts and parts[0] == "idol":
            u = self.user("idol")
            idol = db.execute("SELECT * FROM idols WHERE id=?", (u["idol_id"],)).fetchone()
            if not idol or idol["status"] != "active":
                raise ApiError(403, "정지된 아티스트 계정입니다.")
            if parts == ["idol", "home"]:
                rows = db.execute("SELECT m.*, COALESCE(fp.nickname, us.display_name, us.username) fan_name, "
                                  "(us.avatar IS NOT NULL) fan_has_avatar, us.avatar_ver fan_avatar_ver FROM messages m "
                                  "LEFT JOIN users us ON us.id=m.user_id "
                                  "LEFT JOIN fan_profiles fp ON fp.user_id=m.user_id AND fp.idol_id=m.idol_id "
                                  "WHERE m.idol_id=? AND m.sender!='system' "
                                  "ORDER BY m.created_at, m.id", (idol["id"],)).fetchall()
                fan_today = db.execute("SELECT COUNT(DISTINCT user_id) c FROM messages WHERE idol_id=? AND sender='fan' "
                                       "AND created_at>?", (idol["id"], t - DAY)).fetchone()["c"]
                return {"idol": idol_view(idol, None, t), "messages": [msg_view(r) for r in rows[-500:]],
                        "fans_today": fan_today, "nick_token": NICK_TOKEN, "now": t}
            if parts == ["idol", "post"] and P:
                kind, content, eid = parse_message(b, u)
                cc = count_chars(content) if kind == "text" else 0
                db.execute("INSERT INTO messages(idol_id,sender,user_id,kind,content,emoticon_id,char_count,created_at) "
                           "VALUES (?,?,?,?,?,?,?,?)", (idol["id"], "idol", u["id"], kind, content, eid, cc, t))
                return {"ok": True, "char_count": cc}

        # ── 관리자 ──
        if parts == ["admin", "switch"] and P:
            # 관리자 빠른 계정 전환: 팬 화면(관리자 전용 팬 계정) 또는 특정 아티스트 계정으로 바로 진입
            self.user("admin")
            target = b.get("target")
            if target == "fan":
                fan_name = ADMIN_EMAIL.split("@")[0] + "_fan"
                row = db.execute("SELECT id FROM users WHERE username=?", (fan_name,)).fetchone()
                uid = row["id"] if row else make_user(fan_name, None, display="관리자(팬 보기)", t=t)
                attach_demo(uid, t)
            else:
                row = db.execute("SELECT u.id FROM users u JOIN idols i ON i.id=u.idol_id "
                                 "WHERE u.role='idol' AND i.id=? AND i.status='active'", (int(target or 0),)).fetchone()
                if not row:
                    raise ApiError(404, "전환할 수 있는 활동 중 아티스트가 아닙니다.")
                uid = row["id"]
            return {"token": new_session(uid)}

        if parts and parts[0] == "admin":
            self.user("admin")
            return self.admin_api(parts[1:], P, b, t)

        raise ApiError(404, "없는 API입니다.")

    def admin_api(self, parts, P, b, t):
        if parts == ["overview"]:
            q = lambda sql, *a: db.execute(sql, a).fetchone()[0]  # noqa
            idols = [idol_view(i, None, t) for i in db.execute("SELECT * FROM idols ORDER BY status, id").fetchall()]
            for i in idols:
                acc = db.execute("SELECT username FROM users WHERE role='idol' AND idol_id=?", (i["id"],)).fetchone()
                i["login_id"] = acc["username"] if acc else None
            agencies = []
            for a in db.execute("SELECT * FROM agencies ORDER BY status, id").fetchall():
                agencies.append({**dict(a), "idols": q("SELECT COUNT(*) FROM idols WHERE agency_id=?", a["id"])})
            users = [dict(r) for r in db.execute(
                "SELECT u.id, u.username, u.display_name, u.provider, u.created_at, "
                "(SELECT COUNT(*) FROM subscriptions s WHERE s.user_id=u.id AND s.status='active') subs, "
                "(SELECT COUNT(*) FROM subscriptions s WHERE s.user_id=u.id) subs_total, "
                "(SELECT COALESCE(SUM(amount),0) FROM subscriptions s WHERE s.user_id=u.id) spent, "
                "(SELECT COALESCE(SUM(amount),0) FROM refunds r WHERE r.user_id=u.id) refunded, "
                "(SELECT COUNT(*) FROM messages m WHERE m.user_id=u.id AND m.sender='fan') msgs, "
                "(SELECT MAX(created_at) FROM messages m WHERE m.user_id=u.id AND m.sender='fan') last_active, "
                "(SELECT COUNT(*) FROM profanity_log p WHERE p.user_id=u.id) profanity, u.muted_until "
                "FROM users u WHERE role='fan' ORDER BY u.id DESC LIMIT 500").fetchall()]

            # ── 아티스트별 성과 (실데이터) ──
            w7 = t - 7 * DAY
            for i in idols:
                iid = i["id"]
                i["stats"] = {
                    "subs_total": q("SELECT COUNT(*) FROM subscriptions WHERE idol_id=?", iid),
                    "revenue_active": q("SELECT COALESCE(SUM(amount),0) FROM subscriptions WHERE idol_id=? AND status='active'", iid),
                    "revenue_total": q("SELECT COALESCE(SUM(amount),0) FROM subscriptions WHERE idol_id=?", iid),
                    "refunded": q("SELECT COALESCE(SUM(amount),0) FROM refunds WHERE idol_id=?", iid),
                    "idol_msgs_7d": q("SELECT COUNT(*) FROM messages WHERE idol_id=? AND sender='idol' AND deleted=0 AND created_at>?", iid, w7),
                    "fan_msgs_7d": q("SELECT COUNT(*) FROM messages WHERE idol_id=? AND sender='fan' AND deleted=0 AND created_at>?", iid, w7),
                    "active_fans_7d": q("SELECT COUNT(DISTINCT user_id) FROM messages WHERE idol_id=? AND sender='fan' AND created_at>?", iid, w7),
                    "last_idol_msg": q("SELECT MAX(created_at) FROM messages WHERE idol_id=? AND sender='idol' AND deleted=0 AND char_count>0", iid),
                    "profanity": q("SELECT COUNT(*) FROM profanity_log WHERE idol_id=?", iid),
                }
            for a in agencies:
                a["subscribers"] = q("SELECT COUNT(*) FROM subscriptions s JOIN idols i ON i.id=s.idol_id WHERE i.agency_id=? AND s.status='active'", a["id"])
                a["revenue"] = q("SELECT COALESCE(SUM(s.amount),0) FROM subscriptions s JOIN idols i ON i.id=s.idol_id WHERE i.agency_id=? AND s.status='active'", a["id"])
                a["refunded"] = q("SELECT COALESCE(SUM(r.amount),0) FROM refunds r JOIN idols i ON i.id=r.idol_id WHERE i.agency_id=?", a["id"])

            # ── 최근 14일 일별 추이 (서버 시간 기준 날짜) ──
            def day_key(ts):
                return datetime.fromtimestamp(ts, KST).strftime("%Y-%m-%d")
            days = [day_key(t - k * DAY) for k in range(13, -1, -1)]
            daily = {d: {"date": d, "idol_msgs": 0, "fan_msgs": 0, "new_subs": 0, "sales": 0, "refunds": 0,
                         "refund_amount": 0, "signups": 0, "profanity": 0} for d in days}
            since = t - 15 * DAY

            def bucket(sql, field, mode="count"):
                for r in db.execute(sql, (since,)).fetchall():
                    k = day_key(r[0])
                    if k in daily:
                        daily[k][field] += (r[1] if mode == "sum" else 1)
            bucket("SELECT created_at FROM messages WHERE sender='idol' AND created_at>?", "idol_msgs")
            bucket("SELECT created_at FROM messages WHERE sender='fan' AND created_at>?", "fan_msgs")
            bucket("SELECT started_at FROM subscriptions WHERE started_at>?", "new_subs")
            bucket("SELECT started_at, amount FROM subscriptions WHERE started_at>?", "sales", "sum")
            bucket("SELECT created_at FROM refunds WHERE created_at>?", "refunds")
            bucket("SELECT created_at, amount FROM refunds WHERE created_at>?", "refund_amount", "sum")
            bucket("SELECT created_at FROM users WHERE role='fan' AND created_at>?", "signups")
            bucket("SELECT created_at FROM profanity_log WHERE created_at>?", "profanity")

            subscriptions = [dict(r) for r in db.execute(
                "SELECT s.id, s.amount, s.status, s.started_at, s.expires_at, s.ended_at, i.name idol, "
                "COALESCE(u.display_name, u.username) fan FROM subscriptions s JOIN idols i ON i.id=s.idol_id "
                "JOIN users u ON u.id=s.user_id ORDER BY s.started_at DESC LIMIT 300").fetchall()]
            refunds = [dict(r) for r in db.execute(
                "SELECT r.id, r.amount, r.reason, r.created_at, i.name idol, COALESCE(u.display_name, u.username) fan "
                "FROM refunds r JOIN idols i ON i.id=r.idol_id JOIN users u ON u.id=r.user_id "
                "ORDER BY r.created_at DESC LIMIT 300").fetchall()]
            recent_msgs = [dict(r) for r in db.execute(
                "SELECT m.id, m.sender, m.kind, m.content, m.deleted, m.edited_at, m.char_count, m.created_at, i.name idol, "
                "COALESCE(u.display_name, u.username) who FROM messages m JOIN idols i ON i.id=m.idol_id "
                "LEFT JOIN users u ON u.id=m.user_id ORDER BY m.created_at DESC LIMIT 200").fetchall()]
            profanity = [dict(r) for r in db.execute(
                "SELECT p.created_at, i.name idol, COALESCE(u.display_name, u.username) fan, u.id user_id "
                "FROM profanity_log p LEFT JOIN idols i ON i.id=p.idol_id JOIN users u ON u.id=p.user_id "
                "ORDER BY p.created_at DESC LIMIT 200").fetchall()]
            w14 = t - 14 * DAY
            prev = {"sales_7d": q("SELECT COALESCE(SUM(amount),0) FROM subscriptions WHERE started_at>?", w7),
                    "sales_prev_7d": q("SELECT COALESCE(SUM(amount),0) FROM subscriptions WHERE started_at>? AND started_at<=?", w14, w7),
                    "msgs_7d": q("SELECT COUNT(*) FROM messages WHERE sender IN ('idol','fan') AND created_at>?", w7),
                    "msgs_prev_7d": q("SELECT COUNT(*) FROM messages WHERE sender IN ('idol','fan') AND created_at>? AND created_at<=?", w14, w7),
                    "signups_7d": q("SELECT COUNT(*) FROM users WHERE role='fan' AND created_at>?", w7),
                    "signups_prev_7d": q("SELECT COUNT(*) FROM users WHERE role='fan' AND created_at>? AND created_at<=?", w14, w7)}
            return {
                "daily": [daily[d] for d in days], "trend": prev,
                "subscriptions": subscriptions, "refunds": refunds, "recent_messages": recent_msgs, "profanity": profanity,
                "now": t, "offset_days": float(setting("time_offset", 0)) / DAY, "policy": policy(),
                "dev_mode": DEV_MODE,
                "stats": {
                    "fans": q("SELECT COUNT(*) FROM users WHERE role='fan'"),
                    "active_subs": q("SELECT COUNT(*) FROM subscriptions WHERE status='active'"),
                    "revenue": q("SELECT COALESCE(SUM(amount),0) FROM subscriptions WHERE status='active'"),
                    "refunded": q("SELECT COALESCE(SUM(amount),0) FROM refunds"),
                    "idols_active": q("SELECT COUNT(*) FROM idols WHERE status='active'"),
                    "idols_banned": q("SELECT COUNT(*) FROM idols WHERE status='banned'"),
                    "messages_today": q("SELECT COUNT(*) FROM messages WHERE sender IN ('idol','fan') AND created_at>?", t - DAY),
                    "refund_count": q("SELECT COUNT(*) FROM refunds"),
                    "subs_total": q("SELECT COUNT(*) FROM subscriptions"),
                    "sales_total": q("SELECT COALESCE(SUM(amount),0) FROM subscriptions"),
                    "muted_now": q("SELECT COUNT(*) FROM users WHERE muted_until>?", t),
                    "profanity_7d": q("SELECT COUNT(*) FROM profanity_log WHERE created_at>?", t - 7 * DAY),
                    "agencies_banned": q("SELECT COUNT(*) FROM agencies WHERE status='banned'"),
                    "at_risk": sum(1 for i in idols if i["status"] == "active" and i["activity"]["chars_7d"] < i["activity"]["min_chars"]
                                   and i["activity"]["deadline"] - t < 2 * DAY),
                },
                "idols": idols, "agencies": agencies, "users": users,
                "audit": [dict(r) for r in db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 100").fetchall()],
            }
        if parts == ["policy"] and P:
            for k in DEFAULT_POLICY:
                v = int(b.get(k, 0))
                if not 1 <= v <= 10000:
                    raise ApiError(400, "정책 값이 올바르지 않습니다.")
                set_setting(k, v)
            audit(f"[정책 변경] {policy()}", t)
            return {"ok": True}
        if parts == ["idols"] and P:
            name = (b.get("name") or "").strip()
            login = (b.get("login_id") or "").strip()
            pw = b.get("password") or ""
            if not name or not re.fullmatch(r"[A-Za-z0-9_]{3,20}", login) or len(pw) < 4:
                raise ApiError(400, "이름, 로그인 ID(영문/숫자 3~20자), 비밀번호(4자 이상)를 확인하세요.")
            if db.execute("SELECT 1 FROM users WHERE username=?", (login,)).fetchone():
                raise ApiError(409, "이미 사용 중인 로그인 ID입니다.")
            agency_id = None
            agency_name = (b.get("agency") or "").strip()
            if agency_name:
                ag = db.execute("SELECT * FROM agencies WHERE name=?", (agency_name,)).fetchone()
                if ag and ag["status"] == "banned":
                    raise ApiError(403, "영구 정지된 소속사에는 아티스트를 등록할 수 없습니다.")
                agency_id = ag["id"] if ag else db.execute("INSERT INTO agencies(name) VALUES (?)",
                                                           (agency_name,)).lastrowid
            color = b.get("color") if re.fullmatch(r"#[0-9a-fA-F]{6}", b.get("color") or "") else "#8b5cf6"
            iid = db.execute("INSERT INTO idols(name,agency_id,price,color,joined_at) VALUES (?,?,?,?,?)",
                             (name, agency_id, max(0, int(b.get("price") or 4500)), color, t)).lastrowid
            make_user(login, pw, role="idol", idol_id=iid, display=name, t=t)
            audit(f"[등록] 아티스트 '{name}' ({agency_name or '개인'})", t)
            return {"ok": True}
        if len(parts) == 3 and parts[0] == "users" and parts[2] == "unmute" and P:
            db.execute("UPDATE users SET muted_until=NULL WHERE id=?", (int(parts[1]),))
            audit(f"[채팅 제한 해제] 회원 #{parts[1]}", t)
            return {"ok": True}
        if len(parts) == 3 and parts[0] == "idols" and parts[2] == "avatar" and P:
            # 관리자가 아티스트 프로필 사진 등록/변경 (빈 값이면 삭제)
            idol = db.execute("SELECT id FROM idols WHERE id=?", (int(parts[1]),)).fetchone()
            if not idol:
                raise ApiError(404, "아티스트를 찾을 수 없습니다.")
            img = decode_image(b["avatar"]) if b.get("avatar") else None
            db.execute("UPDATE idols SET avatar=?, avatar_ver=avatar_ver+1 WHERE id=?", (img, idol["id"]))
            db.execute("UPDATE users SET avatar=?, avatar_ver=avatar_ver+1 WHERE role='idol' AND idol_id=?", (img, idol["id"]))
            return {"ok": True}
        if len(parts) == 3 and parts[0] == "idols" and parts[2] == "ban" and P:
            idol = db.execute("SELECT * FROM idols WHERE id=? AND status='active'", (int(parts[1]),)).fetchone()
            if not idol:
                raise ApiError(404, "활성 아티스트가 아닙니다.")
            ban_idols([idol], {idol["id"]: "관리자 수동 정지: " + ((b.get("reason") or "").strip() or "운영정책 위반")}, t)
            return {"ok": True}
        if len(parts) == 3 and parts[0] == "agencies" and parts[2] == "ban" and P:
            ag = db.execute("SELECT * FROM agencies WHERE id=? AND status='active'", (int(parts[1]),)).fetchone()
            if not ag:
                raise ApiError(404, "활성 소속사가 아닙니다.")
            ban_agency(ag["id"], "관리자 수동 정지: " + ((b.get("reason") or "").strip() or "운영정책 위반"), t)
            return {"ok": True}
        if parts == ["advance"] and P and DEV_MODE:
            set_setting("time_offset", float(setting("time_offset", 0)) + float(b.get("days", 1)) * DAY)
            db.commit()
            return {"ok": True, "punished": enforce()}
        if parts == ["reset"] and P and DEV_MODE:
            for tb in ("settings", "agencies", "idols", "subscriptions", "refunds", "messages", "notifications", "audit"):
                db.execute(f"DELETE FROM {tb}")
            db.execute("DELETE FROM fan_profiles")
            db.execute("DELETE FROM profanity_log")
            db.execute("UPDATE users SET muted_until=NULL")
            db.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE role='idol')")
            db.execute("DELETE FROM users WHERE role='idol'")
            db.commit()
            seed()
            for uname in (DEMO_FAN, ADMIN_EMAIL.split("@")[0] + "_fan"):
                row = db.execute("SELECT id FROM users WHERE username=?", (uname,)).fetchone()
                if row:
                    attach_demo(row["id"], now())
            return {"ok": True}
        raise ApiError(404, "없는 API입니다.")


def main():
    init_db()
    url = f"http://localhost:{PORT}"
    try:
        server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    except OSError:
        print(f"이미 실행 중입니다 -> {url}")
        if "--open" in sys.argv:
            webbrowser.open(url + ("/#demo" if "--demo" in sys.argv else ""))
        return
    threading.Thread(target=enforcer_loop, daemon=True).start()
    p = policy()
    print("=" * 52)
    print(f"  Pulse 서버 실행 중  ->  {url}")
    print(f"  정책: {p['window_days']}일 / {p['min_chars']}자   DEV_MODE={DEV_MODE}")
    print(f"  관리자: {ADMIN_EMAIL} / admin1234")
    print("  아이돌: harin, seojun, yuna, gio / 1234")
    print("  이 창을 닫으면 서버가 종료됩니다.")
    print("=" * 52)
    if "--open" in sys.argv:
        target = url + ("/#demo" if "--demo" in sys.argv else "")
        threading.Timer(0.8, lambda: webbrowser.open(target)).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
