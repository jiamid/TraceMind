import asyncio
import json
from datetime import UTC, datetime, timedelta

from mcp import Client, MCPError, StdioServerParameters
from mcp_grafana import get_binary_path

from app.models.admin import GrafanaCredentials
from app.models.schemas import LogEntry, LokiQuery


class GrafanaError(Exception):
    """A message safe to return without exposing MCP responses or credentials."""


async def _call(client: Client, name: str, arguments: dict) -> dict:
    result = await client.call_tool(name, arguments)
    if result.is_error:
        if name == "list_datasources":
            raise GrafanaError("无法读取 Grafana 数据源，请检查地址、账号、密码和数据源读取权限。")
        raise GrafanaError("Grafana 日志查询失败，请检查 LogQL 和 Loki 查询权限。")
    if result.structured_content is not None:
        return result.structured_content
    return json.loads(result.content[0].text)


def _select_loki(datasources: list[dict]) -> str:
    loki = [item for item in datasources if item["type"] == "loki" and item.get("uid")]
    if not loki:
        raise GrafanaError("此账号没有可用的 Loki 数据源。")
    # Prefer Grafana's default, then TraceMind's previous UID, then a stable name order.
    selected = min(
        loki,
        key=lambda item: (
            not item.get("isDefault"),
            item["uid"] != "loki",
            item["name"],
            item["uid"],
        ),
    )
    return selected["uid"]


def _parse_logs(payload: dict, limit: int) -> list[LogEntry]:
    logs = []
    for row in payload["data"][:limit]:
        if "values" in row or "value" in row:
            raise GrafanaError("请使用返回日志行的 LogQL 查询，无法导入指标。")
        # The full format uses Unix nanoseconds. datetime stores microseconds.
        seconds, nanos = divmod(int(row["timestamp"]), 1_000_000_000)
        logs.append(
            LogEntry(
                timestamp=datetime.fromtimestamp(seconds, UTC).replace(microsecond=nanos // 1000),
                line=row.get("line", ""),
                labels={
                    **row["labels"],
                    **row.get("structuredMetadata", {}),
                    **row.get("parsed", {}),
                },
                source="grafana",
            )
        )
    return logs


async def query_grafana(
    credentials: GrafanaCredentials, request: LokiQuery | None = None
) -> list[LogEntry]:
    """Verify the account and optionally query logs in the same read-only MCP session."""
    try:
        server = StdioServerParameters(
            command=get_binary_path(),
            args=[
                "-t",
                "stdio",
                "--disable-write",
                "--enabled-tools=datasource,loki",
                "--usage-stats=disabled",
                "--log-level=error",
                "--max-loki-log-limit=500",
                "--max-loki-response-bytes=2097152",
            ],
            env={
                "GRAFANA_URL": credentials.base_url,
                "GRAFANA_USERNAME": credentials.username,
                "GRAFANA_PASSWORD": credentials.password.get_secret_value(),
            },
        )
        async with asyncio.timeout(30), Client(server) as client:
            data = await _call(client, "list_datasources", {"type": "loki"})
            uid = _select_loki(data["datasources"])
            if request is None:
                return []
            end = datetime.now(UTC)
            start = end - timedelta(minutes=request.since_minutes)
            payload = await _call(
                client,
                "query_loki_logs",
                {
                    "datasourceUid": uid,
                    "logql": request.query,
                    "startRfc3339": start.isoformat(timespec="milliseconds"),
                    "endRfc3339": end.isoformat(timespec="milliseconds"),
                    "limit": request.limit,
                    "format": "full",
                },
            )
            return _parse_logs(payload, request.limit)
    except TimeoutError:
        raise GrafanaError("Grafana 请求超时，请稍后重试。") from None
    except (MCPError, OSError, ValueError, KeyError, IndexError, TypeError, ExceptionGroup) as exc:
        # The MCP stdio transport wraps tool errors in AnyIO task groups.
        while isinstance(exc, ExceptionGroup) and len(exc.exceptions) == 1:
            exc = exc.exceptions[0]
        if isinstance(exc, GrafanaError):
            raise exc from None
        raise GrafanaError("无法通过 mcp-grafana 读取日志，请检查 Grafana 服务和连接。") from None
