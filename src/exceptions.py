"""Custom exceptions untuk validasi data dan aturan bisnis CleanQ."""


class CleanQError(Exception):
    """Base exception untuk domain CleanQ."""


class DataValidationError(CleanQError):
    """Raised ketika baris data gagal validasi format atau nilai wajib."""

    def __init__(self, message: str, reason_code: str = "INVALID_DATA") -> None:
        super().__init__(message)
        self.reason_code = reason_code


class BusinessRuleError(CleanQError):
    """Raised ketika transaksi melanggar aturan bisnis CleanQ."""

    def __init__(self, message: str, reason_code: str = "BUSINESS_RULE_VIOLATION") -> None:
        super().__init__(message)
        self.reason_code = reason_code
