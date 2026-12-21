# -*- coding: utf-8 -*-
"""SchoolGrade 1.6.1: кружки из учащихся разных классов, ручной порядок в журнале, выбывшие, миграция 8."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_pulse as T  # noqa: E402


class V161(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        T.PulseTest.setUpClass.__func__(cls)
        cls.adm = cls.cl["admin"] if "admin" in cls.cl else T.Client(cls.base)
        if "admin" not in cls.cl:
            cls.adm.call("POST", "/api/login", {"login": "admin", "password": "Secret123"})

    @classmethod
    def tearDownClass(cls):
        T.PulseTest.tearDownClass.__func__(cls)

    def make_club(self):
        subj = self.adm.call("POST", "/api/subjects", {"name": "Шахматы", "short": "Шах", "category": "opi", "eval_type": "attend"})
        sid = subj["id"] if isinstance(subj, dict) and "id" in subj else \
            [x for x in self.adm.call("GET", "/api/subjects") if x["name"] == "Шахматы"][0]["id"]
        ids = [self.studs[2], self.studs[0], self.other_stud]
        return self.adm.call("POST", "/api/clubs", {"subject_id": sid, "teacher_id": self.t2, "student_ids": ids})["id"]

    def test_01_cross_class_club_and_order(self):
        aid = self.make_club()
        ro = self.adm.call("GET", "/api/clubs/roster")
        self.assertEqual(len(ro["classes"]), 2)
        J = self.adm.call("GET", "/api/journal/%d" % aid + "?month=2026-11")
        names = [s["name"] for s in J["students"]]
        self.assertEqual(len(names), 3)
        self.assertTrue(J["multi_class"])
        self.assertEqual(names, sorted(names))           # по умолчанию — по алфавиту
        # ручной порядок: чужой — первым
        order = [self.other_stud, self.studs[2], self.studs[0]]
        self.adm.call("PUT", "/api/assignments/%d/order" % aid, {"student_ids": order})
        J = self.adm.call("GET", "/api/journal/%d" % aid + "?month=2026-11")
        self.assertEqual([s["id"] for s in J["students"]], order)
        self.assertTrue(J["custom_order"])
        # другой журнал не затронут
        # новичок добавляется в конец
        self.adm.call("PUT", "/api/assignments/%d" % aid, {"student_ids": order + [self.studs[1]]})
        J = self.adm.call("GET", "/api/journal/%d" % aid + "?month=2026-11")
        self.assertEqual(J["students"][-1]["id"], self.studs[1])
        # сброс — по алфавиту
        self.adm.call("DELETE", "/api/assignments/%d/order" % aid)
        J = self.adm.call("GET", "/api/journal/%d" % aid + "?month=2026-11")
        names = [s["name"] for s in J["students"]]
        self.assertEqual(names, sorted(names))
        self.assertFalse(J["custom_order"])

    def test_02_order_is_per_journal_and_class_journal(self):
        J1 = self.adm.call("GET", "/api/journal/%d?period=q1" % self.a_math)
        ids = [s["id"] for s in J1["students"]]
        rev = list(reversed(ids))
        self.adm.call("PUT", "/api/assignments/%d/order" % self.a_math, {"student_ids": rev})
        self.assertEqual([s["id"] for s in self.adm.call("GET", "/api/journal/%d?period=q1" % self.a_math)["students"]], rev)
        J2 = self.adm.call("GET", "/api/journal/%d?period=q1" % self.a_inf)
        self.assertNotEqual([s["id"] for s in J2["students"]], rev)
        self.adm.call("DELETE", "/api/assignments/%d/order" % self.a_math)

    def test_03_order_rejects_foreign_and_teacher(self):
        self.adm.call("PUT", "/api/assignments/%d/order" % self.a_math, {"student_ids": [self.other_stud]}, expect=400)
        self.cl["sidorova"].call("PUT", "/api/assignments/%d/order" % self.a_inf, {"student_ids": []}, expect=403)

    def test_04_left_students(self):
        d = self.app.db
        sid = self.studs[4]
        self.adm.call("POST", "/api/classes/%d/leave" % self.cid, {"student_id": sid, "date": "2026-11-01", "reason": "выбыл"})
        J = self.adm.call("GET", "/api/journal/%d?period=q1" % self.a_math)
        self.assertNotIn(sid, [s["id"] for s in J["students"]])          # по умолчанию скрыты
        self.adm.call("PUT", "/api/rules", {"show_left_students": True})
        J = self.adm.call("GET", "/api/journal/%d?period=q1" % self.a_math)
        row = [s for s in J["students"] if s["id"] == sid]
        self.assertEqual(len(row), 1)
        self.assertTrue(row[0]["left"])
        self.assertEqual(J["students"][-1]["id"], sid)                    # на своём (алфавитном) месте — Яковлев последний
        lid = self.adm.call("POST", "/api/journal/%d/lessons" % self.a_math, {"date": "2026-11-10"})["id"]
        self.cl["sidorova"].call("POST", "/api/marks", {"items": [{"lesson_id": lid, "student_id": sid, "value": "8"}]}, expect=400)
        self.adm.call("PUT", "/api/rules", {"show_left_students": False})
        J = self.adm.call("GET", "/api/journal/%d?period=q1" % self.a_math)
        self.assertNotIn(sid, [s["id"] for s in J["students"]])

    def test_06_report_builder(self):
        lid = self.adm.call("POST", "/api/journal/%d/lessons" % self.a_math, {"date": "2026-11-11"})["id"]
        for sid, v in ((self.studs[0], "8"), (self.studs[1], "10"), (self.studs[2], "6")):
            self.adm.call("POST", "/api/marks", {"items": [{"lesson_id": lid, "student_id": sid, "value": v}]})
        subj = [x for x in self.adm.call("GET", "/api/subjects") if x["name"] == "Математика"][0]["id"]
        q = "?classes=%d&subjects=%d&date_from=2026-11-01&date_to=2026-11-30" % (self.cid, subj)
        r = self.adm.call("GET", "/api/reports/builder" + q + "&type=avg_class")
        self.assertEqual(r["rows"][0][1], "8,00")
        for t in ("avg_student", "quality", "distribution", "teacher"):
            r = self.adm.call("GET", "/api/reports/builder" + q + "&type=" + t)
            self.assertTrue(r["rows"], t)
        r = self.adm.call("GET", "/api/reports/builder?grades=6&type=quality&date_from=2026-11-01")
        self.assertTrue(r["rows"])
        self.adm.call("GET", "/api/reports/builder" + q + "&type=avg_class&format=xlsx")
        self.cl["dir"].call("GET", "/api/reports/builder" + q + "&type=nope", expect=400)

    def test_05_schema(self):
        self.assertEqual(self.app.db.val("SELECT value FROM meta WHERE key='schema'"), "10")


if __name__ == "__main__":
    unittest.main()
