from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

PACKAGE_DIR = Path(__file__).resolve().parents[1]
ROOT = PACKAGE_DIR.parents[1]
PRESETS_DIR = PACKAGE_DIR / "presets"


def _resolve(base: Path, value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = (base / path).resolve()
    return path


@dataclass
class Settings:
    root: Path
    timezone: str
    data_dir: Path
    memory_dir: Path
    files_dir: Path
    index_path: Path
    state_path: Path
    family_yaml: Path
    calendar_acl: Path
    shares_yaml: Path
    family_dir: Path
    users_dir: Path
    max_upload_mb: int
    bash_timeout_sec: int
    hitl_timeout_sec: int
    memory_hits: int
    recent_turns: int
    tool_output_max_bytes: int
    compaction_keep_turns: int
    host: str
    port: int
    openai_api_key: str
    openai_base_url: str
    openai_model: str
    telegram_token: str
    session_secret: str
    web_backend: str
    web_search_backend: str
    web_extract_backend: str
    web_cache_ttl_sec: int
    web_extract_char_limit: int
    max_parallel: int = 4
    max_depth: int = 2
    turn_steps: int = 48

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


def load_settings(root: Path | None = None, *, workspace: Path | None = None) -> Settings:
    root = (root or Path(os.environ.get("FAMILY_AGENT_ROOT", ROOT))).resolve()
    load_dotenv(root / ".env")
    run_path = Path(os.environ.get("FAMILY_AGENT_RUN", root / "run.yaml"))
    raw = yaml.safe_load(run_path.read_text(encoding="utf-8")) or {}
    paths = raw.get("paths") or {}
    files = raw.get("files") or {}
    bash = raw.get("bash") or {}
    hitl = raw.get("hitl") or {}
    context = raw.get("context") or {}
    server = raw.get("server") or {}
    web = raw.get("web") or {}
    delegation = raw.get("delegation") or {}
    data_dir = _resolve(root, paths.get("data", "./data"))
    if workspace is not None:
        data_dir = workspace.resolve()
        paths = {name: str(data_dir / child) for name, child in (
            ("memory", "memory"), ("files", "files"), ("index", "index.sqlite")
        )}
    return Settings(
        root=root,
        max_parallel=max(1, min(8, int(delegation.get("max_parallel", 4)))),
        max_depth=max(0, min(4, int(delegation.get("max_depth", 2)))),
        turn_steps=max(1, min(256, int(delegation.get("turn_steps", 48)))) ,
        timezone=raw.get("timezone", "Europe/Moscow"),
        data_dir=data_dir,
        memory_dir=_resolve(root, paths.get("memory", "./data/memory")),
        files_dir=_resolve(root, paths.get("files", "./data/files")),
        index_path=_resolve(root, paths.get("index", "./data/index.sqlite")),
        state_path=data_dir / "state.sqlite",
        family_yaml=data_dir / "family.yaml",
        calendar_acl=data_dir / "calendar_acl.yaml",
        shares_yaml=data_dir / "shares.yaml",
        family_dir=data_dir / "family",
        users_dir=data_dir / "users",
        max_upload_mb=int(files.get("max_upload_mb", 20)),
        bash_timeout_sec=int(bash.get("timeout_sec", 15)),
        hitl_timeout_sec=int(hitl.get("timeout_sec", 300)),
        memory_hits=int(context.get("memory_hits", 5)),
        recent_turns=int(context.get("recent_turns", 12)),
        tool_output_max_bytes=int(context.get("tool_output_max_bytes", 16000)),
        compaction_keep_turns=int(context.get("compaction_keep_turns", 8)),
        host=str(server.get("host", "0.0.0.0")),
        port=int(server.get("port", 8000)),
        openai_api_key=os.environ.get("OPENAI_API_KEY", ""),
        openai_base_url=os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        openai_model=os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
        telegram_token=os.environ.get("TELEGRAM_BOT_TOKEN", ""),
        session_secret=os.environ.get("SESSION_SECRET", "dev-family-agent"),
        web_backend=str(web.get("backend") or ""),
        web_search_backend=str(web.get("search_backend") or ""),
        web_extract_backend=str(web.get("extract_backend") or ""),
        web_cache_ttl_sec=int(web.get("cache_ttl_sec", 300)),
        web_extract_char_limit=int(web.get("extract_char_limit", 15000)),
    )
