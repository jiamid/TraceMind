import re
from pathlib import Path


class RepositoryInspector:
    def __init__(self, root: str, max_chars: int):
        self.root = Path(root).resolve()
        self.max_chars = max_chars

    def search(self, term: str) -> str:
        if not term.strip():
            return "No search term was provided."
        pattern = re.compile(re.escape(term), re.IGNORECASE)
        matches: list[str] = []
        for path in self.root.rglob("*"):
            if not path.is_file() or any(part in {".git", ".venv", "node_modules", "__pycache__"} for part in path.parts):
                continue
            try:
                text = path.read_text(errors="ignore")
            except OSError:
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
            lines = candidate.read_text(errors="ignore").splitlines()
        except OSError as exc:
            return f"Unable to read {path}: {exc}"
        if line:
            start = max(0, line - 20)
            end = min(len(lines), line + 20)
            lines = lines[start:end]
        return "\n".join(lines)[: self.max_chars]
