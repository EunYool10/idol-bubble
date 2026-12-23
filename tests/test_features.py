"""새 기능 시험 — 보안 · 운영/시연 분리 · 대화 기능 · 첨부 · 구독/환불 · 이의제기 · 관리자 · 이전/백업

실행: python -m unittest discover -s tests -v
TEST_DATABASE_URL 이 있으면 PostgreSQL 로, TEST_MIGRATE_URL 이 있으면 SQLite → PostgreSQL 옮기기도 시험한다.
"""
import contextlib
import gzip
import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

_TMP = tempfile.mkdtemp()
os.environ.setdefault("DB_PATH", os.path.join(_TMP, "test.db"))
os.environ["APP_MODE"] = "development"
os.environ["ADMIN_PASSWORD"] = "test-admin-pass-2026"
os.environ["PBKDF2_ITERATIONS"] = "1000"
os.environ["AUTO_REPLY_DELAY"] = "0.1"
os.environ["AUTO_REPLY_ALL"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pg_reset  # noqa: E402,F401

import server  # noqa: E402
from pulse import config  # noqa: E402
from pulse import db as dbmod  # noqa: E402
from pulse.core import DAY, now, set_setting  # noqa: E402
from pulse.db import LOCK, Database, db  # noqa: E402
from pulse.enforcement import enforce  # noqa: E402
from pulse.security import limiter, verify_pw  # noqa: E402
from pulse.web import http as webhttp  # noqa: E402

PORT = 8798
BASE = f"http://127.0.0.1:{PORT}"
ADMIN = (server.ADMIN_EMAIL, os.environ["ADMIN_PASSWORD"])
FAN_PW = "fanpass2026"


def req(path, body=None, token=None, headers=None, raw=None, method=None, cookie=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    if cookie:
        h["Cookie"] = cookie
    h.update(headers or {})
    r = urllib.request.Request(BASE + path, data=data, method=method or ("POST" if data is not None else "GET"), headers=h)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.headers, e.read()


def api(path, body=None, token=None, **kw):
    code, _, raw = req("/api" + path, body, token, **kw)
    return code, (json.loads(raw) if raw else {})


def ok(path, body=None, token=None, **kw):
    code, data = api(path, body, token, **kw)
    assert code == 200, (path, code, data)
    assert data.get("ok") is True, (path, data)
    return data


def upload(kind, data, token, duration=None):
    q = f"/api/media?kind={kind}" + (f"&duration={duration}" if duration is not None else "")
    code, _, raw = req(q, token=token, raw=data, headers={"Content-Type": "application/octet-stream"})
    return code, json.loads(raw)


def sql(fn):
    """테스트에서 DB를 직접 고칠 때 (서버와 같은 잠금 사용)"""
    with LOCK:
        out = fn()
        db.commit()
    return out


def tiny_png():
    from test_server import tiny_png as make
    return make()


@contextlib.contextmanager
def mode(name):
    """운영 / 시연 / 개발 모드를 잠시 바꿔서 시험"""
    keys = ("MODE", "IS_PROD", "DEMO_ENABLED", "DEV_TOOLS", "LOGIN_TEST", "DEV_MODE")
    saved = {k: getattr(config, k) for k in keys}
    config.MODE = name
    config.IS_PROD = name == "production"
    config.DEMO_ENABLED = name in ("demo", "development")
    config.DEV_TOOLS = config.DEV_MODE = name == "development"
    config.LOGIN_TEST = config.DEV_TOOLS
    try:
        yield
    finally:
        for k, v in saved.items():
            setattr(config, k, v)


class FeatureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server.init_db()
        limiter.enabled = False
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", PORT), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        limiter.reset()
        self.admin = ok("/login", {"username": ADMIN[0], "password": ADMIN[1]})["token"]
        ok("/admin/reset", {}, self.admin)
        self.ids = {i["name"]: i["id"] for i in ok("/idols", token=self.admin)["idols"]}

    def fan(self, name, subscribe=None):
        code, data = api("/signup", {"username": name, "password": FAN_PW})
        if code == 409:
            data = ok("/login", {"username": name, "password": FAN_PW})
        tok = data["token"]
        for n in subscribe or ():
            ok(f"/idols/{self.ids[n]}/subscribe", {}, tok)
        return tok

    def idol(self, login):
        return ok("/login", {"username": login, "password": "1234"})["token"]

    def messages(self, iid, tok, query=""):
        return ok(f"/idols/{iid}/messages{query}", token=tok)

    # ───────────── 보안 ─────────────
    def test_password_policy(self):
        for pw in ("short1", "abcdefgh", "12345678", "password1", "aaaa1111a", "zpwuserz9"):
            code, data = api("/signup", {"username": "pwuser", "password": pw})
            self.assertEqual((code, data["code"]), (400, "weak_password"), pw)
        ok("/signup", {"username": "pwuser", "password": "Moon-light7"})
        self.assertEqual(api("/signup", {"username": "PWUSER", "password": "Moon-light7"})[0], 409)   # 대소문자만 다른 아이디
        self.assertEqual(api("/signup", {"username": "admin_x", "password": "Moon-light7"})[0], 400)
        self.assertEqual(api("/signup", {"username": "a<b>", "password": "Moon-light7"})[0], 400)

    def test_login_lockout_and_rate_limits(self):
        limiter.enabled = True
        try:
            self.fan("lockme")
            for _ in range(5):
                self.assertEqual(api("/login", {"username": "lockme", "password": "wrongpass1"})[0], 401)
            code, data = api("/login", {"username": "lockme", "password": FAN_PW})
            self.assertEqual((code, data["code"]), (429, "login_locked"))     # 맞는 비밀번호도 잠긴 동안은 거절
            ok("/login", {"username": ADMIN[0], "password": ADMIN[1]})         # 다른 아이디는 그대로
            limiter.reset()
            ok("/login", {"username": "lockme", "password": FAN_PW})
            codes = [api("/signup", {"username": f"rate{i}", "password": FAN_PW})[0] for i in range(11)]
            self.assertEqual(codes[:10], [200] * 10)
            code, headers, raw = req("/api/signup", {"username": "rate99", "password": FAN_PW})
            self.assertEqual(code, 429)
            self.assertTrue(int(headers["Retry-After"]) > 0)
        finally:
            limiter.enabled = False
            limiter.reset()

    def test_cookie_session_and_csrf(self):
        self.fan("cookiefan")
        code, headers, raw = req("/api/login", {"username": "cookiefan", "password": FAN_PW})
        self.assertEqual(code, 200)
        token = json.loads(raw)["token"]
        sc = next(c for c in headers.get_all("Set-Cookie") if c.startswith("pulse_sid="))
        self.assertIn("HttpOnly", sc)
        self.assertIn("SameSite=Lax", sc)
        sid = sc.split(";")[0]
        self.assertEqual(ok("/me", cookie=sid)["username"], "cookiefan")
        body = {"name": "쿠키", "bio": ""}
        self.assertEqual(api("/profile", body, cookie=sid)[1]["code"], "csrf")                 # 화면 표시 헤더 없음
        self.assertEqual(api("/profile", body, cookie=sid, headers={"X-Pulse": "1", "Origin": "https://evil.example"})[0], 403)
        ok("/profile", body, cookie=sid, headers={"X-Pulse": "1", "Origin": BASE})
        ok("/profile", body, token)                                                             # Bearer 는 그대로
        # 로그인 값은 해시로만 저장
        self.assertEqual(sql(lambda: db.val("SELECT COUNT(*) FROM auth_sessions WHERE token_hash=?", token)), 0)
        self.assertEqual(sql(lambda: db.val("SELECT COUNT(*) FROM auth_sessions WHERE token_hash=?",
                                            hashlib.sha256(token.encode()).hexdigest())), 1)
        code, headers, _ = req("/api/logout", {}, cookie=sid, headers={"X-Pulse": "1"})
        self.assertEqual(code, 200)
        self.assertIn("Max-Age=0", headers["Set-Cookie"])
        self.assertEqual(api("/me", cookie=sid)[0], 401)
        self.assertEqual(api("/me", token=token)[0], 401)

    def test_sessions_logout_all_and_password_change(self):
        f1 = self.fan("multi")
        f2 = ok("/login", {"username": "multi", "password": FAN_PW})["token"]
        sess = ok("/sessions", token=f1)["sessions"]
        self.assertEqual((len(sess), sum(s["current"] for s in sess)), (2, 1))
        ok("/logout-all", {}, f1)
        self.assertEqual(api("/me", token=f2)[0], 401)
        ok("/me", token=f1)
        f3 = ok("/login", {"username": "multi", "password": FAN_PW})["token"]
        self.assertEqual(api("/password", {"current": FAN_PW, "new": "short"}, f1)[1]["code"], "weak_password")
        ok("/password", {"current": FAN_PW, "new": "Other-pass9"}, f1)
        self.assertEqual(api("/me", token=f3)[0], 401)          # 비밀번호를 바꾸면 다른 기기는 로그아웃
        ok("/me", token=f1)
        self.assertEqual(api("/login", {"username": "multi", "password": FAN_PW})[0], 401)

    def test_expired_session_is_rejected(self):
        f = self.fan("oldsession")
        sql(lambda: db.run("UPDATE auth_sessions SET last_seen_at=? WHERE user_id=(SELECT id FROM users WHERE username=?)",
                           time.time() - (config.SESSION_IDLE_DAYS + 1) * DAY, "oldsession"))
        self.assertEqual(api("/me", token=f)[0], 401)

    # ───────────── 운영 / 시연 분리 ─────────────
    def test_production_mode_blocks_test_tools(self):
        with mode("production"):
            p = ok("/policy")
            self.assertEqual((p["mode"], p["demo"], p["dev_tools"], p["login_test"]), ("production", False, False, False))
            self.assertEqual(api("/admin/advance", {"days": 1}, self.admin)[0], 404)
            self.assertEqual(api("/admin/reset", {}, self.admin)[0], 404)
            for path in ("/auth/browse", "/auth/demo-as", "/auth/demo"):
                self.assertEqual(api(path, {"role": "fan", "provider": "google"})[0], 404, path)
            self.assertEqual(api("/demo/artists")[0], 404)
            self.assertEqual(api("/login", {"username": "harin", "password": "1234"})[0], 401)   # 시연 계정 로그인 불가
            sql(lambda: set_setting("time_offset", 5 * DAY))
            self.assertLess(abs(now() - time.time()), 5)                                       # 시간 이동 무시
        sql(lambda: db.run("DELETE FROM settings WHERE key='time_offset'"))
        saved = config.ADMIN_PASSWORD
        try:
            with mode("production"), contextlib.redirect_stderr(io.StringIO()):
                for pw in (None, "short"):
                    config.ADMIN_PASSWORD = pw
                    with self.assertRaises(SystemExit) as cm:
                        config.check_startup()
                    self.assertEqual(cm.exception.code, 2)
                config.ADMIN_PASSWORD = "long-enough-password"
                config.check_startup()
        finally:
            config.ADMIN_PASSWORD = saved

    def test_demo_mode_separation(self):
        real = ok("/admin/idols", {"name": "실제가수", "agency": "", "price": 3000, "login_id": "realidol",
                                   "password": "Bright-stage-77"}, self.admin)["id"]
        with mode("demo"):
            self.assertEqual(api("/auth/demo-as", {"role": "admin"})[0], 403)
            self.assertEqual(api("/admin/advance", {"days": 1}, self.admin)[0], 404)
            self.assertEqual(api("/auth/browse", {})[0], 404)
            self.assertEqual(api("/auth/demo-as", {"role": "idol", "idol_id": real})[0], 403)    # 실제 아티스트는 못 고름
            self.assertNotIn(real, [a["id"] for a in ok("/demo/artists")["artists"]])
            a = ok("/auth/demo-as", {"role": "fan"})["token"]
            b = ok("/auth/demo-as", {"role": "fan"})["token"]
            self.assertNotEqual(ok("/me", token=a)["id"], ok("/me", token=b)["id"])          # 방문자마다 다른 계정
            jid = next(i["id"] for i in ok("/idols", token=a)["idols"] if i["name"] == "중순")
            ok(f"/idols/{jid}/reply", {"content": "비밀 답장"}, a)
            self.assertFalse([m for m in self.messages(jid, b)["messages"] if m["content"] == "비밀 답장"])
            ok("/login", {"username": "realidol", "password": "Bright-stage-77"})

    # ───────────── 대화 ─────────────
    def test_reply_quote_reactions_pins_and_notice(self):
        iid = self.ids["하린"]
        f, g = self.fan("quote1", ["하린"]), self.fan("quote2", ["하린"])
        h = self.idol("harin")
        a = ok("/idol/post", {"content": "{닉네임} 오늘 뭐 했어?"}, h)["id"]
        r = ok(f"/idols/{iid}/reply", {"content": "공부했어", "reply_to": a}, f)["id"]
        mine = next(m for m in self.messages(iid, f)["messages"] if m["id"] == r)
        self.assertEqual((mine["reply"]["id"], mine["reply"]["name"]), (a, "하린"))
        self.assertIn("오늘 뭐 했어?", mine["reply"]["preview"])
        self.assertNotIn("{닉네임}", mine["reply"]["preview"])
        self.assertEqual(api(f"/idols/{iid}/reply", {"content": "안녕", "reply_to": r}, g)[0], 400)   # 남의 답장은 인용 불가
        self.assertEqual(api("/idol/post", {"content": "답", "reply_to": r}, h)[0], 400)            # 아티스트도 팬 답장 인용 불가
        ok("/idol/post", {"content": "내 글 인용", "reply_to": a}, h)
        # 반응
        ok(f"/messages/{a}/react", {"kind": "heart"}, f)
        ok(f"/messages/{a}/react", {"kind": "heart"}, g)
        self.assertEqual(api(f"/messages/{a}/react", {"kind": "poop"}, f)[0], 400)
        self.assertEqual(api(f"/messages/{r}/react", {"kind": "like"}, f)[0], 400)    # 내 답장에는 반응 못 함
        self.assertEqual(api(f"/messages/{r}/react", {"kind": "like"}, g)[0], 404)    # 남의 답장은 보이지도 않음
        ok(f"/messages/{r}/react", {"kind": "check"}, h)                               # 아티스트는 팬 답장에 반응
        msgs = {m["id"]: m for m in self.messages(iid, f)["messages"]}
        self.assertEqual((msgs[a]["reactions"], msgs[a]["my_reaction"]), ({"heart": 2}, "heart"))
        self.assertEqual(msgs[r]["reactions"], {"check": 1})
        ok(f"/messages/{a}/react", {"kind": None}, g)
        self.assertEqual({m["id"]: m for m in self.messages(iid, g)["messages"]}[a]["reactions"], {"heart": 1})
        # 내 고정
        self.assertTrue(ok(f"/messages/{a}/pin", {}, f)["pinned"])
        self.assertEqual([p["id"] for p in ok(f"/idols/{iid}/pins", token=f)["pins"]], [a])
        self.assertEqual(ok(f"/idols/{iid}/pins", token=g)["pins"], [])
        self.assertFalse(ok(f"/messages/{a}/pin", {}, f)["pinned"])
        # 공지 (모든 팬)
        ok("/idol/notice", {"message_id": a}, h)
        self.assertEqual(self.messages(iid, g)["notice"]["id"], a)
        self.assertEqual(api("/idol/notice", {"message_id": r}, h)[0], 404)
        ok(f"/messages/{a}/delete", {}, h)
        self.assertIsNone(self.messages(iid, g)["notice"])

    def test_read_markers(self):
        iid = self.ids["유나"]
        f = self.fan("reader", ["유나"])
        h = self.idol("yuna")
        m1 = ok("/idol/post", {"content": "첫 번째"}, h)["id"]
        m2 = ok("/idol/post", {"content": "두 번째"}, h)["id"]
        self.assertEqual(next(i for i in ok("/idols", token=f)["idols"] if i["id"] == iid)["room"]["unread"], 2)
        counts = ok("/idol/home", token=h)["unread_counts"]
        self.assertEqual((counts[str(m1)], counts[str(m2)]), (1, 1))
        self.assertEqual(ok(f"/idols/{iid}/read", {"last_id": 10 ** 9}, f)["last_read_id"], m2)   # 끝을 넘지 않음
        self.assertEqual(ok("/idol/home", token=h)["unread_counts"][str(m2)], 0)
        self.assertEqual(ok(f"/idols/{iid}/read", {"last_id": m1}, f)["last_read_id"], m2)        # 뒤로 가지 않음
        r = ok(f"/idols/{iid}/reply", {"content": "읽어 줘"}, f)["id"]
        self.assertLess(self.messages(iid, f)["room"]["idol_read_upto"], r)
        self.assertEqual(ok("/idol/home", token=h)["unread_replies"], 1)
        ok("/idol/read", {"last_id": r}, h)
        self.assertEqual(self.messages(iid, f)["room"]["idol_read_upto"], r)

    def test_paging_search_and_delta(self):
        iid = self.ids["지오"]
        f = self.fan("pager", ["지오"])
        h = self.idol("gio")
        for k in range(65):
            ok("/idol/post", {"content": f"메시지 {k} " + ("사과" if k == 3 else "바나나")}, h)
        d = self.messages(iid, f)
        self.assertEqual((len(d["messages"]), d["has_more"]), (60, True))
        older = self.messages(iid, f, f"?before={d['messages'][0]['id']}")
        self.assertEqual((len(older["messages"]), older["has_more"]), (5, False))
        res = ok(f"/idols/{iid}/search?q=" + urllib.parse.quote("사과"), token=f)["results"]
        self.assertEqual(len(res), 1)
        self.assertIn("사과", res[0]["snippet"])
        self.assertIn(res[0]["id"], [m["id"] for m in self.messages(iid, f, f"?around={res[0]['id']}")["messages"]])
        self.assertEqual(len(ok("/idol/search?q=" + urllib.parse.quote("사과"), token=h)["results"]), 1)
        cursor = d["cursor"]
        new = ok("/idol/post", {"content": "새 메시지"}, h)["id"]
        self.assertEqual([m["id"] for m in self.messages(iid, f, f"?since={cursor}")["messages"]], [new])
        ok(f"/messages/{new}/edit", {"content": "고친 메시지"}, h)
        delta = self.messages(iid, f, f"?since={cursor}")["messages"]
        self.assertEqual([(m["id"], m["content"], m["edited"]) for m in delta], [(new, "고친 메시지", True)])
        self.assertEqual(api(f"/idols/{iid}/messages?before=abc", token=f)[0], 400)
        self.assertEqual(api(f"/idols/{iid}/search?q=", token=f)[0], 400)

    def test_send_retry_is_not_duplicated(self):
        iid = self.ids["하린"]
        f = self.fan("retry", ["하린"])
        h = self.idol("harin")
        ok("/idol/post", {"content": "안녕", "client_id": "idol-msg-0001"}, h)
        self.assertTrue(ok("/idol/post", {"content": "안녕", "client_id": "idol-msg-0001"}, h)["duplicate"])
        a = ok(f"/idols/{iid}/reply", {"content": "한 번만", "client_id": "fan-msg-0001"}, f)
        b = ok(f"/idols/{iid}/reply", {"content": "한 번만", "client_id": "fan-msg-0001"}, f)
        self.assertEqual((a["id"], b.get("duplicate")), (b["id"], True))
        self.assertEqual(len([m for m in self.messages(iid, f)["messages"] if m["content"] == "한 번만"]), 1)
        self.assertEqual(len([m for m in self.messages(iid, f)["messages"] if m["content"] == "안녕"]), 1)
        self.assertEqual(api(f"/idols/{iid}/reply", {"content": "x", "client_id": "bad id!"}, f)[0], 400)

    def test_media_upload_access_and_range(self):
        iid = self.ids["하린"]
        f, g = self.fan("media1", ["하린"]), self.fan("media2", ["하린"])
        outsider = self.fan("media3")
        h = self.idol("harin")
        ok("/idol/post", {"content": "사진 보내 줘"}, h)
        png = tiny_png()
        code, data = upload("image", png, f)
        self.assertEqual((code, data["media"]["mime"]), (200, "image/png"))
        mid = data["media"]["id"]
        msg = ok(f"/idols/{iid}/reply", {"media_id": mid}, f)["id"]
        self.assertEqual(api(f"/idols/{iid}/reply", {"media_id": mid}, f)[0], 409)        # 같은 첨부 두 번 X
        self.assertEqual(api(f"/idols/{iid}/reply", {"media_id": mid}, g)[0], 404)        # 남의 첨부 X
        m = next(x for x in self.messages(iid, f)["messages"] if x["id"] == msg)
        self.assertEqual((m["kind"], m["media"]["url"]), ("image", f"/media/{mid}"))
        code, headers, body = req(f"/media/{mid}", token=f)
        self.assertEqual((code, headers["Content-Type"], body), (200, "image/png", png))
        self.assertEqual(req(f"/media/{mid}", token=g)[0], 404)                              # 다른 팬의 답장 첨부
        self.assertEqual(req(f"/media/{mid}", token=h)[0], 200)                              # 아티스트는 봄
        self.assertEqual(req(f"/media/{mid}")[0], 404)                                       # 로그인 안 함
        code, headers, body = req(f"/media/{mid}", token=f, headers={"Range": "bytes=0-3"})
        self.assertEqual((code, body, headers["Content-Range"]), (206, png[:4], f"bytes 0-3/{len(png)}"))
        # 형식 · 종류 · 길이 · 크기
        self.assertEqual(upload("image", b"<script>alert(1)</script>", f)[0], 415)
        self.assertEqual(upload("video", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 40, f)[0], 403)   # 팬은 영상 X
        ogg = b"OggS" + b"\x00" * 200
        self.assertEqual(upload("voice", ogg, h, duration=500)[0], 400)
        code, data = upload("voice", ogg, h, duration=3.5)
        self.assertEqual((data["media"]["mime"], data["media"]["duration"]), ("audio/ogg", 3.5))
        vid = data["media"]["id"]
        ok("/idol/post", {"media_id": vid}, h)
        self.assertEqual(req(f"/media/{vid}", token=g)[0], 200)                              # 구독자는 아티스트 첨부를 봄
        self.assertEqual(req(f"/media/{vid}", token=outsider)[0], 404)                       # 구독 안 한 팬
        drawer = ok(f"/idols/{iid}/drawer", token=f)
        self.assertEqual(([x["id"] for x in drawer["media"]], len(drawer["voice"])), ([msg], 1))
        saved = config.MEDIA_LIMITS["image"]["bytes"]
        config.MEDIA_LIMITS["image"]["bytes"] = 20
        try:
            code, data = upload("image", png, f)
            self.assertEqual((code, data["code"]), (413, "too_large"))
        finally:
            config.MEDIA_LIMITS["image"]["bytes"] = saved

    # ───────────── 구독 · 환불 ─────────────
    def test_renew_and_cancel_next_refund(self):
        iid = self.ids["하린"]
        f = self.fan("renewer")
        other = self.fan("renewer2")
        sid = ok(f"/idols/{iid}/subscribe", {}, f)["subscription_id"]
        self.assertEqual(api(f"/idols/{iid}/renew", {}, f)[0], 400)                         # 아직 이름
        sql(lambda: db.run("UPDATE subscriptions SET expires_at=? WHERE id=?", time.time() + 3 * DAY, sid))
        self.assertTrue(self.messages(iid, f)["room"]["can_renew"])
        nid = ok(f"/idols/{iid}/renew", {}, f)["subscription_id"]
        self.assertEqual(api(f"/idols/{iid}/renew", {}, f)[0], 409)
        room = self.messages(iid, f)["room"]
        self.assertEqual((room["next_sub"]["id"], room["can_renew"]), (nid, False))
        self.assertEqual({s["id"]: s["pay_status"] for s in ok("/me", token=f)["subscriptions"]}, {sid: "paid", nid: "paid"})
        ok(f"/idols/{iid}/unsubscribe", {}, f)
        me = ok("/me", token=f)
        self.assertEqual({s["id"]: s["status"] for s in me["subscriptions"]}, {sid: "cancelled", nid: "refunded"})
        self.assertEqual((len(me["refunds"]), me["refund_total"]), (1, 4500))
        rid = me["refunds"][0]["id"]
        d = ok(f"/refunds/{rid}", token=f)["refund"]
        self.assertEqual((d["payment"]["status"], d["subscription"]["id"], d["sanction"]), ("refunded", nid, None))
        self.assertEqual(api(f"/refunds/{rid}", token=other)[0], 404)
        ok(f"/refunds/{rid}", token=self.admin)
        self.assertIn(f"refund:{rid}", [n["link"] for n in me["notifications"]])

    def test_expiry_and_warning_notices(self):
        iid = self.ids["하린"]
        f = self.fan("expiring")
        quiet = self.fan("quietfan")
        renewed = self.fan("renewedfan")
        ok("/settings/notifications", {"expiry": False}, quiet)
        subs = [ok(f"/idols/{iid}/subscribe", {}, t)["subscription_id"] for t in (f, quiet, renewed)]
        soon = time.time() + 0.5 * DAY
        q = ",".join("?" * len(subs))
        sql(lambda: db.run(f"UPDATE subscriptions SET expires_at=? WHERE id IN ({q})", soon, *subs))
        ok(f"/idols/{iid}/renew", {}, renewed)
        enforce(force=True)
        enforce(force=True)

        def expiry(tok):
            return [n for n in ok("/notifications", token=tok)["notifications"] if n["kind"] == "expiry"]
        self.assertEqual(len(expiry(f)), 1)                 # 하루 안에 끝나면 '1일 전' 알림 하나만
        self.assertEqual(len(expiry(quiet)), 0)             # 알림 끈 사람
        self.assertEqual(len(expiry(renewed)), 0)           # 다음 이용권이 있는 사람
        # 잠수 방지 사전 경고 (정책은 그대로: 기간이 지나야 정지)
        gid = self.ids["지오"]
        sql(lambda: db.run("UPDATE idols SET joined_at=? WHERE id=?", time.time() - 6.5 * DAY, gid))
        enforce(force=True)
        enforce(force=True)
        h = self.idol("gio")
        warns = [n for n in ok("/notifications", token=h)["notifications"] if n["kind"] == "warning"]
        self.assertEqual(len(warns), 1)
        self.assertIn("100자를 더 쓰지 않으면", warns[0]["text"])
        home = ok("/idol/home", token=h)
        self.assertEqual((home["idol"]["status"], home["idol"]["activity"]["risk"]), ("active", "danger"))
        self.assertGreaterEqual(ok("/admin/overview", token=self.admin)["stats"]["at_risk"], 1)

    def test_inactive_policy_unchanged(self):
        """잠수 방지 정책: 7일 100자 미만이면 영구 정지 + 전액 환불 (소속사 연대)"""
        f = self.fan("policyfan", ["지오", "유나"])
        h = self.idol("yuna")
        ok("/idol/post", {"content": "가" * 99}, h)
        punished = ok("/admin/advance", {"days": 7.01}, self.admin)["punished"]
        self.assertEqual(set(punished) & {"지오", "유나"}, {"지오", "유나"})                     # 99자는 기준 미달
        self.assertEqual(ok("/me", token=f)["refund_total"], 3900 + 4500)

    # ───────────── 정지 · 이의제기 ─────────────
    def test_ban_appeal_and_lift(self):
        gid = self.ids["지오"]
        f = self.fan("appealfan", ["지오"])
        ok(f"/admin/idols/{gid}/ban", {"reason": "시험 정지"}, self.admin)
        code, data = api("/login", {"username": "gio", "password": "1234"})
        self.assertEqual((code, data["code"]), (403, "idol_banned"))
        self.assertIn("시험 정지", data["ban"]["reason"])
        at = data["appeal_token"]
        self.assertEqual(ok("/me", token=at)["scope"], "appeal")
        self.assertEqual(api("/idol/home", token=at)[1]["code"], "appeal_only")
        self.assertEqual(api("/idols", token=at)[0], 403)
        st = ok("/idol/status", token=at)
        self.assertEqual((st["idol"]["status"], st["sanction"]["kind"]), ("banned", "manual"))
        self.assertEqual(api("/appeals", {"message": "짧음"}, at)[0], 400)
        text = "활동 기록을 다시 확인해 주세요. 매일 글을 썼어요."
        aid = ok("/appeals", {"message": text}, at)["id"]
        self.assertEqual(api("/appeals", {"message": text}, at)[0], 409)
        ov = ok("/admin/overview", token=self.admin)
        self.assertEqual((ov["stats"]["appeals_pending"], ov["appeals"][0]["id"]), (1, aid))
        self.assertEqual(api(f"/admin/appeals/{aid}/decide", {"decision": "maybe", "note": "확인"}, self.admin)[0], 400)
        self.assertEqual(api(f"/admin/appeals/{aid}/decide", {"decision": "accepted", "note": "확인"}, f)[0], 403)
        ok(f"/admin/appeals/{aid}/decide", {"decision": "accepted", "note": "기록을 확인했어요"}, self.admin)
        tok = ok("/login", {"username": "gio", "password": "1234"})["token"]
        home = ok("/idol/home", token=tok)
        self.assertTrue(home["idol"]["activity"]["in_grace"])                       # 다시 시작한 날부터 새 유예
        self.assertTrue([n for n in ok("/notifications", token=tok)["notifications"] if "받아들였어요" in n["text"]])
        me = ok("/me", token=f)                                                    # 이미 한 환불은 그대로
        self.assertEqual(me["refund_total"], 3900)
        d = ok(f"/refunds/{me['refunds'][0]['id']}", token=f)["refund"]
        self.assertEqual(d["sanction"]["kind"], "manual")
        self.assertIn("시험 정지", d["sanction"]["reason"])
        actions = {(a["action"], a["actor_id"]) for a in ok("/admin/audit", token=self.admin)["audit"]}
        admin_id = ok("/me", token=self.admin)["id"]
        self.assertIn(("idol_ban", admin_id), actions)
        self.assertIn(("appeal_accepted", admin_id), actions)
        sanctions = ok("/admin/sanctions", token=self.admin)["sanctions"]
        self.assertIsNotNone(next(s for s in sanctions if s["target_type"] == "idol" and s["target_id"] == gid)["lifted_at"])
        ok(f"/idols/{gid}/subscribe", {}, f)                                       # 다시 구독 가능

    def test_mute_appeal(self):
        g = self.fan("mutedfan")
        self.assertEqual(api("/appeals", {"message": "제한이 없는데 이의제기해요"}, g)[0], 400)
        sql(lambda: db.run("UPDATE users SET muted_until=? WHERE username='mutedfan'", time.time() + 3600))
        a1 = ok("/appeals", {"message": "욕설이 아니라 노래 가사였어요."}, g)["id"]
        ok(f"/admin/appeals/{a1}/decide", {"decision": "rejected", "note": "기준에 맞아요"}, self.admin)
        self.assertIsNotNone(ok("/me", token=g)["muted_until"])
        a2 = ok("/appeals", {"message": "한 번 더 확인 부탁드려요. 가사였어요."}, g)["id"]
        ok(f"/admin/appeals/{a2}/decide", {"decision": "accepted", "note": "다시 보니 가사였어요"}, self.admin)
        self.assertIsNone(ok("/me", token=g)["muted_until"])
        self.assertEqual([a["status"] for a in ok("/appeals", token=g)["appeals"]], ["accepted", "rejected"])

    # ───────────── 관리자 ─────────────
    def test_admin_message_removal_backup_and_audit(self):
        ok("/login", {"username": ADMIN[0], "password": ADMIN[1]})          # 로그인도 기록에 남는지
        iid = self.ids["하린"]
        f = self.fan("viewfan", ["하린"])
        h = self.idol("harin")
        mid = ok("/idol/post", {"content": "가" * 120}, h)["id"]
        self.assertEqual(api(f"/admin/messages/{mid}/delete", {}, f)[0], 403)
        ok(f"/admin/messages/{mid}/delete", {}, self.admin)
        m = next(x for x in self.messages(iid, f)["messages"] if x["id"] == mid)
        self.assertEqual((m["kind"], m["removed_by_admin"], m["content"]), ("deleted", True, ""))
        self.assertEqual(ok("/idol/home", token=h)["idol"]["activity"]["chars_7d"], 0)
        code, _, _ = req("/api/admin/backup", {"password": "wrong-password"}, self.admin)
        self.assertEqual(code, 403)
        self.assertEqual(req("/api/admin/backup", {"password": FAN_PW}, f)[0], 403)
        code, headers, raw = req("/api/admin/backup", {"password": ADMIN[1]}, self.admin)
        self.assertEqual((code, headers["Content-Type"]), (200, "application/gzip"))
        data = json.loads(gzip.decompress(raw))
        self.assertEqual(data["format"], "pulse-backup/1")
        self.assertIn("viewfan", [u["username"] for u in data["tables"]["users"]])
        admin_id = ok("/me", token=self.admin)["id"]
        actions = {(a["action"], a["actor_id"]) for a in ok("/admin/audit", token=self.admin)["audit"]}
        self.assertTrue({("message_remove", admin_id), ("backup", admin_id), ("admin_login", admin_id)} <= actions)

    def test_admin_overview_uses_real_values(self):
        before = ok("/admin/overview", token=self.admin)["stats"]
        f = self.fan("statfan1", ["하린", "지오"])
        self.fan("statfan2", ["하린"])
        s = ok("/admin/overview", token=self.admin)["stats"]
        self.assertEqual(s["fans"] - before["fans"], 2)
        self.assertEqual(s["active_subs"] - before["active_subs"], 3)
        self.assertEqual(s["sales_total"] - before["sales_total"], 4500 * 2 + 3900)
        ok(f"/admin/idols/{self.ids['지오']}/ban", {"reason": "통계 시험"}, self.admin)
        ov = ok("/admin/overview", token=self.admin)
        s2 = ov["stats"]
        self.assertEqual(s2["refund_manual"] - s["refund_manual"], 3900)
        self.assertEqual(s2["net_sales"], s2["sales_total"] - s2["refunded"])
        self.assertEqual(s2["idols_banned"] - s["idols_banned"], 1)
        self.assertEqual(ov["admin_actions"][0]["action"], "idol_ban")
        self.assertEqual(len(ov["daily"]), 14)
        users = {u["username"]: u for u in ok("/admin/users", token=self.admin)["users"]}
        self.assertEqual((users["statfan1"]["spent"], users["statfan1"]["refunded"]), (8400, 3900))
        self.assertEqual(api("/admin/overview", token=f)[0], 403)

    def test_admin_switch_and_back(self):
        fan_view = ok("/admin/switch", {"target": "fan"}, self.admin)["token"]
        me = ok("/me", token=fan_view)
        self.assertEqual((me["role"], bool(me.get("acting"))), ("fan", True))
        ok("/admin/overview", token=fan_view)                     # 관리자 본인은 그대로 관리자 화면을 쓸 수 있음
        ok("/admin/switch-back", {}, fan_view)
        self.assertEqual(ok("/me", token=fan_view)["role"], "admin")

    # ───────────── HTTP 공통 ─────────────
    def test_security_headers_and_hidden_errors(self):
        code, headers, body = req("/")
        self.assertEqual(code, 200)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual((headers["X-Frame-Options"], headers["X-Content-Type-Options"]), ("DENY", "nosniff"))
        code, headers, _ = req("/api/policy")
        self.assertEqual(headers["Cache-Control"], "no-store")
        code, data = api("/nope")
        self.assertEqual((code, data["ok"], data["code"]), (404, False, "not_found"))
        self.assertEqual(req("/chats/3")[0], 200)                    # 화면 주소는 앱으로
        self.assertEqual(req("/missing-file.js")[0], 404)
        self.assertEqual(req("/../server.py")[0] in (400, 404), True)
        self.assertEqual(api("/policy", method="PUT", raw=b"{}")[0], 405)

        def boom(ctx):
            raise RuntimeError("SECRET-DETAIL")
        webhttp.ROUTES.insert(0, ("GET", re.compile("/api/__boom$"), boom, False, False, False))
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                code, data = api("/__boom")
        finally:
            webhttp.ROUTES.pop(0)
        self.assertEqual((code, data["code"]), (500, "server_error"))
        self.assertNotIn("SECRET", json.dumps(data))
        self.assertIn("오류 번호", data["error"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(api("/login", raw=b"[1,2]")[0], 400)
            self.assertEqual(api("/login", raw=b"{bad json")[0], 400)

    def test_input_cleanup(self):
        iid = self.ids["하린"]
        f = self.fan("cleaner", ["하린"])
        self.assertEqual(api(f"/idols/{iid}/nickname", {"nickname": "<b>x</b>"}, f)[0], 400)
        self.assertEqual(api(f"/idols/{iid}/nickname", {"nickname": "a{닉네임}"}, f)[0], 400)
        ok("/profile", {"name": "\u202e이름\u0000", "bio": "안녕\u200b"}, f)
        me = ok("/me", token=f)
        self.assertEqual((me["name"], me["bio"]), ("이름", "안녕"))
        self.assertEqual(api("/idols/abc", token=f)[0], 404)

    def test_realtime_events(self):
        iid = self.ids["하린"]
        f = self.fan("live", ["하린"])
        h = self.idol("harin")
        self.assertEqual(api("/events")[0], 401)
        r = urllib.request.urlopen(urllib.request.Request(BASE + "/api/events", headers={"Authorization": "Bearer " + f}),
                                   timeout=15)
        try:
            self.assertEqual(r.headers["Content-Type"], "text/event-stream; charset=utf-8")
            while r.readline().strip() != b"data: {}":                 # hello
                pass
            ok("/idol/post", {"content": "실시간"}, h)
            got = None
            for _ in range(20):
                line = r.readline().strip()
                if line.startswith(b"data: {") and b"message" in line:
                    got = json.loads(line[6:])
                    break
            self.assertEqual((got["type"], got["idol_id"], got["sender"]), ("message", iid, "idol"))
        finally:
            r.close()

    # ───────────── 이전 · 백업 ─────────────
    def test_old_database_upgrade(self):
        """예전 server.py 가 만든 data.db 를 그대로 열어도 자료가 남고 새 구조로 바뀐다"""
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        con = sqlite3.connect(path)
        con.executescript(OLD_SCHEMA)
        salt = secrets.token_hex(16)
        old_hash = hashlib.pbkdf2_hmac("sha256", b"oldpass12", bytes.fromhex(salt), 120_000).hex()
        t = time.time()
        con.execute("INSERT INTO users(id,username,pw_salt,pw_hash,created_at) VALUES (1,'oldfan',?,?,?)", (salt, old_hash, t))
        con.execute("INSERT INTO idols(id,name,joined_at) VALUES (1,'옛가수',?)", (t,))
        con.execute("INSERT INTO idols(id,name,joined_at,status,banned_at,ban_reason) VALUES (2,'잠수가수',?,?,?,?)",
                    (t - 20 * DAY, "banned", t - DAY, "최근 7일간 활동 기준(100자) 미달 - 영구 정지"))
        con.execute("INSERT INTO subscriptions(id,user_id,idol_id,amount,started_at,expires_at) VALUES (1,1,1,4500,?,?)",
                    (t, t + 30 * DAY))
        con.execute("INSERT INTO subscriptions(id,user_id,idol_id,amount,status,started_at,expires_at,ended_at) "
                    "VALUES (2,1,2,4500,'refunded',?,?,?)", (t - 10 * DAY, t + 20 * DAY, t - DAY))
        con.execute("INSERT INTO refunds(subscription_id,user_id,idol_id,amount,reason,created_at) VALUES (2,1,2,4500,'정지',?)",
                    (t - DAY,))
        con.execute("INSERT INTO messages(idol_id,sender,user_id,content,char_count,created_at) VALUES (1,'idol',NULL,'안녕',2,?)",
                    (t,))
        con.execute("INSERT INTO messages(idol_id,sender,user_id,content,char_count,created_at) VALUES (1,'fan',1,'반가워',0,?)",
                    (t,))
        con.execute("INSERT INTO sessions(token,user_id) VALUES ('plain-token',1)")
        con.commit()
        con.close()
        from pulse import schema
        with LOCK:
            before = dbmod._Proxy._current
            old = Database(path=path)
            dbmod.use(old)
            try:
                schema.migrate()
                schema.migrate()                                                  # 두 번 해도 같음
                self.assertNotIn("sessions", old.tables())                         # 평문 로그인 값 표 삭제
                pays = old.all("SELECT subscription_id, status, refunded_amount FROM payments ORDER BY subscription_id")
                self.assertEqual([(p["subscription_id"], p["status"]) for p in pays], [(1, "paid"), (2, "refunded")])
                s = old.one("SELECT * FROM sanctions WHERE target_type='idol' AND target_id=2")
                self.assertEqual((s["kind"], s["refund_count"], s["refund_amount"]), ("auto", 1, 4500))
                self.assertEqual(old.val("SELECT COUNT(*) FROM refunds WHERE payment_id IS NULL OR sanction_id IS NULL"), 0)
                self.assertEqual(old.val("SELECT COUNT(*) FROM messages WHERE rev<>id"), 0)
                u = old.one("SELECT * FROM users WHERE username='oldfan'")
                self.assertEqual(u["pw_iter"], 120_000)
                self.assertTrue(verify_pw(u, "oldpass12"))                         # 예전 비밀번호 그대로 로그인
                self.assertEqual(old.val("SELECT COUNT(*) FROM messages"), 2)
            finally:
                old.close()
                dbmod.use(before)

    def test_backup_roundtrip_and_postgres_move(self):
        from pulse.tools.backup import export_data, import_data
        self.fan("backupfan", ["하린"])
        with LOCK:
            data = export_data()
            db.commit()
        path = os.path.join(tempfile.mkdtemp(), "restored.db")
        before = dbmod._Proxy._current
        with LOCK:
            dst = Database(path=path)
            counts = import_data(data, dst)
            self.assertIs(dbmod._Proxy._current, before)                        # 원래 DB로 돌아옴
            for table, rows in data["tables"].items():
                self.assertEqual(dst.val(f"SELECT COUNT(*) FROM {table}"), len(rows), table)
            self.assertEqual(counts.get("users"), len(data["tables"]["users"]))
            self.assertEqual(dst.val("SELECT COUNT(*) FROM users WHERE username='backupfan'"), 1)
            with self.assertRaises(SystemExit):
                import_data(data, dst)                                             # 비어 있지 않은 DB에는 안 들여옴
            dst.close()
        url = os.environ.get("TEST_MIGRATE_URL")
        if not url:
            return
        import psycopg
        with psycopg.connect(url, autocommit=True) as c:
            c.execute("DROP SCHEMA public CASCADE")
            c.execute("CREATE SCHEMA public")
        from pulse.tools.migrate import migrate
        with LOCK:
            self.assertTrue(migrate(path, url, verbose=False))
            self.assertIs(dbmod._Proxy._current, before)
        pg = Database(url=url)
        try:
            self.assertEqual(pg.val("SELECT COUNT(*) FROM users WHERE username='backupfan'"), 1)
            new_id = pg.insert("INSERT INTO audit(text,created_at) VALUES (?,?)", "이어 붙이기", time.time())
            self.assertGreater(new_id, max([0] + [r["id"] for r in data["tables"]["audit"]]))    # id 번호가 이어짐
            pg.commit()
        finally:
            pg.close()


OLD_SCHEMA = """
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE agencies (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
  status TEXT NOT NULL DEFAULT 'active', banned_at REAL, ban_reason TEXT);
CREATE TABLE idols (id INTEGER PRIMARY KEY, name TEXT NOT NULL, agency_id INTEGER,
  price INTEGER NOT NULL DEFAULT 4500, color TEXT NOT NULL DEFAULT '#8b5cf6',
  joined_at REAL NOT NULL, status TEXT NOT NULL DEFAULT 'active', banned_at REAL, ban_reason TEXT);
CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
  pw_salt TEXT NOT NULL, pw_hash TEXT NOT NULL, created_at REAL NOT NULL,
  display_name TEXT, provider TEXT NOT NULL DEFAULT 'local', role TEXT NOT NULL DEFAULT 'fan', idol_id INTEGER);
CREATE TABLE sessions (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL);
CREATE TABLE social_accounts (provider TEXT NOT NULL, provider_uid TEXT NOT NULL, user_id INTEGER NOT NULL,
  PRIMARY KEY (provider, provider_uid));
CREATE TABLE subscriptions (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, idol_id INTEGER NOT NULL,
  amount INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'active',
  started_at REAL NOT NULL, expires_at REAL NOT NULL, ended_at REAL);
CREATE TABLE refunds (id INTEGER PRIMARY KEY, subscription_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
  idol_id INTEGER NOT NULL, amount INTEGER NOT NULL, reason TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE messages (id INTEGER PRIMARY KEY, idol_id INTEGER NOT NULL, sender TEXT NOT NULL, user_id INTEGER,
  kind TEXT NOT NULL DEFAULT 'text', content TEXT NOT NULL DEFAULT '', emoticon_id INTEGER,
  char_count INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE emoticons (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, name TEXT NOT NULL,
  image BLOB NOT NULL, created_at REAL NOT NULL, deleted INTEGER NOT NULL DEFAULT 0);
CREATE TABLE notifications (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, text TEXT NOT NULL,
  created_at REAL NOT NULL, read INTEGER NOT NULL DEFAULT 0);
CREATE TABLE audit (id INTEGER PRIMARY KEY, text TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE fan_profiles (user_id INTEGER NOT NULL, idol_id INTEGER NOT NULL, nickname TEXT NOT NULL,
  PRIMARY KEY (user_id, idol_id));
CREATE TABLE profanity_log (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, idol_id INTEGER, created_at REAL NOT NULL);
CREATE INDEX idx_msg_idol ON messages(idol_id, created_at);
"""


if __name__ == "__main__":
    unittest.main()
