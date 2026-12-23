"""실행 환경 설정 — 환경변수 하나(APP_MODE)로 운영 / 시연 / 개발을 나눈다.

production  : 운영. 시연 데이터·시간 이동·초기화·테스트 로그인 없음. ADMIN_PASSWORD 필수.
demo        : 공개 시연 서버. 방문자마다 따로 만든 시연 팬 계정, 시연 아티스트만 비밀번호 없이 입장.
              시간 이동·초기화·테스트 로그인은 막힘.
development : 이 PC에서 개발·시험. 모든 시험 도구 사용 가능.
"""
import json
import os
import secrets
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(BASE, "static")


def _env(name, default=None):
    v = os.environ.get(name)
    return v if v not in (None, "") else default


def _mode():
    mode = (_env("APP_MODE") or "").lower()
    if mode in ("production", "demo", "development"):
        return mode
    # 예전 설정(DEV_MODE / LOGIN_TEST)과 호환: DEV_MODE=1 이고 LOGIN_TEST=0 이면 공개 시연 서버
    if _env("DEV_MODE") == "1":
        return "development" if _env("LOGIN_TEST", "1") == "1" else "demo"
    return "production"


MODE = _mode()
IS_PROD = MODE == "production"
DEMO_ENABLED = MODE in ("demo", "development")      # 시연 데이터 · 역할 고르기 · 자동 답장
DEV_TOOLS = MODE == "development"                    # 시간 이동 · 초기화 · 테스트 로그인 · 관리자 시연
LOGIN_TEST = DEV_TOOLS and _env("LOGIN_TEST", "1") == "1"
DEV_MODE = DEV_TOOLS                                 # 예전 이름 (테스트 코드 호환)

PORT = int(_env("PORT", "8000"))
DATABASE_URL = _env("DATABASE_URL")                  # postgresql://... 이면 PostgreSQL, 없으면 SQLite
DB_PATH = _env("DB_PATH") or os.path.join(BASE, "data.db")

# ── 소셜 로그인 (config.json 또는 환경변수) ──
CONFIG_PATH = os.path.join(BASE, "config.json")
CONFIG = {}
if os.path.isfile(CONFIG_PATH):
    with open(CONFIG_PATH, encoding="utf-8") as _f:
        CONFIG = json.load(_f)
for _p in ("google", "kakao", "naver"):
    _id, _sec = _env(f"{_p.upper()}_CLIENT_ID"), _env(f"{_p.upper()}_CLIENT_SECRET")
    if _id:
        CONFIG[_p] = {"client_id": _id, "client_secret": _sec or ""}

BASE_URL = (_env("BASE_URL") or _env("RENDER_EXTERNAL_URL") or CONFIG.get("base_url")
            or f"http://localhost:{PORT}").rstrip("/")
SECURE_COOKIE = BASE_URL.startswith("https://")
# Render 같은 호스팅은 앞단 프록시가 X-Forwarded-For 끝에 실제 접속 IP를 붙인다
TRUST_PROXY = _env("TRUST_PROXY", "1" if _env("RENDER") else "0") == "1"

ADMIN_EMAIL = (_env("ADMIN_EMAIL") or CONFIG.get("admin_email") or "eunyool100208@gmail.com").lower()
ADMIN_PASSWORD = _env("ADMIN_PASSWORD")
ADMIN_PASSWORD_GENERATED = False
if not ADMIN_PASSWORD and DEV_TOOLS:
    ADMIN_PASSWORD = secrets.token_urlsafe(12)      # 개발 모드: 실행할 때마다 새로 만들어 화면에 보여 줌
    ADMIN_PASSWORD_GENERATED = True

# ── 정책 · 한도 ──
DAY = 86400
DEFAULT_POLICY = {"window_days": 7, "min_chars": 100, "sub_days": 30}
REPLY_BASE, REPLY_STEP, REPLY_MAX = 20, 2, 100       # 팬 답장 글자 수: 첫날 20자, 하루 +2자, 최대 100자
REPLIES_PER_MSG = 3                                  # 아티스트 메시지 1개당 팬 답장 횟수
PROFANITY_LIMIT, PROFANITY_WINDOW_H, MUTE_HOURS = 3, 24, 5
IDOL_MSG_MAX = 2000
EMOTICON_MAX = 48
RENEW_BEFORE_DAYS = 7                                # 만료 7일 전부터 다음 이용권 미리 구매 가능
EXPIRY_NOTICE_DAYS = (3, 1)                          # 만료 3일 전 · 1일 전 알림
WARN_HOURS = (48, 24)                                # 정지 48시간 · 24시간 전 아티스트 경고

SESSION_DAYS = 30                                    # 로그인 유지 최대 기간
SESSION_IDLE_DAYS = 14                               # 이 기간 동안 쓰지 않으면 로그아웃
PBKDF2_ITERATIONS = int(_env("PBKDF2_ITERATIONS", "310000"))
PAYMENT_MODE = "test"                                # 실제 결제 대행사 연결 전: 시험 결제만 기록

MEDIA_LIMITS = {                                     # 종류별 최대 크기(바이트)와 길이(초)
    "image": {"bytes": 5 * 1024 * 1024, "seconds": 0},
    "video": {"bytes": 25 * 1024 * 1024, "seconds": 180},
    "voice": {"bytes": 4 * 1024 * 1024, "seconds": 120},
}
MEDIA_QUOTA = 300 * 1024 * 1024                      # 한 사람이 올릴 수 있는 전체 용량
FAN_MEDIA_KINDS = ("image", "voice")                 # 팬 답장에 쓸 수 있는 첨부
IDOL_MEDIA_KINDS = ("image", "video", "voice")

AUTO_REPLY_DELAY = float(_env("AUTO_REPLY_DELAY", "1.5"))
AUTO_REPLY_ALL = DEMO_ENABLED and _env("AUTO_REPLY_ALL", "1") == "1"   # 시연: 모든 시연 아티스트 자동 답장
DEMO_TTL_HOURS = 24                                  # 시연 방문자 계정 보관 시간


def check_startup():
    """운영 모드에서 꼭 필요한 설정이 빠졌으면 시작하지 않는다."""
    problems = []
    if IS_PROD:
        if not ADMIN_PASSWORD:
            problems.append("ADMIN_PASSWORD 환경변수가 없습니다.")
        elif len(ADMIN_PASSWORD) < 12:
            problems.append("ADMIN_PASSWORD는 12자 이상이어야 합니다.")
    if problems:
        print("Pulse를 시작할 수 없습니다 (APP_MODE=production):", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        sys.exit(2)
