"""API 오류 — 화면에 그대로 보여 줄 수 있는 한국어 문장만 담는다."""


class ApiError(Exception):
    def __init__(self, status, message, code=None, headers=None, extra=None, keep=False):
        """keep=True: 오류로 답하더라도 그 전까지 DB에 쓴 것(로그인 실패 기록, 이의제기용 로그인 등)은 저장한다"""
        super().__init__(message)
        self.keep = keep
        self.status = status
        self.code = status        # 예전 이름 호환
        self.msg = message
        self.err_code = code or {400: "bad_request", 401: "login_required", 403: "forbidden", 404: "not_found",
                                 409: "conflict", 413: "too_large", 429: "rate_limited"}.get(status, "error")
        self.headers = headers or {}
        self.extra = extra or {}
