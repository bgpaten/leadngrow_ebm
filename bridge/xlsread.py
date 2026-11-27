"""Legacy Excel (.xls, BIFF8 inside an OLE2 compound file) reader — no dependencies.

Company exports such as the POS product master ("PRODUK - MULTI JUAL … .xls") still come as .xls. This reads cell
values (text, numbers, cached formula results, booleans) sheet by sheet and yields rows in the same shape as the
streaming xlsx reader in bigdata.py, so .xls files take the same path onto the archive shelves.
Not supported (not needed for data): formatting, merged cells, charts, encrypted workbooks, BIFF5 and older.
"""
from __future__ import annotations

import struct
from pathlib import Path
from typing import Any, Iterator

FREE, END_CHAIN = 0xFFFFFFFF, 0xFFFFFFFE


class XlsError(ValueError):
    pass


# ------------------------------------------------------------------------------------------- OLE2
def _ole_stream(data: bytes, names: tuple[str, ...] = ("Workbook", "Book")) -> bytes:
    if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise XlsError("bukan berkas Excel .xls (OLE2)")
    sec = 1 << struct.unpack_from("<H", data, 0x1E)[0]
    mini = 1 << struct.unpack_from("<H", data, 0x20)[0]
    n_fat, first_dir = struct.unpack_from("<II", data, 0x2C)
    cutoff, first_minifat, n_minifat, first_difat, n_difat = struct.unpack_from("<IIIII", data, 0x38)

    def sector(i: int) -> bytes:
        o = 512 + i * sec
        return data[o:o + sec]

    difat = [x for x in struct.unpack_from("<109I", data, 0x4C) if x not in (FREE, END_CHAIN)]
    d = first_difat
    for _ in range(n_difat):
        if d in (FREE, END_CHAIN):
            break
        s = sector(d)
        entries = struct.unpack(f"<{sec // 4}I", s)
        difat += [x for x in entries[:-1] if x not in (FREE, END_CHAIN)]
        d = entries[-1]
    fat: list[int] = []
    for i in difat[:n_fat]:
        fat += struct.unpack(f"<{sec // 4}I", sector(i))

    def chain(start: int) -> bytes:
        out, i, seen = [], start, 0
        while i not in (FREE, END_CHAIN) and i < len(fat) and seen <= len(fat):
            out.append(sector(i))
            i, seen = fat[i], seen + 1
        return b"".join(out)

    dirs = chain(first_dir)
    entries = []
    for o in range(0, len(dirs) - 127, 128):
        nlen = struct.unpack_from("<H", dirs, o + 64)[0]
        name = dirs[o:o + max(0, nlen - 2)].decode("utf-16-le", "replace")
        typ = dirs[o + 66]
        start, size = struct.unpack_from("<II", dirs, o + 116)
        entries.append((name, typ, start, size))
    root = next((e for e in entries if e[1] == 5), None)
    ent = next((e for e in entries if e[0] in names and e[1] == 2), None)
    if not ent:
        raise XlsError("stream Workbook tidak ditemukan — mungkin bukan Excel 97–2003")
    _, _, start, size = ent
    if size >= cutoff or not root:
        return chain(start)[:size]
    ministream = chain(root[2])                     # small stream: read through the MiniFAT
    minifat: list[int] = []
    raw = chain(first_minifat) if n_minifat else b""
    minifat = list(struct.unpack(f"<{len(raw) // 4}I", raw))
    out, i = [], start
    while i not in (FREE, END_CHAIN) and i < len(minifat):
        out.append(ministream[i * mini:(i + 1) * mini])
        i = minifat[i]
    return b"".join(out)[:size]


# ------------------------------------------------------------------------------------------- BIFF8
def _records(wb: bytes, pos: int = 0) -> Iterator[tuple[int, int, bytes]]:
    n = len(wb)
    while pos + 4 <= n:
        rid, ln = struct.unpack_from("<HH", wb, pos)
        yield pos, rid, wb[pos + 4:pos + 4 + ln]
        pos += 4 + ln


class _Chunks:
    """Reads across an SST record and its CONTINUE records (a string's characters may continue in the next one,
    which then starts with a fresh option byte)."""

    def __init__(self, parts: list[bytes]):
        self.parts, self.i, self.o = parts, 0, 0

    def _cur(self) -> bytes:
        while self.i < len(self.parts) and self.o >= len(self.parts[self.i]):
            self.i, self.o = self.i + 1, 0
        if self.i >= len(self.parts):
            raise XlsError("SST terpotong")
        return self.parts[self.i]

    def take(self, k: int) -> bytes:
        out = b""
        while k:
            p = self._cur()
            got = p[self.o:self.o + k]
            out += got
            self.o += len(got)
            k -= len(got)
        return out

    def chars(self, cch: int, high: bool) -> str:
        out = []
        while cch:
            if self.i < len(self.parts) and self.o >= len(self.parts[self.i]):
                self.i, self.o = self.i + 1, 0         # characters continue in the next CONTINUE: new option byte
                if self.i >= len(self.parts):
                    raise XlsError("SST terpotong")
                high = bool(self.parts[self.i][0] & 1)
                self.o = 1
                continue
            p = self._cur()
            room = (len(p) - self.o) // (2 if high else 1)
            k = min(cch, room)
            seg = p[self.o:self.o + k * (2 if high else 1)]
            out.append(seg.decode("utf-16-le" if high else "latin-1"))
            self.o += len(seg)
            cch -= k
        return "".join(out)


def _sst(parts: list[bytes]) -> list[str]:
    c = _Chunks(parts)
    _, unique = struct.unpack("<II", c.take(8))
    out = []
    for _ in range(unique):
        cch, = struct.unpack("<H", c.take(2))
        flags = c.take(1)[0]
        runs = struct.unpack("<H", c.take(2))[0] if flags & 0x08 else 0
        ext = struct.unpack("<I", c.take(4))[0] if flags & 0x04 else 0
        out.append(c.chars(cch, bool(flags & 1)))
        if runs:
            c.take(4 * runs)
        if ext:
            c.take(ext)
    return out


def _ustr(b: bytes, o: int, len_bytes: int = 2) -> str:
    cch = b[o] if len_bytes == 1 else struct.unpack_from("<H", b, o)[0]
    o += len_bytes
    flags = b[o]
    o += 1
    if flags & 0x08:
        o += 2
    if flags & 0x04:
        o += 4
    return (b[o:o + 2 * cch].decode("utf-16-le", "replace") if flags & 1 else b[o:o + cch].decode("latin-1"))


def _rk(v: int) -> float:
    if v & 2:
        x = float(v >> 2 if v < 0x80000000 else (v - 0x100000000) >> 2)
    else:
        x = struct.unpack("<d", struct.pack("<Q", (v & 0xFFFFFFFC) << 32))[0]
    return x / 100 if v & 1 else x


def _clean(v: Any) -> Any:
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return int(v)
    if isinstance(v, str):
        return v.strip()
    return v


def read_xls(path: Path | str) -> list[tuple[str, list[tuple[int, list[Any]]]]]:
    """-> [(sheet name, [(1-based row number, cells…)])] for every worksheet; empty rows are left out."""
    wb = _ole_stream(Path(path).read_bytes())
    sheets: list[tuple[str, int]] = []
    sst: list[str] = []
    recs = list(_records(wb))
    for k, (_, rid, body) in enumerate(recs):
        if rid == 0x0085:                                   # BOUNDSHEET
            pos, _, kind = struct.unpack_from("<IBB", body, 0)
            if kind == 0:                                   # worksheet (not chart / macro)
                sheets.append((_ustr(body, 6, 1), pos))
        elif rid == 0x00FC:                                 # SST (+ CONTINUE)
            parts = [body]
            for _, r2, b2 in recs[k + 1:]:
                if r2 != 0x003C:
                    break
                parts.append(b2)
            sst = _sst(parts)
        elif rid == 0x000A and sheets:                      # EOF of the globals substream
            break
    out = []
    for name, start in sheets:
        cells: dict[int, dict[int, Any]] = {}
        pending: tuple[int, int] | None = None              # FORMULA with a string result: value in the next STRING

        def put(r: int, c: int, v: Any) -> None:
            if v not in (None, ""):
                cells.setdefault(r, {})[c] = _clean(v)
        for _, rid, b in _records(wb, start):
            if rid == 0x000A:                               # EOF of this sheet
                break
            if rid == 0x00FD:                               # LABELSST
                r, c, _, i = struct.unpack_from("<HHHI", b)
                put(r, c, sst[i] if i < len(sst) else "")
            elif rid == 0x0203:                             # NUMBER
                r, c, _, v = struct.unpack_from("<HHHd", b)
                put(r, c, v)
            elif rid == 0x027E:                             # RK
                r, c, _, v = struct.unpack_from("<HHHI", b)
                put(r, c, _rk(v))
            elif rid == 0x00BD:                             # MULRK
                r, c0 = struct.unpack_from("<HH", b)
                n = (len(b) - 6) // 6
                for j in range(n):
                    _, v = struct.unpack_from("<HI", b, 4 + j * 6)
                    put(r, c0 + j, _rk(v))
            elif rid == 0x0204:                             # LABEL (older writers)
                r, c, _ = struct.unpack_from("<HHH", b)
                put(r, c, _ustr(b, 6))
            elif rid == 0x0205:                             # BOOLERR
                r, c, _, v, is_err = struct.unpack_from("<HHHBB", b)
                if not is_err:
                    put(r, c, bool(v))
            elif rid == 0x0006:                             # FORMULA: cached result
                r, c, _ = struct.unpack_from("<HHH", b)
                res = b[6:14]
                if res[6:8] == b"\xff\xff":
                    if res[0] == 0:
                        pending = (r, c)
                    elif res[0] == 1:
                        put(r, c, bool(res[2]))
                else:
                    put(r, c, struct.unpack("<d", res)[0])
            elif rid == 0x0207 and pending:                 # STRING (result of the previous FORMULA)
                put(*pending, _ustr(b, 0))
                pending = None
        rows = []
        for r in sorted(cells):
            row = cells[r]
            rows.append((r + 1, [row.get(i) for i in range(max(row) + 1)]))
        out.append((name, rows))
    return out


def iter_xls(path: Path) -> tuple[int, Iterator[tuple[str, int, list[Any], int]]]:
    """Same contract as bigdata.iter_xlsx: (total bytes, generator of (sheet, row number, cells, bytes done))."""
    size = Path(path).stat().st_size or 1
    sheets = read_xls(path)
    total_rows = sum(len(r) for _, r in sheets) or 1

    def gen():
        done = 0
        for name, rows in sheets:
            for row_no, cells in rows:
                done += 1
                yield name, row_no, cells, int(size * done / total_rows)
    return size, gen()
