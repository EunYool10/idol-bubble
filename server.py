"""
Pulse - 아이돌 프라이빗 메시지 서비스 (팬 / 아티스트 / 관리자)

  python server.py              (APP_MODE 로 운영 / 시연 / 개발 모드를 고른다. config.py 참고)

- 핵심 정책: 아티스트가 최근 N일 동안 M자 이상 쓰지 않으면
  -> 아티스트 영구 정지 + 구독자 전액 환불
  -> 소속사가 있으면 소속사 + 소속 아티스트 전원 정지 + 전원 구독자 환불
- 실제 코드는 pulse/ 폴더에 기능별로 나뉘어 있다.
"""
import sys
import types

from pulse import config
from pulse.app import init_db, main, make_server  # noqa: F401
from pulse.moderation import has_bad, mask_bad  # noqa: F401
from pulse.web.http import Handler, Server as ThreadingHTTPServer  # noqa: F401

ADMIN_EMAIL = config.ADMIN_EMAIL
DEV_MODE = config.DEV_TOOLS
AUTO_REPLY_ALL = config.AUTO_REPLY_ALL


class _Module(types.ModuleType):
    """예전 코드·테스트가 server.AUTO_REPLY_ALL 등을 바꾸면 설정에도 반영"""
    def __setattr__(self, name, value):
        if name in ("AUTO_REPLY_ALL",):
            setattr(config, name, value)
        super().__setattr__(name, value)


sys.modules[__name__].__class__ = _Module

if __name__ == "__main__":
    main()
