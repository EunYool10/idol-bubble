"""가입 · 로그인 · 시연 입장 · 내 정보 · 설정 · 알림 · 이의제기 · 환불 상세"""
import json
import re

from .. import config
from ..accounts import make_user, set_password
from ..core import DEFAULT_PREFS, audit, avatar_url, decode_image, display, policy, prefs_of
from ..db import db
from ..errors import ApiError
from ..moderation import mask_bad
from ..security import (as_int, as_text, check_password_policy, create_session, drop_session, drop_user_sessions,
                        limiter, verify_pw)
from ..views import refund_detail
from .http import route
from .oauth import OAUTH, PROVIDER_NAMES, provider_ready, social_login


def _login_response(ctx, user_id, role, scope="full", extra=None):
    token = create_session(user_id, ctx.ip, ctx.h.headers.get("User-Agent"), scope=scope,
                           days=1 if scope != "full" else None)
    ctx.set_session_cookie(token, 1 if scope != "full" else None)
    return {"token": token, "role": role, **(extra or {})}


@route("GET", "/policy", auth=False)
def get_policy(ctx):
    return {**policy(), "mode": config.MODE, "demo": config.DEMO_ENABLED, "dev_tools": config.DEV_TOOLS,
            "dev_mode": config.DEV_TOOLS, "login_test": config.LOGIN_TEST, "now": ctx.t,
            "providers": {p: provider_ready(p) for p in OAUTH}, "payment_mode": config.PAYMENT_MODE,
            "reply": {"base": config.REPLY_BASE, "step": config.REPLY_STEP, "max": config.REPLY_MAX,
                      "per_msg": config.REPLIES_PER_MSG},
            "media": {k: v for k, v in config.MEDIA_LIMITS.items()},
            "fan_media": list(config.FAN_MEDIA_KINDS), "idol_media": list(config.IDOL_MEDIA_KINDS),
            "admin_password_login": bool(config.ADMIN_PASSWORD)}


@route("POST", "/signup", auth=False)
def signup(ctx):
    b = ctx.json()
    limiter.hit("signup_ip", ctx.ip)
    username = b.get("username") if isinstance(b.get("username"), str) else ""
    username = username.strip()
    if not 2 <= len(username) <= 20:
        raise ApiError(400, "아이디는 2~20자로 입력하세요.")
    if not re.fullmatch(r"[A-Za-z0-9_가-힣]+", username):
        raise ApiError(400, "아이디는 한글/영문/숫자/_ 만 사용할 수 있어요.")
    if username.lower() == config.ADMIN_EMAIL or username.lower().startswith(("demo_", "admin")):
        raise ApiError(400, "쓸 수 없는 아이디예요.")
    check_password_policy(b.get("password") or "", username)
    if db.val("SELECT 1 FROM users WHERE LOWER(username)=LOWER(?)", username):
        raise ApiError(409, "이미 사용 중인 아이디입니다.")
    nick = as_text(b.get("nickname"), "닉네임", 0, 12)
    uid = make_user(username, b["password"], display=mask_bad(nick) or None, t=ctx.t)
    return _login_response(ctx, uid, "fan")


@route("POST", "/login", auth=False)
def login(ctx):
    b = ctx.json()
    limiter.hit("login_ip", ctx.ip)
    username = (b.get("username") if isinstance(b.get("username"), str) else "").strip()
    pw = b.get("password") if isinstance(b.get("password"), str) else ""
    if not (2 <= len(username) <= 80) or not pw or len(pw) > 128:
        raise ApiError(400, "아이디와 비밀번호를 입력하세요.")
    limiter.check_locked(username)
    u = db.one("SELECT * FROM users WHERE username=? AND provider='local'", username)
    if not verify_pw(u, pw) or (u.get("is_demo") and not config.DEMO_ENABLED):
        limiter.fail(username)
        if u and u["role"] == "admin":
            audit("[관리자 로그인 실패]", ctx.t, action="admin_login_fail", ip=ctx.ip)
        raise ApiError(401, "아이디 또는 비밀번호가 올바르지 않습니다.", "bad_login", keep=True)
    limiter.success(username)
    if (u.get("pw_iter") or 0) < config.PBKDF2_ITERATIONS and not u.get("is_demo"):
        set_password(u["id"], pw)          # 예전 방식으로 저장된 비밀번호는 로그인할 때 더 강하게 다시 저장
    db.run("UPDATE users SET last_login_at=? WHERE id=?", ctx.t, u["id"])
    if u["role"] == "idol":
        idol = db.one("SELECT * FROM idols WHERE id=?", u["idol_id"])
        if not idol or idol["status"] != "active":
            # 정지된 아티스트: 정지 사유 확인과 이의제기만 할 수 있는 하루짜리 로그인
            token = create_session(u["id"], ctx.ip, ctx.h.headers.get("User-Agent"), scope="appeal", days=1)
            ctx.set_session_cookie(token, 1)
            raise ApiError(403, "영구 정지된 아티스트 계정입니다.", "idol_banned", keep=True,
                           extra={"appeal_token": token, "ban": {"reason": idol["ban_reason"] if idol else "",
                                                                 "banned_at": idol["banned_at"] if idol else None}})
    if u["role"] == "admin":
        audit("[관리자 로그인] 비밀번호", ctx.t, actor=u, action="admin_login", ip=ctx.ip)
    return _login_response(ctx, u["id"], u["role"])


@route("POST", "/logout", auth=False, appeal_ok=True)
def logout(ctx):
    drop_session(ctx.token)
    ctx.clear_session_cookie()
    return {}


@route("POST", "/logout-all")
def logout_all(ctx):
    drop_user_sessions(ctx.real_user["id"], keep_token=ctx.token)
    return {}


@route("GET", "/sessions")
def sessions(ctx):
    from ..security import token_hash
    mine = token_hash(ctx.token) if ctx.token else ""
    rows = db.all("SELECT token_hash, created_at, last_seen_at, ip, user_agent FROM auth_sessions WHERE user_id=? "
                  "AND scope='full' ORDER BY last_seen_at DESC LIMIT 20", ctx.real_user["id"])
    return {"sessions": [{"current": r["token_hash"] == mine, "created_at": r["created_at"],
                          "last_seen_at": r["last_seen_at"], "device": _device(r["user_agent"])} for r in rows]}


def _device(ua):
    ua = ua or ""
    os_ = next((n for k, n in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"),
                               ("Mac OS", "Mac"), ("Linux", "Linux")) if k in ua), "알 수 없는 기기")
    br = next((n for k, n in (("Edg/", "Edge"), ("SamsungBrowser", "삼성 인터넷"), ("Whale", "웨일"), ("Chrome", "Chrome"),
                              ("Firefox", "Firefox"), ("Safari", "Safari")) if k in ua), "")
    return f"{os_} · {br}" if br else os_


# ───────────── 시연 ─────────────
def _demo_only():
    if not config.DEMO_ENABLED:
        raise ApiError(404, "없는 API입니다.")


@route("POST", "/auth/browse", auth=False)
def browse(ctx):
    """로그인 화면 '둘러보기' (개발 모드 전용): 시연 팬 계정으로 바로 입장"""
    if not config.LOGIN_TEST:
        raise ApiError(404, "없는 API입니다.")
    from .. import demo
    limiter.hit("demo", ctx.ip)
    return _login_response(ctx, demo.new_visitor(ctx.t), "fan")


@route("GET", "/demo/artists", auth=False)
def demo_artists(ctx):
    _demo_only()
    from .. import demo
    rows = db.all("SELECT i.id, i.name, i.color, i.bio, i.status, i.avatar_ver, i.is_demo, "
                  "CASE WHEN i.avatar IS NULL THEN 0 ELSE 1 END has_avatar, u.username login FROM idols i "
                  "JOIN users u ON u.idol_id=i.id AND u.role='idol' WHERE i.is_demo=1 OR ?=1 "
                  "ORDER BY i.status='banned', i.id", 1 if config.DEV_TOOLS else 0)
    order = {login: k for k, login in enumerate(demo.DEMO_REPLY_LOGINS)}
    out = [{"id": r["id"], "name": r["name"], "color": r["color"], "bio": r["bio"] or "", "status": r["status"],
            "agency": None, "avatar": avatar_url("idol", r), "demo": demo.is_auto_reply_idol(r),
            "subscribers": db.val("SELECT COUNT(DISTINCT user_id) FROM subscriptions WHERE idol_id=? AND status='active'",
                                  r["id"]), "_o": order.get(r["login"], 99)} for r in rows]
    out.sort(key=lambda x: (x["status"] != "active", x.pop("_o")))
    return {"artists": out}


@route("POST", "/auth/demo-as", auth=False)
def demo_as(ctx):
    """시연 역할 고르기: 팬(방문자마다 새 시연 계정) / 시연 아티스트 / 관리자(개발 PC에서만)"""
    _demo_only()
    from .. import demo
    b = ctx.json()
    limiter.hit("demo", ctx.ip)
    role = b.get("role")
    if role == "fan":
        return _login_response(ctx, demo.new_visitor(ctx.t), "fan")
    if role == "idol":
        if b.get("idol_id"):
            row = db.one("SELECT u.id FROM users u JOIN idols i ON i.id=u.idol_id WHERE u.role='idol' AND i.id=? "
                         "AND i.status='active' AND (i.is_demo=1 OR ?=1)", as_int(b["idol_id"], "아티스트"),
                         1 if config.DEV_TOOLS else 0)
        else:
            row = db.one("SELECT u.id FROM users u JOIN idols i ON i.id=u.idol_id WHERE u.username=? AND i.status='active'",
                         demo.DEMO_ACTIVE)
        if not row:
            raise ApiError(403, "정지된 아티스트예요. 다른 아티스트를 골라 주세요.")
        return _login_response(ctx, row["id"], "idol")
    if role == "admin":
        # 개발 모드에서 이 PC로 직접 접속할 때만 (터널·호스팅의 프록시 경유 접속은 차단)
        if not config.DEV_TOOLS or ctx.h.client_address[0] not in ("127.0.0.1", "::1") or ctx.h.proxied():
            raise ApiError(403, "관리자 시연은 서버 PC에서만 가능해요. 다른 기기에서는 관리자 계정으로 로그인하세요.")
        row = db.one("SELECT id FROM users WHERE username=?", config.ADMIN_EMAIL)
        return _login_response(ctx, row["id"], "admin")
    raise ApiError(400, "역할을 선택하세요.")


@route("POST", "/auth/demo", auth=False)
def test_social(ctx):
    """소셜 로그인 키 없이 시험 (개발 모드 전용)"""
    b = ctx.json()
    provider = b.get("provider")
    if not config.LOGIN_TEST or provider not in OAUTH:
        raise ApiError(404, "없는 API입니다.")
    token, role = social_login(provider, "demo", f"{PROVIDER_NAMES[provider]} 테스트 사용자", ctx.ip)
    ctx.set_session_cookie(token)
    return {"token": token, "role": role}


# ───────────── 내 정보 ─────────────
@route("GET", "/me", appeal_ok=True)
def me(ctx):
    u = ctx.user
    base = {"id": u["id"], "username": u["username"], "name": display(u), "role": u["role"],
            "bio": u["bio"] or "", "avatar": avatar_url("user", u), "has_password": bool(u["pw_hash"]),
            "provider": u["provider"], "now": ctx.t, "is_demo": bool(u.get("is_demo")),
            "prefs": prefs_of(u), "scope": ctx.session["scope"]}
    if ctx.user["id"] != ctx.real_user["id"]:
        base["acting"] = {"admin_name": display(ctx.real_user)}
    if u["role"] == "idol":
        idol = db.one("SELECT id, name, status, ban_reason, banned_at FROM idols WHERE id=?", u["idol_id"])
        base["idol"] = idol
        if ctx.session["scope"] != "full":
            base["appeals"] = _my_appeals(u)
            return base
    unread = db.val("SELECT COUNT(*) FROM notifications WHERE user_id=? AND read=0", u["id"])
    base["unread"] = unread
    if u["role"] != "fan":
        return base
    subs = db.all("SELECT s.*, i.name idol_name, i.color, p.status pay_status, p.method pay_method FROM subscriptions s "
                  "JOIN idols i ON i.id=s.idol_id LEFT JOIN payments p ON p.subscription_id=s.id "
                  "WHERE s.user_id=? ORDER BY s.started_at DESC, s.id DESC", u["id"])
    refunds = db.all("SELECT r.*, i.name idol_name FROM refunds r JOIN idols i ON i.id=r.idol_id "
                     "WHERE r.user_id=? ORDER BY r.created_at DESC, r.id DESC", u["id"])
    notis = db.all("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 50", u["id"])
    return {**base, "subscriptions": subs, "refunds": refunds, "notifications": notis,
            "refund_total": sum(r["amount"] for r in refunds), "muted_until": u.get("muted_until"),
            "appeals": _my_appeals(u)}


@route("POST", "/profile")
def profile(ctx):
    u, b = ctx.user, ctx.json()
    name = mask_bad(as_text(b.get("name"), "이름", 1, 12))
    bio = mask_bad(as_text(b.get("bio"), "상태메시지", 0, 60))
    img = decode_image(b["avatar"]) if b.get("avatar") else None
    remove = b.get("avatar") == ""
    if u["role"] == "idol":
        # 아티스트: 활동명은 관리자만 바꾸고, 사진 · 상태메시지 · 테마색은 직접 바꾼다
        name = u["display_name"]
        color = b.get("color") if re.fullmatch(r"#[0-9a-fA-F]{6}", b.get("color") or "") else None
        db.run("UPDATE idols SET bio=?, color=COALESCE(?, color) WHERE id=?", bio, color, u["idol_id"])
        if img or remove:
            db.run("UPDATE idols SET avatar=?, avatar_ver=avatar_ver+1 WHERE id=?", img, u["idol_id"])
    db.run("UPDATE users SET display_name=?, bio=? WHERE id=?", name, bio, u["id"])
    if img or remove:
        db.run("UPDATE users SET avatar=?, avatar_ver=avatar_ver+1 WHERE id=?", img, u["id"])
    return {}


@route("POST", "/password")
def password(ctx):
    u, b = ctx.user, ctx.json()
    if not u["pw_hash"]:
        raise ApiError(400, "소셜 로그인 계정은 비밀번호가 없어요.")
    limiter.check_locked(u["username"])
    if not verify_pw(u, b.get("current") or ""):
        limiter.fail(u["username"])
        raise ApiError(400, "현재 비밀번호가 올바르지 않습니다.")
    new = b.get("new") or ""
    check_password_policy(new, u["username"])
    if new == b.get("current"):
        raise ApiError(400, "지금과 다른 비밀번호를 정해 주세요.")
    set_password(u["id"], new)
    drop_user_sessions(u["id"], keep_token=ctx.token)      # 다른 기기는 로그아웃
    return {}


@route("GET", "/settings/notifications")
def get_prefs(ctx):
    return {"prefs": prefs_of(ctx.user)}


@route("POST", "/settings/notifications")
def set_prefs(ctx):
    b = ctx.json()
    cur = prefs_of(ctx.user)
    for k in DEFAULT_PREFS:
        if k in b:
            cur[k] = bool(b[k])
    db.run("UPDATE users SET notify_prefs=? WHERE id=?", json.dumps(cur), ctx.user["id"])
    return {"prefs": cur}


# ───────────── 알림 ─────────────
@route("GET", "/notifications")
def notifications(ctx):
    rows = db.all("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100", ctx.user["id"])
    return {"notifications": rows, "unread": sum(1 for r in rows if not r["read"])}


@route("POST", "/notifications/read")
def notifications_read(ctx):
    db.run("UPDATE notifications SET read=1 WHERE user_id=? AND read=0", ctx.user["id"])
    return {}


# ───────────── 환불 상세 ─────────────
@route("GET", r"/refunds/(\d+)")
def refund(ctx, rid):
    r = db.one("SELECT * FROM refunds WHERE id=?", int(rid))
    if not r or (r["user_id"] != ctx.user["id"] and ctx.real_user["role"] != "admin"):
        raise ApiError(404, "환불 내역을 찾을 수 없어요.")
    return {"refund": refund_detail(r)}


# ───────────── 이의제기 ─────────────
def _my_appeals(u):
    return db.all("SELECT id, target, message, status, admin_note, created_at, decided_at FROM appeals WHERE user_id=? "
                  "ORDER BY id DESC LIMIT 20", u["id"])


@route("GET", "/appeals", appeal_ok=True)
def my_appeals(ctx):
    return {"appeals": _my_appeals(ctx.user)}


@route("POST", "/appeals", appeal_ok=True)
def create_appeal(ctx):
    """정지된 아티스트(정지 이의제기) · 채팅 제한된 팬(제한 이의제기)"""
    u, b = ctx.user, ctx.json()
    limiter.hit("appeal", str(u["id"]))
    message = mask_bad(as_text(b.get("message"), "이의제기 내용", 10, 1000))
    if u["role"] == "idol":
        idol = db.one("SELECT * FROM idols WHERE id=?", u["idol_id"])
        if not idol or idol["status"] != "banned":
            raise ApiError(400, "정지된 계정만 이의제기할 수 있어요.")
        target, idol_id = "ban", idol["id"]
        sanction = db.val("SELECT id FROM sanctions WHERE target_type='idol' AND target_id=? AND lifted_at IS NULL "
                          "ORDER BY id DESC LIMIT 1", idol["id"])
    elif u["role"] == "fan":
        if not (u.get("muted_until") and u["muted_until"] > ctx.t):
            raise ApiError(400, "채팅이 제한된 동안에만 이의제기할 수 있어요.")
        target, idol_id, sanction = "mute", None, None
    else:
        raise ApiError(400, "이의제기할 수 없는 계정이에요.")
    if db.val("SELECT 1 FROM appeals WHERE user_id=? AND target=? AND status='pending'", u["id"], target):
        raise ApiError(409, "이미 접수한 이의제기가 있어요. 결과를 기다려 주세요.")
    aid = db.insert("INSERT INTO appeals(user_id,target,idol_id,sanction_id,message,status,created_at) VALUES (?,?,?,?,?,?,?)",
                    u["id"], target, idol_id, sanction, message, "pending", ctx.t)
    audit(f"[이의제기 접수] {display(u)} ({'정지' if target == 'ban' else '채팅 제한'})", ctx.t, actor=None,
          action="appeal_create", target_type="appeal", target_id=aid)
    from ..events import emit
    emit(["admin"], {"type": "appeal"})
    return {"id": aid}

