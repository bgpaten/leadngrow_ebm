"""Load the Lead n Grow skill implementations directly from hermes-profile/skills.

Deterministic tools (margin math, PDCA math, templates) are called in-process:
they must give the same answer every time, so they never go through an LLM.
"""
from __future__ import annotations

import importlib.util
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

SKILL_FILES = {
    "calc_margin": ("calc-margin", "calc_margin.py"),
    "generate_campaign": ("generate-campaign", "generate_campaign.py"),
    "scraper": ("scraper", "scraper.py"),
    "pdca_metrics": ("pdca-metrics", "pdca_metrics.py"),
    "trigger_engine": ("trigger-engine", "trigger_engine.py"),
    "parse_file": ("parse-file", "parse_file.py"),
}


class Skills:
    def __init__(self, skills_dir: Path):
        self.dir = skills_dir

    @lru_cache(maxsize=None)
    def _module(self, name: str) -> ModuleType:
        folder, file = SKILL_FILES[name]
        path = self.dir / folder / file
        spec = importlib.util.spec_from_file_location(f"lng_skill_{name}", path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load skill {name} from {path}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def fn(self, name: str) -> Callable[..., dict[str, Any]]:
        return getattr(self._module(name), name)

    def call(self, name: str, **kwargs: Any) -> dict[str, Any]:
        return self.fn(name)(**kwargs)


# Demo inventory used when a campaign has no ingested items yet. Clearly
# labelled as sample data in every payload that uses it.
SAMPLE_ITEMS: list[dict[str, Any]] = [
    {"sku": "SKU-001", "name": "Kopi Susu Botol 250ml", "stock": 180, "unit_cost": 11000, "current_price": 20000, "days_idle": 46},
    {"sku": "SKU-014", "name": "Roti Sobek Cokelat", "stock": 95, "unit_cost": 8500, "current_price": 16000, "days_idle": 38},
    {"sku": "SKU-027", "name": "Granola Bar Madu", "stock": 240, "unit_cost": 6000, "current_price": 12000, "days_idle": 61},
]
