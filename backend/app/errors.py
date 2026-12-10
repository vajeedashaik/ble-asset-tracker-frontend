class ApiError(Exception):
    """Documented API error -> {"error": {"code", "message"}} with the given HTTP status."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
