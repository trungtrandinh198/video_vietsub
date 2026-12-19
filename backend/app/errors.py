class AppError(Exception):
    """Lỗi nghiệp vụ có mã và thông báo tiếng Việt."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
