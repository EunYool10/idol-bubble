"""Pulse 서버 통합 테스트 — 실행: python -m unittest discover -s tests -v"""
import base64
import json
import os
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zlib

_TMP = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(_TMP, "test.db")
os.environ["APP_MODE"] = "development"
os.environ["ADMIN_PASSWORD"] = "test-admin-pass-2026"   # 기본 관리자 비밀번호는 없어졌다 (환경변수 필수)
os.environ["PBKDF2_ITERATIONS"] = "1000"                # 테스트 속도용
os.environ["AUTO_REPLY_DELAY"] = "0.1"
os.environ["AUTO_REPLY_ALL"] = "0"
os.environ["PORT"] = "8799"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pg_reset  # noqa: E402,F401  (TEST_DATABASE_URL 이 있으면 PostgreSQL 로 시험)

import server  # noqa: E402
from pulse.security import limiter  # noqa: E402

BASE = "http://127.0.0.1:8799"
ADMIN = (server.ADMIN_EMAIL, os.environ["ADMIN_PASSWORD"])
FAN_PW = "fanpass2026"                                   # 비밀번호 정책: 8자 이상, 영문+숫자


def call(path, body=None, token=None):
    req = urllib.request.Request(
        BASE + "/api" + path, data=json.dumps(body).encode() if body is not None else None,
        method="POST" if body is not None else "GET",
        headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def ok(path, body=None, token=None):
    code, data = call(path, body, token)
    assert code == 200, (path, code, data)
    return data


def tiny_png():
    raw = b"".join(b"\x00" + b"\xff\x00\x00\xff" * 4 for _ in range(4))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class PulseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server.init_db()
        limiter.enabled = False                              # 요청 속도 제한은 test_features 에서 따로 시험
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 8799), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def setUp(self):
        self.admin = ok("/login", {"username": ADMIN[0], "password": ADMIN[1]})["token"]
        ok("/admin/reset", {}, self.admin)
        self.ids = {i["name"]: i["id"] for i in ok("/idols", token=self.admin)["idols"]}

    def fan(self, name):
        code, data = call("/signup", {"username": name, "password": FAN_PW})
        if code == 409:
            data = ok("/login", {"username": name, "password": FAN_PW})
        return data["token"]

    def idol(self, login):
        return ok("/login", {"username": login, "password": "1234"})["token"]

    # ── 기본 ──
    def test_static_and_policy(self):
        with urllib.request.urlopen(BASE + "/") as r:
            self.assertIn(b"/js/main.js", r.read())
        p = ok("/policy")
        self.assertEqual((p["window_days"], p["min_chars"]), (7, 100))

    def test_auth(self):
        self.assertEqual(call("/login", {"username": ADMIN[0], "password": "wrong"})[0], 401)
        self.assertEqual(ok("/me", token=self.admin)["role"], "admin")
        f = self.fan("tester1")
        self.assertEqual(ok("/me", token=f)["role"], "fan")
        self.assertEqual(call("/admin/overview", token=f)[0], 403)
        self.assertEqual(call("/idol/home", token=f)[0], 403)

    # ── 핵심 정책 ──
    def test_inactive_idol_banned_with_refund_and_agency_cascade(self):
        f = self.fan("fan_policy")
        for n in ("하린", "서준", "유나"):
            ok(f"/idols/{self.ids[n]}/subscribe", {}, f)
        ok("/idol/post", {"content": "가" * 120}, self.idol("yuna"))  # 유나만 활동
        ok("/admin/advance", {"days": 3}, self.admin)
        ok("/idol/post", {"content": "나" * 120}, self.idol("yuna"))
        punished = ok("/admin/advance", {"days": 5}, self.admin)["punished"]
        self.assertIn("하린", punished)
        idols = {i["name"]: i for i in ok("/idols", token=f)["idols"]}
        self.assertEqual(idols["하린"]["status"], "banned")
        self.assertEqual(idols["서준"]["status"], "banned")       # 같은 소속사 연대 정지
        self.assertEqual(idols["유나"]["status"], "active")       # 기준 충족
        self.assertEqual(ok("/me", token=f)["refund_total"], 9000)  # 하린 + 서준 환불
        self.assertEqual(call(f"/idols/{self.ids['하린']}/subscribe", {}, f)[0], 403)
        self.assertEqual(call("/login", {"username": "harin", "password": "1234"})[0], 403)

    def test_whitespace_and_emoticons_do_not_count(self):
        h = self.idol("gio")
        self.assertEqual(ok("/idol/post", {"content": "가 나 다\n라"}, h)["char_count"], 4)
        emo = ok("/emoticons", {"name": "x", "image": "data:image/png;base64," + base64.b64encode(tiny_png()).decode()}, h)
        self.assertEqual(ok("/idol/post", {"emoticon_id": emo["id"]}, h)["char_count"], 0)

    # ── 메시지 규칙 ──
    def test_reply_rules_and_nickname(self):
        f = self.fan("fan_rules")
        iid = self.ids["하린"]
        ok(f"/idols/{iid}/subscribe", {}, f)
        ok(f"/idols/{iid}/nickname", {"nickname": "별님"}, f)
        self.assertEqual(call(f"/idols/{iid}/reply", {"content": "hi"}, f)[0], 429)  # 아이돌 메시지 전
        ok("/idol/post", {"content": "{닉네임} 안녕"}, self.idol("harin"))
        self.assertEqual(call(f"/idols/{iid}/reply", {"content": "가" * 21}, f)[0], 400)  # 첫날 20자
        for _ in range(3):
            ok(f"/idols/{iid}/reply", {"content": "좋아"}, f)
        self.assertEqual(call(f"/idols/{iid}/reply", {"content": "좋아"}, f)[0], 429)  # 3회 제한
        m = ok(f"/idols/{iid}/messages", token=f)
        self.assertEqual(m["messages"][0]["content"], "별님 안녕")
        feed = ok("/idol/home", token=self.idol("harin"))
        self.assertEqual(feed["messages"][1]["fan_name"], "별님")

    # ── 시연 ──
    def test_demo_rooms_and_auto_reply(self):
        d = ok("/auth/browse", {})["token"]
        mine = {i["name"]: i for i in ok("/idols", token=d)["idols"] if i["subscription"]}
        self.assertEqual(mine["중순"]["status"], "active")
        self.assertEqual(mine["중순 (정지 시연)"]["status"], "banned")
        self.assertEqual(mine["중순 (정지 시연)"]["subscription"]["status"], "refunded")
        self.assertIn("은율", mine)
        self.assertIn("예찬", mine)
        yid = mine["예찬"]["id"]
        n0 = len(ok(f"/idols/{yid}/messages", token=d)["messages"])
        ok(f"/idols/{yid}/reply", {"content": "안녕"}, d)
        for _ in range(50):
            ym = ok(f"/idols/{yid}/messages", token=d)["messages"]
            if len(ym) >= n0 + 2:
                break
            time.sleep(0.1)
        self.assertTrue(ym[-1]["content"].endswith("멍!"))
        jid = mine["중순"]["id"]
        before = len(ok(f"/idols/{jid}/messages", token=d)["messages"])
        ok(f"/idols/{jid}/reply", {"content": "밥 먹었어?"}, d)
        for _ in range(50):
            msgs = ok(f"/idols/{jid}/messages", token=d)["messages"]
            if len(msgs) >= before + 2:
                break
            time.sleep(0.1)
        self.assertEqual(msgs[-1]["sender"], "idol")
        self.assertNotIn("{닉네임}", msgs[-1]["content"])  # 닉네임 치환된 자동 답장

    def test_demo_role_picker(self):
        roles = {}
        for role in ("fan", "idol", "admin"):
            tok = ok("/auth/demo-as", {"role": role})["token"]
            roles[role] = ok("/me", token=tok)
        self.assertTrue(roles["fan"]["username"].startswith("demo"))   # 방문자마다 따로 만든 시연 팬 계정
        self.assertEqual((roles["idol"]["role"], roles["idol"]["name"]), ("idol", "중순"))
        self.assertEqual(roles["admin"]["role"], "admin")
        self.assertEqual(call("/auth/demo-as", {"role": "x"})[0], 400)
        # 터널/호스팅(프록시 경유) 접속에서는 관리자 시연 차단
        req = urllib.request.Request(BASE + "/api/auth/demo-as", data=json.dumps({"role": "admin"}).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "X-Forwarded-For": "1.2.3.4"})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        self.assertEqual(cm.exception.code, 403)
        cm.exception.close()
        artists = ok("/demo/artists")["artists"]
        names = [x["name"] for x in artists if x["status"] == "active"]
        self.assertEqual(names[:3], ["중순", "은율", "예찬"])
        yechan = next(x for x in artists if x["name"] == "예찬")
        tok = ok("/auth/demo-as", {"role": "idol", "idol_id": yechan["id"]})["token"]
        self.assertEqual(ok("/me", token=tok)["name"], "예찬")
        banned = next(x for x in artists if x["status"] == "banned")
        self.assertEqual(call("/auth/demo-as", {"role": "idol", "idol_id": banned["id"]})[0], 403)

    def test_profanity_masked(self):
        f = self.fan("fan_mask")
        iid = self.ids["하린"]
        ok(f"/idols/{iid}/subscribe", {}, f)
        ok("/idol/post", {"content": "안녕"}, self.idol("harin"))
        ok(f"/idols/{iid}/reply", {"content": "씨 발 SEX"}, f)
        ok(f"/idols/{iid}/reply", {"content": "보지마"}, f)
        texts = [m["content"] for m in ok(f"/idols/{iid}/messages", token=f)["messages"] if m["sender"] == "fan"]
        self.assertEqual(texts, ["** ***", "보지마"])

    def test_mask_korean_typed_in_english(self):
        cases = {"TLQKFFJA": "********", "qudtls TmfprltoRo dho tksi": "****** ********** *** ****",
                 "안녕 tlqkf": "안녕 *****", "I love you so much": "I love you so much", "dkssud": "dkssud",
                 "시바견 귀여워": "시바견 귀여워", "보지마": "보지마"}
        for raw, want in cases.items():
            self.assertEqual(server.mask_bad(raw), want, raw)
        self.assertTrue(server.has_bad("tlqkf"))
        self.assertFalse(server.has_bad("hello"))

    def test_profanity_strikes_and_mute(self):
        f = self.fan("fan_strike")
        iid = self.ids["유나"]
        ok(f"/idols/{iid}/subscribe", {}, f)
        ok("/idol/post", {"content": "안녕"}, self.idol("yuna"))
        r1 = ok(f"/idols/{iid}/reply", {"content": "ㅅㅂ"}, f)
        self.assertEqual((r1["profanity"], r1["muted"]), (1, False))
        ok(f"/idols/{iid}/reply", {"content": "병신"}, f)
        r3 = ok(f"/idols/{iid}/reply", {"content": "존나"}, f)
        self.assertTrue(r3["muted"])
        code, data = call(f"/idols/{iid}/reply", {"content": "안녕"}, f)
        self.assertEqual(code, 403)
        self.assertIn("제한", data["error"])
        m = ok(f"/idols/{iid}/messages", token=f)
        sys_msgs = [x["content"] for x in m["messages"] if x["sender"] == "system"]
        self.assertEqual(len(sys_msgs), 3)
        self.assertTrue(sys_msgs[0].startswith("[시스템] 욕설을 1회 사용했습니다."))
        self.assertIn("5시간", sys_msgs[-1])
        self.assertIsNotNone(m["room"]["muted_until"])
        # 아티스트 화면에는 시스템 안내가 보이지 않음
        self.assertFalse([x for x in ok("/idol/home", token=self.idol("yuna"))["messages"] if x["sender"] == "system"])
        # 관리자가 해제
        uid = ok("/me", token=f)["id"]
        ok(f"/admin/users/{uid}/unmute", {}, self.admin)
        self.assertIsNone(ok(f"/idols/{iid}/messages", token=f)["room"]["muted_until"])

    def test_edit_and_delete_own_message(self):
        h = self.idol("gio")
        ok("/idol/post", {"content": "가" * 120}, h)
        mid = ok("/idol/home", token=h)["messages"][-1]["id"]
        ok(f"/messages/{mid}/edit", {"content": "수정된 메시지"}, h)
        self.assertTrue(ok("/idol/home", token=h)["messages"][-1]["edited"])
        f = self.fan("fan_edit")
        self.assertEqual(call(f"/messages/{mid}/delete", {}, f)[0], 403)  # 남의 메시지
        ok(f"/messages/{mid}/delete", {}, h)
        home = ok("/idol/home", token=h)
        self.assertEqual(home["messages"][-1]["kind"], "deleted")
        self.assertEqual(home["idol"]["activity"]["chars_7d"], 0)  # 지우면 활동 글자 수에서도 빠짐

    def test_auto_reply_all_and_not_counted(self):
        server.AUTO_REPLY_ALL = True
        try:
            f = self.fan("fan_auto")
            iid = self.ids["지오"]
            ok(f"/idols/{iid}/subscribe", {}, f)
            ok("/idol/post", {"content": "안녕"}, self.idol("gio"))
            before = ok(f"/idols/{iid}", token=f)["idol"]["activity"]["chars_7d"]
            ok(f"/idols/{iid}/reply", {"content": "밥 먹었어?"}, f)
            for _ in range(50):
                msgs = ok(f"/idols/{iid}/messages", token=f)["messages"]
                if msgs[-1]["sender"] == "idol":
                    break
                time.sleep(0.1)
            self.assertEqual(msgs[-1]["sender"], "idol")                       # 일반 아티스트도 자동 답장
            after = ok(f"/idols/{iid}", token=f)["idol"]["activity"]["chars_7d"]
            self.assertEqual(before, after)                                    # 활동 글자 수에는 미포함
        finally:
            server.AUTO_REPLY_ALL = False

    # ── 관리자 ──
    def test_admin_switch_and_manual_ban(self):
        fan_tok = ok("/admin/switch", {"target": "fan"}, self.admin)["token"]
        self.assertEqual(ok("/me", token=fan_tok)["role"], "fan")
        idol_tok = ok("/admin/switch", {"target": self.ids["지오"]}, self.admin)["token"]
        self.assertEqual(ok("/me", token=idol_tok)["role"], "idol")
        ok(f"/admin/idols/{self.ids['지오']}/ban", {"reason": "테스트"}, self.admin)
        self.assertEqual(call("/admin/switch", {"target": self.ids["지오"]}, self.admin)[0], 404)
        ok("/admin/idols", {"name": "새별", "agency": "", "price": 3000, "login_id": "newstar", "password": "Starlight-2026"}, self.admin)
        self.assertEqual(ok("/me", token=ok("/login", {"username": "newstar", "password": "Starlight-2026"})["token"])["name"], "새별")

    def test_profile_and_password(self):
        f = self.fan("fan_profile")
        jpg = "data:image/jpeg;base64," + base64.b64encode(bytes.fromhex("ffd8ffe0") + b"0" * 50).decode()
        ok("/profile", {"name": "새이름", "bio": "안녕", "avatar": jpg}, f)
        me = ok("/me", token=f)
        self.assertEqual((me["name"], me["bio"]), ("새이름", "안녕"))
        with urllib.request.urlopen(BASE + me["avatar"]) as r:
            self.assertEqual(r.headers["Content-Type"], "image/jpeg")
        self.assertEqual(call("/password", {"current": "nope", "new": "abcdef12"}, f)[0], 400)
        ok("/password", {"current": FAN_PW, "new": "abcdef12"}, f)
        ok("/login", {"username": "fan_profile", "password": "abcdef12"})


if __name__ == "__main__":
    unittest.main()
