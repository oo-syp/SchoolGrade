# -*- coding: utf-8 -*-
"""SchoolGrade 2.0, этап 8: обмен с SchoolLibrary (format_v1)."""
import base64
import datetime as DT
import json
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from schoolgrade import main as M, server as S  # noqa: E402
from test_v13 import Client  # noqa: E402

TODAY = DT.date.today()


def ext(base, method, path, key, data=None):
    rq = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None, method=method)
    rq.add_header("X-SchoolGrade-Key", key)
    rq.add_header("Content-Type", "application/json")
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        r = op.open(rq, timeout=20)
        return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


class LibraryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.app = M.init_app(cls.tmp)
        cls.srv = S.ServerThread(cls.app, "127.0.0.1", 0)
        cls.srv.start()
        cls.base = "http://127.0.0.1:%d" % cls.srv.httpd.server_address[1]
        c = cls.c = Client(cls.base)
        c.call("POST", "/api/login", {"login": "admin", "password": "admin"})
        c.call("POST", "/api/me/password", {"old": "admin", "new": "Secret123"})
        c.call("PUT", "/api/org_type", {"org_type": "secondary", "country": "BY"})
        sy = TODAY.year if TODAY.month >= 9 else TODAY.year - 1
        c.call("POST", "/api/years", {"start_year": sy})
        cls.a = c.call("POST", "/api/classes", {"grade": 7, "letter": "А"})["id"]
        cls.b = c.call("POST", "/api/classes", {"grade": 7, "letter": "Б"})["id"]
        cls.s = [c.call("POST", "/api/students", {"class_id": cls.a, "last_name": ln, "first_name": "Имя", "birth_date": "2014-03-14",
                                                  "address": "секрет", "phone": "+375"})["id"] for ln in ("Антонов", "Борисов", "Васильев")]
        cls.t = c.call("POST", "/api/staff", {"last_name": "Ковалёв", "first_name": "Пётр", "position": "учитель"})["id"]
        c.call("PUT", "/api/classes/%d" % cls.a, {"teacher_id": cls.t})
        sub = c.call("POST", "/api/subjects", {"name": "Информатика"})["id"]
        cls.sub = sub
        c.call("POST", "/api/assignments", {"class_id": cls.a, "subject_id": sub, "teacher_id": cls.t, "hours": 1})
        d = (TODAY - DT.timedelta(days=3)).isoformat()
        # Борисов переведён в 7 «Б», Васильев выбыл
        c.call("POST", "/api/classes/%d/leave" % cls.a, {"student_id": cls.s[1], "date": d, "to_class_id": cls.b})
        c.call("POST", "/api/classes/%d/leave" % cls.a, {"student_id": cls.s[2], "date": d, "left_school": True, "reason": "переезд"})
        c.call("POST", "/api/users", {"login": "kov", "password": "Kov123456", "role": "teacher", "staff_ids": [cls.t]})
        cls.kov = Client(cls.base)
        cls.kov.call("POST", "/api/login", {"login": "kov", "password": "Kov123456"})
        cls.kov.call("POST", "/api/me/password", {"old": "Kov123456", "new": "Kov123456x"})
        c.call("POST", "/api/users", {"login": "room", "password": "Room123456", "role": "workspace"})
        cls.room = Client(cls.base)
        cls.room.call("POST", "/api/login", {"login": "room", "password": "Room123456"})
        cls.room.call("POST", "/api/me/password", {"old": "Room123456", "new": "Room123456x"})

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.app.db.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_1_key_and_people(self):
        st = self.c.call("GET", "/api/library/settings")
        self.assertFalse(st["enabled"])
        self.assertEqual(ext(self.base, "GET", "/api/ext/library/ping", st["key"])[0], 403)   # выключено
        st = self.c.call("PUT", "/api/library/settings", {"enabled": True})
        self.assertEqual(ext(self.base, "GET", "/api/ext/library/ping", "wrong")[0], 403)
        code, p = ext(self.base, "GET", "/api/ext/library/ping", st["key"])
        self.assertEqual(code, 200)
        self.assertEqual(p["api"], 1)
        self.assertEqual(p["source_id"], st["source_id"])
        code, P = ext(self.base, "GET", "/api/ext/library/people", st["key"])
        self.assertEqual(code, 200)
        self.assertEqual(P["format"], "schoolgrade-library-people")
        self.assertEqual(P["left_years"], 2)
        by = {s["id"]: s for s in P["students"]}
        self.assertEqual(by[self.s[0]]["class_id"], self.a)
        self.assertEqual(by[self.s[1]]["class_id"], self.b)
        self.assertEqual(by[self.s[1]]["moved"]["from_class_id"], self.a)
        self.assertEqual(by[self.s[2]]["status"], "left")
        self.assertIsNone(by[self.s[2]]["class_id"])
        raw = json.dumps(P, ensure_ascii=False)
        for bad in ("секрет", "+375", "переезд"):
            self.assertNotIn(bad, raw)
        self.assertTrue(any(c["teacher_id"] == self.t for c in P["classes"]))
        self.assertTrue(P["load"] and P["subjects"])
        # не изменился source_id
        self.assertEqual(ext(self.base, "GET", "/api/ext/library/ping", st["key"])[1]["source_id"], st["source_id"])

    def test_2_loans(self):
        st = self.c.call("PUT", "/api/library/settings", {"enabled": True})
        doc = {"format": "schoollibrary-loans", "version": 1, "app": "SchoolLibrary 1.0.0", "source_id": st["source_id"],
               "students": [{"id": self.s[0], "textbooks": [
                   {"title": "Информатика, 7 класс", "subject_id": self.sub, "state": "issued", "issued": "2026-09-01", "due": "2027-05-31"},
                   {"title": "Геометрия, 7 класс", "subject_id": None, "state": "missing"},
                   {"title": "Неизвестно", "state": "returned"}],
                   "overdue": [{"title": "Белый Клык", "due": "2026-12-10"}]},
                   {"id": self.s[2], "textbooks": [{"title": "Алгебра, 7 класс", "state": "lost"}], "overdue": []},
                   {"id": 999999, "textbooks": []}]}
        code, r = ext(self.base, "POST", "/api/ext/library/loans", st["key"], doc)
        self.assertEqual(code, 200, r)
        self.assertEqual(r["saved"], 2)
        self.assertEqual(r["unknown"], [999999])
        bad = dict(doc, source_id="чужой")
        self.assertEqual(ext(self.base, "POST", "/api/ext/library/loans", st["key"], bad)[0], 409)
        # классный руководитель видит свой класс
        C = self.kov.call("GET", "/api/library/classes")
        self.assertEqual([c["id"] for c in C["classes"]], [self.a])
        D = self.kov.call("GET", "/api/library/class/%d" % self.a)
        a0 = [s for s in D["students"] if s["id"] == self.s[0]][0]
        self.assertEqual((a0["issued"], a0["missing"], len(a0["textbooks"]), len(a0["overdue"])), (1, 1, 2, 1))
        self.kov.call("GET", "/api/library/class/%d" % self.b, expect=403)
        # «Учительская» — любой класс
        self.assertEqual(len(self.room.call("GET", "/api/library/classes")["classes"]), 2)
        self.room.call("GET", "/api/library/class/%d" % self.b)
        # долг выбывшего виден администратору
        dbt = self.c.call("GET", "/api/library/student/%d" % self.s[2])["debts"]
        self.assertEqual(dbt["textbooks"][0]["state"], "lost")
        # файл заменяет целиком
        doc2 = dict(doc, students=[{"id": self.s[1], "textbooks": [], "overdue": [{"title": "Книга", "due": "2026-12-01"}]}])
        r = self.c.call("POST", "/api/library/loans_file", {"data": base64.b64encode(json.dumps(doc2).encode()).decode()})
        self.assertEqual(r["saved"], 1)
        self.assertIsNone(self.c.call("GET", "/api/library/student/%d" % self.s[2])["debts"])
        self.assertEqual(self.c.call("GET", "/api/library/settings")["state"]["via"], "file")
        self.assertTrue(self.kov.call("GET", "/api/me")["user"]["library_on"])

    def test_3_people_file_admin_only(self):
        body = self.c.call("GET", "/api/library/people_file?left_years=5")
        self.assertEqual(body["left_years"], 5)
        self.kov.call("GET", "/api/library/people_file", expect=403)


if __name__ == "__main__":
    unittest.main()
