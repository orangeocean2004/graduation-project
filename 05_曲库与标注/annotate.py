"""本地音乐标注工作台。python annotate.py --open"""
import argparse
import csv
import io
import json
import re
import sqlite3
import threading
import webbrowser
import xml.etree.ElementTree as ET
import zipfile
from contextlib import closing
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parent
DB = ROOT / "曲库.sqlite3"
BOOKS = [ROOT / "华语曲库/华语歌曲评分表.xlsx", ROOT / "全曲库分类与纯音乐候选.xlsx"]
SCENES = ["学习", "运动", "睡前放松", "通勤"]
OPTIONS = {
    **{s: ["0", "1", "2", "未知"] for s in SCENES},
    "熟悉程度": ["熟悉", "重听确认", "不熟悉"],
    "演唱语言": ["普通话", "粤语", "闽南语", "英语", "其他", "多语", "纯音乐", "未知"],
    "人声": ["有", "无", "未知"],
    "唤醒度": ["低", "中", "高", "未知"],
}
FIELDS = [*OPTIONS, "备注"]
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.mount("/assets", StaticFiles(directory=ROOT / "label_ui"), name="assets")


def connect():
    db = sqlite3.connect(DB.as_uri() + "?mode=rw", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init():
    with closing(connect()) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS label_log (
          rev INTEGER PRIMARY KEY, listener TEXT NOT NULL, track_id TEXT NOT NULL REFERENCES tracks,
          payload TEXT NOT NULL, origin TEXT NOT NULL,
          created TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));
        CREATE INDEX IF NOT EXISTS label_lookup ON label_log(listener,track_id,rev);
        CREATE TABLE IF NOT EXISTS label_current (
          listener TEXT NOT NULL, track_id TEXT NOT NULL REFERENCES tracks,
          rev INTEGER NOT NULL REFERENCES label_log, status TEXT NOT NULL,
          PRIMARY KEY(listener,track_id));
        CREATE INDEX IF NOT EXISTS label_track ON label_current(track_id);
        """)
        # 首次写入前保留原数据库的评分与人声记录，供旧数据迁移时核对。
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='pre_label_verification'").fetchone():
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE pre_label_verification AS SELECT * FROM verification")
                db.execute("CREATE TABLE pre_label_ratings AS SELECT * FROM ratings")


def check_listener(name):
    if not isinstance(name, str) or not name.strip() or len(name) > 32 or name.strip() != name:
        raise HTTPException(422, "请输入 1 到 32 个字符的评分者名称")
    return name


def sanitize(data):
    if not isinstance(data, dict) or set(data) - set(FIELDS):
        raise HTTPException(422, "标注字段不匹配")
    result = {}
    for k, v in data.items():
        if v is None or v == "":
            continue
        if not isinstance(v, str) or len(v) > 1000 or (k in OPTIONS and v not in OPTIONS[k]):
            raise HTTPException(422, f"请检查「{k}」的取值")
        result[k] = v
    if result.get("演唱语言") == "纯音乐" and result.get("人声") == "有":
        raise HTTPException(422, "人声与纯音乐标记冲突，请核对该版本")
    return result


def state(data):
    if not data:
        return "empty"
    if all(k in data for k in SCENES):
        return "done"
    if data.get("熟悉程度") == "不熟悉" and not any(k in data for k in SCENES):
        return "skip"
    return "partial"


def current(db, name, tid):
    row = db.execute("""SELECT c.rev,payload FROM label_current c JOIN label_log USING(rev)
                        WHERE c.listener=? AND c.track_id=?""", (name, tid)).fetchone()
    return (row[0], json.loads(row[1])) if row else (0, {})


def record(db, name, tid, data, rev, origin):
    old_rev, prev = current(db, name, tid)
    if old_rev != rev:
        raise HTTPException(409, "该曲在其他页面已更改，请刷新后核对")
    if prev == data:
        return old_rev
    if not old_rev and db.execute("SELECT 1 FROM pre_label_ratings WHERE listener=? AND track_id=?",
                                  (name, tid)).fetchone():
        raise HTTPException(409, "该评分者已有旧版记录，请改用新名称以保留原记录")
    new_rev = db.execute("INSERT INTO label_log(listener,track_id,payload,origin) VALUES(?,?,?,?)",
                         (name, tid, json.dumps(data, ensure_ascii=False), origin)).lastrowid
    db.execute("INSERT OR REPLACE INTO label_current VALUES(?,?,?,?)", (name, tid, new_rev, state(data)))
    db.execute("DELETE FROM ratings WHERE listener=? AND track_id=?", (name, tid))
    for scene in SCENES:
        if scene in data:
            score = None if data[scene] == "未知" else int(data[scene])
            db.execute("INSERT INTO ratings(track_id,listener,scene,score,note) VALUES(?,?,?,?,?)",
                       (tid, name, scene, score, data.get("备注")))
    # 只汇总明确核实的值，出现相互矛盾的答案时回退为未知。
    all_labels = [json.loads(r[0]) for r in db.execute("""SELECT payload FROM label_current c
                  JOIN label_log USING(rev) WHERE c.track_id=?""", (tid,))]
    baseline = db.execute("SELECT language,vocal FROM pre_label_verification WHERE track_id=?", (tid,)).fetchone()
    if baseline:
        all_labels.append(dict(zip(["演唱语言", "人声"], baseline)))
    def consensus(k):
        values = {d[k] for d in all_labels if d.get(k) and d[k] != "未知"}
        return next(iter(values)) if len(values) == 1 else "未知"
    if any(d.get("人声") or d.get("演唱语言") for d in all_labels):
        db.execute("INSERT OR REPLACE INTO verification(track_id,language,vocal) VALUES(?,?,?)",
                   (tid, consensus("演唱语言"), consensus("人声")))
    else:
        db.execute("DELETE FROM verification WHERE track_id=?", (tid,))
    return new_rev


def summary(db, name):
    totals = dict(db.execute("SELECT status,count(*) FROM label_current WHERE listener=? GROUP BY status", (name,)))
    counts = {s: [0, 0, 0, 0] for s in SCENES}
    for scene, score, n in db.execute("""SELECT scene,score,count(*) FROM ratings
                        WHERE listener=? GROUP BY scene,score""", (name,)):
        counts[scene][3 if score is None else score] = n
    return {"totals": totals, "counts": counts}


@app.get("/")
def home():
    return FileResponse(ROOT / "label_ui/index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/config")
def config():
    with closing(connect()) as db:
        return {"genres": [v[0] for v in db.execute("SELECT DISTINCT genre FROM source_rows ORDER BY genre")],
                "listeners": [v[0] for v in db.execute("SELECT DISTINCT listener FROM label_current")],
                "options": OPTIONS, "scenes": SCENES}


@app.get("/api/tracks")
def tracks(listener: str, q: str = "", pool: str = "chinese", genre: str = "",
           status: str = "", page: int = Query(0, ge=0)):
    check_listener(listener)
    cond = ["t.track_name<>''", "t.artists<>''"]
    args = [listener]
    if pool == "chinese":
        cond.append("t.track_id IN (SELECT track_id FROM source_rows WHERE genre IN ('mandopop','cantopop'))")
    elif pool == "instrumental":
        cond.append("t.instrumentalness>=0.9")
    if genre:
        cond.append("t.track_id IN (SELECT track_id FROM source_rows WHERE genre=?)")
        args.append(genre)
    if q.strip():
        cond.append("""instr(lower(t.track_name||' '||t.artists||' '||coalesce(t.title_search,'')||
                     ' '||coalesce(t.artist_search,'')||' '||t.track_id),lower(?))>0""")
        args.append(q.strip())
    if status:
        cond.append("coalesce(c.status,'empty')=?")
        args.append(status)
    base = """ FROM tracks t LEFT JOIN label_current c ON t.track_id=c.track_id AND c.listener=?
              WHERE """ + " AND ".join(cond)
    with closing(connect()) as db:
        size = 40
        n = db.execute("SELECT count(*)" + base, args).fetchone()[0]
        page = min(page, max(0, (n-1)//size))
        # 仅用流行度排浏览顺序，不给候选预填评分。
        query = """SELECT t.track_id,t.track_name,t.artists,t.album_name,t.duration_ms,
            t.title_search,t.artist_search,c.rev,c.status,
            (SELECT payload FROM label_log l WHERE l.rev=c.rev) AS payload,
            (SELECT max(popularity) FROM source_rows s WHERE s.track_id=t.track_id) AS pop""" + base
        query += " ORDER BY pop DESC,t.track_id LIMIT ? OFFSET ?"
        items = [dict(row) for row in db.execute(query, [*args, size, page*size])]
        for item in items:
            item["data"] = json.loads(item.pop("payload") or "{}")
            item["rev"] = item["rev"] or 0
        return dict(items=items, total=n, page=page, size=size, **summary(db, listener))


def write_check(request):
    if request.headers.get("X-Local-Label") != "1":
        raise HTTPException(403, "请使用本地工作台操作")


@app.post("/api/save")
def save(request: Request, body: dict):
    write_check(request)
    name, tid = check_listener(body.get("listener")), body.get("track_id")
    data = sanitize(body.get("data"))
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not isinstance(tid, str) or not db.execute("SELECT 1 FROM tracks WHERE track_id=?", (tid,)).fetchone():
            raise HTTPException(404, "曲目不存在")
        rev = record(db, name, tid, data, body.get("rev"), "网页")
        return dict(rev=rev, status=state(data), **summary(db, name))


@app.get("/api/export")
def export(listener: str, fmt: str = "json"):
    check_listener(listener)
    with closing(connect()) as db:
        rows = [dict(track_id=tid, listener=listener, track_name=title, artists=artist,
                     updated_utc=ts, **json.loads(payload)) for tid, title, artist, ts, payload in db.execute("""
            SELECT t.track_id,t.track_name,t.artists,l.created,l.payload FROM label_current c
            JOIN label_log l ON c.rev=l.rev JOIN tracks t ON c.track_id=t.track_id
            WHERE c.listener=? AND c.status<>'empty' ORDER BY c.rev""", (listener,))]
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=["track_id", "listener", "track_name", "artists", "updated_utc", *FIELDS])
        w.writeheader()
        for row in rows:
            w.writerow({k: "'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v for k,v in row.items()})
        payload, mime = "\ufeff" + buf.getvalue(), "text/csv"
    else:
        payload, mime, fmt = json.dumps(rows, ensure_ascii=False, indent=2), "application/json", "json"
    return Response(payload, media_type=mime, headers={"Content-Disposition": f'attachment; filename="ratings.{fmt}"'})


def read_sheet(path):
    # 两份项目工作簿的第一张表，第 3 行为列名。按列名读取，允许排序及稀疏单元格。
    with zipfile.ZipFile(path) as book:
        strings = []
        if "xl/sharedStrings.xml" in book.namelist():
            strings = ["".join(s.itertext()) for s in ET.fromstring(book.read("xl/sharedStrings.xml"))]
        header = {}
        for _, row in ET.iterparse(io.BytesIO(book.read("xl/worksheets/sheet1.xml"))):
            if not row.tag.endswith("}row"):
                continue
            num = int(row.get("r"))
            cells = {}
            for cell in row.findall("{*}c"):
                col = re.sub(r"\d+", "", cell.get("r"))
                value = cell.findtext("{*}v") or ""
                if cell.get("t") == "s":
                    value = strings[int(value)]
                if cell.get("t") == "inlineStr":
                    value = "".join(cell.itertext())
                cells[col] = value.strip()
            row.clear()
            if num == 3:
                header = {k: "人声" if v == "人声核实" else v for k, v in cells.items()}
                if not set(["track_id", *SCENES, "人声"]).issubset(header.values()):
                    raise ValueError("表头不匹配")
            elif num > 3:
                values = {header.get(k): v for k, v in cells.items() if v}
                fields = {k: values[k] for k in FIELDS if k in values}
                if fields:
                    yield num, values.get("track_id"), fields
        if not header:
            raise ValueError("缺少表头")


@app.post("/api/import")
def load_excel(request: Request, body: dict):
    write_check(request)
    name = check_listener(body.get("listener"))
    idx = body.get("book")
    if idx not in (0, 1):
        raise HTTPException(422, "请选择项目内的评分表")
    try:
        filled = list(read_sheet(BOOKS[idx]))
    except (OSError, zipfile.BadZipFile, ET.ParseError, ValueError, KeyError, IndexError) as ex:
        raise HTTPException(422, "请检查原评分表是否存在、可读取且表头未变") from ex
    added, conflicts = 0, []
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for row, tid, fields in filled:
            if not db.execute("SELECT 1 FROM tracks WHERE track_id=?", (tid,)).fetchone():
                raise HTTPException(422, f"第 {row} 行 ID 无效，本次未导入")
            rev, old = current(db, name, tid)
            if rev and (not old or any(k in old and old[k] != v for k, v in fields.items())):
                conflicts.append(row)
                continue
            try:
                new = sanitize({**old, **fields})
                if new != old:
                    record(db, name, tid, new, rev, BOOKS[idx].name)
                    added += 1
            except HTTPException as error:
                raise HTTPException(422, f"第 {row} 行，{error.detail}。本次未导入") from error
    return {"added": added, "filled": len(filled), "conflicts": conflicts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    init()
    if args.open:
        threading.Timer(1.2, webbrowser.open, [f"http://127.0.0.1:{args.port}/"]).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)
