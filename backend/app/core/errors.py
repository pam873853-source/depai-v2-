"""Error terstruktur yang aman ditampilkan ke pengguna."""
from __future__ import annotations


class DepaiError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.retryable = retryable


class NotFound(DepaiError):
    status_code = 404
    code = "not_found"


class Unauthorized(DepaiError):
    status_code = 401
    code = "unauthorized"


class Forbidden(DepaiError):
    status_code = 403
    code = "forbidden"


class ProviderError(DepaiError):
    """Error dari OpenRouter / penyedia eksternal."""
    status_code = 502
    code = "provider_error"
