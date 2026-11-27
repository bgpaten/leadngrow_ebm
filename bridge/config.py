"""Bridge settings, read from environment variables (optionally a bridge/.env file)."""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("bridge.config")

BRIDGE_DIR = Path(__file__).resolve().parent
REPO_DIR = BRIDGE_DIR.parent
_PROFILE_CANDIDATES = [
    Path.home() / "AppData" / "Local" / "hermes" / "profiles" / "leadngrow" / "config.yaml",  # Windows desktop install
    Path.home() / ".hermes" / "profiles" / "leadngrow" / "config.yaml",                       # Linux / macOS / VPS
]
DEFAULT_PROFILE_CONFIG = next((p for p in _PROFILE_CANDIDATES if p.exists()), _PROFILE_CANDIDATES[-1])


def _load_dotenv(path: Path) -> None:
    """Minimal KEY=VALUE loader so the bridge needs no extra dependency."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _key_from_profile(path: Path) -> str:
    """Fallback: read platforms.api_server.key from the Hermes profile config.

    Local-dev convenience only. Prefer API_SERVER_KEY in bridge/.env.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    m = re.search(r"^\s*api_server:\s*$(.*?)^\S", text + "\nEND", re.M | re.S)
    block = m.group(1) if m else text
    k = re.search(r'^\s*key:\s*"?([^"\n#]+?)"?\s*$', block, re.M)
    if k:
        log.warning("API_SERVER_KEY not set; using the key from %s (move it to bridge/.env)", path)
        return k.group(1).strip()
    return ""


def _stages(raw: str) -> set[int]:
    return {int(s) for s in raw.replace(" ", "").split(",") if s.isdigit()}


@dataclass
class Settings:
    hermes_url: str = "http://127.0.0.1:8080"
    api_key: str = ""
    hermes_enabled: bool = True
    # Stages that call Hermes for reasoning; everything else is deterministic.
    hermes_stages: set[int] = field(default_factory=lambda: {3})
    hermes_timeout: float = 150.0
    db_path: Path = BRIDGE_DIR / "data" / "leadngrow.db"
    skills_dir: Path = REPO_DIR / "hermes-profile" / "skills"
    stage_delay: float = 2.5  # seconds between stages so couriers can walk the folder over
    scheduler_enabled: bool = True  # time trigger + API polling loop
    bos_code: str = ""      # BOS_ACCESS_CODE — empty with STAFF_ACCESS_CODE empty = auth off (dev)
    staff_code: str = ""    # STAFF_ACCESS_CODE
    cookie_secure: bool = False  # COOKIE_SECURE=1 behind HTTPS
    publish_mode: str = "mock"  # PUBLISH_MODE=live enables real posting for configured channels
    meta_page_id: str = ""
    meta_page_token: str = ""
    # AI picture for program materials: any OpenAI-compatible /images/generations endpoint (empty = layout only)
    image_api_url: str = ""
    image_api_key: str = ""
    image_model: str = ""
    copy_ai: bool = True    # COPY_AI=0: headline/captions from templates only, no Hermes call
    max_discount_pct: float = 30.0
    target_margin_pct: float = 20.0

    @classmethod
    def from_env(cls) -> "Settings":
        _load_dotenv(BRIDGE_DIR / ".env")
        key = os.environ.get("API_SERVER_KEY", "").strip()
        if not key:
            key = _key_from_profile(Path(os.environ.get("HERMES_PROFILE_CONFIG", DEFAULT_PROFILE_CONFIG)))
        return cls(
            hermes_url=os.environ.get("HERMES_URL", cls.hermes_url).rstrip("/"),
            api_key=key,
            hermes_enabled=os.environ.get("HERMES_ENABLED", "1") not in ("0", "false", "off"),
            hermes_stages=_stages(os.environ.get("HERMES_STAGES", "3")),
            hermes_timeout=float(os.environ.get("HERMES_TIMEOUT", cls.hermes_timeout)),
            db_path=Path(os.environ.get("BRIDGE_DB", BRIDGE_DIR / "data" / "leadngrow.db")),
            stage_delay=float(os.environ.get("STAGE_DELAY", cls.stage_delay)),
            scheduler_enabled=os.environ.get("SCHEDULER", "1") not in ("0", "false", "off"),
            bos_code=os.environ.get("BOS_ACCESS_CODE", ""),
            staff_code=os.environ.get("STAFF_ACCESS_CODE", ""),
            cookie_secure=os.environ.get("COOKIE_SECURE", "0") in ("1", "true", "on"),
            publish_mode=os.environ.get("PUBLISH_MODE", "mock"),
            meta_page_id=os.environ.get("META_PAGE_ID", ""),
            meta_page_token=os.environ.get("META_PAGE_TOKEN", ""),
            image_api_url=os.environ.get("IMAGE_API_URL", "").rstrip("/"),
            image_api_key=os.environ.get("IMAGE_API_KEY", ""),
            image_model=os.environ.get("IMAGE_MODEL", ""),
            copy_ai=os.environ.get("COPY_AI", "1") not in ("0", "false", "off"),
        )
