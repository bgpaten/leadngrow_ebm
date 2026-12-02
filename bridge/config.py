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


DEFAULT_VISION_MODEL = "ds/deepseek-v4.1-flash"   # the DeepSeek model reads pictures too (OCR, design assets)


def _vision_from_profile(path: Path) -> tuple[str, str]:
    """Fallback for reading pictures (OCR, design assets): the leadngrow Hermes profile's own router — its base_url and
    the key in the profile .env (named by key_env). The model the profile chats with may not see images, so the bridge
    calls a vision model on the same router directly. Prefer VISION_API_URL / VISION_API_KEY in bridge/.env."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return "", ""
    url = re.search(r"^\s*base_url:\s*\"?([^\"\n#]+?)\"?\s*$", text, re.M)
    env = re.search(r"^\s*key_env:\s*\"?([A-Za-z0-9_]+)\"?\s*$", text, re.M)
    if not url or not env:
        return "", ""
    key = os.environ.get(env.group(1), "")
    if not key:
        try:
            for line in (path.parent / ".env").read_text(encoding="utf-8").splitlines():
                if line.strip().startswith(env.group(1) + "="):
                    key = line.split("=", 1)[1].strip().strip('"').strip("'")
        except OSError:
            pass
    if key:
        log.warning("VISION_API_URL not set; reading pictures through the router of %s (set VISION_* in bridge/.env)", path)
    return (url.group(1).strip().rstrip("/"), key) if key else ("", "")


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
    # Reading pictures (OCR of menus/notas, logo & product cut-outs from design examples): an OpenAI-compatible
    # /chat/completions endpoint with a vision model. Empty = fall back to the Hermes profile's router.
    vision_api_url: str = ""
    vision_api_key: str = ""
    vision_model: str = ""
    search_model: str = ""     # Scout's web research (Google-grounded model on the same router); empty = off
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
            **cls._vision_env(),
        )

    @staticmethod
    def _vision_env() -> dict[str, str]:
        url, key = os.environ.get("VISION_API_URL", "").rstrip("/"), os.environ.get("VISION_API_KEY", "")
        if os.environ.get("VISION_ENABLED", "1") in ("0", "false", "off"):
            return {"vision_api_url": "", "vision_api_key": "", "vision_model": "", "search_model": ""}
        if not url:
            url, key = _vision_from_profile(Path(os.environ.get("HERMES_PROFILE_CONFIG", DEFAULT_PROFILE_CONFIG)))
        return {"vision_api_url": url, "vision_api_key": key,
                "vision_model": os.environ.get("VISION_MODEL", DEFAULT_VISION_MODEL if url else ""),
                # web research needs a model that can search; no ds/ model can, so it is off unless SEARCH_MODEL is set
                "search_model": "" if os.environ.get("SEARCH_ENABLED", "1") in ("0", "false", "off")
                else os.environ.get("SEARCH_MODEL", "")}
