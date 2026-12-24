import json
from collections.abc import Awaitable, Callable
from typing import Annotated

from pydantic import Field

from app.db.dao.grafana import get_grafana_credentials
from app.models.schemas import LogEntry, LokiQuery
from app.tools.grafana import GrafanaError, get_loki_labels, list_loki_datasources, query_grafana

Minutes = Annotated[int, Field(ge=1, le=7 * 24 * 60)]


class GrafanaTools:
    """Read-only tools for the investigation agent. Connection details stay server-side."""

    def __init__(self, progress: Callable[[str, str], None]):
        self.progress = progress

    async def _fetch(
        self, message: str, key: str, operation: Callable[..., Awaitable[list]], **kwargs
    ) -> dict:
        self.progress("tool", message)
        credentials = await get_grafana_credentials()
        if credentials is None:
            return {"error": "尚未配置 Grafana，请在基础设置中添加 Grafana 账号。"}
        try:
            rows = await operation(credentials, **kwargs)
        except GrafanaError as exc:
            return {"error": str(exc)}

        # Tool responses persist in the conversation history. Bound the context per call.
        remaining = 24_000
        items = []
        for row in rows[:100]:
            item = row.model_dump(mode="json") if isinstance(row, LogEntry) else row
            remaining -= len(json.dumps(item, ensure_ascii=False))
            if remaining < 0:
                break
            items.append(item)
        return {key: items, "truncated": len(items) < len(rows)}

    async def list_datasources(self) -> dict:
        """List accessible Grafana Loki datasources and their UIDs for this investigation."""
        return await self._fetch(
            "正在读取 Grafana 的 Loki 数据源", "datasources", list_loki_datasources
        )

    async def list_loki_label_names(
        self,
        since_minutes: Minutes = 60,
        matcher: str | None = None,
        datasource_uid: str | None = None,
    ) -> dict:
        """Discover Loki label names. Optionally narrow by a LogQL selector such as {env="prod"}."""
        return await self._fetch(
            "正在读取 Loki 日志标签",
            "names",
            get_loki_labels,
            since_minutes=since_minutes,
            matcher=matcher,
            datasource_uid=datasource_uid,
        )

    async def list_loki_label_values(
        self,
        label_name: Annotated[str, Field(pattern=r"^[a-zA-Z_][a-zA-Z0-9_]*$")],
        since_minutes: Minutes = 60,
        matcher: str | None = None,
        datasource_uid: str | None = None,
    ) -> dict:
        """Find service or environment values for a Loki label, optionally scoped by a selector."""
        return await self._fetch(
            "正在确认 Loki 标签值",
            "values",
            get_loki_labels,
            label_name=label_name,
            since_minutes=since_minutes,
            matcher=matcher,
            datasource_uid=datasource_uid,
        )

    async def query_loki_logs(
        self,
        logql: Annotated[str, Field(min_length=1, max_length=4096)],
        since_minutes: Minutes = 60,
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
        datasource_uid: str | None = None,
    ) -> dict:
        """Fetch recent matching log lines via LogQL. Omit datasource_uid for the default Loki."""
        return await self._fetch(
            f"正在查询 Grafana 最近 {since_minutes} 分钟的日志",
            "logs",
            query_grafana,
            request=LokiQuery(query=logql, since_minutes=since_minutes, limit=limit),
            datasource_uid=datasource_uid,
        )
