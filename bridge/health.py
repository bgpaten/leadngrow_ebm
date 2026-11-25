"""Kesehatan resto — standar perusahaan (sheet STATUS pada "REKAP SIMULASI ALL RESTO").

Each of the 4 sides of the PnL simulation falls into a zone; zones give points, points are weighted:

  side    measure                Red      Orange   Yellow   Green    White    weight
  omset   omset per hari        ≤ 2,0jt  ≤ 3,5jt  ≤ 5,5jt  ≤ 9jt    > 9jt     40%
  cogs    % omset               ≥ 73     ≥ 71     ≥ 70     ≥ 68     < 68      30%
  biaya   expense % omset       > 25     > 23     > 20     > 15     ≤ 15      15%
  profit  net profit % omset    ≤ 5      ≤ 6      ≤ 8      ≤ 10     > 10      15%

  points  Red 1 · Orange 2 · Yellow 3 · Green 4 · White 5
  capaian = Σ(bobot × poin) ÷ 5         SEHAT ≥ 75% · KURANG SEHAT ≥ 50% · TIDAK SEHAT < 50%

Checked against all 218 rows of DATA RESTO (Nov 2026): every zone and capaian matches, except one row whose biaya
zone in the sheet looks mistyped. Percentages are compared at 2 decimals, as the sheet shows them.
The Bos may change bounds, weights and the status limits (setting `sickStandard`).
"""
from __future__ import annotations

from typing import Any

ZONES = ["Red", "Orange", "Yellow", "Green", "White"]
ZONE_LABEL = {"Red": "Merah", "Orange": "Oranye", "Yellow": "Kuning", "Green": "Hijau", "White": "Putih"}
SIDES = ["omset", "cogs", "expense", "net"]          # side keys kept from M7b (programs/tracking use them)

# op: how a value is tested against the bound of a zone, worst zone first
#   le: value ≤ bound   ge: value ≥ bound   gt: value > bound
COMPANY_STANDARD: dict[str, Any] = {
    "sides": {
        "omset": {"label": "Omset/hari", "unit": "Rp", "op": "le", "bounds": [2_000_000, 3_500_000, 5_500_000, 9_000_000],
                  "weight": 40},
        "cogs": {"label": "COGS", "unit": "%", "op": "ge", "bounds": [73, 71, 70, 68], "weight": 30},
        "expense": {"label": "Biaya", "unit": "%", "op": "gt", "bounds": [25, 23, 20, 15], "weight": 15},
        "net": {"label": "Profit", "unit": "%", "op": "le", "bounds": [5, 6, 8, 10], "weight": 15},
    },
    "points": [1, 2, 3, 4, 5],
    "sehatPct": 75,
    "kurangPct": 50,
    "minTargetPct": 100,       # proyeksi target bulanan (not part of the STATUS sheet)
    "source": "Standar perusahaan (sheet STATUS, Rekap Simulasi All Resto)",
}


def _copy(d: Any) -> Any:
    import json
    return json.loads(json.dumps(d))


def standard(store: Any) -> tuple[dict[str, Any], bool]:
    """-> (standard, changed_by_bos). An old M7b-shaped setting (maxCogsPct …) is ignored."""
    s = store.get_setting("sickStandard") or {}
    std = _copy(COMPANY_STANDARD)
    if isinstance(s.get("sides"), dict):
        for k, v in s["sides"].items():
            if k in std["sides"] and isinstance(v, dict):
                std["sides"][k].update({kk: v[kk] for kk in ("bounds", "weight") if kk in v})
        for k in ("sehatPct", "kurangPct", "minTargetPct"):
            if k in s:
                std[k] = s[k]
        std["source"] = "Diubah Bos (awal: standar perusahaan)"
        return std, True
    return std, False


def validate(patch: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    """Merge a Bos edit into `base`; raises ValueError with a readable reason."""
    std = _copy(base)
    for k, v in (patch.get("sides") or {}).items():
        if k not in std["sides"]:
            raise ValueError(f"sisi tidak dikenal: {k}")
        side = std["sides"][k]
        if "bounds" in v:
            b = [float(x) for x in v["bounds"]]
            if len(b) != 4:
                raise ValueError(f"{side['label']}: perlu 4 batas (Merah, Oranye, Kuning, Hijau)")
            rising = side["op"] == "le"
            if any((b[i] >= b[i + 1]) if rising else (b[i] <= b[i + 1]) for i in range(3)):
                raise ValueError(f"{side['label']}: batas harus {'naik' if rising else 'turun'} dari Merah ke Hijau")
            side["bounds"] = b
        if "weight" in v:
            w = float(v["weight"])
            if not 0 <= w <= 100:
                raise ValueError(f"{side['label']}: bobot 0–100")
            side["weight"] = w
    if round(sum(s["weight"] for s in std["sides"].values()), 6) != 100:
        raise ValueError("jumlah bobot keempat sisi harus 100%")
    for k in ("sehatPct", "kurangPct", "minTargetPct"):
        if patch.get(k) is not None:
            std[k] = float(patch[k])
    if not 0 < std["kurangPct"] < std["sehatPct"] <= 100:
        raise ValueError("batas status: 0 < kurang sehat < sehat ≤ 100")
    return std


def zone(side: dict[str, Any], value: float) -> int:
    """Zone index 0 (Red) … 4 (White)."""
    v = round(value, 2) if side["unit"] == "%" else value
    for i, b in enumerate(side["bounds"]):
        if (side["op"] == "le" and v <= b) or (side["op"] == "ge" and v >= b) or (side["op"] == "gt" and v > b):
            return i
    return 4


def green_goal(side: dict[str, Any]) -> tuple[float, str]:
    """The value a side must reach to leave Yellow and enter Green (the per-side program goal)."""
    b = side["bounds"][2]
    if side["op"] == "le":
        return b, f"> {fmt(side, b)}"
    if side["op"] == "ge":
        return b, f"< {fmt(side, b)}"
    return b, f"≤ {fmt(side, b)}"


def fmt(side: dict[str, Any], v: float) -> str:
    if side["unit"] == "Rp":
        return "Rp" + f"{round(v):,}".replace(",", ".")
    return f"{v:g}%"


def status_of(score: float, std: dict[str, Any]) -> str:
    return "SEHAT" if score >= std["sehatPct"] else "KURANG SEHAT" if score >= std["kurangPct"] else "TIDAK SEHAT"


def evaluate(values: dict[str, float | None], std: dict[str, Any]) -> dict[str, Any]:
    """values: omset (per day), cogs / expense / net (% of omset). A missing side counts as Red (the sheet does the
    same with an empty PnL) and is reported as missing."""
    sides, total = [], 0.0
    for key in SIDES:
        sd = std["sides"][key]
        v = values.get(key)
        zi = zone(sd, v) if v is not None else 0
        pts = std["points"][zi]
        total += sd["weight"] * pts
        goal, goal_txt = green_goal(sd)
        sides.append({"side": key, "label": sd["label"], "unit": sd["unit"], "value": v, "zone": ZONES[zi],
                      "zoneLabel": ZONE_LABEL[ZONES[zi]], "point": pts, "weight": sd["weight"],
                      "bad": zi <= 2, "missing": v is None, "goal": goal,
                      "standard": f"hijau {goal_txt}"})
    score = round(total / 5, 2)
    return {"sides": sides, "score": score, "status": status_of(score, std)}
