"""Official Python SDK for the Pushimo API.

Send notifications from your applications, scripts and servers to your own phones::

    from pushimo import Pushimo

    client = Pushimo(source="Shop")  # reads PUSHIMO_API_KEY
    client.send("New order", message="Order #1042, €84.00")
"""

from ._client import DEFAULT_BASE_URL, AsyncPushimo, Pushimo
from ._version import __version__
from .errors import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    ConfigurationError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    PushimoError,
    QuotaExceededError,
    RateLimitError,
    ServerError,
    ValidationError,
)
from .models import Account, Device, Entitlements, Plan, Priority, Quota, RateLimit, SendResult, Usage

__all__ = [
    "DEFAULT_BASE_URL",
    "APIConnectionError",
    "APITimeoutError",
    "Account",
    "AsyncPushimo",
    "AuthenticationError",
    "ConfigurationError",
    "ConflictError",
    "Device",
    "Entitlements",
    "NotFoundError",
    "PermissionDeniedError",
    "Plan",
    "Priority",
    "Pushimo",
    "PushimoError",
    "Quota",
    "QuotaExceededError",
    "RateLimit",
    "RateLimitError",
    "SendResult",
    "ServerError",
    "Usage",
    "ValidationError",
    "__version__",
]
