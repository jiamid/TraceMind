import re
from pathlib import Path


class RepositoryInspector:
    def __init__(self, root: str, max_chars: int):
        self.root = Path(root).resolve()
        self.max_chars = max_chars

    @staticmethod
    def _read_source(path: Path) -> str | None:
        with path.open("rb") as stream:
            prefix = stream.read(8192)
            if b"\x00" in prefix:
                return None
            data = prefix + stream.read()
        if b"\x00" in data:
            return None
        return data.decode("utf-8", errors="ignore")

    def search(self, term: str) -> str:
        if not term.strip():
            return "No search term was provided."
        pattern = re.compile(re.escape(term), re.IGNORECASE)
        matches: list[str] = []
        for path in self.root.rglob("*"):
            if not path.is_file() or any(part in {".git", ".venv", "node_modules", "__pycache__"} for part in path.parts):
                continue
            try:
                text = self._read_source(path)
            except OSError:
                continue
            if text is None:
                continue
            for index, line in enumerate(text.splitlines(), start=1):
                if pattern.search(line):
                    matches.append(f"{path.relative_to(self.root)}:{index}: {line.strip()}")
                    if len("\n".join(matches)) >= self.max_chars:
                        return "\n".join(matches)[: self.max_chars]
        return "\n".join(matches) or f"No repository match for: {term}"

    def read_file(self, path: str, line: int | None = None) -> str:
        candidate = (self.root / path).resolve()
        if self.root not in candidate.parents and candidate != self.root:
            return "Path is outside the configured repository root."
        try:
            text = self._read_source(candidate)
        except OSError as exc:
            return f"Unable to read {path}: {exc}"
        if text is None:
            return f"Skipped binary file: {path}"
        lines = text.splitlines()
        if line:
            start = max(0, line - 20)
            end = min(len(lines), line + 20)
            lines = lines[start:end]
        return "\n".join(lines)[: self.max_chars]
