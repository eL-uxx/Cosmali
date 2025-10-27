import functools
from datetime import timedelta
from quart import request
from quart_rate_limiter import rate_limit
from settings import Settings


def api_rate_limit():
    """Decorator applying per-minute rate limiting unless IP is allowlisted.

    If Settings.rate_limit <= 0, rate limiting is disabled (no wrapper applied).
    """

    def decorate(func):
        count = Settings.rate_limit
        period = timedelta(seconds=60)

        limited_func = None
        if isinstance(count, int) and count > 0:
            limited_func = rate_limit(count, period)(func)

        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            if Settings.is_ip_allowed(request.remote_addr):
                return await func(*args, **kwargs)

            if limited_func is None:
                return await func(*args, **kwargs)

            return await limited_func(*args, **kwargs)

        return wrapper

    return decorate
