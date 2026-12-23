"""소셜 로그인 (구글 · 카카오 · 네이버)"""
import json
import secrets
import threading
import time
import urllib.request
from urllib.parse import urlencode

from .. import config
from ..accounts import make_user, random_username
from ..core import audit, now
from ..db import LOCK, db
from ..errors import ApiError
from ..security import create_session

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
_states = {}
_slock = threading.Lock()


def provider_ready(p):
    c = config.CONFIG.get(p) or {}
    return bool(c.get("client_id")) and (p == "kakao" or bool(c.get("client_secret")))


def http_json(url, data=None, headers=None):
    body = urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers=headers or {})
    if body is not None:
        req.add_header("Content-Type", "application/x-www-form-urlencoded;charset=utf-8")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def oauth_profile(provider, code, state):
    c = config.CONFIG[provider]
    data = {"grant_type": "authorization_code", "client_id": c["client_id"], "code": code,
            "redirect_uri": f"{config.BASE_URL}/auth/{provider}/callback"}
    if c.get("client_secret"):
        data["client_secret"] = c["client_secret"]
    if provider == "naver":
        data["state"] = state
    tok = http_json(OAUTH[provider]["token"], data)
    if "access_token" not in tok:
        raise ApiError(400, "토큰 발급 실패")
    me = http_json(OAUTH[provider]["me"], headers={"Authorization": "Bearer " + tok["access_token"]})
    if provider == "google":
        if me.get("email_verified") and (me.get("email") or "").lower() == config.ADMIN_EMAIL:
            return "__admin__", "관리자"
        return me["sub"], me.get("name") or me.get("email") or "구글 사용자"
    if provider == "kakao":
        nick = (me.get("properties") or {}).get("nickname") or \
               ((me.get("kakao_account") or {}).get("profile") or {}).get("nickname")
        return str(me["id"]), nick or "카카오 사용자"
    r = me.get("response") or {}
    return r["id"], r.get("nickname") or r.get("name") or "네이버 사용자"


def social_login(provider, uid, nickname, ip=None, ua=None):
    """반환: (토큰, 역할). LOCK 안에서 부른다."""
    t = now()
    from ..moderation import mask_bad
    nickname = mask_bad((nickname or "")[:20]) or PROVIDER_NAMES[provider] + " 사용자"
    if provider == "google" and uid == "__admin__":
        admin = db.one("SELECT id FROM users WHERE username=?", config.ADMIN_EMAIL)
        audit("[관리자 로그인] 구글", t, actor=admin, action="admin_login", ip=ip)
        return create_session(admin["id"], ip, ua), "admin"
    row = db.one("SELECT user_id FROM social_accounts WHERE provider=? AND provider_uid=?", provider, uid)
    if row:
        user_id = row["user_id"]
        db.run("UPDATE users SET display_name=? WHERE id=?", nickname, user_id)
    else:
        user_id = make_user(random_username(provider), None, display=nickname, provider=provider, t=t)
        db.execute("INSERT INTO social_accounts(provider,provider_uid,user_id) VALUES (?,?,?)", (provider, uid, user_id))
    db.run("UPDATE users SET last_login_at=? WHERE id=?", t, user_id)
    return create_session(user_id, ip, ua), "fan"


def handle(h, path, q):
    parts = path.strip("/").split("/")  # auth/<provider>/<start|callback>
    if len(parts) != 3 or parts[1] not in OAUTH:
        return h.redirect("/")
    provider, step = parts[1], parts[2]
    if not provider_ready(provider):
        return h.redirect("/#error=" + PROVIDER_NAMES[provider] + " 로그인이 아직 준비되지 않았어요")
    c = config.CONFIG[provider]
    if step == "start":
        state = secrets.token_urlsafe(16)
        with _slock:
            for k, (_, exp) in list(_states.items()):
                if exp < time.time():
                    del _states[k]
            _states[state] = (provider, time.time() + 600)
        params = {"response_type": "code", "client_id": c["client_id"], "state": state,
                  "redirect_uri": f"{config.BASE_URL}/auth/{provider}/callback"}
        if OAUTH[provider]["scope"]:
            params["scope"] = OAUTH[provider]["scope"]
        return h.redirect(OAUTH[provider]["auth"] + "?" + urlencode(params))
    if step == "callback":
        state = (q.get("state") or [""])[0]
        code = (q.get("code") or [""])[0]
        with _slock:
            saved = _states.pop(state, None)
        if not saved or saved[0] != provider or saved[1] < time.time() or not code:
            return h.redirect("/#error=로그인이 취소되었거나 만료되었습니다")
        try:
            uid, nick = oauth_profile(provider, code, state)
        except Exception:  # noqa
            return h.redirect("/#error=소셜 로그인에 실패했습니다")
        from .http import Ctx
        from urllib.parse import urlparse
        ctx = Ctx(h, "GET", urlparse(h.path))
        with LOCK:
            db.ensure_alive()
            token, role = social_login(provider, uid, nick, ctx.ip, h.headers.get("User-Agent"))
            db.commit()
        ctx.set_session_cookie(token)
        return h.redirect("/admin" if role == "admin" else "/", ctx.cookies_out)
    return h.redirect("/")
