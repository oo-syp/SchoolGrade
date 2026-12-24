# -*- coding: utf-8 -*-
"""SchoolGrade 2.0, этап 5: колледж и ВУЗ (термины, подразделения, роли декана и заведующего кафедрой, сессия,
зачётная книжка) и режим России (паспорт, итоги года, термины)."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from schoolgrade import main as M, server as S, terms as TM  # noqa: E402
from test_v13 import Client  # noqa: E402


class CollegeTest(unittest.TestCase):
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
        c.call("PUT", "/api/org_type", {"org_type": "university", "country": "BY"})
        c.call("POST", "/api/years", {"start_year": 2026})
        cls.fac = c.call("POST", "/api/units", {"kind": "faculty", "name": "Физико-математический факультет"})["id"]
        cls.fac2 = c.call("POST", "/api/units", {"kind": "faculty", "name": "Филологический факультет"})["id"]
        cls.chair = c.call("POST", "/api/units", {"kind": "chair", "name": "Кафедра высшей математики"})["id"]
        cls.g1 = c.call("POST", "/api/classes", {"grade": 1, "letter": "ФМ-11", "faculty_id": cls.fac})["id"]
        cls.g2 = c.call("POST", "/api/classes", {"grade": 1, "letter": "ФЛ-11", "faculty_id": cls.fac2})["id"]
        cls.studs = [c.call("POST", "/api/students", {"class_id": cls.g1, "last_name": ln, "first_name": "Имя"})["id"]
                     for ln in ("Антонов", "Борисов", "Васильев")]
        cls.t1 = c.call("POST", "/api/staff", {"last_name": "Ковалёв", "first_name": "Пётр", "chair_id": cls.chair})["id"]
        cls.t2 = c.call("POST", "/api/staff", {"last_name": "Литвин", "first_name": "Ольга"})["id"]
        cls.sub = c.call("POST", "/api/subjects", {"name": "Математический анализ"})["id"]
        cls.sub2 = c.call("POST", "/api/subjects", {"name": "Философия"})["id"]
        c.call("POST", "/api/assignments", {"class_id": cls.g1, "subject_id": cls.sub, "teacher_id": cls.t1, "hours": 4})
        c.call("POST", "/api/assignments", {"class_id": cls.g1, "subject_id": cls.sub2, "teacher_id": cls.t2, "hours": 2})
        c.call("POST", "/api/assignments", {"class_id": cls.g2, "subject_id": cls.sub2, "teacher_id": cls.t2, "hours": 2})
        db = cls.app.db
        cls.a1 = db.val("SELECT id FROM assignments WHERE class_id=? AND subject_id=?", (cls.g1, cls.sub))
        cls.a2 = db.val("SELECT id FROM assignments WHERE class_id=? AND subject_id=?", (cls.g1, cls.sub2))
        c.call("POST", "/api/users", {"login": "dean", "password": "Dean12345", "role": "dean", "unit_id": cls.fac})
        c.call("POST", "/api/users", {"login": "zav", "password": "Zav123456", "role": "chair", "unit_id": cls.chair})
        c.call("POST", "/api/users", {"login": "kov", "password": "Kov123456", "role": "teacher", "staff_ids": [cls.t1]})
        cls.dean, cls.zav, cls.kov = (cls.login(n, p) for n, p in (("dean", "Dean12345"), ("zav", "Zav123456"), ("kov", "Kov123456")))

    @classmethod
    def login(cls, name, pw):
        u = Client(cls.base)
        u.call("POST", "/api/login", {"login": name, "password": pw})
        u.call("POST", "/api/me/password", {"old": pw, "new": pw + "x"})
        return u

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.app.db.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_terms_and_year(self):
        me = self.c.call("GET", "/api/me")
        self.assertEqual(me["mode"], "university")
        ru = dict(map(tuple, me["terms"]["ru"]))
        self.assertEqual(ru["класс"], "группа")
        self.assertEqual(ru["классный руководитель"], "куратор")
        self.assertEqual(ru["учащиеся"], "студенты")
        self.assertEqual(ru["директор"], "ректор")
        self.assertEqual(me["roles"]["dean"], "Декан / заместитель декана")
        self.assertEqual(me["current_year"]["scheme"], "halves")
        # предметы школьного плана в ВУЗе не заводятся
        names = [s["name"] for s in self.c.call("GET", "/api/subjects")]
        self.assertNotIn("Человек и мир", names)
        # колледж в Беларуси: «учащиеся» остаются, ученик → учащийся
        p = dict(map(tuple, TM.pairs("college", "BY")["ru"]))
        self.assertNotIn("учащиеся", p)
        self.assertEqual(p["ученик"], "учащийся")
        self.assertEqual(TM.pairs("secondary", "BY"), {"ru": [], "be": []})
        # админ может назвать обучающихся сам
        self.c.call("PUT", "/api/student_word", {"word": "cadets"})
        ru = dict(map(tuple, self.c.call("GET", "/api/me")["terms"]["ru"]))
        self.assertEqual(ru["учащиеся"], "курсанты")
        self.c.call("PUT", "/api/student_word", {"word": "auto"})

    def test_dean_and_chair_scope(self):
        me = self.dean.call("GET", "/api/me")
        self.assertEqual(me["user"]["own_classes"], [self.g1])
        ids = [c["id"] for c in self.dean.call("GET", "/api/classes")]
        self.assertEqual(ids, [self.g1])
        self.dean.call("GET", "/api/journal/%d" % self.a1)
        self.dean.call("GET", "/api/classes/%d/students" % self.g2, expect=403)
        # заведующий кафедрой: группы, где ведут преподаватели кафедры, и нагрузка кафедры
        ids = [c["id"] for c in self.zav.call("GET", "/api/classes")]
        self.assertEqual(ids, [self.g1])
        load = self.zav.call("GET", "/api/chair_load")
        self.assertEqual([s["name"].split()[0] for s in load["staff"]], ["Ковалёв"])
        self.assertEqual(load["total"], 4)
        self.zav.call("GET", "/api/chair_load?unit_id=%d" % self.fac, expect=403)
        units = self.c.call("GET", "/api/units")
        self.assertEqual(dict((u["id"], u.get("n_groups", u.get("n_staff"))) for u in units)[self.fac], 1)

    def test_session_flow(self):
        sess = self.dean.call("GET", "/api/session?class_id=%d&half=h1" % self.g1)
        self.assertTrue(sess["can_plan"])
        self.assertEqual(len(sess["items"]), 2)
        self.kov.call("PUT", "/api/session/item", {"assignment_id": self.a1, "half": "h1", "form": "exam"}, expect=403)
        iid = self.dean.call("PUT", "/api/session/item", {"assignment_id": self.a1, "half": "h1", "form": "exam", "date": "2027-01-15"})["id"]
        cid = self.c.call("PUT", "/api/session/item", {"assignment_id": self.a2, "half": "h1", "form": "credit"})["id"]
        s1, s2, s3 = self.studs
        # преподаватель заполняет ведомость: 8, 3 (неуд. при пороге 4), неявка
        self.kov.call("PUT", "/api/session/item/%d/marks" % iid, {"marks": [
            {"student_id": s1, "attempt": 1, "value": "8"}, {"student_id": s2, "attempt": 1, "value": "3"},
            {"student_id": s3, "attempt": 1, "value": "ня"}]})
        # пересдача положительной отметки запрещена
        self.kov.call("PUT", "/api/session/item/%d/marks" % iid, {"marks": [{"student_id": s1, "attempt": 2, "value": "9"}]}, expect=400)
        self.kov.call("PUT", "/api/session/item/%d/marks" % iid, {"marks": [{"student_id": s2, "attempt": 2, "value": "5"}]})
        self.kov.call("PUT", "/api/session/item/%d/marks" % iid, {"marks": [{"student_id": s1, "attempt": 1, "value": "11"}]}, expect=400)
        self.kov.call("PUT", "/api/session/item/%d/marks" % cid, {"marks": [{"student_id": s1, "attempt": 1, "value": "зач"}]}, expect=403)
        self.c.call("PUT", "/api/session/item/%d/marks" % cid, {"marks": [
            {"student_id": s1, "attempt": 1, "value": "зач"}, {"student_id": s2, "attempt": 1, "value": "незач"}]})
        sheet = self.kov.call("GET", "/api/session/item/%d" % iid)
        fin = dict((r["student_id"], (r["final"], r["debt"])) for r in sheet["rows"])
        self.assertEqual(fin[s1], ("8", False))
        self.assertEqual(fin[s2], ("5", False))
        self.assertEqual(fin[s3], ("н/я", True))
        debts = self.dean.call("GET", "/api/session/debts?class_id=%d" % self.g1)["rows"]
        self.assertEqual(sorted((d["student_id"], d["value"]) for d in debts), sorted([(s3, "н/я"), (s2, "не зачтено")]))
        # закрытая ведомость: преподаватель не правит, открыть может только администрация
        self.dean.call("POST", "/api/session/item/%d/close" % iid, {"closed": True})
        self.kov.call("PUT", "/api/session/item/%d/marks" % iid, {"marks": [{"student_id": s3, "attempt": 2, "value": "6"}]}, expect=403)
        self.dean.call("POST", "/api/session/item/%d/close" % iid, {"closed": False}, expect=403)
        self.c.call("POST", "/api/session/item/%d/close" % iid, {"closed": False})
        # форму контроля с отметками нельзя убрать
        self.dean.call("PUT", "/api/session/item", {"assignment_id": self.a1, "half": "h1", "form": ""}, expect=400)
        book = self.dean.call("GET", "/api/students/%d/record_book" % s2)
        lines = dict((l["subject"], l) for l in book["terms"][0]["lines"])
        self.assertEqual(lines["Математический анализ"]["value"], "5")
        self.assertEqual(lines["Математический анализ"]["attempt"], 2)
        self.assertTrue(lines["Философия"]["debt"])


class RussiaTest(unittest.TestCase):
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
        c.call("PUT", "/api/org_type", {"org_type": "secondary", "country": "RU"})

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.app.db.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_russia_fields(self):
        me = self.c.call("GET", "/api/me")
        general = dict(me["school_fields"])["Общие данные"]
        for f in ("ИНН", "КПП", "ОГРН", "Учредитель"):
            self.assertIn(f, general)
        self.assertNotIn("УНП", general)
        self.assertIn("получил аттестат с медалью «За особые успехи в учении» I степени", me["dicts"]["year_result"])
        ru = dict(map(tuple, me["terms"]["ru"]))
        self.assertEqual(ru["Идентификационный номер"], "СНИЛС")
        self.assertEqual(me["scale"], 5)


if __name__ == "__main__":
    unittest.main()
