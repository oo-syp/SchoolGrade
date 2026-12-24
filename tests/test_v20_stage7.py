# -*- coding: utf-8 -*-
"""SchoolGrade 2.0, этап 7: уведомления, комментарии к отметкам, заметки, чек-лист закрытия, «Что нового»,
журнал входов, проверка готовности, сводка мониторинга по учителям, план кабинета учителем."""
import datetime as DT
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from schoolgrade import main as M, server as S  # noqa: E402
from test_v13 import Client  # noqa: E402

TODAY = DT.date.today()


class Stage7Test(unittest.TestCase):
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
        db = cls.app.db
        y = db.one("SELECT * FROM years ORDER BY id DESC LIMIT 1")
        # текущий период: сегодня −20 … сегодня +3
        for p in db.q("SELECT * FROM periods WHERE year_id=?", (y["id"],)):
            db.ex("UPDATE periods SET start_date='', end_date='' WHERE id=?", (p["id"],))
        db.ex("UPDATE periods SET start_date=?, end_date=? WHERE year_id=? AND kind='q2'",
              ((TODAY - DT.timedelta(days=20)).isoformat(), (TODAY + DT.timedelta(days=3)).isoformat(), y["id"]))
        cls.cls = c.call("POST", "/api/classes", {"grade": 7, "letter": "А"})["id"]
        cls.studs = [c.call("POST", "/api/students", {"class_id": cls.cls, "last_name": ln, "first_name": "Имя"})["id"]
                     for ln in ("Антонов", "Борисов", "Васильев")]
        cls.t1 = c.call("POST", "/api/staff", {"last_name": "Ковалёв", "first_name": "Пётр"})["id"]
        c.call("PUT", "/api/classes/%d" % cls.cls, {"teacher_id": cls.t1})
        cls.sub = c.call("POST", "/api/subjects", {"name": "Математика"})["id"]
        c.call("POST", "/api/assignments", {"class_id": cls.cls, "subject_id": cls.sub, "teacher_id": cls.t1, "hours": 4})
        cls.aid = db.val("SELECT id FROM assignments WHERE class_id=?", (cls.cls,))
        c.call("POST", "/api/users", {"login": "kov", "password": "Kov123456", "role": "teacher", "staff_ids": [cls.t1]})
        cls.kov = Client(cls.base)
        cls.kov.call("POST", "/api/login", {"login": "kov", "password": "Kov123456"})
        cls.kov.call("POST", "/api/me/password", {"old": "Kov123456", "new": "Kov123456x"})
        cls.lid = cls.kov.call("POST", "/api/journal/%d/lessons" % cls.aid, {"date": (TODAY - DT.timedelta(days=1)).isoformat(), "topic": ""})["id"]
        cls.kov.call("POST", "/api/marks", {"items": [{"lesson_id": cls.lid, "student_id": cls.studs[0], "value": "2"},
                                                      {"lesson_id": cls.lid, "student_id": cls.studs[1], "value": "1"},
                                                      {"lesson_id": cls.lid, "student_id": cls.studs[2], "value": "н"}]})

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.app.db.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_notifications(self):
        k = self.kov
        self.assertEqual(k.call("GET", "/api/notifications?fresh=1")["count"], 0)      # пороги не заданы
        self.c.call("PUT", "/api/notify/rules", {"events": {"period_marks": {"on": True, "a": 5}, "low_marks": {"on": True, "a": 1, "b": 7},
                                                            "absences": {"on": True, "a": 1, "b": 7}, "backup_old": {"on": True, "a": 3}}})
        self.c.call("PUT", "/api/notify/rules", {"events": {"low_marks": {"on": True, "a": "x"}}}, expect=400)
        k.call("PUT", "/api/notify/rules", {"events": {}}, expect=403)
        items = k.call("GET", "/api/notifications?fresh=1")["items"]
        ev = [i["event"] for i in items]
        self.assertIn("period_marks", ev)
        self.assertGreaterEqual(ev.count("low_marks"), 1)
        self.assertEqual(ev.count("absences"), 1)
        self.assertNotIn("backup_old", ev)                                               # только администрации
        self.assertIn("backup_old", [i["event"] for i in self.c.call("GET", "/api/notifications?fresh=1")["items"]])
        it = [i for i in items if i["event"] == "absences"][0]
        k.call("POST", "/api/notifications/dismiss", {"id": it["id"], "sig": it["sig"]})
        it2 = [i for i in items if i["event"] == "period_marks"][0]
        k.call("POST", "/api/notifications/snooze", {"id": it2["id"], "for": "day"})
        ev2 = [i["event"] for i in k.call("GET", "/api/notifications")["items"]]
        self.assertNotIn("absences", ev2)
        self.assertNotIn("period_marks", ev2)
        # напоминание завуча
        self.c.call("POST", "/api/notify/remind", {"staff_id": self.t1, "text": "Заполните темы уроков"})
        msgs = [i for i in k.call("GET", "/api/notifications?fresh=1")["items"] if i["event"] == "msg"]
        self.assertEqual(len(msgs), 1)
        k.call("POST", "/api/notifications/dismiss", {"id": msgs[0]["id"]})
        self.assertFalse([i for i in k.call("GET", "/api/notifications?fresh=1")["items"] if i["event"] == "msg"])
        self.c.call("PUT", "/api/notify/rules", {"events": {}})

    def test_comments(self):
        k = self.kov
        k.call("PUT", "/api/marks/comment", {"lesson_id": self.lid, "student_id": self.studs[0], "comment": "без тетради"})
        J = k.call("GET", "/api/journal/%d" % self.aid)
        self.assertEqual(J["comments"]["%d_%d" % (self.lid, self.studs[0])], "без тетради")
        self.assertIn("без тетради", k.call("GET", "/api/comment_templates")["common"])
        k.call("PUT", "/api/comment_templates", {"mine": ["молодец"]})
        self.assertEqual(k.call("GET", "/api/comment_templates")["mine"], ["молодец"])
        k.call("PUT", "/api/comment_templates", {"common": []}, expect=403)
        # отметку другого автора комментирует только он сам
        self.c.call("POST", "/api/marks", {"items": [{"lesson_id": self.lid, "student_id": self.studs[1], "value": "3"}]})
        k.call("PUT", "/api/marks/comment", {"lesson_id": self.lid, "student_id": self.studs[1], "comment": "x"}, expect=403)

    def test_notes(self):
        k, sid = self.kov, self.studs[0]
        k.call("POST", "/api/students/%d/notes" % sid, {"text": "Лучше спрашивать устно", "shared": True})
        k.call("POST", "/api/students/%d/notes" % sid, {"text": "Личное"})
        self.c.call("POST", "/api/users", {"login": "other", "password": "Oth123456", "role": "teacher"})
        o = Client(self.base)
        o.call("POST", "/api/login", {"login": "other", "password": "Oth123456"})
        o.call("POST", "/api/me/password", {"old": "Oth123456", "new": "Oth123456x"})
        self.assertEqual(o.call("GET", "/api/students/%d/notes" % sid)["items"], [])          # не ведёт у класса
        self.assertEqual(len(self.c.call("GET", "/api/students/%d/notes" % sid)["items"]), 2)  # администратор видит все
        mine = k.call("GET", "/api/students/%d/notes" % sid)["items"]
        self.assertEqual(len(mine), 2)
        J = k.call("GET", "/api/journal/%d" % self.aid)
        self.assertIn(sid, J["noted"])
        nid = [n for n in mine if not n["shared"]][0]["id"]
        o.call("PUT", "/api/notes/%d" % nid, {"text": "x"}, expect=403)
        k.call("PUT", "/api/notes/%d" % nid, {"text": "Изменено"})
        k.call("DELETE", "/api/notes/%d" % nid)
        self.assertEqual(len(k.call("GET", "/api/students/%d/notes" % sid)["items"]), 1)

    def test_close_checklist(self):
        D = self.c.call("GET", "/api/close?kind=q2")
        ids = dict((i["id"], i) for i in D["items"])
        self.assertFalse(ids["finals"]["ok"])
        self.assertFalse(ids["topics"]["ok"])
        self.assertFalse(ids["absences"]["ok"])
        self.c.call("PUT", "/api/close/manual", {"kind": "q2", "id": "printed", "done": True})
        self.c.call("PUT", "/api/close/items", {"items": [{"title": "Протокол педсовета подписан"}]})
        D = self.c.call("GET", "/api/close?kind=q2")
        ids = dict((i["id"], i) for i in D["items"])
        self.assertTrue(ids["printed"]["ok"])
        self.assertTrue(any(i.get("custom") for i in D["items"]))
        K = self.kov.call("GET", "/api/close?kind=q2")
        self.assertFalse(K["can_manual"])
        self.kov.call("PUT", "/api/close/manual", {"kind": "q2", "id": "printed", "done": False}, expect=403)

    def test_whatsnew_logins_readiness(self):
        W = self.c.call("GET", "/api/whatsnew")
        self.assertTrue(W["show"])
        self.c.call("POST", "/api/whatsnew/seen", {})
        self.assertFalse(self.c.call("GET", "/api/whatsnew")["show"])
        self.assertFalse(self.kov.call("GET", "/api/whatsnew")["show"])
        Client(self.base).call("POST", "/api/login", {"login": "kov", "password": "wrong"}, expect=401)
        L = self.c.call("GET", "/api/logins?kind=fail")
        self.assertTrue(any(x["login"] == "kov" for x in L["items"]))
        self.assertGreaterEqual(L["suspicious"], 1)
        self.kov.call("GET", "/api/logins", expect=403)
        R = self.c.call("GET", "/api/readiness")
        titles = [c["title"] for c in R["checks"]]
        self.assertIn("Резервные копии", titles)
        self.assertIn("Связь с SchoolTest", titles)

    def test_monitor_teachers(self):
        rep = self.c.call("GET", "/api/reports/monitor_teachers")
        self.assertEqual(rep["teachers"][0]["name"][:6], "Ковалё")
        self.assertIn("без темы: 1", rep["rows"][0][-1])

    def test_room_plan_by_teacher(self):
        db = self.app.db
        rid = db.ex("INSERT INTO classrooms(name, short, kind, active, sort) VALUES('Каб. 21','21','computer',1,10)")
        self.kov.call("PUT", "/api/classrooms/%d/plan" % rid, {"plan": {"w": 8, "h": 6, "items": []}}, expect=403)
        db.ex("UPDATE assignments SET pc_room_id=? WHERE id=?", (rid, self.aid))
        self.assertTrue(self.kov.call("GET", "/api/classrooms/%d/plan" % rid)["can_edit"])
        r = self.kov.call("PUT", "/api/classrooms/%d/plan" % rid, {"plan": {"w": 8, "h": 6, "items": [
            {"t": "pc", "x": 1, "y": 1, "w": 1, "h": 1, "label": "ПК1", "net": "K21-PC01"}]}})
        self.assertEqual(r["plan"]["items"][0]["net"], "K21-PC01")


if __name__ == "__main__":
    unittest.main()
