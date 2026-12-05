"""Who may use the capture server: it shows the screen, but browsers let any website reach this computer."""

from urllib.parse import urlsplit

from aiohttp import web

_LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def _hostname(url: str) -> str | None:
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None


def allowed_origin(origin: str | None) -> bool:
    """Requests without an Origin don't come from another website's page (curl, MiningCat's server...)."""
    return origin is None or _hostname(origin) in _LOCAL_HOSTS


def allowed_host(host: str) -> bool:
    """Another host name is a website whose address was made to lead here (DNS rebinding)."""
    return _hostname(f"//{host}") in _LOCAL_HOSTS


@web.middleware
async def local_only(request: web.Request, handler):
    if not allowed_origin(request.headers.get("Origin")) or not allowed_host(request.host):
        return web.Response(status=403, text="Only MiningCat's own pages can use this server.")
    return await handler(request)
