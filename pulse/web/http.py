"""HTTP 처리 — 경로 찾기, 로그인 확인, 보안 헤더, 오류 응답, 정적 파일, 실시간 연결(SSE), 첨부 전송

응답 모양
- 성공: 200, {"ok": true, ...내용}
- 실패: 4xx/5xx, {"ok": false, "error": "화면에 보여 줄 문장", "code": "짧은_이름"}
서버 내부 오류는 내용을 숨기고 오류 번호만 알려 준다 (자세한 내용은 서버 로그에만).
"""
import gzip
import hashlib
import json
import mimetypes
import os
import queue
import re
import secrets
import time
import traceback
from decimal import Decimal
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from .. import config, events
from ..core import now
from ..db import LOCK, db
from ..errors import ApiError
from ..security import limiter, load_session

COOKIE = "pulse_sid"
ROUTES = []
_static_cache = {}


def route(method, pattern, auth=True, appeal_ok=False, raw=False):
    """auth: 로그인 필요 여부 / appeal_ok: 정지된 아티스트의 이의제기용 로그인도 허용 / raw: 본문을 JSON 으로 읽지 않음"""
    def deco(fn):
        ROUTES.append((method, re.compile("/api" + pattern + "$"), fn, auth, appeal_ok, raw))
        return fn
    return deco


class Raw:
    """JSON 이 아닌 응답 (파일 내려받기 등)"""
    def __init__(self, body, ctype, headers=None, status=200):
        self.body, self.ctype, self.headers, self.status = body, ctype, headers or {}, status


class Ctx:
    def __init__(self, handler, method, url):
        self.h = handler
        self.method = method
        self.path = url.path
        self.query = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.ip = handler.client_ip()
        self.t = now()
        self.token = None
        self.auth_via = None
        self.session = None
        self.real_user = None
        self.user = None
        self.cookies_out = []
        self._body = None

    # ── 본문 ──
    def json(self):
        if self._body is None:
            self._body = self.h.read_json()
        return self._body

    # ── 로그인 ──
    def need(self, role=None):
        if not self.user:
            raise ApiError(401, "로그인이 필요합니다.")
        if role and self.user["role"] != role:
            raise ApiError(403, "권한이 없습니다.")
        return self.user

    def need_admin(self):
        if not self.real_user or self.real_user["role"] != "admin" or (self.session or {}).get("scope") != "full":
            raise ApiError(403 if self.real_user else 401, "권한이 없습니다." if self.real_user else "로그인이 필요합니다.")
        return self.real_user

    def set_session_cookie(self, token, days=None):
        c = SimpleCookie()
        c[COOKIE] = token
        m = c[COOKIE]
        m["path"] = "/"
        m["httponly"] = True
        m["samesite"] = "Lax"
        if config.SECURE_COOKIE:
            m["secure"] = True
        m["max-age"] = str((days or config.SESSION_DAYS) * config.DAY) if token else "0"
        self.cookies_out.append(m.OutputString())

    def clear_session_cookie(self):
        self.set_session_cookie("", None)
        self.cookies_out[-1] = f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax" + ("; Secure" if config.SECURE_COOKIE else "")


def _default(o):
    if isinstance(o, Decimal):
        return int(o) if o == int(o) else float(o)
    if isinstance(o, (bytes, memoryview)):
        return None
    raise TypeError(type(o).__name__)


CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
       "font-src 'self' https://cdn.jsdelivr.net data:; img-src 'self' data: blob:; media-src 'self' blob:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")


class Handler(BaseHTTPRequestHandler):
    server_version = "Pulse"
    sys_version = ""

    def log_message(self, *a):
        pass

    # ── 공통 ──
    def client_ip(self):
        ip = self.client_address[0]
        if config.TRUST_PROXY:
            fwd = self.headers.get("X-Forwarded-For")
            if fwd:
                ip = fwd.split(",")[-1].strip() or ip
        return ip

    def proxied(self):
        return any(self.headers.get(k) for k in ("X-Forwarded-For", "X-Real-IP", "CF-Connecting-IP", "Forwarded"))

    def security_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Permissions-Policy", "microphone=(self), camera=(), geolocation=(), payment=()")
        if config.SECURE_COOKIE:
            self.send_header("Strict-Transport-Security", "max-age=31536000")

    def send_bytes(self, status, body, ctype, headers=None, cookies=None):
        self.drain_body()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.security_headers()
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        for c in cookies or []:
            self.send_header("Set-Cookie", c)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, status, obj, headers=None, cookies=None):
        body = json.dumps(obj, ensure_ascii=False, default=_default).encode()
        self.send_bytes(status, body, "application/json; charset=utf-8",
                        {"Cache-Control": "no-store", **(headers or {})}, cookies)

    def redirect(self, url, cookies=None):
        if "#error=" in url:
            head, msg = url.split("#error=", 1)
            url = head + "#error=" + quote(msg)
        self.send_response(302)
        self.send_header("Location", url)
        self.send_header("Content-Length", "0")
        self.security_headers()
        for c in cookies or []:
            self.send_header("Set-Cookie", c)
        self.end_headers()

    def read_body(self, limit):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "잘못된 요청 형식입니다.")
        if n > limit:
            self.close_connection = True          # 읽지 않은 본문이 남으므로 이 연결은 응답 뒤 닫는다
            raise ApiError(413, "요청이 너무 큽니다.", "too_large")
        self._body_done = True
        return self.rfile.read(n) if n else b""

    def drain_body(self):
        """본문을 읽기 전에 응답하는 경우(없는 API · 권한 없음 등) 남은 본문을 마저 읽는다.
        그대로 두면 연결이 끊기며 상대가 응답을 못 받는 일이 생긴다."""
        if getattr(self, "_body_done", False) or self.close_connection:
            return
        self._body_done = True
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except (ValueError, TypeError):
            n = 0
        if 0 < n <= 2_300_000:
            self.rfile.read(n)
        elif n:
            self.close_connection = True

    def read_json(self):
        raw = self.read_body(2_300_000)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode())
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "잘못된 요청 형식입니다.")
        if not isinstance(data, dict):
            raise ApiError(400, "잘못된 요청 형식입니다.")
        return data

    def session_token(self):
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            return auth[7:].strip(), "bearer"
        c = SimpleCookie()
        try:
            c.load(self.headers.get("Cookie", ""))
        except Exception:  # noqa
            return None, None
        return (c[COOKIE].value, "cookie") if COOKIE in c else (None, None)

    def authenticate(self, ctx):
        token, how = self.session_token()
        ctx.token, ctx.auth_via = token, how
        if not token:
            return
        s, real = load_session(token)
        if not s:
            return
        ctx.session, ctx.real_user = s, real
        ctx.user = real
        if s.get("acting_user_id") and real["role"] == "admin":
            acting = db.one("SELECT * FROM users WHERE id=?", s["acting_user_id"])
            if acting:
                ctx.user = acting

    def check_csrf(self, ctx):
        """쿠키로 로그인한 상태의 쓰기 요청은 같은 사이트 화면에서 온 것만 받는다"""
        origin = self.headers.get("Origin")
        if origin and origin != "null":
            host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
            if urlparse(origin).netloc != host:
                raise ApiError(403, "허용되지 않은 요청입니다.", "csrf")
        if ctx.auth_via == "cookie" and self.headers.get("X-Pulse") != "1":
            raise ApiError(403, "허용되지 않은 요청입니다.", "csrf")

    # ── 메서드 ──
    def do_GET(self):
        self.dispatch("GET")

    def do_HEAD(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.send_json(405, {"ok": False, "error": "지원하지 않는 요청입니다.", "code": "method"})

    do_DELETE = do_PATCH = do_OPTIONS = do_PUT

    def dispatch(self, method):
        self._body_done = False
        url = urlparse(self.path)
        path = url.path
        try:
            if path.startswith("/auth/"):
                from .oauth import handle
                return handle(self, path, parse_qs(url.query))
            m = re.fullmatch(r"/img/(user|idol)/(\d+)", path)
            if m:
                return self.profile_image(m.group(1), int(m.group(2)))
            m = re.fullmatch(r"/emo/(\d+)\.png", path)
            if m:
                return self.emoticon_image(int(m.group(1)))
            m = re.fullmatch(r"/media/(\d+)", path)
            if m:
                return self.media(int(m.group(1)))
            if path == "/api/events":
                return self.sse(url)
            if path.startswith("/api/"):
                return self.api(method, url)
            if path == "/healthz":
                return self.send_json(200, {"ok": True})
            return self.static(path)
        except (BrokenPipeError, ConnectionResetError):
            pass

    # ── API ──
    def api(self, method, url):
        ctx = Ctx(self, method, url)
        rid = secrets.token_hex(4)
        try:
            limiter.hit("api", ctx.ip)
            found = None
            allowed = False
            for m, rx, fn, auth, appeal_ok, raw in ROUTES:
                mt = rx.fullmatch(ctx.path)
                if mt:
                    allowed = True
                    if m == method:
                        found = (fn, mt.groups(), auth, appeal_ok, raw)
                        break
            if not found:
                raise ApiError(405 if allowed else 404, "지원하지 않는 요청입니다." if allowed else "없는 API입니다.")
            fn, groups, auth, appeal_ok, raw = found
            from ..enforcement import enforce
            enforce()
            with LOCK:
                db.ensure_alive()
                try:
                    self.authenticate(ctx)
                    if method == "POST":
                        self.check_csrf(ctx)
                    if auth:
                        if not ctx.user:
                            raise ApiError(401, "로그인이 필요합니다.")
                        if ctx.session["scope"] != "full" and not appeal_ok:
                            raise ApiError(403, "정지된 계정은 이의제기만 할 수 있어요.", "appeal_only")
                    result = fn(ctx, *groups)
                    db.commit()
                except ApiError as e:
                    if e.keep:
                        db.commit()
                    else:
                        db.rollback()
                        events.discard()
                    raise
                except BaseException:
                    db.rollback()
                    events.discard()
                    raise
            events.flush()
            if isinstance(result, Raw):
                return self.send_bytes(result.status, result.body, result.ctype, result.headers, ctx.cookies_out)
            if isinstance(result, dict) and "ok" not in result:
                result = {"ok": True, **result}
            self.send_json(200, result, cookies=ctx.cookies_out)
        except ApiError as e:
            self.send_json(e.status, {"ok": False, "error": e.msg, "code": e.err_code, **e.extra}, e.headers,
                           cookies=ctx.cookies_out)
        except (ValueError, TypeError, KeyError, AttributeError):
            print(f"[{rid}] 잘못된 요청 {method} {ctx.path}\n" + traceback.format_exc())
            self.send_json(400, {"ok": False, "error": "요청 값이 올바르지 않습니다.", "code": "bad_request"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:  # noqa
            print(f"[{rid}] 서버 오류 {method} {ctx.path}\n" + traceback.format_exc())
            self.send_json(500, {"ok": False, "error": f"잠시 문제가 생겼어요. 다시 해 주세요. (오류 번호 {rid})",
                                 "code": "server_error", "request_id": rid})

    # ── 실시간 연결 ──
    def sse(self, url):
        ctx = Ctx(self, "GET", url)
        try:
            with LOCK:
                db.ensure_alive()
                self.authenticate(ctx)
                if not ctx.user or ctx.session["scope"] != "full":
                    raise ApiError(401, "로그인이 필요합니다.")
                u = ctx.user
                channels = [f"user:{u['id']}"]
                if u["role"] == "fan":
                    channels += [f"room:{r['idol_id']}" for r in
                                 db.all("SELECT DISTINCT idol_id FROM subscriptions WHERE user_id=?", u["id"])]
                elif u["role"] == "idol" and u["idol_id"]:
                    channels.append(f"feed:{u['idol_id']}")
                elif u["role"] == "admin":
                    channels.append("admin")
                db.commit()
        except ApiError as e:
            return self.send_json(e.status, {"ok": False, "error": e.msg, "code": e.err_code})
        q = events.bus.subscribe(channels)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.security_headers()
            self.end_headers()
            self.wfile.write(b"retry: 3000\nevent: hello\ndata: {}\n\n")
            self.wfile.flush()
            end = time.time() + 600          # 10분마다 다시 연결 (새로 구독한 방 반영)
            while time.time() < end:
                try:
                    data = q.get(timeout=20)
                    self.wfile.write(f"data: {data}\n\n".encode())
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            events.bus.unsubscribe(q, channels)

    # ── 사진 · 이모티콘 · 첨부 ──
    def profile_image(self, kind, rid):
        table = "users" if kind == "user" else "idols"
        with LOCK:
            row = db.one(f"SELECT avatar FROM {table} WHERE id=?", rid)
            db.commit()
        if not row or not row["avatar"]:
            return self.send_bytes(404, b"", "text/plain")
        img = bytes(row["avatar"])
        self.send_bytes(200, img, "image/png" if img[:4] == b"\x89PNG" else "image/jpeg",
                        {"Cache-Control": "public, max-age=31536000, immutable"})

    def emoticon_image(self, eid):
        with LOCK:
            row = db.one("SELECT image FROM emoticons WHERE id=?", eid)
            db.commit()
        if not row:
            return self.send_bytes(404, b"", "text/plain")
        self.send_bytes(200, bytes(row["image"]), "image/png", {"Cache-Control": "public, max-age=31536000, immutable"})

    def media(self, mid):
        from .. import media
        ctx = Ctx(self, "GET", urlparse(self.path))
        with LOCK:
            db.ensure_alive()
            self.authenticate(ctx)
            m = media.can_view(ctx.user, mid) if ctx.user and ctx.session["scope"] == "full" else None
            data = media.data(mid) if m else None
            db.commit()
        if not m or data is None:
            return self.send_json(404, {"ok": False, "error": "볼 수 없는 파일이에요.", "code": "not_found"})
        size = len(data)
        headers = {"Cache-Control": "private, max-age=86400", "Accept-Ranges": "bytes",
                   "Content-Disposition": "inline"}
        rng = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
        if rng and (rng.group(1) or rng.group(2)):
            if rng.group(1):
                start = int(rng.group(1))
                end = min(int(rng.group(2)) if rng.group(2) else size - 1, size - 1)
            else:
                start, end = max(0, size - int(rng.group(2))), size - 1
            if start > end or start >= size:
                return self.send_bytes(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
            return self.send_bytes(206, data[start:end + 1], m["mime"], headers)
        self.send_bytes(200, data, m["mime"], headers)

    # ── 정적 파일 ──
    def static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        full = os.path.normpath(os.path.join(config.STATIC, path.lstrip("/")))
        if os.path.commonpath([full, config.STATIC]) != config.STATIC or not os.path.isfile(full):
            if re.search(r"\.[a-z0-9]{2,5}$", path):          # 없는 파일 (화면 주소가 아님)
                return self.send_bytes(404, "찾을 수 없어요".encode(), "text/plain; charset=utf-8")
            full = os.path.join(config.STATIC, "index.html")   # 화면 주소(/chats/3 등)는 앱으로
        ext = os.path.splitext(full)[1]
        ctype = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".json": "application/json", ".svg": "image/svg+xml",
                 ".png": "image/png", ".ico": "image/x-icon", ".webmanifest": "application/manifest+json"}.get(
            ext, mimetypes.guess_type(full)[0] or "application/octet-stream")
        st = os.stat(full)
        etag = '"' + hashlib.md5(f"{st.st_mtime_ns}-{st.st_size}".encode()).hexdigest()[:16] + '"'
        headers = {"ETag": etag, "Cache-Control": "no-cache" if ext in (".html", ".js", ".css", ".json") else "public, max-age=86400"}
        if ext == ".html":
            headers["Content-Security-Policy"] = CSP
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            return
        gz = ext in (".js", ".css", ".html", ".svg", ".json") and "gzip" in self.headers.get("Accept-Encoding", "")
        key = (full, etag, gz)
        data = _static_cache.get(key)
        if data is None:
            with open(full, "rb") as f:
                data = f.read()
            if gz:
                data = gzip.compress(data, 6)
            if len(data) < 2_000_000:
                _static_cache[key] = data
        if gz:
            headers["Content-Encoding"] = "gzip"
            headers["Vary"] = "Accept-Encoding"
        self.send_bytes(200, data, ctype, headers)


class Server(ThreadingHTTPServer):
    daemon_threads = True
