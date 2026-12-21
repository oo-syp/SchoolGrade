# -*- coding: utf-8 -*-
"""SchoolGrade 1.7.4: двойные отметки (9/8), номера ПК и план кабинета, миграция 9 -> 10."""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_pulse as T  # noqa: E402
from schoolgrade import grading as G, db as DB  # noqa: E402

DAY = T.DAY


class DualGrading(unittest.TestCase):
    def setUp(self):
        G.configure({"grade_scale": 10})

    def test_normalize(self):
        for raw in ("9/8", "9.8", "9,8", " 9 / 8 "):
            self.assertEqual(G.normalize(raw, "current", dual=True), "9/8")
        self.assertEqual(G.normalize("10/9", "final", dual=True), "10/9")
        self.assertEqual(G.normalize("7", "current", dual=True), "7")
        self.assertEqual(G.normalize("н", "current", dual=True), "н")
        self.assertEqual(G.normalize("н/а", "final", dual=True), "н/а")      # не путать с двойной отметкой
        with self.assertRaises(ValueError):
            G.normalize("9/8", "current")                                    # не включено у предмета
        with self.assertRaises(ValueError):
            G.normalize("11/8", "current", dual=True)
        with self.assertRaises(ValueError):
            G.normalize("0/8", "final", dual=True)

    def test_calculations(self):
        self.assertEqual(G.points("9/8"), [9, 8])
        self.assertEqual(G.points("н/а"), [])
        self.assertEqual(G.expand(["8", "9/8", "н", "зач."]), [8, 9, 8])
        # пример из задания: годовая 8, экзамен 8/9 -> (8+8+9)/3 = 8,33 -> 8
        f = G.suggest_final_mark("8", "8/9")
        self.assertEqual((f["value"], f["avg"], f["count"]), ("8", 8.33, 3))
        self.assertEqual(G.suggest_final_mark("9", "10/10")["value"], "10")     # 29/3 = 9,67
        self.assertIsNone(G.suggest_final_mark("8", ""))
        s = G.suggest_period_mark(["6", "7/8", "5"], hours_per_week=3)
        self.assertEqual((s["count"], s["avg"], s["value"]), (4, 6.5, "7"))
        st = G.stats(["9/8", "8"])
        self.assertEqual(st["count"], 3)
        self.assertEqual(st["by_point"][8], 2)
        self.assertEqual(G.student_level(["9/3", "8"]), "sat")              # по самой низкой отметке
        self.assertEqual(G.suggest_year_mark([{"value": "8"}, {"value": "8/9"}])["value"], "8")

    def test_five_point_scale(self):
        G.configure({"grade_scale": 5})
        try:
            self.assertEqual(G.normalize("5.4", "current", dual=True), "5/4")
            with self.assertRaises(ValueError):
                G.normalize("6/4", "current", dual=True)
        finally:
            G.configure({"grade_scale": 10})


class Api174(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        T.PulseTest.setUpClass.__func__(cls)
        G.configure({"grade_scale": 10})

    @classmethod
    def tearDownClass(cls):
        T.PulseTest.tearDownClass.__func__(cls)

    def lesson(self, aid, date=DAY, who=None):
        return (who or self.c).call("POST", "/api/journal/%d/lessons" % aid, {"date": date, "topic": "Тема"})["id"]

    # ------------------------------------------------------------ двойные отметки
    def test_01_dual_toggle_rights(self):
        a = self.a_math
        self.cl["sidorova"].call("PUT", "/api/assignments/%d/dual" % a, {"dual": True}, expect=403)   # учитель предмета — нет
        self.cl["dir"].call("PUT", "/api/assignments/%d/dual" % a, {"dual": True})                   # завуч — да
        self.cl["kozlov"].call("PUT", "/api/assignments/%d/dual" % a, {"dual": False})               # кл. рук. 6А — да
        self.cl["kozlov"].call("PUT", "/api/assignments/%d/dual" % self.a_math2, {"dual": True}, expect=403)   # чужой класс
        r = self.c.call("PUT", "/api/assignments/%d/dual" % a, {"dual": True})
        self.assertTrue(r["dual"])
        log = self.app.db.q("SELECT details FROM audit WHERE action='dual_marks' ORDER BY id")
        self.assertGreaterEqual(len(log), 3)

    def test_02_dual_marks_and_finals(self):
        a, s = self.a_math, self.studs[0]
        self.c.call("PUT", "/api/assignments/%d/dual" % a, {"dual": True})
        lid = self.lesson(a)
        r = self.cl["sidorova"].call("POST", "/api/marks", {"items": [{"lesson_id": lid, "student_id": s, "value": "9,8"}]})
        self.assertEqual(r["saved"][0]["value"], "9/8")
        J = self.c.call("GET", "/api/journal/%d?period=q2" % a)
        self.assertEqual(J["marks"]["%d_%d" % (lid, s)], "9/8")
        self.assertTrue(J["can_dual"])
        self.assertEqual(J["suggest"][str(s)]["count"] if str(s) in J["suggest"] else J["suggest"][s]["count"], 2)
        # итоговая по годовой и экзаменационной
        self.c.call("POST", "/api/finals", {"items": [{"assignment_id": a, "student_id": s, "kind": "year", "value": "8"},
                                                      {"assignment_id": a, "student_id": s, "kind": "exam", "value": "8.9"}]})
        F = self.c.call("GET", "/api/finals/%d" % a)
        row = [x for x in F["rows"] if x["id"] == s][0]
        self.assertEqual(row["finals"]["exam"]["value"], "8/9")
        self.assertEqual(row["suggest"]["final"]["value"], "8")
        self.assertEqual(row["suggest"]["final"]["avg"], 8.33)
        # выключение не стирает выставленные отметки, но новые двойные не принимаются
        off = self.c.call("PUT", "/api/assignments/%d/dual" % a, {"dual": False})
        self.assertGreaterEqual(off["kept"], 2)
        J = self.c.call("GET", "/api/journal/%d?period=q2" % a)
        self.assertEqual(J["marks"]["%d_%d" % (lid, s)], "9/8")
        self.c.call("POST", "/api/marks", {"items": [{"lesson_id": lid, "student_id": self.studs[1], "value": "7/6"}]}, expect=400)
        # в другом предмете (не включено) — отказ
        self.c.call("POST", "/api/marks", {"items": [{"lesson_id": self.lesson(self.a_math2), "student_id": self.other_stud, "value": "9/8"}]},
                    expect=400)

    # ------------------------------------------------------------ план кабинета
    def test_03_room_plan(self):
        rid = self.c.call("POST", "/api/classrooms", {"name": "Каб. 27 (информатика)", "short": "27", "kind": "computer"})["id"]
        plan = {"w": 10, "h": 7, "items": [{"t": "pc", "x": 0, "y": 1.5, "label": "INF1-1"}, {"t": "pc", "x": 0, "y": 2.5, "label": "INF1-2"},
                                          {"t": "teacher", "x": 8, "y": 1, "w": 1.5, "label": "Учитель"}, {"t": "board", "x": 3, "y": 0, "w": 4, "h": 0.5},
                                          {"t": "pc", "x": 99, "y": 99, "label": "INF1-3"}, {"t": "bogus", "x": 1, "y": 1}]}
        r = self.c.call("PUT", "/api/classrooms/%d/plan" % rid, {"plan": plan})
        self.assertEqual(r["pcs"], 4)
        got = self.c.call("GET", "/api/classrooms/%d/plan" % rid)["plan"]
        self.assertEqual(len(got["items"]), 5)                                   # неизвестный тип отброшен
        far = [o for o in got["items"] if o["label"] == "INF1-3"][0]
        self.assertEqual((far["x"], far["y"]), (9, 6))                          # прижат к границам
        bad = dict(plan, items=plan["items"][:2] + [{"t": "pc", "x": 3, "y": 3, "label": "INF1-1"}])
        self.c.call("PUT", "/api/classrooms/%d/plan" % rid, {"plan": bad}, expect=400)   # одинаковые обозначения
        self.cl["sidorova"].call("PUT", "/api/classrooms/%d/plan" % rid, {"plan": plan}, expect=403)
        rooms = self.c.call("GET", "/api/classrooms")["items"]
        self.assertTrue([x for x in rooms if x["id"] == rid][0]["has_plan"])
        self.assertNotIn("plan", rooms[0])
        type(self).room = rid

    # ------------------------------------------------------------ рассадка
    def test_04_seating(self):
        a = self.a_inf                     # подгруппа из двух учащихся, учитель Козлов
        s1, s2 = self.studs[0], self.studs[1]
        P = self.cl["kozlov"].call("GET", "/api/assignments/%d/pcs?room_id=%d" % (a, self.room))
        self.assertEqual([x["id"] for x in P["students"]], [s1, s2])
        self.assertTrue(P["can_edit"])
        self.cl["kozlov"].call("PUT", "/api/assignments/%d/pcs" % a, {"room_id": self.room, "seats": {str(s1): "INF1-1", str(s2): "INF1-1"}})
        P = self.cl["kozlov"].call("GET", "/api/assignments/%d/pcs" % a)
        self.assertEqual(P["room"]["id"], self.room)                            # кабинет запомнен у нагрузки
        self.assertEqual(P["seats"], {str(s1): "INF1-1", str(s2): "INF1-1"})   # один ПК — двум учащимся
        self.cl["sidorova"].call("PUT", "/api/assignments/%d/pcs" % a, {"seats": {str(s1): "X"}}, expect=403)
        self.cl["kozlov"].call("PUT", "/api/assignments/%d/pcs" % a, {"seats": {str(self.studs[3]): "X"}}, expect=400)  # не в подгруппе
        self.cl["kozlov"].call("PUT", "/api/assignments/%d/pcs" % a, {"seats": {str(s1): "Я" * 21}}, expect=400)
        # замена на урок: заменяющий учитель Сидорова в день замены
        lid = self.lesson(a)
        self.cl["sidorova"].call("PUT", "/api/lessons/%d/pcs" % lid, {"seats": {str(s2): "INF1-2"}}, expect=403)
        self.app.db.ex("INSERT INTO substitutions(date,lesson_no,assignment_id,absent_id,substitute_id) VALUES(?,?,?,?,?)",
                       (DAY, 2, a, self.t2, self.t1))
        self.cl["sidorova"].call("PUT", "/api/lessons/%d/pcs" % lid, {"seats": {str(s2): "INF1-2"}})
        L = self.cl["sidorova"].call("GET", "/api/assignments/%d/pcs?lesson_id=%d" % (a, lid))
        self.assertEqual(L["lesson"]["seats"], {str(s2): "INF1-2"})
        self.assertTrue(L["lesson"]["can_edit"])
        J = self.c.call("GET", "/api/journal/%d?period=q2" % a)
        self.assertTrue(J["pcs"]["show"])
        self.assertEqual(J["pcs"]["seats"][str(s1)], "INF1-1")
        self.assertEqual(J["pcs"]["lesson"]["%d_%d" % (lid, s2)], "INF1-2")
        # пустое значение снимает замену на урок
        self.cl["sidorova"].call("PUT", "/api/lessons/%d/pcs" % lid, {"seats": {str(s2): ""}})
        self.assertEqual(self.c.call("GET", "/api/journal/%d?period=q2" % a)["pcs"]["lesson"], {})

    def test_05_switch_off(self):
        self.c.call("PUT", "/api/rules", {"pc_numbers": False})
        try:
            self.assertIsNone(self.c.call("GET", "/api/journal/%d?period=q2" % self.a_inf)["pcs"])
            self.cl["kozlov"].call("GET", "/api/assignments/%d/pcs" % self.a_inf, expect=400)
            self.cl["kozlov"].call("PUT", "/api/assignments/%d/pcs" % self.a_inf, {"seats": {}}, expect=400)
            # рассадка не стирается
            self.assertTrue(self.app.db.val("SELECT COUNT(*) FROM pc_seats WHERE assignment_id=?", (self.a_inf,)))
        finally:
            self.c.call("PUT", "/api/rules", {"pc_numbers": True})
        self.assertTrue(self.c.call("GET", "/api/me")["rules"]["pc_numbers"])


class Migration174(unittest.TestCase):
    def test_9_to_10(self):
        tmp = tempfile.mkdtemp()
        try:
            path = os.path.join(tmp, "old.db")
            d = DB.Database(path)
            d.close()
            con = sqlite3.connect(path)          # имитируем базу 1.7.3 (схема 9) без новых колонок и таблиц
            con.execute("DROP TABLE pc_seats")
            con.execute("DROP TABLE lesson_pcs")
            con.execute("CREATE TABLE a2 AS SELECT id, class_id, subject_id, teacher_id, group_name, hours, eval_type, scheme FROM assignments")
            con.execute("DROP TABLE assignments")
            con.execute("ALTER TABLE a2 RENAME TO assignments")
            con.execute("CREATE TABLE r2 AS SELECT id, name, short, capacity, kind, sort, active FROM classrooms")
            con.execute("DROP TABLE classrooms")
            con.execute("ALTER TABLE r2 RENAME TO classrooms")
            con.execute("UPDATE meta SET value='9' WHERE key='schema'")
            con.commit()
            con.close()
            d = DB.Database(path)
            cols = [r["name"] for r in d.q("PRAGMA table_info(assignments)")]
            self.assertIn("dual", cols)
            self.assertIn("pc_room_id", cols)
            self.assertIn("plan", [r["name"] for r in d.q("PRAGMA table_info(classrooms)")])
            self.assertEqual(d.val("SELECT value FROM meta WHERE key='schema'"), "10")
            d.q("SELECT * FROM pc_seats")
            d.q("SELECT * FROM lesson_pcs")
            d.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
