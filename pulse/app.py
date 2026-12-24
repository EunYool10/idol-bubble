"""서버 시작"""
import sys
import threading
import time
import webbrowser

from . import config
from .accounts import ensure_admin
from .db import LOCK, db
from .web import http
from .web import routes_admin, routes_auth, routes_fan, routes_idol  # noqa: F401  (경로 등록)


def init_db():
    from . import demo, schema
    from .core import reset_rev
    with LOCK:
        schema.migrate()
        reset_rev()
        t = time.time()
        ensure_admin(t)
        if config.DEMO_ENABLED:
            if config.MODE == "demo" and time.time() - float(
                    db.val("SELECT value FROM settings WHERE key='demo_refreshed_at'") or 0) > config.DAY:
                demo.refresh(t)
            else:
                demo.seed(t)
                from .accounts import admin_fan_name
                fan = db.one("SELECT id FROM users WHERE username=?", admin_fan_name())
                if fan:
                    demo.attach_demo(fan["id"], t)
        db.commit()


def make_server(host="0.0.0.0", port=None):
    return http.Server((host, port or config.PORT), http.Handler)


def main(argv=None):
    argv = argv if argv is not None else sys.argv
    config.check_startup()
    init_db()
    url = f"http://localhost:{config.PORT}"
    try:
        server = make_server()
    except OSError:
        print(f"이미 실행 중입니다 -> {url}")
        if "--open" in argv:
            webbrowser.open(url + ("/demo" if "--demo" in argv else ""))
        return
    from .core import policy
    p = policy()
    line = "=" * 56
    print(line)
    print(f"  Pulse 서버 실행 중  ->  {url}")
    print(f"  모드: {config.MODE}   DB: {db.kind}   정책: {p['window_days']}일 / {p['min_chars']}자")
    if config.ADMIN_PASSWORD_GENERATED:
        print(f"  관리자: {config.ADMIN_EMAIL} / {config.ADMIN_PASSWORD}  (이번 실행에서만 쓰는 비밀번호)")
    elif not config.ADMIN_PASSWORD:
        print("  관리자 비밀번호 로그인 꺼짐 (ADMIN_PASSWORD 없음)")
    if config.DEV_TOOLS:
        print("  견본 아티스트: harin, seojun, yuna, gio / 1234")
    print("  이 창을 닫으면 서버가 종료됩니다.")
    print(line)
    from .enforcement import enforcer_loop
    threading.Thread(target=enforcer_loop, daemon=True).start()     # 위의 DB 읽기가 끝난 뒤에 시작 (연결 하나를 같이 씀)
    if "--open" in argv:
        target = url + ("/demo" if "--demo" in argv else "")
        threading.Timer(0.8, lambda: webbrowser.open(target)).start()
    server.serve_forever()
