from settings import Settings
from quart import request, websocket
import functools


def black_list_ip():
    """Decorator to allow only explicitly whitelisted IPs (works for HTTP & WebSocket)."""

    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            client_ip = None
            try:
                client_ip = websocket.remote_addr
            except RuntimeError:
                try:
                    client_ip = request.remote_addr
                except RuntimeError:
                    return "Access Denied: No context available", 403

            if Settings.is_ip_allowed(client_ip):
                return await func(*args, **kwargs)
            return "Access Denied", 403

        return wrapper

    return decorator
