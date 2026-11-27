"""Minimal PDF writer (no dependencies): A4 pages, Helvetica / Helvetica-Bold, wrapped text, simple tables, page numbers.

Enough for printable reports; text is encoded as WinAnsi (cp1252) — characters outside it are replaced by readable
ASCII (≤ → <=, → → ->, ✓ → v …).
"""
from __future__ import annotations

import zlib
from typing import Any

# Helvetica glyph widths (1/1000 em) for ASCII 32..126 (Adobe standard metrics)
_W = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556,
      556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
      722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556,
      556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334,
      260, 334, 584]
_REPL = {"≤": "<=", "≥": ">=", "→": "->", "←": "<-", "✓": "v", "✔": "v", "✖": "x", "✕": "x", "⚠": "!", "×": "x",
         "−": "-", "≈": "~", "±": "+/-", "…": "...", "🤒": "", "📋": "", "⬇": ""}
PAGE_W, PAGE_H, M = 595.0, 842.0, 40.0


def _txt(s: Any) -> str:
    s = "" if s is None else str(s)
    for a, b in _REPL.items():
        s = s.replace(a, b)
    return s


def width(s: str, size: float, bold: bool = False) -> float:
    w = 0
    for ch in _txt(s):
        o = ord(ch)
        w += _W[o - 32] if 32 <= o <= 126 else 556
    return w * size / 1000 * (1.05 if bold else 1.0)


def wrap(s: str, size: float, max_w: float, bold: bool = False) -> list[str]:
    out: list[str] = []
    for para in _txt(s).split("\n"):
        line = ""
        for word in para.split(" "):
            cand = f"{line} {word}".strip()
            if width(cand, size, bold) <= max_w or not line:
                while width(cand, size, bold) > max_w and len(cand) > 1:   # one very long word: hard cut
                    cut = len(cand) - 1
                    while cut > 1 and width(cand[:cut], size, bold) > max_w:
                        cut -= 1
                    out.append(cand[:cut])
                    cand = cand[cut:]
                line = cand
            else:
                out.append(line)
                line = word
        out.append(line)
    return out or [""]


def _esc(s: str) -> bytes:
    b = _txt(s).encode("cp1252", errors="replace")
    return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


class Pdf:
    def __init__(self, title: str = "Laporan", footer: str = ""):
        self.title, self.footer = title, footer
        self.pages: list[list[bytes]] = []
        self.images: list[tuple[bytes, int, int]] = []     # JPEG bytes, pixel width, pixel height
        self.y = 0.0
        self._new_page()

    # ------------------------------------------------------------- primitives
    def _new_page(self) -> None:
        self.pages.append([])
        self.y = PAGE_H - M

    def _ops(self) -> list[bytes]:
        return self.pages[-1]

    def need(self, h: float) -> None:
        if self.y - h < M + 20:
            self._new_page()

    def text(self, x: float, y: float, s: str, size: float = 10, bold: bool = False, gray: float = 0.0) -> None:
        self._ops().append(b"BT %.3f g /%s %.1f Tf %.2f %.2f Td (%s) Tj ET" % (
            gray, b"F2" if bold else b"F1", size, x, y, _esc(s)))

    def rect(self, x: float, y: float, w: float, h: float, fill: float | None = None, stroke: bool = True) -> None:
        if fill is not None:
            self._ops().append(b"%.3f g %.2f %.2f %.2f %.2f re f 0 g" % (fill, x, y, w, h))
        if stroke:
            self._ops().append(b"0.5 w 0.6 G %.2f %.2f %.2f %.2f re S 0 G" % (x, y, w, h))

    def line(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self._ops().append(b"0.5 w 0.6 G %.2f %.2f m %.2f %.2f l S 0 G" % (x1, y1, x2, y2))

    def image(self, jpeg: bytes, px_w: int, px_h: int, max_w: float, max_h: float, caption: str = "") -> None:
        """A JPEG (DCTDecode, no re-encoding) scaled to fit max_w × max_h, on its own line."""
        s = min(max_w / px_w, max_h / px_h)
        w, h = px_w * s, px_h * s
        self.need(h + 18)
        self.y -= h
        self.images.append((jpeg, px_w, px_h))
        self._ops().append(b"q %.2f 0 0 %.2f %.2f %.2f cm /Im%d Do Q" % (w, h, M, self.y, len(self.images)))
        self._ops().append(b"0.5 w 0.6 G %.2f %.2f %.2f %.2f re S 0 G" % (M, self.y, w, h))
        if caption:
            self.y -= 11
            self.text(M, self.y, caption, 8, gray=0.35)
        self.y -= 8

    # --------------------------------------------------------------- blocks
    def heading(self, s: str, size: float = 12) -> None:
        self.need(size * 2.2)
        self.y -= size * 1.4
        self.text(M, self.y, s, size, bold=True)
        self.y -= size * 0.5

    def para(self, s: str, size: float = 9.5, bold: bool = False, gray: float = 0.0, indent: float = 0) -> None:
        for ln in wrap(s, size, PAGE_W - 2 * M - indent, bold):
            self.need(size * 1.35)
            self.y -= size * 1.35
            self.text(M + indent, self.y, ln, size, bold, gray)
        self.y -= size * 0.4          # room for descenders before whatever follows

    def gap(self, h: float = 6) -> None:
        self.y -= h

    def kv(self, rows: list[tuple[str, Any]], size: float = 9.5, key_w: float | None = None) -> None:
        if key_w is None:       # fit the longest label (bold), within reason
            key_w = min(260.0, max([150.0] + [width(k, size, True) + 12 for k, _ in rows]))
        for k, v in rows:
            lines = wrap(str(v if v is not None else "-"), size, PAGE_W - 2 * M - key_w)
            self.need(size * 1.35 * len(lines))
            for i, ln in enumerate(lines):
                self.y -= size * 1.35
                if i == 0:
                    self.text(M, self.y, k, size, bold=True)
                self.text(M + key_w, self.y, ln, size)

    def table(self, headers: list[str], rows: list[list[Any]], widths: list[float] | None = None, size: float = 8.0,
              align: list[str] | None = None, total: list[Any] | None = None) -> None:
        avail = PAGE_W - 2 * M
        widths = widths or [1] * len(headers)
        scale = avail / sum(widths)
        ws = [w * scale for w in widths]
        align = align or ["l"] * len(headers)
        pad, lh = 3.0, size * 1.25

        def draw_row(cells: list[Any], bold: bool = False, fill: float | None = None) -> None:
            wrapped = [wrap(str(c if c is not None else ""), size, w - 2 * pad, bold) for c, w in zip(cells, ws)]
            h = max(len(x) for x in wrapped) * lh + 2 * pad
            if self.y - h < M + 20:
                self._new_page()
                if not bold:
                    draw_row(headers, True, 0.88)
            x = M
            for lines, w, a in zip(wrapped, ws, align):
                self.rect(x, self.y - h, w, h, fill=fill)
                for i, ln in enumerate(lines):
                    tx = x + w - pad - width(ln, size, bold) if a == "r" else x + pad
                    self.text(tx, self.y - pad - (i + 1) * lh + 2, ln, size, bold)
                x += w
            self.y -= h

        self.need(lh * 3)
        draw_row(headers, True, 0.88)
        for r in rows:
            draw_row(r)
        if total:
            draw_row(total, True, 0.95)
        self.gap(4)

    def signatures(self, cols: list[tuple[str, str, str]]) -> None:
        """[(role, name, title)] — printed as reference (decision M6 §10.4)."""
        self.need(110)
        self.y -= 20
        w = (PAGE_W - 2 * M) / max(1, len(cols))
        for i, (role, name, title) in enumerate(cols):
            x = M + i * w
            self.text(x + 4, self.y, role, 9, bold=True)
            self.line(x + 4, self.y - 60, x + w - 12, self.y - 60)
            self.text(x + 4, self.y - 72, name or "", 9)
            self.text(x + 4, self.y - 83, title or "", 8, gray=0.35)
        self.y -= 95

    # ---------------------------------------------------------------- output
    def render(self) -> bytes:
        objs: list[bytes] = []

        def add(b: bytes) -> int:
            objs.append(b)
            return len(objs)

        f1 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        f2 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        ims = [add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB /BitsPerComponent 8 "
                   b"/Filter /DCTDecode /Length %d >>\nstream\n" % (w, h, len(j)) + j + b"\nendstream") for j, w, h in self.images]
        xobj = b" /XObject << %s >>" % b" ".join(b"/Im%d %d 0 R" % (i + 1, o) for i, o in enumerate(ims)) if ims else b""
        kids = []
        n = len(self.pages)
        content_ids = []
        for i, ops in enumerate(self.pages):
            foot = []
            if self.footer or n > 1:
                foot.append(b"BT 0.45 g /F1 7.5 Tf %.2f %.2f Td (%s) Tj ET" % (M, 22, _esc(self.footer)))
                pg = f"Halaman {i + 1} dari {n}"
                foot.append(b"BT 0.45 g /F1 7.5 Tf %.2f %.2f Td (%s) Tj ET" % (PAGE_W - M - width(pg, 7.5), 22, _esc(pg)))
            stream = zlib.compress(b"\n".join(ops + foot))
            content_ids.append(add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream"))
        pages_id = len(objs) + n + 1
        for cid in content_ids:
            kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R "
                            b"/Resources << /Font << /F1 %d 0 R /F2 %d 0 R >>%s >> >>" % (pages_id, PAGE_W, PAGE_H, cid, f1, f2, xobj)))
        assert len(objs) + 1 == pages_id
        add(b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), n))
        info = add(b"<< /Title (%s) /Producer (leadngrow-bridge) >>" % _esc(self.title))
        catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, o in enumerate(objs, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
        out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
        out += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, catalog, info, xref)
        return bytes(out)
