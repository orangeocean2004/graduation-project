"""python -B -m unittest test_annotate，使用临时副本，不向项目曲库写测试分数。"""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import xlsxwriter
from fastapi.testclient import TestClient
import annotate as a


class LabelTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = Path(temp.name) / "test.sqlite3"
        with closing(a.connect()) as src, closing(sqlite3.connect(db)) as dest:
            src.backup(dest)
        p = patch.object(a, "DB", db)
        self.addCleanup(p.stop)
        p.start()
        a.init()
        self.api = TestClient(a.app, base_url="http://127.0.0.1:8765",
                              headers={"X-Local-Label": "1"})
        self.who = "测试评分者"
        self.tid = self.tracks(q="周杰伦")["items"][0]["track_id"]

    def tracks(self, **kw):
        return self.api.get("/api/tracks", params=dict(listener=self.who, **kw)).json()

    def save(self, data, rev=0, name=None):
        return self.api.post("/api/save", json=dict(track_id=self.tid, listener=name or self.who,
                                                    data=data, rev=rev))

    def test_workflow(self):
        self.assertEqual(self.tracks()["total"], 1879)
        self.assertEqual(self.tracks(pool="instrumental")["total"], 5576)
        self.assertEqual(self.tracks(pool="all")["total"], 89740)
        self.assertEqual(self.tracks(q="周杰伦")["total"], 103)
        self.assertEqual(self.save({"学习": "3"}).status_code, 422)
        data = dict(学习="0", 运动="未知", 人声="无", 备注="=备注", 熟悉程度="重听确认")
        r = self.save(data).json()
        self.assertEqual(r["counts"]["学习"], [1,0,0,0])
        self.assertEqual(r["counts"]["运动"], [0,0,0,1])
        self.assertEqual(self.save({}).status_code, 409)
        self.assertEqual(self.tracks(status="partial")["items"][0]["data"], data)
        for fmt in ["json", "csv"]:
            file = self.api.get("/api/export", params=dict(listener=self.who,fmt=fmt))
            if fmt == "json":
                self.assertEqual(json.loads(file.content)[0]["学习"], "0")
            else:
                self.assertIn("'=备注", file.content.decode("utf-8-sig"))
        self.save({"人声":"有"}, name="测试复核人")
        with closing(a.connect()) as db:
            self.assertEqual(db.execute("select vocal from verification where track_id=?", (self.tid,)).fetchone()[0],"未知")
        self.assertEqual(self.save({},r["rev"]).json()["status"],"empty")
        with closing(a.connect()) as db:
            self.assertEqual(db.execute("select count(*) from label_log where listener=?", (self.who,)).fetchone()[0],2)

    def test_xlsx(self):
        path=a.DB.with_suffix(".xlsx")
        with xlsxwriter.Workbook(path) as wb:
            sheet=wb.add_worksheet()
            sheet.write_row(2,0,["track_id","人声核实",*a.SCENES])
            sheet.write_row(3,0,[self.tid,"有",0,2,1,"未知"])
        def upload():
            return self.api.post("/api/import",json={"book":0,"listener":self.who}).json()
        with patch.object(a, "BOOKS", [path]):
            self.assertEqual(upload()["added"],1)
            self.assertEqual(upload()["added"],0)
            t=self.tracks(status="done")["items"][0]
            self.assertEqual(t["data"]["学习"],"0")
            self.save({"学习":"1"},t["rev"])
            self.assertEqual(upload()["conflicts"], [4])
            self.assertEqual(self.tracks(status="partial")["items"][0]["data"],{"学习":"1"})
