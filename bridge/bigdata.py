"""Large-file ingestion (M6a-1): chunked, resumable uploads + background streaming parse.

Why: a month of sales export can be ~60 MB. The old path (one base64 JSON body, parsed in memory)
would exhaust memory or time out. Here:

  1. Upload in chunks (default 5 MB) straight to disk; any chunk can be re-sent, so an interrupted
     upload resumes where it stopped.                      POST/GET/PUT/DELETE /bridge/uploads...
  2. On complete: SHA-256 of the whole file; an identical file already ingested is marked duplicate.
  3. A single background worker parses one file at a time in a thread:
       CSV  -> csv.reader over a buffered stream (delimiter sniffed: , ; tab |)
       XLSX -> zip member streamed through ElementTree.iterparse, rows cleared as they are read
     Memory stays flat regardless of file size.
  4. Rows are written in batches of 5,000 (INSERT OR IGNORE on (source, sheet, row)), each batch
     stores a checkpoint. Pause / resume / cancel are honoured between batches; after a bridge
     restart, unfinished jobs continue from their checkpoint.

Rows land in `source_rows` as JSON (raw, per sheet). Turning them into labelled shelves
(master data, daily sales aggregates) is M6a-2.
"""
from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterator

from .db import Store
from .ingest import normalize

log = logging.getLogger("bridge.bigdata")
Emit = Callable[[dict[str, Any]], Awaitable[None]]

CHUNK_SIZE = 5 * 1024 * 1024
MAX_CHUNK = 8 * 1024 * 1024
BATCH = 5000
SMALL_TABLE_ROWS = 2000          # up to this many rows, items are also attached to the source (old behaviour)
PROGRESS_EVERY = 1.0             # seconds between progress events
BIG_EXT = (".csv", ".tsv", ".txt", ".xlsx", ".xlsm", ".xls")

SCHEMA = """
CREATE TABLE IF NOT EXISTS uploads (id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ingest_jobs (id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS source_rows (
  source_id TEXT NOT NULL,
  sheet TEXT NOT NULL,
  row_no INTEGER NOT NULL,
  data TEXT NOT NULL,
  PRIMARY KEY (source_id, sheet, row_no)
);
"""

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


class UploadError(ValueError):
    pass


def is_big_table(filename: str) -> bool:
    return filename.lower().endswith(BIG_EXT)


# ----------------------------------------------------------------------------- readers
def _clean_header(cells: list[Any]) -> list[tuple[int, str]]:
    """(column index, name) for non-empty header cells only. Company sheets often start at column B and
    put two tables side by side with an empty column between them; empty-header columns are skipped."""
    out, seen = [], {}
    for i, c in enumerate(cells):
        if c in (None, "") or not str(c).strip():
            continue
        name = str(c).strip()
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 1
        out.append((i, name))
    return out


def _sniff(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in (",", ";", "\t", "|")}
        return max(counts, key=counts.get)


def iter_csv(path: Path) -> tuple[int, Iterator[tuple[str, int, dict[str, Any], int]]]:
    """Yields (sheet, row_no, row_dict, bytes_read). Returns (total_bytes, iterator)."""
    total = path.stat().st_size

    def gen():
        csv.field_size_limit(16 * 1024 * 1024)
        with open(path, "rb") as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline="")
            sample = text.read(65536)
            text.seek(0)
            reader = csv.reader(text, delimiter=_sniff(sample))
            for line_no, cells in enumerate(reader, start=1):
                if not any(str(c).strip() for c in cells):
                    continue
                yield "", line_no, [str(c).strip() for c in cells], raw.tell()
    return total, gen()


class _Counting(io.RawIOBase):
    def __init__(self, fh):
        self.fh, self.n = fh, 0

    def readable(self):
        return True

    def readinto(self, b):
        data = self.fh.read(len(b))
        n = len(data)
        b[:n] = data
        self.n += n
        return n


def _xlsx_sheets(z: zipfile.ZipFile) -> list[tuple[str, str]]:
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels")) if "xl/_rels/workbook.xml.rels" in z.namelist() else None
    rmap = {r.get("Id"): r.get("Target") for r in rels} if rels is not None else {}
    out = []
    sheets_el = wb.find(_NS + "sheets")
    for i, sh in enumerate(list(sheets_el) if sheets_el is not None else []):
        target = rmap.get(sh.get(_REL), f"worksheets/sheet{i + 1}.xml").lstrip("/")
        target = target if target.startswith("xl/") else "xl/" + target
        if target in z.namelist():
            out.append((sh.get("name") or f"Sheet{i + 1}", target))
    if not out:  # minimal files without workbook rels
        out = [(Path(n).stem, n) for n in sorted(z.namelist()) if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
    return out


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref or "A").group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def iter_xlsx(path: Path) -> tuple[int, Iterator[tuple[str, int, dict[str, Any], int]]]:
    z = zipfile.ZipFile(path)
    names = z.namelist()
    if "xl/workbook.xml" in names:
        sheets = _xlsx_sheets(z)
    else:
        sheets = [(Path(n).stem, n) for n in sorted(names) if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
    total = sum(z.getinfo(t).file_size for _, t in sheets) or 1

    def shared_strings() -> list[str]:
        out: list[str] = []
        if "xl/sharedStrings.xml" not in names:
            return out
        with z.open("xl/sharedStrings.xml") as fh:
            for _, el in ET.iterparse(fh, events=("end",)):
                if el.tag == _NS + "si":
                    out.append("".join(t.text or "" for t in el.iter(_NS + "t")))
                    el.clear()
        return out

    def gen():
        shared = shared_strings()
        done_before = 0
        try:
            for name, target in sheets:
                with z.open(target) as fh:
                    counter = _Counting(fh)
                    seq = 0
                    sheet_data = None
                    for event, el in ET.iterparse(io.BufferedReader(counter), events=("start", "end")):
                        if event == "start":
                            if el.tag == _NS + "sheetData":
                                sheet_data = el
                            continue
                        if el.tag != _NS + "row":
                            continue
                        seq += 1
                        try:
                            real_row = int(el.get("r") or seq)
                        except ValueError:
                            real_row = seq
                        cells: dict[int, Any] = {}
                        for c in el.findall(_NS + "c"):
                            t, v = c.get("t"), c.find(_NS + "v")
                            if t == "s" and v is not None:
                                val: Any = shared[int(v.text)]
                            elif t == "inlineStr":
                                val = "".join(x.text or "" for x in c.iter(_NS + "t"))
                            elif v is not None and v.text is not None:
                                if t in ("str", "e"):
                                    val = v.text
                                else:
                                    try:
                                        f = float(v.text)
                                        val = int(f) if f.is_integer() else f
                                    except ValueError:
                                        val = v.text
                            else:
                                continue
                            if isinstance(val, str):
                                val = val.strip()
                            cells[_col(c.get("r", ""))] = val
                        if sheet_data is not None:
                            sheet_data.clear()  # drop parsed rows: constant memory
                        if not cells or all(v in ("", None) for v in cells.values()):
                            continue
                        width = max(cells) + 1
                        yield name, real_row, [cells.get(i) for i in range(width)], done_before + counter.n
                done_before += z.getinfo(target).file_size
        finally:
            z.close()
    return total, gen()


def reader_for(path: Path):
    if path.suffix.lower() == ".xlsx":
        return iter_xlsx(path)
    if path.suffix.lower() == ".xls":                  # legacy Excel 97–2003 (e.g. POS product master export)
        from .xlsread import iter_xls
        return iter_xls(path)
    return iter_csv(path)


# ----------------------------------------------------------------------------- service
class BigData:
    def __init__(self, store: Store, emit: Emit, upload_dir: Path, max_bytes: int = 1024 ** 3):
        self.store = store
        self.librarian: Any = None   # model-assisted filing of sheets the rules do not recognise
        self.emit = emit
        self.dir = upload_dir
        self.tmp = upload_dir / "tmp"
        self.max_bytes = max_bytes
        self.triggers: Any = None
        self.pipeline: Any = None   # Data agent shows parse/shelve work in the office
        self.shelver: Any = None
        with store._lock, store._conn:
            store._conn.executescript(SCHEMA)
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._controls: dict[str, str] = {}   # job_id -> "pause" | "cancel"
        self._task: asyncio.Task | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._last_emit: dict[str, float] = {}
        self._running: asyncio.Future | None = None
        self._after: asyncio.Task | None = None   # post-parse work (readiness → analyst → programs) of the current job

    # --- tiny KV helpers on our own tables -------------------------------------------
    def _get(self, table: str, key: str) -> dict[str, Any] | None:
        with self.store._lock:
            row = self.store._conn.execute(f"SELECT data FROM {table} WHERE id=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def _put(self, table: str, key: str, data: dict[str, Any]) -> None:
        with self.store._lock, self.store._conn:
            self.store._conn.execute(f"INSERT INTO {table}(id, data) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                                     (key, json.dumps(data, ensure_ascii=False)))

    def _all(self, table: str) -> list[dict[str, Any]]:
        with self.store._lock:
            rows = self.store._conn.execute(f"SELECT data FROM {table}").fetchall()
        return [json.loads(r[0]) for r in rows]

    def row_count(self, source_id: str, sheet: str | None = None) -> int:
        """Data rows (below the detected header) — from the per-sheet summary kept on the source."""
        src = self.store.get_source(source_id) or {}
        sheets = src.get("sheets") or []
        if sheet is not None:
            sheets = [sh for sh in sheets if sh.get("key", sh.get("name")) == sheet]
        return sum(int(sh.get("rows") or 0) for sh in sheets)

    def raw_rows(self, source_id: str, sheet: str, limit: int = 10_000) -> list[tuple[int, list[Any]]]:
        """Positional cells of a sheet (header and form rows included) — for form-style sheets."""
        with self.store._lock:
            got = self.store._conn.execute(
                "SELECT row_no, data FROM source_rows WHERE source_id=? AND sheet=? ORDER BY row_no LIMIT ?",
                (source_id, sheet, limit)).fetchall()
        return [(r, json.loads(d)) for r, d in got]

    def iter_data_rows(self, source_id: str, sheet: str, batch: int = 5000) -> Iterator[dict[str, Any]]:
        """Stream data rows as dicts on a separate read connection (WAL: does not block writers)."""
        src = self.store.get_source(source_id) or {}
        info = next((sh for sh in src.get("sheets") or [] if sh.get("key", sh.get("name")) == sheet), None)
        if not info or info.get("headerRow") is None:
            return
        idx, names, last = info["colIdx"], info["columns"], int(info["headerRow"])
        conn = sqlite3.connect(self.store.path, check_same_thread=False)
        try:
            while True:
                got = conn.execute("SELECT row_no, data FROM source_rows WHERE source_id=? AND sheet=? AND row_no>? "
                                   "ORDER BY row_no LIMIT ?", (source_id, sheet, last, batch)).fetchall()
                if not got:
                    break
                for row_no, raw in got:
                    vals = json.loads(raw)
                    yield {n: (vals[i] if i < len(vals) else None) for i, n in zip(idx, names)}
                last = got[-1][0]
        finally:
            conn.close()

    def rows(self, source_id: str, sheet: str | None = None, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        src = self.store.get_source(source_id) or {}
        infos = [sh for sh in src.get("sheets") or [] if sheet is None or sh.get("key", sh.get("name")) == sheet]
        out: list[dict[str, Any]] = []
        for info in infos:
            if info.get("headerRow") is None:
                continue
            key = info.get("key", info.get("name"))
            with self.store._lock:
                got = self.store._conn.execute(
                    "SELECT data FROM source_rows WHERE source_id=? AND sheet=? AND row_no>? ORDER BY row_no LIMIT ? OFFSET ?",
                    (source_id, key, int(info["headerRow"]), limit - len(out), offset)).fetchall()
            for (raw,) in got:
                vals = json.loads(raw)
                out.append({n: (vals[i] if i < len(vals) else None) for i, n in zip(info["colIdx"], info["columns"])})
            offset = 0
            if len(out) >= limit:
                break
        return out

    # --- uploads ---------------------------------------------------------------------
    def create_upload(self, filename: str, size: int, mime: str, by: str) -> dict[str, Any]:
        filename = Path(filename or "berkas").name[:160]
        if not is_big_table(filename):
            raise UploadError("upload bertahap untuk .csv, .tsv, .txt, .xlsx, .xls — dokumen/gambar pakai upload biasa")
        if size <= 0:
            raise UploadError("ukuran berkas tidak valid")
        if size > self.max_bytes:
            raise UploadError(f"berkas {size / 1024 ** 2:.0f} MB melebihi batas {self.max_bytes / 1024 ** 2:.0f} MB")
        uid = f"UP-{uuid.uuid4().hex[:10].upper()}"
        total = (size + CHUNK_SIZE - 1) // CHUNK_SIZE
        self.tmp.mkdir(parents=True, exist_ok=True)
        with open(self.tmp / f"{uid}.part", "wb") as fh:
            fh.truncate(size)
        up = {"id": uid, "filename": filename, "mime": mime, "size": size, "chunkSize": CHUNK_SIZE,
              "totalChunks": total, "received": [], "status": "uploading", "by": by, "createdAt": time.time()}
        self._put("uploads", uid, up)
        return up

    def get_upload(self, uid: str) -> dict[str, Any]:
        up = self._get("uploads", uid)
        if not up:
            raise KeyError(uid)
        return up

    def put_chunk(self, uid: str, n: int, data: bytes, sha256: str | None = None) -> dict[str, Any]:
        up = self.get_upload(uid)
        if up["status"] != "uploading":
            raise UploadError(f"upload {uid} berstatus {up['status']}")
        if not 0 <= n < up["totalChunks"]:
            raise UploadError(f"nomor potongan {n} di luar 0..{up['totalChunks'] - 1}")
        expected = min(up["chunkSize"], up["size"] - n * up["chunkSize"])
        if len(data) != expected:
            raise UploadError(f"potongan {n}: {len(data)} byte, seharusnya {expected}")
        if sha256 and hashlib.sha256(data).hexdigest() != sha256.lower():
            raise UploadError(f"checksum potongan {n} tidak cocok — kirim ulang")
        with open(self.tmp / f"{uid}.part", "r+b") as fh:
            fh.seek(n * up["chunkSize"])
            fh.write(data)
        if n not in up["received"]:
            up["received"].append(n)
            up["received"].sort()
        self._put("uploads", uid, up)
        return {"id": uid, "received": len(up["received"]), "totalChunks": up["totalChunks"]}

    def cancel_upload(self, uid: str) -> None:
        up = self.get_upload(uid)
        up["status"] = "cancelled"
        self._put("uploads", uid, up)
        (self.tmp / f"{uid}.part").unlink(missing_ok=True)

    async def complete_upload(self, uid: str) -> dict[str, Any]:
        up = self.get_upload(uid)
        if up["status"] != "uploading":
            raise UploadError(f"upload {uid} berstatus {up['status']}")
        missing = sorted(set(range(up["totalChunks"])) - set(up["received"]))
        if missing:
            raise UploadError(f"{len(missing)} potongan belum diterima (mis. {missing[:5]})")
        part = self.tmp / f"{uid}.part"
        digest = await asyncio.to_thread(_sha256_file, part)
        sid = f"SRC-{uuid.uuid4().hex[:6].upper()}"
        final = (self.dir / f"{sid}{Path(up['filename']).suffix.lower()}").resolve()
        self.dir.mkdir(parents=True, exist_ok=True)
        os.replace(part, final)
        up["status"] = "complete"
        self._put("uploads", uid, up)

        dup = next((s for s in self.store.list_sources()
                    if s.get("sha256") == digest and s.get("status") in ("parsed", "committed", "parsing", "queued")), None)
        src: dict[str, Any] = {
            "id": sid, "type": "file", "kind": "table", "name": up["filename"], "mime": up["mime"],
            "uploadedBy": up["by"], "createdAt": time.time(), "lastSync": time.time(), "bytes": up["size"],
            "sha256": digest, "path": str(final), "big": True,
            "progress": {"bytesDone": 0, "bytesTotal": up["size"], "rowsDone": 0, "rowsBad": 0, "rate": 0, "etaSec": None},
        }
        if dup:
            src.update(status="duplicate", duplicateOf=dup["id"],
                       note=f"Berkas identik sudah pernah diproses ({dup['name']}) — tidak diproses ulang.")
            final.unlink(missing_ok=True)
            self.store.save_source(src)
            await self.emit({"type": "source.upsert", "source": _public(src)})
            await self.emit({"type": "log", "tone": "warn", "text": f"upload  {up['filename']} duplikat dari {dup['id']}"})
            return _public(src)
        src["status"] = "queued"
        self.store.save_source(src)
        job = {"id": sid, "sourceId": sid, "status": "queued", "checkpoint": 0, "createdAt": time.time()}
        self._put("ingest_jobs", sid, job)
        await self.emit({"type": "source.upsert", "source": _public(src)})
        await self.emit({"type": "log", "tone": "info",
                         "text": f"upload  {up['filename']} selesai ({up['size'] / 1024 ** 2:.1f} MB) → antre parsing"})
        self._queue.put_nowait(sid)
        return _public(src)

    # --- job control -----------------------------------------------------------------
    async def control(self, sid: str, action: str) -> dict[str, Any]:
        job = self._get("ingest_jobs", sid)
        src = self.store.get_source(sid)
        if not job or not src:
            raise KeyError(sid)
        if action in ("pause", "cancel"):
            if job["status"] in ("done", "cancelled", "error"):
                raise UploadError(f"proses sudah {job['status']}")
            if job["status"] == "running":
                self._controls[sid] = action      # worker stops at the next batch boundary
            else:
                await self._finish_control(job, src, action)
        elif action == "resume":
            if job["status"] not in ("paused", "error"):
                raise UploadError(f"tidak bisa dilanjutkan dari status {job['status']}")
            job["status"] = "queued"
            self._put("ingest_jobs", sid, job)
            src["status"] = "queued"
            self.store.save_source(src)
            await self.emit({"type": "source.upsert", "source": _public(src)})
            self._queue.put_nowait(sid)
        else:
            raise UploadError("aksi harus pause | resume | cancel")
        return _public(self.store.get_source(sid))

    async def _finish_control(self, job: dict[str, Any], src: dict[str, Any], action: str) -> None:
        if action == "pause":
            job["status"], src["status"] = "paused", "paused"
        else:
            job["status"], src["status"] = "cancelled", "cancelled"
            src["sheets"], job["checkpoint"] = [], 0
            with self.store._lock, self.store._conn:
                self.store._conn.execute("DELETE FROM source_rows WHERE source_id=?", (src["id"],))
        self._put("ingest_jobs", src["id"], job)
        self.store.save_source(src)
        await self.emit({"type": "source.upsert", "source": _public(src)})
        await self.emit({"type": "log", "tone": "warn", "text": f"parsing  {src['name']} → {src['status']}"})

    # --- worker ----------------------------------------------------------------------
    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        for job in self._all("ingest_jobs"):
            if job["status"] in ("queued", "running"):
                self._queue.put_nowait(job["id"])   # resume after restart from checkpoint
        self._task = asyncio.create_task(self._worker(), name="ingest-worker")

    async def stop(self) -> None:
        for sid in [j["id"] for j in self._all("ingest_jobs") if j["status"] == "running"]:
            self._controls[sid] = "pause-shutdown"
        if self._running and not self._running.done():
            # let the thread finish its current batch and write a checkpoint before the db closes
            await asyncio.wait({self._running}, timeout=20)
        if self._after and not self._after.done():
            # readiness/analyst/programs run SQLite in worker threads: let them finish before the db closes
            await asyncio.wait({self._after}, timeout=30)
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _worker(self) -> None:
        while True:
            sid = await self._queue.get()
            job = self._get("ingest_jobs", sid)
            if not job or job["status"] not in ("queued", "running"):
                continue
            await self._agent("working", "parse_file")        # the Data agent is seen working in the office
            try:
                self._running = asyncio.ensure_future(asyncio.to_thread(self.run_job, sid))
                await self._running
            except Exception as exc:  # noqa: BLE001
                await self._agent("idle", None)
                log.exception("ingest %s failed", sid)
                job = self._get("ingest_jobs", sid) or {"id": sid}
                job.update(status="error", error=str(exc)[:300])
                self._put("ingest_jobs", sid, job)
                src = self.store.get_source(sid)
                if src:
                    src.update(status="error", lastError=str(exc)[:300])
                    self.store.save_source(src)
                    await self.emit({"type": "source.upsert", "source": _public(src)})
                    await self.emit({"type": "run.error", "message": f"parsing {src['name']}: {exc}"})
                continue
            await self._agent("idle", None)
            self._after = asyncio.ensure_future(self._after_job(sid))
            try:
                await asyncio.shield(self._after)     # shutdown waits for it instead of cutting it mid-thread
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 — the worker must survive anything, or every later upload waits forever
                log.exception("after-ingest %s failed", sid)

    async def _after_job(self, sid: str) -> None:
        src = self.store.get_source(sid)
        if src and src.get("status") == "parsed" and self.librarian and self.shelver:
            # sheets the rules did not recognise: the Data agent asks the model (pustakawan) and files them again
            try:
                if await self.librarian.review(sid):
                    await asyncio.to_thread(self.shelver.shelve, sid)
                    src = self.store.get_source(sid)
            except Exception:  # noqa: BLE001 — filing help must never break an upload
                log.exception("librarian %s failed", sid)
        if src and src.get("status") == "parsed":
            await self.emit({"type": "source.upsert", "source": _public(src)})
            acc = src.get("schemaAccuracy")
            # big tables have no schema score (they go to the shelves, not to Stage 1)
            await self.emit({"type": "log", "tone": "ok",
                             "text": f"parse_file  {src['name']} · {src.get('rows') or 0:,} baris · "
                                     f"{len(src.get('sheets') or [])} sheet" + (f" · skema {acc:g}%" if acc is not None else "")})
            if self.triggers:
                await self.triggers.on_data_changed(src)
        elif src and src.get("status") in ("paused", "cancelled"):
            await self.emit({"type": "source.upsert", "source": _public(src)})

    async def _agent(self, state: str, tool: str | None) -> None:
        if self.pipeline:
            try:
                await self.pipeline._agent("data", state, None, tool)
            except Exception:  # noqa: BLE001 — cosmetic, never break ingest
                log.debug("agent state", exc_info=True)

    def _agent_threadsafe(self, state: str, tool: str | None) -> None:
        if self.pipeline and self._loop:
            try:
                # wait until applied, so a later "idle" from the worker can never arrive before it
                asyncio.run_coroutine_threadsafe(self._agent(state, tool), self._loop).result(timeout=5)
            except Exception:  # noqa: BLE001 — cosmetic
                pass

    def _emit_threadsafe(self, ev: dict[str, Any]) -> None:
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.emit(ev), self._loop)

    def run_job(self, sid: str) -> None:
        """Runs in a worker thread. Streams the file, writes batches, honours pause/cancel."""
        job = self._get("ingest_jobs", sid)
        src = self.store.get_source(sid)
        path = Path(src["path"])
        start_from = int(job.get("checkpoint") or 0)
        job["status"] = "running"
        self._put("ingest_jobs", sid, job)
        src["status"] = "parsing"
        self.store.save_source(src)
        self._emit_threadsafe({"type": "source.upsert", "source": _public(src)})

        total_bytes, it = reader_for(path)
        prog = dict(src.get("progress") or {})
        prog.update(bytesTotal=total_bytes)
        # Rebuilt from the start of the file on every run (rows before the checkpoint are re-read but not re-inserted),
        # so a resumed job never double-counts.
        sheets: dict[str, dict[str, Any]] = {}
        batch: list[tuple[str, str, int, str]] = []
        n = 0
        t0, rows_at_t0 = time.time(), start_from
        pos = 0

        def flush(final: bool = False) -> str | None:
            nonlocal batch
            if batch:
                with self.store._lock, self.store._conn:
                    self.store._conn.executemany(
                        "INSERT OR IGNORE INTO source_rows(source_id, sheet, row_no, data) VALUES(?,?,?,?)", batch)
                batch = []
            elapsed = max(time.time() - t0, 1e-6)
            rate = (n - rows_at_t0) / elapsed
            frac = pos / total_bytes if total_bytes else 1
            eta = (elapsed / frac - elapsed) if 0 < frac < 1 else 0
            data_rows = sum(int(sh["rows"]) for sh in sheets.values())
            prog.update(bytesDone=min(pos, total_bytes), rowsDone=data_rows, rate=round(rate), etaSec=round(eta))
            job["checkpoint"] = n
            self._put("ingest_jobs", sid, job)
            src["progress"], src["sheets"] = prog, list(sheets.values())
            self.store.save_source(src)
            now = time.time()
            if final or now - self._last_emit.get(sid, 0) >= PROGRESS_EVERY:
                self._last_emit[sid] = now
                self._emit_threadsafe({"type": "source.progress", "sourceId": sid, "status": src["status"], "progress": prog})
            return self._controls.pop(sid, None)

        for sheet, row_no, cells, pos in it:
            n += 1
            info = sheets.setdefault(sheet, {"key": sheet, "name": sheet or "data", "rows": 0, "headerRow": None,
                                             "columns": [], "colIdx": [], "preview": [], "rawHead": []})
            if len(info["rawHead"]) < 12:                    # first rows positionally, for the sheet classifier
                info["rawHead"].append(cells)
            if info["headerRow"] is None:
                if sum(1 for c in cells if c not in (None, "")) >= 2:
                    hdr = _clean_header(cells)
                    info.update(headerRow=row_no, columns=[h for _, h in hdr], colIdx=[i for i, _ in hdr])
            elif row_no > info["headerRow"]:
                info["rows"] += 1
                if len(info["preview"]) < 5:
                    info["preview"].append({h: (cells[i] if i < len(cells) else None)
                                            for i, h in zip(info["colIdx"], info["columns"])})
            if n <= start_from:
                continue
            # positional values only (header kept once per sheet on the source) — compact, and form sheets keep their layout
            batch.append((sid, sheet, row_no, json.dumps(cells, ensure_ascii=False, default=str, separators=(",", ":"))))
            if len(batch) >= BATCH:
                ctl = flush()
                if ctl:
                    self._stop(sid, job, src, ctl)
                    return
        pos = total_bytes
        ctl = flush(final=True)
        if ctl:
            self._stop(sid, job, src, ctl)
            return
        self._summarize(sid, job, src, sheets, n)

    def _stop(self, sid: str, job: dict[str, Any], src: dict[str, Any], ctl: str) -> None:
        if ctl == "cancel":
            job["status"], src["status"] = "cancelled", "cancelled"
            src["sheets"], job["checkpoint"] = [], 0
            with self.store._lock, self.store._conn:
                self.store._conn.execute("DELETE FROM source_rows WHERE source_id=?", (sid,))
        elif ctl == "pause-shutdown":
            job["status"], src["status"] = "queued", "queued"     # resumes automatically on next start
        else:
            job["status"], src["status"] = "paused", "paused"
        self._put("ingest_jobs", sid, job)
        self.store.save_source(src)
        self._emit_threadsafe({"type": "source.upsert", "source": _public(src)})

    def _summarize(self, sid: str, job: dict[str, Any], src: dict[str, Any], sheets: dict[str, Any], n: int) -> None:
        main = max(sheets.values(), key=lambda s: s["rows"]) if sheets else None
        src["sheets"] = list(sheets.values())
        self.store.save_source(src)
        stored = sum(int(sh["rows"]) for sh in sheets.values())
        src.update(status="parsed", rows=stored, lastSync=time.time())
        src["progress"] = {**(src.get("progress") or {}), "rowsDone": stored, "bytesDone": src["progress"].get("bytesTotal")}
        if main:
            cols = main["columns"]
            src.update(columns=cols, preview=main["preview"])
            if main["rows"] <= SMALL_TABLE_ROWS:
                # Small tables keep the old behaviour: item mapping + items on the source.
                norm = normalize(self.rows(sid, sheet=main.get("key", ""), limit=SMALL_TABLE_ROWS), cols)
                src.update(mapping=norm["mapping"], missing=norm["missing"], schemaAccuracy=norm["schemaAccuracy"],
                           items=norm["items"])
            else:
                # Big tables (sales exports etc.): the stock/HPP item mapping is not meaningful here — a sales "Qty"
                # is not stock. Rows stay in source_rows until M6a-2 sorts them onto labelled shelves.
                src.update(items=[], mapping=None, missing=None, schemaAccuracy=None)
                src["note"] = (f"{stored:,} baris tersimpan di arsip dan dirapikan ke rak (ringkasan harian, master) "
                               "— tidak dikirim langsung ke Tahap 1.")
        self.store.save_source(src)
        if self.shelver:
            # M6a-2: recognise each sheet and file it onto labelled shelves (never fails the parse itself)
            self._agent_threadsafe("working", "shelve_archive")   # "menyusun rak"
            try:
                self.shelver.shelve(sid)
            except Exception as exc:  # noqa: BLE001
                log.exception("shelving %s failed", sid)
                src = self.store.get_source(sid) or src
                src["warnings"] = [f"Merapikan ke rak gagal: {exc}"]
                self.store.save_source(src)
        job["status"] = "done"
        job["finishedAt"] = time.time()
        self._put("ingest_jobs", sid, job)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _public(src: dict[str, Any]) -> dict[str, Any]:
    from .sources import public_source
    return public_source(src)


__all__ = ["BigData", "UploadError", "is_big_table", "iter_csv", "iter_xlsx", "CHUNK_SIZE", "threading"]
