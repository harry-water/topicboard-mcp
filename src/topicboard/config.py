"""Runtime configuration resolution: CLI flags > environment variables > config.json > defaults."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence, Tuple

from topicboard.policy import DEFAULT_CLIENTS, LANGUAGES, check, check_client_name

CONFIG_FILENAME = "config.json"


def default_data_dir() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "TopicBoard" / "data"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg).expanduser() / "topicboard"
    return Path.home() / ".local" / "share" / "topicboard"


def default_views_dir() -> Path:
    return Path.home() / "TopicBoard"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    views_dir: Path
    clients: Tuple[str, ...]
    lang: str = "en"
    tz: str = "local"
    views_is_symlink: bool = False


def parse_clients(raw: Sequence[str] | str) -> Tuple[str, ...]:
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",") if part.strip()]
    else:
        items = [str(part).strip() for part in raw if str(part).strip()]
    check(len(items) > 0, "BAD_CONFIG", field="clients")
    seen = []
    for name in items:
        check_client_name(name)
        if name not in seen:
            seen.append(name)
    return tuple(seen)


def _read_config_file(data_dir: Path) -> dict:
    path = data_dir / CONFIG_FILENAME
    if not path.exists():
        return {}
    check(not path.is_symlink() and path.is_file(), "UNSAFE_FILE")
    if os.name == "nt":
        from .winfiles import verify
        verify(data_dir, directory=True)
        verify(path)
    else:
        st = path.stat()
        check(st.st_uid == os.getuid() and not (st.st_mode & 0o077), "UNSAFE_FILE")
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise RuntimeError(f"Invalid config JSON at {path}: {exc}") from exc
    check(isinstance(obj, dict), "BAD_CONFIG")
    for key in ("lang", "tz", "views_dir"):
        if key in obj:
            check(isinstance(obj[key], str) and bool(obj[key].strip()), "BAD_CONFIG", field=key)
    if "clients" in obj:
        clients = obj["clients"]
        labels = clients.split(",") if isinstance(clients, str) else clients
        check(isinstance(labels, list) and labels
              and all(isinstance(label, str) and label.strip() for label in labels),
              "BAD_CONFIG", field="clients")
    return obj


def read_board_config(data_dir: Path) -> dict:
    """Public view of config.json for library callers opening an existing board.

    Returns {} when the board directory or config.json is absent; validation is
    the same as load_settings().
    """
    resolved = Path(data_dir).expanduser().resolve()
    if not resolved.is_dir():
        return {}
    return _read_config_file(resolved)


def write_config(settings: Settings) -> Path:
    settings.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = settings.data_dir / CONFIG_FILENAME
    payload = {
        "views_dir": str(settings.views_dir),
        "clients": list(settings.clients),
        "lang": settings.lang,
        "tz": settings.tz,
    }
    fd, tmp_name = tempfile.mkstemp(prefix=".config-", dir=settings.data_dir)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return path


def load_settings(
    *,
    data_dir: Optional[str | Path] = None,
    views_dir: Optional[str | Path] = None,
    clients: Optional[Sequence[str] | str] = None,
    lang: Optional[str] = None,
    tz: Optional[str] = None,
) -> Settings:
    raw_data = data_dir or os.environ.get("TOPICBOARD_DATA_DIR") or default_data_dir()
    if os.name == "nt":
        from .winfiles import local_path
        local_path(Path(raw_data))
    resolved_data = Path(raw_data).expanduser().resolve()
    file_cfg = _read_config_file(resolved_data) if resolved_data.exists() else {}

    raw_views = (
        views_dir
        or os.environ.get("TOPICBOARD_VIEWS_DIR")
        or file_cfg.get("views_dir")
        or default_views_dir()
    )
    views_path = Path(raw_views).expanduser()
    if os.name == "nt":
        local_path(views_path)

    raw_clients = (
        clients
        or os.environ.get("TOPICBOARD_CLIENTS")
        or file_cfg.get("clients")
        or DEFAULT_CLIENTS
    )
    resolved_clients = parse_clients(raw_clients)

    resolved_lang = (
        lang
        or os.environ.get("TOPICBOARD_LANG")
        or file_cfg.get("lang")
        or "en"
    ).strip().lower()
    check(resolved_lang in LANGUAGES, "BAD_CONFIG", field="lang")

    resolved_tz = (
        tz
        or os.environ.get("TOPICBOARD_TZ")
        or file_cfg.get("tz")
        or "local"
    ).strip().lower()
    check(resolved_tz in ("local", "utc"), "BAD_CONFIG", field="tz")

    return Settings(
        data_dir=resolved_data,
        views_dir=views_path.resolve(),
        views_is_symlink=views_path.is_symlink(),
        clients=resolved_clients,
        lang=resolved_lang,
        tz=resolved_tz,
    )
