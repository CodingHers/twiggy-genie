"""MCP server factory + gateway (SDK v2.4.1, DEC-014).

Verified locally against installed mcp 2.4.1:
- ``MCPServer(token_verifier=..., auth=AuthSettings(...))``
- ``streamable_http_app(stateless_http=..., host=..., transport_security=...)``

SDK constraint discovered in the Phase 6 spike: a session manager's
``run()`` may be called only once per instance, so a statically mounted
app breaks on any second lifespan in the same process (repeated
TestClients/tests). ``McpGateway`` therefore creates a fresh server+app
per host lifespan and delegates /mcp traffic to it.
"""

from contextlib import AsyncExitStack

from starlette.responses import JSONResponse

from mcp.server import MCPServer
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings

from twiggy_genie.core.config import get_settings
from twiggy_genie.mcp.auth import DbTokenVerifier
from twiggy_genie.mcp.tools import register_tools

_DEFAULT_ISSUER = "http://127.0.0.1:8000"
_DEFAULT_RESOURCE = "http://127.0.0.1:8000/mcp"
_DEFAULT_HOSTS = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
_DEFAULT_ORIGINS = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]


def _settings_or_none():
    try:
        return get_settings()
    except Exception:
        return None


def create_mcp_server() -> MCPServer:
    settings = _settings_or_none()
    issuer = settings.mcp_issuer_url if settings else _DEFAULT_ISSUER
    resource = settings.mcp_resource_url if settings else _DEFAULT_RESOURCE
    mcp = MCPServer(
        "twiggy-genie",
        instructions=(
            "Twiggy food ordering tools. Preview is not consent; "
            "place_order with the confirmation reference places the order."
        ),
        token_verifier=DbTokenVerifier(),
        auth=AuthSettings(
            issuer_url=issuer,
            resource_server_url=resource,
            required_scopes=None,
            scopes_supported=[],
            validate_token_resource=False,
        ),
    )
    register_tools(mcp)
    return mcp


def _transport_security() -> TransportSecuritySettings:
    settings = _settings_or_none()
    hosts = list(_DEFAULT_HOSTS)
    origins = list(_DEFAULT_ORIGINS)
    if settings is not None and settings.mcp_allowed_hosts:
        configured = [h.strip() for h in settings.mcp_allowed_hosts.split(",") if h.strip()]
        hosts += configured
        origins += [f"http://{h}" for h in configured if "*" not in h]
    return TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins)


class McpGateway:
    """ASGI delegate owning one MCP server instance per host lifespan."""

    def __init__(self) -> None:
        self._server: MCPServer | None = None
        self._app = None
        self._stack: AsyncExitStack | None = None

    async def start(self) -> None:
        if self._app is not None:
            return
        self._server = create_mcp_server()
        self._app = self._server.streamable_http_app(
            stateless_http=True,
            host="127.0.0.1",
            transport_security=_transport_security(),
        )
        self._stack = AsyncExitStack()
        await self._stack.enter_async_context(self._server.session_manager.run())

    async def stop(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()
        self._stack = None
        self._app = None
        self._server = None

    async def __call__(self, scope, receive, send) -> None:
        path = scope.get("path", "")
        if self._app is None or not (
            path == "/mcp" or path.startswith("/mcp/") or path.startswith("/.well-known/")
        ):
            response = JSONResponse({"detail": "Not Found"}, status_code=404)
            await response(scope, receive, send)
            return
        await self._app(scope, receive, send)


mcp_gateway = McpGateway()
