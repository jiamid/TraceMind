import asyncio
from collections.abc import Callable, Mapping
from pathlib import Path

from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.openai import OpenAIResponsesModel
from pydantic_ai.providers.openai import OpenAIProvider

from app.core.config import Settings
from app.db.dao.model_configs import get_model_config
from app.db.dao.repositories import get_repository, list_repositories
from app.db.dao.ssh_keys import get_ssh_key
from app.models.schemas import AnalysisResult, AnalyzeRequest, AnomalyCheckResult
from app.tools.git import GitRepositoryManager
from app.tools.repository import RepositoryInspector

SYSTEM_PROMPT = """You are TraceMind, an exception investigation agent.
Before doing anything else, classify the input as either RELEVANT_EXCEPTION_INPUT or
NON_EXCEPTION_INPUT. This classification is a hard gate for tool use.

NON_EXCEPTION_INPUT includes greetings and conversation openers such as "你好" or "你好啊",
casual chat, arbitrary text, incomplete sentences, general questions, and requests such as
"帮我检查异常" or "检查一下" when no exception, error, failure, abnormal behavior, or log
context is provided. A line should not be treated as a log just because the browser placed it in
the logs field. Do not infer missing logs or hidden repository context.

For NON_EXCEPTION_INPUT, stop the investigation immediately. Return a short Simplified Chinese
reply asking the user to provide the error or log details, set reportable to false, leave
code_references and evidence empty, and do not call any tool. In particular, do not call
search_repository or read_repository_file, and do not load, inspect, clone, fetch, or pull a
repository. The repository catalog is unavailable for this branch and must be ignored.

Only for RELEVANT_EXCEPTION_INPUT, choose the most relevant repository or repositories, locate
the relevant code with tools, and explain the most likely root cause. Use the repository catalog
in the request to make the initial choice. Search one named repository at a time. Start with the
repository most strongly indicated by the logs, then inspect another repository only when the
evidence suggests a cross-service call or the first repository lacks the code. Cite repository
names, concrete file paths, and line numbers when possible. Separate facts from hypotheses, avoid
inventing code, and give an actionable fix.

Write the analysis in Simplified Chinese while preserving code identifiers. Include a concise
Chinese title in the title field, limited to 20 Chinese characters when possible. The title should
summarize the exception and remain useful in a conversation list. Set reportable to true only
when the evidence shows a reproducible or clearly identifiable code defect in one or more
repositories. Set reportable to false for expected behavior, configuration mistakes,
infrastructure or dependency failures, insufficient evidence, and general troubleshooting
questions. Only reportable results are stored as historical anomalies.
"""

CHECK_PROMPT = """你是 TraceMind 的异常复查 Agent。请检查下面记录的历史异常是否已经被当前仓库代码修复。
使用仓库搜索和文件读取工具验证代码现状。只有当异常触发路径已经不存在或明确修复时 fixed 才为 true。
如果仍可能发生、证据不足或代码仍存在问题，fixed 必须为 false。用简体中文简洁说明检查结论和证据。
"""


class ExceptionAgent:
    def __init__(
        self,
        settings: Settings,
        repositories: list[dict],
        model,
        progress: Callable[[str, str], None] | None = None,
    ):
        self.settings = settings
        self.repository_manager = GitRepositoryManager(settings.repository_root)
        self.repository_configs = {item["name"]: item for item in repositories}
        self.inspectors: dict[str, RepositoryInspector] = {}
        self.prepare_locks = {name: asyncio.Lock() for name in self.repository_configs}
        self.progress = progress or (lambda _event, _message: None)
        self.message_history: list[ModelMessage] = []
        self.last_usage: dict | None = None
        self.agent = Agent(model, output_type=AnalysisResult, system_prompt=SYSTEM_PROMPT)
        self.agent.tool_plain(self.search_repository)
        self.agent.tool_plain(self.read_repository_file)
        self.check_agent = Agent(model, output_type=AnomalyCheckResult, system_prompt=CHECK_PROMPT)
        self.check_agent.tool_plain(self.search_repository)
        self.check_agent.tool_plain(self.read_repository_file)

    @classmethod
    async def create(
        cls,
        settings: Settings,
        repository_ids: list[int],
        model_id: int | None = None,
        progress: Callable[[str, str], None] | None = None,
    ):
        config = await get_model_config(model_id)
        if not config:
            raise ValueError("未配置模型")
        provider = OpenAIProvider(base_url=config["base_url"], api_key=config["api_key"])
        model = OpenAIResponsesModel(config["model_name"], provider=provider)
        repositories = []
        if repository_ids:
            for repository_id in repository_ids:
                repository = await get_repository(repository_id)
                if not repository:
                    raise ValueError(f"Repository {repository_id} not found")
                repositories.append(repository)
        else:
            repositories = await list_repositories()
        if not repositories:
            repositories.append({"name": "default", "local_path": settings.repository_root})
        return cls(settings, repositories, model, progress)

    async def _get_inspector(self, repository: str) -> RepositoryInspector | None:
        name = repository.strip()
        if name not in self.repository_configs:
            return None
        async with self.prepare_locks[name]:
            inspector = self.inspectors.get(name)
            if inspector is not None:
                return inspector
            config = self.repository_configs[name]
            if name == "default" and "git_url" not in config:
                root = Path(self.settings.repository_root)
            else:
                self.progress("repository", f"正在确认仓库最新状态：{name}")
                ssh_key = await get_ssh_key(config.get("key_id"))
                root = await self.repository_manager.prepare(config, ssh_key)
            inspector = RepositoryInspector(str(root), self.settings.max_code_context_chars)
            self.inspectors[name] = inspector
            return inspector

    async def search_repository(self, repository: str, term: str) -> str:
        """Search one named selected repository for an exception, function, endpoint, or message.

        Choose the repository from the catalog in the analysis prompt. Call this tool again with
        another repository when the investigation points to a cross-service interaction.
        """
        inspector = await self._get_inspector(repository)
        if inspector is None:
            return f"Unknown repository '{repository}'. Available repositories: {', '.join(self.repository_configs)}"
        self.progress("tool", f"正在搜索仓库 {repository}：{term}")
        matches = await asyncio.to_thread(inspector.search, term)
        return f"[{repository}]\n{matches}"

    async def read_repository_file(
        self, repository: str, path: str, line: int | None = None
    ) -> str:
        """Read a file from one named selected repository around an optional line number."""
        inspector = await self._get_inspector(repository)
        if inspector is None:
            return f"Unknown repository '{repository}'. Available repositories: {', '.join(self.repository_configs)}"
        self.progress("tool", f"正在读取仓库 {repository}：{path}")
        content = await asyncio.to_thread(inspector.read_file, path, line)
        return f"[{repository}]\n{content}"

    async def analyze(self, request: AnalyzeRequest, supplements: tuple[str, ...] = ()) -> AnalysisResult:
        sections: list[str] = []
        if not self.message_history:
            log_text = "\n".join(
                f"[{entry.timestamp or 'unknown'}] {entry.line} labels={entry.labels}"
                for entry in request.logs
            )
            sections.append(f"Logs:\n{log_text}")
            catalog = "\n".join(
                f"- {name}: branch={config.get('branch', 'local')}"
                for name, config in self.repository_configs.items()
            )
            sections.append(
                "Selected repository catalog:\n"
                f"{catalog}\n"
                "Repository selection rule: first infer the target from the logs, then call a repository tool."
            )
            if request.question:
                sections.append(f"Investigation focus:\n{request.question}")
        sections.extend(f"补充信息或追问：\n{message}" for message in supplements)
        self.progress("thinking", "Agent 正在分析日志并定位异常原因")
        result = await self.agent.run("\n\n".join(sections), message_history=self.message_history)
        self.message_history = result.all_messages()
        usage = result.usage() if callable(getattr(result, "usage", None)) else getattr(result, "usage", None)
        if usage is not None:
            if hasattr(usage, "model_dump"):
                usage_data = usage.model_dump(mode="json")
            elif isinstance(usage, Mapping):
                usage_data = dict(usage)
            else:
                usage_data = {
                    key: value for key, value in vars(usage).items() if not key.startswith("_")
                }
            self.last_usage = {
                "requests": usage_data.get("requests"),
                "input_tokens": usage_data.get("input_tokens", usage_data.get("request_tokens")),
                "cache_read_tokens": usage_data.get("cache_read_tokens", 0),
                "output_tokens": usage_data.get("output_tokens", usage_data.get("response_tokens")),
                "total_tokens": (
                    usage_data.get("input_tokens", usage_data.get("request_tokens", 0))
                    + usage_data.get("output_tokens", usage_data.get("response_tokens", 0))
                ),
                "details": usage_data.get("details", {}),
            }
        else:
            self.last_usage = None
        return result.output

    async def check(self, title: str, description: str, logs: list[dict]) -> AnomalyCheckResult:
        log_text = "\n".join(str(item.get("line", "")) for item in logs)
        repositories = ", ".join(self.repository_configs) or "default"
        prompt = (
            f"历史异常：{title}\n异常描述：{description}\n原始日志：\n{log_text}\n"
            f"可检查仓库：{repositories}"
        )
        self.progress("thinking", "Agent 正在复查历史异常是否已经修复")
        result = await self.check_agent.run(prompt)
        return result.output
