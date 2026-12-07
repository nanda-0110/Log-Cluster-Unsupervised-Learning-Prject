"""Application-level exception types."""


class AppError(Exception):
    """Expected application error rendered by the centralized exception handler."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
