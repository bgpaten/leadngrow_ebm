"""M7e — Laporan yang bisa diunduh (PDF + Excel) dengan format formulir perusahaan (spec M7 §8, keputusan #6).

Two reports, each built once as a data model and rendered to PDF and XLSX:
  program   (M7c)  masalah & bukti → diagnosis → kompetitor → alternatif → program terpilih → perhitungan → pemantauan
  campaign  (M6c)  formulir pengajuan promo seperti formulir perusahaan: paket per item (harga in/ex PB1, HPP, margin,
                   margin setelah promo, profit %, slashing, harga setelah potongan), pembulatan, target per outlet,
                   budget media; the Excel has the sheets "Promo", "Target", "Budget" like the company workbook.
The form header (Divisi Pemasaran, pemohon, jabatan) and the signature roles/names come from the company's own promo
forms in the archive — printed as reference only (one Bos role approves in the system, M6 §10.4).
"""
from __future__ import annotations

import json
from datetime import date
from typing import Any

from .db import Store
from .pdfw import M, PAGE_W, Pdf
from .xlsxw import Workbook

MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def rp(v: Any) -> str:
    if v is None:
        return "-"
    return ("-" if v < 0 else "") + "Rp" + f"{abs(round(v)):,}".replace(",", ".")


def tgl(d: Any) -> str:
    if not d:
        return "-"
    y, m, dd = str(d)[:10].split("-")
    return f"{int(dd)} {MONTHS[int(m) - 1]} {y}"


def pct(v: Any) -> str:
    return "-" if v is None else f"{v:.1f}%".replace(".", ",")


def company_form(store: Store, region: str | None) -> dict[str, Any]:
    """Requester & approvers from the company's latest promo form (region first)."""
    with store._lock:
        rows = store._conn.execute("SELECT region, requested_by, requester_title, approvers FROM promo_form "
                                   "ORDER BY rowid DESC").fetchall()
    pick = next((r for r in rows if r[0] == region), rows[0] if rows else None)
    if not pick:
        return {"requester": "Analis (sistem)", "title": "-", "approvers": []}
    try:
        appr = json.loads(pick[3] or "[]")
    except ValueError:
        appr = []
    return {"requester": pick[1] or "Analis (sistem)", "title": pick[2] or "-", "approvers": appr}


def _signatures(form: dict[str, Any]) -> list[tuple[str, str, str]]:
    sig = [(a.get("role") or "", a.get("name") or "", a.get("title") or "") for a in form["approvers"]][:4]
    return sig or [("Mengajukan,", form["requester"], form["title"]), ("Menyetujui,", "", "Bos")]


# --------------------------------------------------------------------------- model
def program_model(store: Store, prog: dict[str, Any], problem: dict[str, Any] | None,
                  siblings: list[dict[str, Any]], casefile: dict[str, Any] | None = None,
                  signals: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """casefile/signals: M8 programs come from a region report — all the signals they answer, the team's idea and
    reasoning, the region context from Scout, and the Bos decisions (ACC / revisi) are printed too."""
    form = company_form(store, prog.get("region"))
    e = (problem or {}).get("evidence") or {}
    d = (problem or {}).get("diagnosis") or {}
    pr = prog["projection"]
    sections: list[dict[str, Any]] = []
    sections.append({"heading": "Masalah & bukti", "paras": [(problem or {}).get("summary") or prog["problemTitle"]],
                     "kv": [(k, v) for k, v in [
                         ("Jenis masalah", (problem or {}).get("kindLabel")), ("Tingkat", (problem or {}).get("severity")),
                         ("Wilayah", prog.get("region")),
                         ("Periode bukti", f"{tgl(e.get('recentFrom'))} – {tgl(e.get('to'))} vs {tgl(e.get('baseFrom'))} – {tgl(e.get('baseTo'))}"
                          if e.get("recentFrom") else None),
                         ("Omset/hari", f"{rp(e.get('avgDailyBefore'))} -> {rp(e.get('avgDaily'))}" if e.get("avgDaily") is not None else None),
                         ("Dampak", f"±{rp((problem or {}).get('impact'))}/hari" if (problem or {}).get("impact") else None),
                     ] if v]})
    if e.get("sides"):
        head = (f"   Resto sakit — capaian {e.get('score', 0):g}% ({e.get('status', '')})"
                + (f" · ACM {e['acm']}" if e.get("acm") else "") + (f" · SPV {e['spv']}" if e.get("spv") else ""))
        sections.append({"heading": head, "table": {
            "headers": ["Sisi", "Nilai", "Zona", "Poin x bobot", "Target zona hijau"],
            "rows": [[s["label"], s["detail"].split(" · ")[0], s.get("zoneLabel", ""),
                      f"{s.get('point', 0)} x {s.get('weight', 0):g}%", s["standard"]] for s in e["sides"]],
            "widths": [1.2, 1.8, 1.2, 1.4, 2]}})
    diag = []
    if d.get("receipts"):
        diag += [("Penyebab utama", d.get("mainCause")),
                 ("Transaksi/hari", f"{d['receipts']['perDayBefore']} -> {d['receipts']['perDay']} ({pct(d['receipts']['changePct'])})"),
                 ("Nilai per transaksi", f"{rp(d['ticket']['valueBefore'])} -> {rp(d['ticket']['value'])} ({pct(d['ticket']['changePct'])})")]
        if d.get("hours"):
            diag.append(("Jam paling turun", f"{d['hours'][0]['band']} ({pct(d['hours'][0]['changePct'])})"))
    if d.get("products"):
        diag.append(("Produk penyumbang", ", ".join(f"{x['product']} (-{rp(x['lossPerDay'])}/hari)" for x in d["products"][:5])))
    if d.get("programDirection"):
        diag.append(("Arah program", "; ".join(d["programDirection"])))
    if diag:
        sections.append({"heading": "Diagnosis", "kv": diag})
    if prog.get("competitors"):
        sections.append({"heading": "Kompetitor terkait", "table": {
            "headers": ["Kompetitor", "Menu / paket", "Harga", "Promo", "Tanggal", "Sumber"],
            "rows": [[f["competitor"], f["item"], rp(f.get("price")) if f.get("price") else "-", f.get("promo") or "-",
                      f.get("date") or "-", f["url"]] for f in prog["competitors"]],
            "widths": [1.3, 1.8, 1, 2, 1, 2.6]}})
    if casefile is not None:
        more = [x for x in (signals or []) if x.get("id") != (problem or {}).get("id")]
        if more:
            sections.append({"heading": "   Sinyal lain yang ikut dijawab", "list": [f"{x['title']} — {x.get('summary', '')}" for x in more]})
        idea = [(k, v) for k, v in [("Pendekatan", prog.get("idea")), ("Alasan", prog.get("why")),
                                    ("Tema materi", prog.get("theme")),
                                    ("Resto", ", ".join(prog.get("outlets") or []) or "seluruh wilayah"),
                                    ("Disusun oleh", "Strategi + Finance (AI)" if prog.get("freeform") else "Strategi + Finance (katalog)")] if v]
        sections.append({"heading": "Rancangan tim", "kv": idea})
        pf = (casefile.get("research") or {}).get("profile") or {}
        ctx = []
        if pf.get("religion"):
            ctx.append(("Penduduk", f"mayoritas {pf['religion']}" + (f" ({pf['religionNote']})" if pf.get("religionNote") else "")))
        top = sorted(pf.get("topMoments") or [], key=lambda m: -m["weight"])[:4]
        if top:
            ctx.append(("Momen terkuat", "; ".join(f"{m['label']} {tgl(m['start'])}" + (f" ×{m['factor']:g}" if m["factor"] != 1 else "") for m in top)))
        if not pf.get("researched"):
            ctx.append(("Catatan", "profil wilayah belum diriset — kekuatan momen memakai rata-rata nasional"))
        if ctx:
            sections.append({"heading": "Konteks wilayah (Scout)", "kv": ctx})
        alts = prog.get("alternatives") or []
        if alts:
            sections.append({"heading": "   Alternatif yang dipertimbangkan", "table": {
                "headers": ["Program", "Manfaat bersih"], "rows": [[a["title"], rp(a.get("net"))] for a in alts], "widths": [5, 2]}})
    else:
        sections.append({"heading": "Alternatif yang dipertimbangkan", "table": {
            "headers": ["#", "Program", "Manfaat", "Biaya", "Bersih", "Layak", "Status"],
            "rows": [[s["rank"], s["kindLabel"], rp(s["projection"]["benefit"]), rp(s["cost"]["total"]), rp(s["projection"]["net"]),
                      "ya" if s["feasible"] else "tidak", s["status"]] for s in siblings],
            "widths": [0.4, 2.6, 1.3, 1.2, 1.3, 0.8, 1.3]}})
    status = {"disusun": "sedang disusun tim", "diajukan": "diajukan, menunggu keputusan Bos", "dipilih": "di-ACC Bos"}.get(prog["status"], prog["status"])
    sections.append({"heading": f"Program: {prog['title'] if casefile is not None else prog['kindLabel']}", "kv": [
        ("Tujuan", prog["goal"]["text"]), ("Periode", f"{tgl(prog['start'])} – {tgl(prog['end'])} ({prog['durationDays']} hari)"),
        ("Status", status + (f" oleh {prog['decision']['by']}" if prog.get("decision") else "")),
        *([("Riwayat revisi", " -> ".join(f'"{r["notes"]}"' for r in prog["revisions"]))] if prog.get("revisions") else [])],
        "list": prog["actions"]})
    sections.append({"heading": "Perhitungan", "table": {
        "headers": ["Pos biaya", "Jml", "Harga satuan", "Total", "Sumber angka"],
        "rows": [[c["item"], _qty(c["qty"]), rp(c["unitPrice"]), rp(c["total"]), c["source"]] for c in prog["cost"]["items"]],
        "widths": [2.6, 0.6, 1.2, 1.2, 2.8], "total": ["Total biaya", "", "", rp(prog["cost"]["total"]), ""]},
        "kv": [("Omset dasar/hari", rp(pr["baselineDaily"])), ("Tambahan omset", rp(pr["extraOmset"])),
               ("Margin dipakai", pct(pr["marginPct"])), ("Tambahan laba kotor", rp(pr["extraGrossProfit"])),
               ("Penghematan", rp(pr["saving"])), ("Manfaat", rp(pr["benefit"])), ("Biaya", rp(prog["cost"]["total"])),
               ("Manfaat bersih", rp(pr["net"])), ("ROI", f"{pr['roiPct']}%" if pr["roiPct"] is not None else "-"),
               ("Balik modal", f"{pr['breakEvenDays']} hari" if pr["breakEvenDays"] is not None else "-"),
               ("Kelayakan", "layak" if prog["feasible"] else "; ".join(prog["flags"]))]})
    sections.append({"heading": "   Asumsi & sumber angka", "table": {
        "headers": ["Asumsi", "Sumber"], "rows": [[a["text"], a["source"]] for a in prog["assumptions"]], "widths": [4, 3]}})
    if prog.get("priceEstimates"):
        sections.append({"heading": "   Riset harga pasar (Scout)", "paras": [
            "Harga berikut tidak ada di arsip perusahaan; Scout mencarinya di internet. Angka dipakai sebagai perkiraan "
            "(median penawaran) dan perlu dikonfirmasi ke pemasok."], "table": {
            "headers": ["Barang / jasa", "Perkiraan", "Rentang", "Penawaran (sumber)"],
            "rows": [[e["item"], f"{rp(e['price'])} {e['unit']}", f"{rp(e['low'])} – {rp(e['high'])}",
                      "; ".join(f"{o['seller'] or 'toko'} {rp(o['price'])} {o['url']}" for o in e["offers"][:3])]
                     for e in prog["priceEstimates"]],
            "widths": [1.8, 1.4, 1.4, 4]}})
    need = [*((problem or {}).get("dataGaps") or []), *(prog.get("dataGaps") or []),
            *({"need": f"Harga/biaya: {m}", "why": "pos biaya ini belum ada di arsip, jadi belum dihitung", "how": "isi lewat Pusat Data"}
              for m in prog.get("missingData") or [])]
    need = [g for i, g in enumerate(need) if g not in need[:i]]
    if need:
        sections.append({"heading": "Agar lebih tepat, dibutuhkan data", "paras": [
            "Program ini dihitung dengan data yang tersedia sekarang. Bila data berikut disediakan, perhitungan & diagnosis "
            "menjadi lebih tepat:"], "table": {
            "headers": ["Data", "Untuk", "Dari mana"], "rows": [[g["need"], g["why"], g["how"]] for g in need],
            "widths": [2.6, 3, 2.4]}})
    ex = prog.get("execution") or {}
    if ex.get("tasks"):
        sections.append({"heading": "Rencana kerja (disiapkan agent)", "table": {
            "headers": ["#", "Tugas", "PIC", "Tahap", "Tenggat", "Status"],
            "rows": [[t["id"], t["text"], t["pic"], t["step"], tgl(t["due"]), "selesai" if t.get("done") else "belum"] for t in ex["tasks"]],
            "widths": [0.4, 3.6, 1.8, 1, 1, 0.8]}})
    mat = prog.get("materials") or {}
    assets = mat.get("assets") or []
    printed = [a for a in assets if a["group"] == "cetak"]
    social = [a for a in assets if a["group"] == "sosmed"]
    if printed or social:
        sections.append({"heading": "Materi untuk dipasang di resto" if printed else "Materi promosi", "paras": [
            (f"Cetak lalu pasang di outlet: {', '.join(a['label'] for a in printed)}. " if printed else "")
            + (f"Materi sosmed ({len(social)} gambar) siap di Studio Siaran. " if social else "")
            + f"Gambar: {mat.get('picture', '-')}; gaya: {mat.get('style', '-')}."],
            "images": [{"programId": prog["id"], "file": a["id"] + ".png", "label": a["label"]} for a in printed + social[:1]]})
    sections.append({"heading": "Pemantauan", "paras": [
        f"Indikator: {prog['goal']['metric'] or '-'}. Dicek otomatis oleh Analis setiap ada data baru; bila proyeksi tidak "
        "mencapai tujuan pada tenggat, Analis mengusulkan pembaruan program kepada Bos."]})
    kind_label = prog["title"].split(" · ")[0] if casefile is not None else prog["kindLabel"]
    return {"kind": "program", "title": "FORMULIR PENGAJUAN PROGRAM", "file": f"program-{prog['id']}",
            "header": [("Nama Pemohon", form["requester"]), ("Jabatan", form["title"]), ("Divisi", "Marketing"),
                       ("Tanggal Pengajuan", tgl(date.today().isoformat())), ("Tanggal Mulai", tgl(prog["start"])),
                       ("Tanggal Selesai", tgl(prog["end"]))],
            "job": [("JENIS PEKERJAAN", kind_label.upper()), ("PERIODE", f"{tgl(prog['start'])} – {tgl(prog['end'])}"),
                    ("UNTUK KEPERLUAN", prog["problemTitle"]),
                    ("WILAYAH / RESTO", f"Wilayah {prog.get('region')}" if casefile is not None else prog["title"].split(" · ", 1)[-1])],
            "sections": sections, "signatures": _signatures(form)}


def campaign_model(store: Store, c: dict[str, Any]) -> dict[str, Any]:
    form = company_form(store, c["region"])
    f = c.get("finance") or {}
    pkg = f.get("package") or {}
    sections: list[dict[str, Any]] = []
    items = pkg.get("items") or []
    final = pkg.get("finalPrice") or pkg.get("price")
    sections.append({"heading": f"PROMO {c['name'].upper()}", "table": {
        "headers": ["Item", "Harga In PB1", "Harga ex PB1", "HPP", "Margin", "Margin setelah promo", "Profit %", "Slashing value",
                    "Harga setelah Pot"],
        "rows": [[i["name"], rp(i["priceInc"]), rp(i["priceEx"]), rp(i["hpp"]), rp(i["margin"]), rp(i["marginAfter"]),
                  pct(i["profitPct"]), rp(i["slashing"]), rp(i["priceAfter"])] for i in items],
        "widths": [2.2, 1.1, 1.1, 1, 1, 1.2, 0.9, 1.1, 1.2],
        "total": ["TOTAL", rp(pkg.get("normalPrice")), "", rp(pkg.get("hppSum")), "", "", "", "", rp(pkg.get("sumAfterEx"))]} if items else None,
        "kv": [("Harga Ex TAX PB1", rp(pkg.get("sumAfterEx"))), ("Harga In TAX PB1", rp(pkg.get("inTax"))),
               ("Pembulatan Harga PROMO (Finance)", rp(pkg.get("price"))), ("Harga PROMO final (Bos)", rp(final)),
               ("CUSTOMER DISCOUNT (profit paket)", pct(pkg.get("finalProfitPct") or pkg.get("profitPct"))),
               ("Hemat pelanggan", pct(pkg.get("finalSavingPct") or pkg.get("savingPct"))),
               ("Metode", f"potong {(f.get('method') or {}).get('cutPct', '-')}% margin, pembulatan Rp500 terdekat — "
                          f"dari {(f.get('method') or {}).get('packagesMatched', '-')}/{(f.get('method') or {}).get('packagesChecked', '-')} paket formulir arsip")]
        if pkg else [("Finance", "belum lengkap — " + "; ".join(m.get("text", "") for m in f.get("missing", [])))]})
    t = f.get("targets") or {}
    if t.get("outlets"):
        sections.append({"heading": "TARGET PER OUTLET", "paras": [
            f"Rata-rata omset harian = penjualan {tgl(t.get('from'))} – {tgl(t.get('to'))} / jumlah hari data. Target {t.get('targetPct')}%."],
            "table": {"headers": ["No", "Resto", "Penjualan", "Rata-rata Omset", "Target Pencapaian Promo", "Target paket/hari",
                                  "Perkiraan Profit"],
                      "rows": [[n + 1, o["outlet"], rp(o["sales"]), rp(o["avgDaily"]), rp(o["targetOmset"]),
                                f"{(o.get('finalPkgs') or o.get('targetPkgs') or 0):.2f}".replace(".", ","), rp(o.get("finalProfit") or o["profit"])]
                               for n, o in enumerate(t["outlets"])],
                      "widths": [0.4, 2.6, 1.3, 1.3, 1.4, 1, 1.2],
                      "total": ["", "Target Omset Promo / hari", "", "", rp(t.get("omsetDaily")), "", rp(t.get("profitDaily"))]},
            "kv": [("Target Omset Promo 30 Hari", rp(t.get("omset30"))), ("Perkiraan Profit 30 Hari", rp(t.get("finalProfit30") or t.get("profit30")))]})
    b = f.get("budget") or {}
    if b.get("items"):
        sections.append({"heading": "BUDGET MEDIA", "table": {
            "headers": ["No", "Deskripsi", "Jml", "Harga", "Total", "Sumber"],
            "rows": [[n + 1, i["item"], _qty(i.get("qty")), rp(i.get("price")), rp(i.get("total")), i.get("source", "")]
                     for n, i in enumerate(b["items"])],
            "widths": [0.4, 2.4, 0.6, 1.1, 1.2, 2], "total": ["", "TOTAL BIAYA", "", "", rp(b.get("total")), ""]}})
    if c.get("rationale"):
        sections.append({"heading": "ALASAN (Strategi)", "list": c["rationale"]})
    return {"kind": "campaign", "title": "FORMULIR PENGAJUAN", "file": f"promo-{c['id']}",
            "header": [("Nama Pemohon", form["requester"]), ("Jabatan", form["title"]), ("Divisi", "Marketing"),
                       ("Tanggal Pengajuan", tgl(date.today().isoformat())), ("Tanggal Mulai", tgl(c["actionDate"])),
                       ("Tanggal Selesai", tgl(c["endDate"]))],
            "job": [("JENIS PEKERJAAN", f"PROMO {c['name'].upper()}"), ("PERIODE", f"{tgl(c['actionDate'])} – {tgl(c['endDate'])}"),
                    ("UNTUK KEPERLUAN", f"Wilayah {c['region']}"),
                    ("RESTO", f"{'All Area' if c['outlets']['mode'] == 'all' else 'Fokus'} {c['region']} ({c['outlets']['count']} outlet)"),
                    ("MEDIA PROMO", ", ".join(c.get("channels") or []))],
            "sections": [s for s in sections if s], "signatures": _signatures(form), "campaign": c}


# --------------------------------------------------------------------------- render
def _jpeg(files_dir: Any, im: dict[str, Any]) -> tuple[bytes, int, int] | None:
    """Material PNG -> JPEG for the PDF (≤ 1600 px wide keeps the file small)."""
    if not files_dir:
        return None
    from pathlib import Path
    path = Path(files_dir) / im["programId"] / im["file"]
    try:
        from PIL import Image
        import io
        with Image.open(path) as img:
            img = img.convert("RGB")
            img.thumbnail((1600, 1600))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=85)
            return buf.getvalue(), img.size[0], img.size[1]
    except (OSError, ImportError):
        return None



def to_pdf(m: dict[str, Any]) -> bytes:
    p = Pdf(m["title"], footer=f"leadngrow · {m['file']} · dibuat {tgl(date.today().isoformat())}")
    p.text(40, p.y - 12, "D'BESTO · EVALINDA BERKAH MANDIRI", 9, bold=True, gray=0.3)
    p.text(40, p.y - 24, "DIVISI PEMASARAN", 9, gray=0.3)
    p.y -= 30
    p.heading(m["title"], 15)
    p.kv(m["header"])
    p.gap(4)
    p.kv(m["job"])
    p.gap(6)
    n = 0
    for s in m["sections"]:
        sub = s["heading"].startswith(" ")
        if not sub and m["kind"] == "program":
            n += 1
        p.heading(s["heading"] if sub or m["kind"] != "program" else f"{n}. {s['heading']}", 11)
        for t in s.get("paras") or []:
            p.para(t)
        if s.get("table"):
            tb = s["table"]
            p.table(tb["headers"], tb["rows"], tb.get("widths"), total=tb.get("total"))
        if s.get("kv"):
            p.kv(s["kv"])
        for i, a in enumerate(s.get("list") or [], 1):
            p.para(f"{i}. {a}", indent=8)
        for im in s.get("images") or []:
            got = _jpeg(m.get("filesDir"), im)
            if got:
                p.image(*got, max_w=PAGE_W - 2 * M, max_h=300, caption=im["label"])
    p.signatures(m["signatures"])
    return p.render()


def to_xlsx(m: dict[str, Any]) -> bytes:
    wb = Workbook()
    main = wb.sheet("Promo" if m["kind"] == "campaign" else "Program")
    main.widths = {0: 28, 1: 16, 2: 16, 3: 14, 4: 14, 5: 18, 6: 12, 7: 14, 8: 16}
    main.add(("D'BESTO · EVALINDA BERKAH MANDIRI — DIVISI PEMASARAN", "b"))
    main.add((m["title"], "t"))
    main.blank()
    for k, v in m["header"] + m["job"]:
        main.add((k, "b"), v)
    extra: dict[str, Any] = {}
    for s in m["sections"]:
        main.blank()
        if m["kind"] == "campaign" and s["heading"] in ("TARGET PER OUTLET", "BUDGET MEDIA"):
            extra[s["heading"]] = s                      # own sheets, like the company workbook
            continue
        main.add((s["heading"], "b"))
        for t in s.get("paras") or []:
            main.add(t)
        if s.get("table"):
            _table(main, s["table"])
        for k, v in s.get("kv") or []:
            main.add((k, "b"), _num(v))
        for i, a in enumerate(s.get("list") or [], 1):
            main.add(f"{i}. {a}")
    main.blank()
    main.add(*[(r, "b") for r, _, _ in m["signatures"]])
    main.blank()
    main.blank()
    main.add(*[n for _, n, _ in m["signatures"]])
    main.add(*[t for _, _, t in m["signatures"]])
    for heading, name in (("TARGET PER OUTLET", "Target"), ("BUDGET MEDIA", "Budget")):
        if heading in extra:
            sh = wb.sheet(name)
            sh.widths = {0: 6, 1: 34, 2: 16, 3: 16, 4: 20, 5: 16, 6: 18}
            sh.add((heading, "t"))
            for t in extra[heading].get("paras") or []:
                sh.add(t)
            sh.blank()
            _table(sh, extra[heading]["table"])
            for k, v in extra[heading].get("kv") or []:
                sh.add((k, "b"), _num(v))
    return wb.render()


def _qty(v: Any) -> Any:
    return "-" if v is None else int(v) if float(v).is_integer() else v


def _num(v: Any) -> Any:
    """'Rp1.234.567' -> (1234567, 'rp') so Excel can sum it; other text unchanged."""
    if isinstance(v, str) and v.lstrip("-").startswith("Rp") and v.lstrip("-")[2:].replace(".", "").isdigit():
        return (int(v.lstrip("-")[2:].replace(".", "")) * (-1 if v.startswith("-") else 1), "rp")
    return v


def _table(sh: Any, tb: dict[str, Any]) -> None:
    sh.add(*[(h, "h") for h in tb["headers"]])
    for r in tb["rows"]:
        sh.add(*[(_num(c)[0], "n") if isinstance(_num(c), tuple) else (c, "c") for c in r])
    if tb.get("total"):
        sh.add(*[(_num(c)[0], "rpb") if isinstance(_num(c), tuple) else (c, "b") for c in tb["total"]])
