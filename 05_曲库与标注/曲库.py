"""本地曲库。首次搜索自动建库。示例：python 曲库.py 周杰伦 --分类 mandopop"""
import argparse
import csv
import io
import json
import sqlite3
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "华语曲库"
DB = ROOT / "曲库.sqlite3"


def build(db):
    with (SOURCE / "华语曲目特征.csv").open(encoding="utf-8-sig", newline="") as f:
        aliases = {r["track_id"]: (r["title_search"], r["artist_search"]) for r in csv.DictReader(f)}
    db.execute("BEGIN")
    db.execute("""CREATE TABLE tracks (
        track_id TEXT PRIMARY KEY, track_name TEXT, artists TEXT, album_name TEXT,
        title_search TEXT, artist_search TEXT, duration_ms INTEGER, explicit INTEGER,
        danceability REAL, energy REAL, key INTEGER, loudness REAL, mode INTEGER,
        speechiness REAL, acousticness REAL, instrumentalness REAL, liveness REAL,
        valence REAL, tempo REAL, time_signature INTEGER)""")
    # 流行度存在同曲多值，按原表行保留。检索结果每个 ID 仅出现一次。
    db.execute("""CREATE TABLE source_rows (
        row_no INTEGER PRIMARY KEY, track_id TEXT REFERENCES tracks, genre TEXT, popularity INTEGER)""")
    db.execute("""CREATE TABLE verification (
        track_id TEXT PRIMARY KEY REFERENCES tracks, language TEXT,
        vocal TEXT CHECK(vocal IN ('有','无','未知')))""")
    db.execute("""CREATE TABLE ratings (
        track_id TEXT REFERENCES tracks, listener TEXT NOT NULL,
        scene TEXT NOT NULL CHECK(scene IN ('学习','运动','睡前放松','通勤')),
        score INTEGER CHECK(score IN (0,1,2)), note TEXT,
        PRIMARY KEY(track_id,listener,scene))""")
    with zipfile.ZipFile(SOURCE / "spotify-tracks-dataset.zip") as z:
        for r in csv.DictReader(io.TextIOWrapper(z.open("dataset.csv"), encoding="utf-8-sig")):
            key = r["track_id"]
            r["title_search"], r["artist_search"] = aliases.get(key, (None, None))
            r["explicit"] = int(r["explicit"] == "True")
            db.execute("""INSERT INTO tracks VALUES (
                :track_id,:track_name,:artists,:album_name,:title_search,:artist_search,
                :duration_ms,:explicit,:danceability,:energy,:key,:loudness,:mode,
                :speechiness,:acousticness,:instrumentalness,:liveness,:valence,:tempo,:time_signature)
                ON CONFLICT(track_id) DO NOTHING""", r)
            db.execute("INSERT INTO source_rows VALUES (?,?,?,?)",
                       (r[""], key, r["track_genre"], r["popularity"]))
    db.execute("CREATE INDEX genre_tracks ON source_rows(genre,track_id)")
    db.execute("CREATE INDEX track_genres ON source_rows(track_id,genre)")
    counts = db.execute("""SELECT (SELECT count(*) FROM tracks), count(*),
                        count(DISTINCT genre) FROM source_rows""").fetchone()
    if tuple(counts) != (89741, 114000, 114):
        raise ValueError("数据规模与已核实版本不同，请核对来源")
    db.commit()


def search(db, a):
    sql = """SELECT t.track_id, t.track_name, t.artists, t.album_name,
        (SELECT group_concat(DISTINCT genre) FROM source_rows s WHERE s.track_id=t.track_id) AS genres,
        t.instrumentalness, v.language, v.vocal,
        'https://open.spotify.com/track/' || t.track_id AS track_url
        FROM tracks t LEFT JOIN verification v USING(track_id)
        WHERE t.track_name<>'' AND t.artists<>''"""
    args = []
    if a.keyword:
        sql += """ AND instr(lower(t.track_name || ' ' || t.artists || ' ' ||
            coalesce(t.title_search,'') || ' ' || coalesce(t.artist_search,'')),lower(?))>0"""
        args.append(a.keyword)
    if a.genre:
        sql += " AND t.track_id IN (SELECT track_id FROM source_rows WHERE genre=?)"
        args.append(a.genre)
    if a.instrumental:
        sql += " AND t.instrumentalness >= 0.9"
    if a.no_vocals:
        sql += " AND v.vocal='无'"
    sql += " ORDER BY t.track_name,t.track_id LIMIT ?"
    return [dict(row) for row in db.execute(sql, [*args, a.limit])]


def main():
    p = argparse.ArgumentParser(description="搜索本地 Spotify 曲目信息，按曲名排序。导出仅含元数据与链接。")
    p.add_argument("keyword", nargs="?", default="", help="曲名或歌手")
    p.add_argument("--分类", dest="genre", help="原始分类，如 piano、study")
    p.add_argument("--器乐候选", dest="instrumental", action="store_true", help="器乐性至少 0.9，未核实人声")
    p.add_argument("--无人声", dest="no_vocals", action="store_true", help="仅已核实无人声的曲目")
    p.add_argument("--数量", dest="limit", type=int, default=10)
    p.add_argument("--导出", dest="export", type=Path, help="新建 JSON 文件")
    a = p.parse_args()
    if a.limit < 1:
        p.error("数量应为正整数")
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tracks'").fetchone():
            build(db)
        results = search(db, a)
    finally:
        db.close()
    if not results:
        print("没有符合条件的曲目。人声未知的曲目不能满足严格无人声要求。" if a.no_vocals else "没有符合条件的曲目。")
        return
    for r in results:
        print(r["track_name"], "—", r["artists"], r["genres"], r["track_url"])
    if a.export:
        with a.export.open("x", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
