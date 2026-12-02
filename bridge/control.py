"""Lemari Pengaturan di Ruang Bos: kredensial, gateway Hermes, dan model tiap agent — diubah tanpa restart bridge.

Nilai dasar tetap dari bridge/.env (Settings.from_env). Yang diubah Bos di panel disimpan di setting `controlPanel` dan
menimpa nilai dasar saat bridge menyala dan seketika saat disimpan (objek Hermes, Vision, WebSearch, Publisher ikut
diperbarui di tempat, jadi semua modul yang memegangnya langsung memakai nilai baru).

Rahasia (API key, token) tidak pernah dikirim balik ke browser: GET hanya memberi `set` + 4 karakter terakhir. Pada PUT,
rahasia yang tidak dikirim / null = tetap, "" = dihapus, teks = diganti.
"""
from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from .config import Settings
from .db import Store

log = logging.getLogger("bridge.control")

KEY = "controlPanel"
AGENTS = ("data", "scout", "strategi", "kalender", "kalkulus", "desainer", "poster", "pemantau")
MODEL_PREFIX = "ds/"          # Bos: hanya model router ds/ (bukan penyedia lain)

# panel field -> (Settings attribute, type, secret)
FIELDS: dict[str, tuple[str, type, bool]] = {
    "hermesUrl": ("hermes_url", str, False),
    "hermesKey": ("api_key", str, True),
    "hermesEnabled": ("hermes_enabled", bool, False),
    "hermesTimeout": ("hermes_timeout", float, False),
    "routerUrl": ("vision_api_url", str, False),
    "routerKey": ("vision_api_key", str, True),
    "visionModel": ("vision_model", str, False),
    "searchModel": ("search_model", str, False),
    "imageUrl": ("image_api_url", str, False),
    "imageKey": ("image_api_key", str, True),
    "imageModel": ("image_model", str, False),
    "copyAi": ("copy_ai", bool, False),
    "publishMode": ("publish_mode", str, False),
    "metaPageId": ("meta_page_id", str, False),
    "metaPageToken": ("meta_page_token", str, True),
}


def _hint(v: str) -> str:
    return ("…" + v[-4:]) if len(v) > 8 else ("•" * len(v))


def _coerce(name: str, typ: type, v: Any) -> Any:
    if typ is bool:
        if not isinstance(v, bool):
            raise ValueError(f"{name} harus ya/tidak")
        return v
    if typ is float:
        try:
            f = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{name} harus angka") from None
        if not 10 <= f <= 900:
            raise ValueError(f"{name} harus 10–900 detik")
        return f
    if not isinstance(v, str):
        raise ValueError(f"{name} harus teks")
    v = v.strip()
    if name.endswith("Url") and v:
        if not v.startswith(("http://", "https://")):
            raise ValueError(f"{name} harus diawali http:// atau https://")
        v = v.rstrip("/")
    if name == "publishMode" and v not in ("mock", "live"):
        raise ValueError("publishMode harus mock atau live")
    if name == "visionModel" and v and not v.startswith(MODEL_PREFIX):
        raise ValueError(f"model vision harus model {MODEL_PREFIX}")
    if len(v) > 500:
        raise ValueError(f"{name} terlalu panjang")
    return v


class Control:
    def __init__(self, store: Store, settings: Settings, app_state: Any = None):
        self.store, self.s, self.state = store, settings, app_state
        self.base = {f: getattr(settings, attr) for f, (attr, _, _) in FIELDS.items()}   # .env values
        self.agent_models: dict[str, str] = {}

    # ------------------------------------------------------------------ state
    def saved(self) -> dict[str, Any]:
        return self.store.get_setting(KEY) or {}

    def apply_saved(self) -> None:
        """Startup: lay the Bos' saved values over .env before the clients are built."""
        cfg = self.saved()
        for f, v in (cfg.get("values") or {}).items():
            if f in FIELDS:
                setattr(self.s, FIELDS[f][0], v)
        self.agent_models = {a: m for a, m in (cfg.get("agentModels") or {}).items() if a in AGENTS and m}

    def view(self) -> dict[str, Any]:
        cfg = self.saved()
        changed = set((cfg.get("values") or {}).keys())
        values: dict[str, Any] = {}
        for f, (attr, _, secret) in FIELDS.items():
            v = getattr(self.s, attr)
            values[f] = {"set": bool(v), "hint": _hint(v) if v else ""} if secret else v
        return {"values": values, "changed": sorted(changed), "agentModels": {a: self.agent_models.get(a, "") for a in AGENTS},
                "agents": list(AGENTS), "prefix": MODEL_PREFIX, "updatedAt": cfg.get("updatedAt"), "updatedBy": cfg.get("updatedBy")}

    # ------------------------------------------------------------------ update
    def update(self, patch: dict[str, Any], by: str = "Bos") -> dict[str, Any]:
        cfg = self.saved()
        values = dict(cfg.get("values") or {})
        for f, v in (patch.get("values") or {}).items():
            if f not in FIELDS:
                raise ValueError(f"pengaturan tidak dikenal: {f}")
            _, typ, secret = FIELDS[f]
            if v is None:
                if secret:
                    continue                                  # secret left untouched
                values.pop(f, None)                           # back to the .env value
                continue
            values[f] = _coerce(f, typ, v)
        models = dict(self.agent_models)
        for a, m in (patch.get("agentModels") or {}).items():
            if a not in AGENTS:
                raise ValueError(f"agent tidak dikenal: {a}")
            m = (m or "").strip()
            if m and not m.startswith(MODEL_PREFIX):
                raise ValueError(f"model {a} harus model {MODEL_PREFIX} (contoh {MODEL_PREFIX}deepseek-v4.1-flash)")
            if m:
                models[a] = m
            else:
                models.pop(a, None)
        # every field falls back to .env first, then the saved overrides on top
        for f, (attr, _, _) in FIELDS.items():
            setattr(self.s, attr, values.get(f, self.base[f]))
        self.agent_models = models
        self.store.set_setting(KEY, {"values": values, "agentModels": models, "updatedAt": time.time(), "updatedBy": by})
        self.refresh_clients()
        what = sorted(set((patch.get("values") or {}).keys()) | {f"model:{a}" for a in (patch.get("agentModels") or {})})
        log.info("pengaturan diubah oleh %s: %s", by, ", ".join(what))
        return self.view()

    def refresh_clients(self) -> None:
        """Push the current settings into the live client objects (shared by every module)."""
        st = self.state
        if st is None:
            return
        h = getattr(st, "hermes", None)
        if h is not None:
            h.configure(self.s.hermes_url, self.s.api_key, self.s.hermes_enabled, self.s.hermes_timeout)
            h.models = self.agent_models
        for name, model in (("vision", self.s.vision_model), ("web", self.s.search_model)):
            c = getattr(st, name, None)
            if c is not None:
                c.url, c.key, c.model = self.s.vision_api_url.rstrip("/"), self.s.vision_api_key, model
        p = getattr(st, "pipeline", None)
        if p is not None and getattr(p, "publisher", None) is not None:
            from .publish import Publisher
            p.publisher = Publisher(self.s.publish_mode, self.s.meta_page_id, self.s.meta_page_token)

    # ------------------------------------------------------------------ router
    async def models(self) -> dict[str, Any]:
        """The ds/ models the router offers (for the dropdowns)."""
        url, key = self.s.vision_api_url, self.s.vision_api_key
        if not url:
            return {"models": [], "error": "alamat router belum diisi"}
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.get(f"{url}/models", headers={"Authorization": f"Bearer {key}"} if key else {})
            if r.status_code >= 400:
                return {"models": [], "error": f"router menjawab {r.status_code}"}
            data = r.json()
            ids = sorted({str(m.get("id")) for m in (data.get("data") or []) if isinstance(m, dict) and m.get("id")})
            return {"models": [i for i in ids if i.startswith(MODEL_PREFIX)], "error": None}
        except (httpx.HTTPError, ValueError) as exc:
            return {"models": [], "error": f"router tidak bisa dihubungi ({type(exc).__name__})"}

    async def test(self) -> dict[str, Any]:
        st = self.state
        hermes = await st.hermes.health() if st is not None and getattr(st, "hermes", None) else False
        router = await self.models()
        return {"hermes": {"enabled": self.s.hermes_enabled, "reachable": hermes, "url": self.s.hermes_url},
                "router": {"reachable": router["error"] is None, "models": len(router["models"]), "error": router["error"]}}
