from enum import Enum


class FailureCode(str, Enum):
    UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    TIMEOUT = "PROVIDER_TIMEOUT"
    RATE_LIMITED = "PROVIDER_RATE_LIMITED"
    REJECTED = "PROVIDER_REQUEST_REJECTED"
    INVALID_PAYLOAD = "PROVIDER_INVALID_PAYLOAD"
    RESPONSE_TOO_LARGE = "PROVIDER_RESPONSE_TOO_LARGE"
    QUOTA_UNAVAILABLE = "PROVIDER_QUOTA_UNAVAILABLE"


class ProviderFailure(Exception):
    def __init__(
        self,
        code: FailureCode,
        *,
        retryable: bool = False,
        retry_after: float | None = None,
    ):
        self.code = code
        self.retryable = retryable
        self.retry_after = retry_after

        super().__init__(code.value)
