from __future__ import annotations

import os
import re
import shlex
import subprocess
from pathlib import Path

from family_agent.config.settings import Settings
from family_agent.files.filesystem import FamilyFilesystem

READ_COMMANDS = {
    "ls",
    "cat",
    "find",
    "head",
    "tail",
    "wc",
    "stat",
    "file",
    "pwd",
    "echo",
    "grep",
    "du",
}
WRITE_MARKERS = (
    ">",
    ">>",
    "rm ",
    "rm\t",
    "mv ",
    "cp ",
    "mkdir",
    "touch",
    "chmod",
    "chown",
    "tee ",
    "sed -i",
    "truncate",
    "dd ",
    "ln ",
    "unlink",
)
DENIED_TOKENS = {
    "sudo",
    "su",
    "ssh",
    "scp",
    "curl",
    "wget",
    "nc",
    "ncat",
    "python",
    "python3",
    "perl",
    "ruby",
    "node",
    "osascript",
}


class JailedBash:
    def __init__(self, settings: Settings, fs: FamilyFilesystem):
        self.settings = settings
        self.fs = fs

    def is_mutating(self, command: str) -> bool:
        lowered = f" {command.strip()} "
        if any(marker in command for marker in (">", ">>")):
            return True
        first = command.strip().split(" ", 1)[0]
        if first in {"rm", "mv", "cp", "mkdir", "touch", "chmod", "chown", "tee", "ln", "unlink", "dd"}:
            return True
        return any(marker in lowered for marker in WRITE_MARKERS)

    def validate(self, member_id: str, command: str) -> None:
        if not command.strip():
            raise ValueError("Пустая команда")
        if any(tok in command for tok in ("$(", "`", "\n")):
            raise PermissionError("Подстановки и многострочные команды запрещены")
        try:
            tokens = shlex.split(command)
        except ValueError as exc:
            raise PermissionError("Не удалось разобрать команду") from exc
        if not tokens:
            raise ValueError("Пустая команда")
        if tokens[0] in DENIED_TOKENS or any(t in DENIED_TOKENS for t in tokens):
            raise PermissionError("Команда запрещена в jail")
        if tokens[0] not in READ_COMMANDS and not self.is_mutating(command):
            # allow a few write commands already covered; otherwise only known set
            if tokens[0] not in {"rm", "mv", "cp", "mkdir", "touch", "chmod", "tee"}:
                raise PermissionError(f"Команда {tokens[0]} не разрешена")
        for token in tokens[1:]:
            if token.startswith("-"):
                continue
            if self._looks_like_path(token):
                self._check_path(member_id, token)
        if ".." in command:
            raise PermissionError("Выход через .. запрещён")

    def run(self, member_id: str, command: str) -> str:
        self.validate(member_id, command)
        jail = self._build_jail(member_id)
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(jail),
            "PWD": str(jail / "family"),
            "LANG": "C.UTF-8",
        }
        rewritten = self._rewrite(member_id, command, jail)
        proc = subprocess.run(
            ["/bin/bash", "-lc", rewritten],
            cwd=str(jail / "family"),
            env=env,
            capture_output=True,
            text=True,
            timeout=self.settings.bash_timeout_sec,
        )
        output = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        if proc.returncode != 0:
            output = f"exit {proc.returncode}\n{output}"
        return output.strip() or "(пусто)"

    def _looks_like_path(self, token: str) -> bool:
        return token.startswith("/") or token.startswith("./") or "/" in token or token in {".", ".."}

    def _check_path(self, member_id: str, token: str) -> None:
        if token.startswith("/people/") and not (
            token == f"/people/{member_id}" or token.startswith(f"/people/{member_id}/")
        ):
            raise PermissionError("Чужой user folder недоступен")
        if token in {"/people", "/people/"}:
            raise PermissionError("Нельзя перечислять чужие папки")
        if token.startswith("/") and not (
            token == "/family"
            or token.startswith("/family/")
            or token == "/me"
            or token.startswith("/me/")
            or token == f"/people/{member_id}"
            or token.startswith(f"/people/{member_id}/")
        ):
            raise PermissionError("Путь вне разрешённых корней")
        if token.startswith("/"):
            self.fs.virtual_to_real(member_id, token if token != "/people" else f"/people/{member_id}")

    def _build_jail(self, member_id: str) -> Path:
        jail = self.settings.data_dir / "jail" / member_id
        family_link = jail / "family"
        me_link = jail / "me"
        people_dir = jail / "people"
        people_link = people_dir / member_id
        people_dir.mkdir(parents=True, exist_ok=True)
        self.fs.ensure_member(member_id)
        self._relink(family_link, self.settings.files_dir / "family")
        self._relink(me_link, self.settings.files_dir / "people" / member_id)
        self._relink(people_link, self.settings.files_dir / "people" / member_id)
        return jail

    def _relink(self, link: Path, target: Path) -> None:
        target.mkdir(parents=True, exist_ok=True)
        if link.is_symlink() or link.exists():
            if link.is_symlink() and Path(os.readlink(link)) == target:
                return
            if link.is_dir() and not link.is_symlink():
                return
            link.unlink()
        link.symlink_to(target)

    def _rewrite(self, member_id: str, command: str, jail: Path) -> str:
        text = command
        text = text.replace("/family", str(jail / "family"))
        text = text.replace("/me", str(jail / "me"))
        text = text.replace(f"/people/{member_id}", str(jail / "people" / member_id))
        return text
