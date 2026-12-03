import asyncio
import os
import re
import shlex
import shutil
import signal
import stat
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import BinaryIO

from app.core.config import settings
from app.core.security import decrypt


def _git_details(output_file: BinaryIO) -> str:
    size = output_file.seek(0, os.SEEK_END)
    output_file.seek(max(0, size - 16384))
    details = output_file.read().decode(errors="replace").strip()
    details = "\n".join(line.rstrip("\r").rsplit("\r", 1)[-1] for line in details.split("\n"))
    return re.sub(r"(?i)(https?://)[^\s/]+@", r"\1[redacted]@", details)


class GitRepositoryManager:
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    async def prepare(self, repository: dict, ssh_key: dict | None) -> Path:
        destination = Path(repository["local_path"]) if repository.get("local_path") else self.root / str(repository["id"])
        destination = destination.resolve()
        if destination.exists() and (destination / ".git").exists():
            await self._run_git(["-C", str(destination), "fetch", "--all", "--prune"], ssh_key)
            await self._run_git(["-C", str(destination), "checkout", repository["branch"]], ssh_key)
            await self._run_git(["-C", str(destination), "pull", "--ff-only", "origin", repository["branch"]], ssh_key)
            return destination
        fresh_checkout = not destination.exists()
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            await self._run_git(
                [
                    "clone", "--progress", "--depth", "1", "--single-branch",
                    "--branch", repository["branch"], "--", repository["git_url"], str(destination),
                ],
                ssh_key,
            )
        except BaseException:
            if fresh_checkout:
                shutil.rmtree(destination, ignore_errors=True)
            raise
        return destination

    def remove(self, repository: dict) -> None:
        destination = Path(repository["local_path"]) if repository.get("local_path") else self.root / str(repository["id"])
        destination = destination.resolve()
        if destination in {destination.anchor and Path(destination.anchor), self.root}:
            raise RuntimeError("Refusing to remove the repository root")
        if destination.exists():
            if destination.is_dir():
                shutil.rmtree(destination)
            else:
                destination.unlink()

    async def _run_git(self, args: list[str], ssh_key: dict | None, *, timeout: int | None = None) -> None:
        if timeout is None:
            timeout = settings.git_timeout_seconds
        command = f"git {args[2] if args[0] == '-C' else args[0]}"
        environment = os.environ.copy()
        environment["GIT_TERMINAL_PROMPT"] = "0"
        with tempfile.TemporaryDirectory(prefix="tracemind-ssh-") as temporary:
            if ssh_key:
                passphrase = decrypt(ssh_key.get("passphrase"))
                key_path = Path(temporary) / "id_key"
                private_key = decrypt(ssh_key["private_key"]) or ""
                private_key = private_key.replace("\r\n", "\n").strip()
                key_path.write_text(f"{private_key}\n", encoding="utf-8", newline="\n")
                key_path.chmod(stat.S_IRUSR | stat.S_IWUSR)
                environment["GIT_SSH_COMMAND"] = " ".join(
                    [
                        "ssh",
                        f"-i {shlex.quote(str(key_path))}",
                        "-o IdentitiesOnly=yes",
                        "-o ConnectTimeout=30",
                        "-o ServerAliveInterval=15",
                        "-o ServerAliveCountMax=3",
                        "-o StrictHostKeyChecking=yes",
                        f"-o BatchMode={'no' if passphrase else 'yes'}",
                        "-o PreferredAuthentications=publickey",
                    ]
                )
                if passphrase:
                    askpass = Path(temporary) / "askpass.sh"
                    askpass.write_text(f"#!/bin/sh\nprintf '%s' {shlex.quote(passphrase)}\n")
                    askpass.chmod(stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
                    environment["SSH_ASKPASS"] = str(askpass)
                    environment["SSH_ASKPASS_REQUIRE"] = "force"
                    environment["DISPLAY"] = "tracemind"
            with tempfile.TemporaryFile() as output_file:
                process = await asyncio.create_subprocess_exec(
                    "git", *args, env=environment, stdin=asyncio.subprocess.DEVNULL,
                    stdout=output_file, stderr=asyncio.subprocess.STDOUT,
                    start_new_session=os.name == "posix",
                )
                try:
                    await asyncio.wait_for(process.wait(), timeout=timeout)
                except TimeoutError as exc:
                    with suppress(ProcessLookupError):
                        if os.name == "posix":
                            os.killpg(process.pid, signal.SIGKILL)
                        else:
                            process.kill()
                    await process.wait()
                    details = _git_details(output_file)
                    suffix = f"\n{details}" if details else ""
                    raise RuntimeError(
                        f"Git command timed out after {timeout} seconds: {command}{suffix}"
                    ) from exc
                except asyncio.CancelledError:
                    with suppress(ProcessLookupError):
                        if os.name == "posix":
                            os.killpg(process.pid, signal.SIGKILL)
                        else:
                            process.kill()
                    await process.wait()
                    raise
                if process.returncode:
                    details = _git_details(output_file) or "no output"
                    raise RuntimeError(f"Git command failed ({process.returncode}): {command}\n{details}")
