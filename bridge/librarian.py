"""Pustakawan arsip — the model takes part in filing data the rules do not recognise.

The rules (shelves.classify) know the company's usual layouts. When a sheet does not match them, the Data agent asks
Hermes to look at the sheet like a person would: what is this data, which row holds the column titles, which column
means what, which regions it is for — or whether it is a scratch / helper sheet to skip.

The model decides; the code checks before anything reaches a shelf:
  * the type must be one of the shelves below, the header row must exist, every mapped column must exist
  * after renaming the columns to the shelf's vocabulary, the rule classifier must now recognise the sheet as that
    very type (otherwise the decision is rejected and the sheet stays unshelved, with the model's reason shown)
  * regions must be known regions or words that appear in the file / sheet name
So the model can make the archive smarter, but it cannot put numbers on a shelf that the parsers would not accept.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Awaitable, Callable

from .bigdata import _clean_header
from .hermes import HermesError, extract_json
from .shelves import classify, menu_cols, norm

log = logging.getLogger("bridge.librarian")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

# shelf type -> (what it is, canonical column names the rules understand)
TYPES: dict[str, tuple[str, list[str]]] = {
    "menu_price": ("daftar harga jual menu (per wilayah / per kanal online)",
                   ["Produk", "Varian", "Kategori", "Wilayah", "Harga Jual Normal", "Harga Jual GoFood",
                    "Harga Jual GrabFood", "Harga Jual ShopeeFood", "Harga Online"]),
    "hpp_list": ("HPP (harga pokok) per produk per wilayah", ["Wilayah", "Produk", "Kategori", "HPP", "Harga"]),
    "pnl": ("laba rugi (PnL) per outlet per periode",
            ["Outlet", "Bulan", "Tanggal Mulai", "Tanggal Selesai", "Omset", "COGS", "Gaji", "Sewa", "Utilitas",
             "Marketing", "Komisi Online", "Biaya Lain", "Total Expense", "Net Profit"]),
    "target": ("target omset per outlet/wilayah per bulan", ["Outlet", "Wilayah", "Bulan", "Target Omset"]),
    "stock_snapshot": ("stok akhir per lokasi per tanggal",
                       ["Lokasi", "Jenis Lokasi", "Item", "Qty", "Satuan", "Nilai", "Tanggal", "Kedaluwarsa"]),
    "stock_move": ("mutasi stok (masuk/pakai/transfer/waste)",
                   ["Lokasi", "Item", "Jenis Mutasi", "Qty", "Satuan", "Tanggal", "Lokasi Tujuan"]),
    "sales": ("penjualan per produk per tanggal", ["Tanggal", "Outlet", "Produk", "Kategori", "Qty", "Sales"]),
    "social_insight": ("insight media sosial", ["Tanggal", "Platform", "Reach", "Impressions", "Interaksi"]),
}
LABEL = {"menu_price": "daftar harga menu", "hpp_list": "daftar HPP", "pnl": "laba rugi", "target": "target omset",
         "stock_snapshot": "stok", "stock_move": "mutasi stok", "sales": "penjualan", "social_insight": "insight sosmed",
         "skip": "lembar bantu (dilewati)"}
SAMPLE_ROWS = 15


def _cell(v: Any) -> Any:
    return v if not isinstance(v, str) else v[:40]


class Librarian:
    def __init__(self, store: Any, hermes: Any, emit: Emit, bigdata: Any, shelver: Any, pipeline: Any = None):
        self.store, self.hermes, self.emit, self.bd, self.shelver, self.pipeline = store, hermes, emit, bigdata, shelver, pipeline

    @property
    def enabled(self) -> bool:
        return bool(getattr(self.hermes, "enabled", False))

    async def review(self, sid: str) -> bool:
        """Ask the model about every sheet the rules left unshelved. True when any sheet info changed."""
        src = self.store.get_source(sid) or {}
        unknown = {c["sheet"] for c in src.get("classification") or [] if c.get("type") == "unknown"}
        if not unknown:
            return False
        changed = False
        for info in src.get("sheets") or []:
            name = info.get("name") or info.get("key")
            if name not in unknown or info.get("aiDecision"):
                continue
            key = info.get("key", name)
            raw = await asyncio.to_thread(self.bd.raw_rows, sid, key, 60)
            filled = [(r, c) for r, c in raw if any(v not in (None, "", 0) for v in c)]
            if len(filled) < 2 or max(sum(1 for v in c if v not in (None, "")) for _, c in filled) < 2:
                info["aiDecision"] = {"type": "skip", "reason": "lembar kosong / hanya satu kolom tanpa judul", "by": "aturan"}
                changed = True
                continue
            if not self.enabled:
                continue
            await self._agent("thinking", "hermes:pustakawan")
            try:
                decision = await self._ask(src.get("name") or "", name, filled[:SAMPLE_ROWS])
            except HermesError as exc:
                log.info("librarian %s/%s: %s", sid, name, exc)
                continue
            finally:
                await self._agent("idle", None)
            info["aiDecision"] = await asyncio.to_thread(self.apply, sid, info, decision, raw, src.get("name") or "")
            changed = True
            d = info["aiDecision"]
            await self.emit({"type": "log", "tone": "ok" if d["type"] != "unknown" else "warn",
                             "text": f"pustakawan  {src.get('name')} · {name}: "
                                     + (f"dikenali agent sebagai {LABEL.get(d['type'], d['type'])}" if d["type"] != "unknown"
                                        else f"agent tidak yakin — {d.get('reason', '')}")})
        if changed:
            self.store.save_source(src)
        return changed

    async def _ask(self, file_name: str, sheet: str, rows: list[tuple[int, list[Any]]]) -> dict[str, Any]:
        sample = "\n".join(f"baris {r}: " + json.dumps([_cell(v) for v in c], ensure_ascii=False, default=str) for r, c in rows)
        kinds = "\n".join(f"- {k}: {d}. Kolom baku: {', '.join(cols)}" for k, (d, cols) in TYPES.items())
        prompt = (f"Berkas: {file_name}\nSheet: {sheet}\nIsi baris pertama (nomor baris asli):\n{sample}\n\n"
                  f"Jenis rak arsip yang tersedia:\n{kinds}\n- skip: lembar bantu/coretan/kosong yang tidak perlu dirak.")
        instr = ("Kamu pustakawan data perusahaan F&B (restoran ayam goreng D'Besto, banyak wilayah). Tentukan sheet ini masuk rak "
                 "mana. Jangan mengarang: pakai hanya kolom yang benar-benar ada. 'TA' pada nama produk = take away. "
                 "'Harga Beli' bukan harga jual dan bukan HPP resmi. Balas HANYA JSON: {\"type\": \"salah satu jenis di atas atau skip\", "
                 "\"headerRow\": nomor baris judul kolom, \"columns\": {\"judul kolom persis di sheet\": \"kolom baku\"}, "
                 "\"regions\": [\"wilayah bila tidak ada kolom Wilayah, dari nama berkas/sheet\"], \"reason\": \"1 kalimat\"}.")
        out = await self.hermes.run(prompt, instr, agent="data")
        data = extract_json(out)
        if not isinstance(data, dict):
            raise HermesError("jawaban pustakawan bukan JSON")
        return data

    # ------------------------------------------------------------------ validation (pure, testable)
    def apply(self, sid: str, info: dict[str, Any], d: dict[str, Any], raw: list[tuple[int, list[Any]]],
              file_name: str) -> dict[str, Any]:
        typ = str(d.get("type") or "").strip()
        reason = str(d.get("reason") or "")[:200]
        if typ == "skip":
            return {"type": "skip", "reason": reason or "lembar bantu", "by": "agent"}
        if typ not in TYPES:
            return {"type": "unknown", "reason": f"jenis '{typ}' tidak dikenal", "rejected": True, "by": "agent"}
        rows = dict(raw)
        try:
            hr = int(d.get("headerRow") or info.get("headerRow") or 0)
        except (TypeError, ValueError):
            hr = 0
        if hr not in rows:
            return {"type": "unknown", "reason": f"baris judul {hr} tidak ada", "rejected": True, "by": "agent"}
        head = _clean_header(rows[hr])
        names = [n for _, n in head]
        canon = {c.lower(): c for c in TYPES[typ][1]}
        alias: dict[str, str] = {}
        for k, v in (d.get("columns") or {}).items():
            if str(k) in names and str(v).lower() in canon:
                alias[str(k)] = canon[str(v).lower()]
        renamed = [alias.get(n, n) for n in names]
        regions = self._regions(d.get("regions"), file_name, info.get("name") or "")
        ok = (menu_cols(renamed, self.shelver.known_regions()) is not None) if typ == "menu_price" else \
            classify({"columns": renamed, "rawHead": [renamed]}) == typ
        if not ok:
            return {"type": "unknown", "reason": (reason + " — " if reason else "") + "kolom wajib jenis ini tidak lengkap",
                    "rejected": True, "proposed": typ, "by": "agent"}
        info.update(headerRow=hr, colIdx=[i for i, _ in head], columns=renamed, origColumns=names)
        if regions:
            info["regions"] = regions
        return {"type": typ, "reason": reason, "aliases": alias, "headerRow": hr, "regions": regions, "by": "agent"}

    def _regions(self, got: Any, *texts: str) -> list[str]:
        known = {norm(r): r for r in self.shelver.known_regions()}
        hay = " ".join(norm(t) for t in texts)
        out = []
        for r in got if isinstance(got, list) else []:
            n = norm(str(r))
            if not n:
                continue
            if n in known:
                out.append(known[n])
            elif re.search(rf"\b{re.escape(n)}\b", hay):       # a region named in the file name, not yet in the archive
                out.append(str(r).strip().title())
        return list(dict.fromkeys(out))

    async def _agent(self, state: str, tool: str | None) -> None:
        if self.pipeline:
            try:
                await self.pipeline._agent("data", state, None, tool)
            except Exception:  # noqa: BLE001 — cosmetic
                pass
