"""Fixed server-side MCP placement call (official mcp client, Phase 6 proven).

Used only after explicit UI approval has been recorded; the model never
calls place_order itself (policy allowlist excludes it).
"""

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client


class McpCallError(RuntimeError):
    pass


def _result_text(result) -> str:
    parts = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    return "".join(parts) or "tool call failed"


async def call_tool_via_mcp(
    mcp_url: str, token: str, name: str, args: dict
) -> dict | list:
    """One authenticated MCP tool call over real Streamable HTTP (WU-9).

    Used by the orchestrator's deterministic completion guard (add +
    preview only — never placement). Returns the structured result;
    raises McpCallError with a safe message on tool errors.
    """
    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=httpx2.Timeout(30.0, read=30.0),
    ) as http_client:
        transport = streamable_http_client(mcp_url, http_client=http_client)
        async with Client(transport) as client:
            result = await client.call_tool(name, args)
    if result.is_error:
        raise McpCallError(_result_text(result))
    structured = result.structured_content
    if isinstance(structured, dict) and set(structured) == {"result"}:
        structured = structured["result"]
    return structured


async def place_order_via_mcp(
    mcp_url: str, token: str, confirmation_id: str, *, high_value_ack: bool = False
) -> dict:
    structured = await call_tool_via_mcp(
        mcp_url,
        token,
        "place_order",
        {"confirmation_id": confirmation_id, "high_value_ack": high_value_ack},
    )
    if not isinstance(structured, dict):
        raise McpCallError("unexpected place_order result shape")
    return structured
