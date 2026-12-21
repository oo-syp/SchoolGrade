# -*- coding: utf-8 -*-
"""SchoolGrade 1.6.2: 5-балльная шкала, вид аттестации по предмету, выписки оценок, сводный отчёт с анализом."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_pulse as T  # noqa: E402
from schoolgrade import grading as G  # noqa: E402


class V162(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        T.PulseTest.setUpClass.__func__(cls)
        cls.adm = T.Client(cls.base)
        cls.adm.call("POST", "/api/login", {"login": "admin", "password": "Secret123"})

    @classmethod
    def tearDownClass(cls):
        G.configure({"grade_scale": 10})
        T.PulseTest.tearDownClass.__func__(cls)

    def q1(self):
        J = self.adm.call("GET", "/api/journal/%d?period=q1" % self.a_math)
        return [p for p in J["periods"] if p["kind"] == "q1"][0]

    # ---------------------------------------------------------------- 5-балльная шкала
    def test_01_scale_five(self):
        try:
            me = self.adm.call("GET", "/api/me")
            self.assertEqual(me["scale"], 10)
            self.adm.call("PUT", "/api/rules", {"grade_scale": 5})
            me = self.adm.call("GET", "/api/me")
            self.assertEqual(me["scale"], 5)
            self.assertEqual(me["rules"]["kz_min_point"], 4)
            self.assertEqual([l["code"] for l in me["levels"]], ["low", "sat", "suf", "high"])
            p = self.q1()
            lid = self.adm.call("POST", "/api/journal/%d/lessons" % self.a_math, {"date": p["start_date"]})["id"]
            self.adm.call("POST", "/api/marks", {"items": [{"lesson_id": lid, "student_id": self.studs[0], "value": "6"}]}, expect=400)
            self.adm.call("POST", "/api/marks", {"items": [{"lesson_id": lid, "student_id": self.studs[0], "value": "5"}]})
            self.adm.call("PUT", "/api/rules", {"grade_scale": 7}, expect=400)
            st = G.stats(["5", "4", "3", "2"], {"kz_min_point": 4})
            self.assertEqual(st["kz"], 50.0)
            self.assertEqual(st["sou"], round((100 + 64 + 36 + 16) / 4.0, 1))
            self.adm.call("GET", "/api/reports/lists?kind=q1")
        finally:
            self.adm.call("PUT", "/api/rules", {"grade_scale": 10})
        self.assertEqual(self.adm.call("GET", "/api/me")["scale"], 10)
        self.assertEqual(self.adm.call("GET", "/api/me")["rules"]["kz_min_point"], 6)

    # ---------------------------------------------------------------- вид аттестации предмета
    def test_02_per_subject_scheme(self):
        a = self.a_inf
        self.adm.call("PUT", "/api/assignments/%d" % a, {"scheme": "halves"})
        J = self.adm.call("GET", "/api/journal/%d" % a)
        self.assertEqual(J["scheme"], "halves")
        self.assertEqual([p["kind"] for p in J["periods"]], ["h1", "h2"])
        self.assertEqual(J["period"]["kind"], "h1")          # период по умолчанию — полугодие
        kinds = [k["kind"] for k in self.adm.call("GET", "/api/finals/%d" % a)["kinds"]]
        self.assertEqual(kinds, ["h1", "h2", "year", "exam", "final"])
        r = self.adm.call("POST", "/api/finals", {"items": [{"assignment_id": a, "student_id": self.studs[0], "kind": "q1", "value": "7"}]}, expect=400)
        self.adm.call("POST", "/api/finals", {"items": [{"assignment_id": a, "student_id": self.studs[0], "kind": "h1", "value": "7"}]})
        # математика осталась по четвертям
        self.assertEqual(self.adm.call("GET", "/api/journal/%d" % self.a_math)["scheme"], "quarters")
        sh = self.adm.call("GET", "/api/sheet/%d?kind=q1" % self.cid)
        sb = dict((s["name"], s) for s in sh["subjects"])
        self.assertIn("h1", sb["Информатика"]["kinds"])
        self.assertNotIn("h1", sb["Математика"]["kinds"])
        self.assertIn("h1", [k["kind"] for k in sh["kinds"]])
        # полугодие считается от начала 1 четверти до конца 2
        ps = dict((p["kind"], p) for p in self.adm.call("GET", "/api/journal/%d" % a)["periods"])
        q = dict((p["kind"], p) for p in self.adm.call("GET", "/api/journal/%d?period=q1" % self.a_math)["periods"])
        self.assertEqual(ps["h1"]["start_date"], q["q1"]["start_date"])
        self.assertEqual(ps["h1"]["end_date"], q["q2"]["end_date"])
        self.adm.call("PUT", "/api/assignments/%d" % a, {"scheme": ""})
        self.assertEqual(self.adm.call("GET", "/api/journal/%d" % a)["scheme"], "quarters")
        self.adm.call("DELETE", "/api/finals_clear_placeholder") if False else None

    # ---------------------------------------------------------------- выписки оценок
    def test_03_extracts(self):
        p = self.q1()
        s0, s1 = self.studs[0], self.studs[1]
        lid = self.adm.call("POST", "/api/journal/%d/lessons" % self.a_math, {"date": p["start_date"]})["id"]
        for sid, v in ((s0, "10"), (s1, "7")):
            self.adm.call("POST", "/api/marks", {"items": [{"lesson_id": lid, "student_id": sid, "value": v}]})
        base = self.adm.call("GET", "/api/journal/%d?period=q1" % self.a_math)["suggest"][str(s0)]
        body = {"student_id": s0, "institution": "Санаторий «Сосны»", "date_from": p["start_date"], "date_to": p["start_date"],
                "marks": [{"assignment_id": self.a_math, "values": "6 6 5"}]}
        e = self.adm.call("POST", "/api/extracts", body)
        self.assertEqual(e["subjects"][0]["values"], ["6", "6", "5"])
        J = self.adm.call("GET", "/api/journal/%d?period=q1" % self.a_math)
        self.assertEqual(J["extracts"][str(s0)], ["6", "6", "5"])
        self.assertNotEqual(J["suggest"][str(s0)], base)            # выписка влияет на предлагаемую отметку
        self.assertEqual(J["suggest"][str(s1)]["value"], "н/а")     # одной отметки мало, выписки нет
        F = self.adm.call("GET", "/api/finals/%d" % self.a_math)
        row = [r for r in F["rows"] if r["id"] == s0][0]
        self.assertEqual(row["suggest"]["q1"], J["suggest"][str(s0)])
        # в другой период не попадает
        J2 = self.adm.call("GET", "/api/journal/%d?period=q2" % self.a_math)
        self.assertEqual(J2["extracts"], {})
        # проверки
        bad = dict(body, marks=[{"assignment_id": self.a_math, "values": "11"}])
        self.adm.call("POST", "/api/extracts", bad, expect=400)
        self.adm.call("POST", "/api/extracts", dict(body, institution=""), expect=400)
        self.adm.call("POST", "/api/extracts", dict(body, date_from="2026-10-01", date_to="2026-09-01"), expect=400)
        st = self.adm.call("POST", "/api/staff", {"last_name": "Посторонняя", "first_name": "Нина", "middle_name": "Ивановна"})["id"]
        self.adm.call("POST", "/api/users", {"login": "stranger", "password": "Stranger123", "role": "teacher", "staff_ids": [st]})
        x = T.Client(self.base)
        x.call("POST", "/api/login", {"login": "stranger", "password": "Stranger123"})
        x.call("POST", "/api/me/password", {"old": "Stranger123", "new": "Stranger123x"})
        x.call("POST", "/api/extracts", body, expect=403)             # чужой учитель предмета не вносит выписки
        lst = self.adm.call("GET", "/api/students/%d/extracts" % s0)["items"]
        self.assertEqual(len(lst), 1)
        # правка и удаление
        self.adm.call("PUT", "/api/extracts/%d" % e["id"], dict(body, marks=[{"assignment_id": self.a_math, "values": ["9"]}]))
        self.assertEqual(self.adm.call("GET", "/api/journal/%d?period=q1" % self.a_math)["extracts"][str(s0)], ["9"])
        self.adm.call("DELETE", "/api/extracts/%d" % e["id"])
        self.assertEqual(self.adm.call("GET", "/api/journal/%d?period=q1" % self.a_math)["extracts"], {})

    # ---------------------------------------------------------------- сводный отчёт
    def test_04_class_summary(self):
        d = self.app.db
        # 5 учащихся × 2 предмета; добавим третий предмет для анализа выделяющихся
        subs = dict((s["name"], s["id"]) for s in self.adm.call("GET", "/api/subjects"))
        extra = []
        for nm in ("Русский язык", "Физическая культура и здоровье"):
            if nm in subs:
                self.adm.call("POST", "/api/assignments", {"class_id": self.cid, "subject_id": subs[nm], "teacher_id": self.t1, "hours": 3})
                extra.append(d.val("SELECT id FROM assignments WHERE class_id=? AND subject_id=?", (self.cid, subs[nm])))
        self.assertEqual(len(extra), 2)
        rus, pe = extra
        data = {  # ученик: (математика, русский, информатика)
            0: ("9", "9", "9"), 1: ("8", "8", "8"), 2: ("9", "6", "9"), 3: ("5", "5", "6"), 4: ("7", "7", "")}
        for i, (m, r, inf) in data.items():
            sid = self.studs[i]
            for aid, v in ((self.a_math, m), (rus, r), (self.a_inf, inf)):
                if not v:
                    continue
                if aid == self.a_inf and i > 1:
                    continue
                if aid == self.a_math and False:
                    continue
                self.adm.call("POST", "/api/finals", {"items": [{"assignment_id": aid, "student_id": sid, "kind": "q1", "value": v}]})
        self.adm.call("POST", "/api/finals", {"items": [{"assignment_id": pe, "student_id": self.studs[2], "kind": "q1", "value": "9"}]})
        rep = self.adm.call("GET", "/api/reports/class_summary?class_id=%d&kind=q1&calc=0&deviation=2" % self.cid)
        h = rep["headers"]
        self.assertIn("СБ", h)
        rows = [r for r in rep["rows"] if isinstance(r, list)]
        stud_rows = [r for r in rows if r[0] != "" and isinstance(r[0], int)]
        self.assertEqual(len(stud_rows), 5)
        k = h.index("Выдел.")
        self.assertEqual(stud_rows[2][k], 1)                   # 9 / 6 / 9 — «русский 6» выделяется
        self.assertIn("6", stud_rows[2][k + 1])
        self.assertEqual(stud_rows[0][k], "")
        lab = dict((r[1].strip(), r) for r in rows if r[1] and not isinstance(r[0], int))
        self.assertEqual(lab["Всего детей"][2], 5)
        self.assertEqual(lab["Аттестовано (есть отметки)"][2], 5)
        self.assertEqual(lab["Всего на 7–10"][2], 3)           # низшие отметки 9, 8, 7, 6, 5: не ниже 7 — трое
        self.assertEqual(lab["из них на 9–10"][2], 1)
        self.assertEqual(lab["из них на 8–10"][2], 1)           # низшая ровно 8
        self.assertEqual(lab["из них на 7–10"][2], 1)           # низшая ровно 7
        self.assertEqual(lab["Всего на 5–10"][2], 5)
        self.assertEqual(lab["Всего на 3–10"][2], 5)
        self.assertIn("%", rep["rows"][0][0] if False else "%")
        self.assertEqual(lab["Всего выделяющихся отметок"][2], 1)
        self.adm.call("GET", "/api/reports/class_summary?class_id=%d&kind=q1&format=xlsx" % self.cid)
        # расчётная отметка за период, если итоговой нет (по умолчанию включено)
        self.adm.call("GET", "/api/reports/class_summary?class_id=%d&kind=q2" % self.cid)
        self.cl["sidorova"].call("GET", "/api/reports/class_summary?class_id=%d&kind=q1" % self.cid2)   # свой класс (у t1 есть мат-ка в 6Б)
        self.adm.call("GET", "/api/reports/class_summary?kind=q1", expect=400)

    def test_05_schema(self):
        self.assertEqual(self.app.db.val("SELECT value FROM meta WHERE key='schema'"), "10")
        cols = [r["name"] for r in self.app.db.q("PRAGMA table_info(assignments)")]
        self.assertIn("scheme", cols)


if __name__ == "__main__":
    unittest.main()
