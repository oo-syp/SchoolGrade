# -*- coding: utf-8 -*-
"""SchoolGrade 2.0, этап 8: обмен с РИОС по шаблонам xlsx."""
import base64
import datetime as DT
import io
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from schoolgrade import main as M, server as S, xlsx, rios  # noqa: E402
from schoolgrade.rios_lists import TEMPLATES  # noqa: E402
from test_v13 import Client  # noqa: E402

TODAY = DT.date.today()
U1, U2, U3 = "1a2b3c4d-0000-4000-8000-000000000001", "1a2b3c4d-0000-4000-8000-000000000002", "1a2b3c4d-0000-4000-8000-0000000000aa"


def b64(data):
    return base64.b64encode(data).decode()


class RiosTest(unittest.TestCase):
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
        cls.s1 = c.call("POST", "/api/students", {"class_id": cls.a, "last_name": "Антонов", "first_name": "Иван", "middle_name": "Петрович",
                                                  "birth_date": "2014-03-14", "gender": "м", "health_group": "II", "language1": "русский"})["id"]
        cls.s2 = c.call("POST", "/api/students", {"class_id": cls.a, "last_name": "Борисова", "first_name": "Анна", "birth_date": "2014-05-02"})["id"]
        cls.s3 = c.call("POST", "/api/students", {"class_id": cls.a, "last_name": "Ёлкина", "first_name": "Мария", "birth_date": "2013-01-01"})["id"]
        cls.t1 = c.call("POST", "/api/staff", {"last_name": "Ковалёв", "first_name": "Пётр", "position": "учитель", "birth_date": "1980-02-02",
                                               "hire_date": "2005-08-25", "category": "высшая"})["id"]

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()
        cls.app.db.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_1_export_start(self):
        data = self.c.call("GET", "/api/rios/export?tpl=S_start")
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertIn("xl/worksheets/sheet1.xml", z.namelist())
        rows = xlsx.read_first_sheet(data)
        self.assertEqual(rows[0], TEMPLATES["S_start"]["headers"])
        self.assertEqual(len(rows), 4)
        self.assertEqual(rios.to_iso(rows[1][3]), "2014-03-14")        # дата — числом Excel
        # «О получающем ОСО»: параллель, ступень по умолчанию, список классов на отдельном листе
        data = self.c.call("GET", "/api/rios/export?tpl=S_oso")
        rows = xlsx.read_first_sheet(data)
        r = [x for x in rows if x[0] == "Антонов"][0]
        self.assertEqual(r[3], "7")
        self.assertEqual(r[4], "II ступень – базовое образование")
        wb = zipfile.ZipFile(io.BytesIO(data)).read("xl/workbook.xml").decode()
        self.assertIn('name="classTypes"', wb)
        st = self.c.call("GET", "/api/rios/export?tpl=S_do18")
        self.assertEqual([x for x in xlsx.read_first_sheet(st) if x[0] == "Антонов"][0][3], "2 группа здоровья")
        W = xlsx.read_first_sheet(self.c.call("GET", "/api/rios/export?tpl=W_start"))
        self.assertEqual(W[1][4], "основная работа")

    def test_2_import_start_with_ids(self):
        hd = TEMPLATES["S_start"]["headers"]
        rows = [["Антонов", "Иван", "Петрович", "2014-03-14", U1], ["Борисова", "Анна", "", "2014-05-02", U2],
                ["Елкина", "Мария", "", "2013-01-01", U3], ["Незнакомов", "Олег", "", "2012-12-12", "1a2b3c4d-0000-4000-8000-0000000000ff"]]
        data = rios.build_template("S_start", rows)
        self.assertEqual(xlsx.read_first_sheet(data)[0], hd)
        # не тот шаблон
        self.c.call("POST", "/api/rios/preview", {"tpl": "S_osn", "data": b64(data)}, expect=400)
        P = self.c.call("POST", "/api/rios/preview", {"tpl": "S_start", "data": b64(data)})
        by = {r["fio"]: r for r in P["rows"]}
        self.assertEqual(by["Антонов Иван Петрович"]["how"], "fio_birth")
        self.assertEqual(by["Елкина Мария"]["match"]["id"], self.s3)          # «ё» = «е»
        self.assertIsNone(by["Незнакомов Олег"]["match"])
        self.assertEqual(by["Антонов Иван Петрович"]["changes"][0]["key"], "uid")
        self.c.call("POST", "/api/rios/apply", {"token": P["token"]}, expect=400)          # без подтверждения
        r = self.c.call("POST", "/api/rios/apply", {"token": P["token"], "confirm": True, "skip": [3]})
        self.assertEqual(r["saved"], 2)                                                     # Борисова пропущена
        card = self.c.call("GET", "/api/rios/card/students/%d" % self.s1)
        self.assertEqual(card["uid"], U1)
        # ручное сопоставление: строка Борисовой → s2
        P = self.c.call("POST", "/api/rios/preview", {"tpl": "S_start", "data": b64(data)})
        self.assertEqual([r for r in P["rows"] if r["fio"] == "Антонов Иван Петрович"][0]["how"], "uid")
        row_b = [r for r in P["rows"] if r["fio"] == "Борисова Анна"][0]["row"]
        r = self.c.call("POST", "/api/rios/apply", {"token": P["token"], "confirm": True, "manual": {str(row_b): self.s2}})
        self.assertEqual(self.c.call("GET", "/api/rios/card/students/%d" % self.s2)["uid"], U2)

    def test_3_import_base_and_grade_mismatch(self):
        hd = TEMPLATES["S_oso"]["headers"]
        row = {h: "" for h in hd}
        row.update({"Фамилия": "Антонов", "Имя": "Иван", "Отчество": "Петрович", "Текущий класс (параллель)": "8",
                    "Форма получения образования": "очная дневная", "Обучение на дому": "Нет", "Дата зачисления": "01.09.2020", "Уникальный ID": U1})
        data = rios.build_template("S_oso", [[row[h] for h in hd]])
        P = self.c.call("POST", "/api/rios/preview", {"tpl": "S_oso", "data": b64(data)})
        self.assertEqual(P["mismatch"][0]["rios"], "8")
        ch = {c["label"]: c["new"] for c in P["rows"][0]["changes"]}
        self.assertEqual(ch["Форма получения образования"], "Очная дневная")            # приведено к списку
        self.assertEqual(ch["Дата зачисления"], "2020-09-01")
        self.assertNotIn("Текущий класс (параллель)", ch)
        self.c.call("POST", "/api/rios/apply", {"token": P["token"], "confirm": True})
        cls_now = self.app.db.val("SELECT c.grade FROM class_students cs JOIN classes c ON c.id=cs.class_id WHERE cs.student_id=?", (self.s1,))
        self.assertEqual(cls_now, 7)                                                         # класс не меняется
        v = self.c.call("GET", "/api/rios/card/students/%d" % self.s1)["values"]
        self.assertEqual(v["Обучение на дому"], "Нет")
        # поля обычной карточки: пол и ИН заменяются (до 18 / основные сведения)
        hd = TEMPLATES["S_osn"]["headers"]
        data = rios.build_template("S_osn", [["Борисова", "Анна", "", "женский", "5140514A001PB1", "Республика Беларусь", U2]])
        P = self.c.call("POST", "/api/rios/preview", {"tpl": "S_osn", "data": b64(data)})
        keys = {c["key"] for c in P["rows"][0]["changes"]}
        self.assertIn("col:gender", keys)
        self.assertIn("col:personal_no", keys)
        self.c.call("POST", "/api/rios/apply", {"token": P["token"], "confirm": True})
        st = self.c.call("GET", "/api/students/%d" % self.s2)["student"]
        self.assertEqual((st["gender"], st["personal_no"]), ("ж", "5140514A001PB1"))
        enc = self.app.db.val("SELECT extra FROM students WHERE id=?", (self.s2,))
        self.assertNotIn("Республика", enc)                                                  # extra зашифрован
        # повторная загрузка того же — изменений нет
        P = self.c.call("POST", "/api/rios/preview", {"tpl": "S_osn", "data": b64(data)})
        self.assertEqual(P["rows"][0]["changes"], [])

    def test_4_staff_card_and_departed(self):
        self.c.call("PUT", "/api/rios/card/staff/%d" % self.t1, {"uid": U1, "values": {"Форма трудоустройства": "работа по совместительству",
                                                                                     "Совместительство: Текущая должность": "учитель", "Дата увольнения": "10.12.2026",
                                                                                     "Причина увольнения": "по соглашению сторон", "Неизвестное": "x"}})
        card = self.c.call("GET", "/api/rios/card/staff/%d" % self.t1)
        self.assertEqual(card["values"]["Дата увольнения"], "2026-12-10")
        self.assertNotIn("Неизвестное", card["values"])
        rows = xlsx.read_first_sheet(self.c.call("GET", "/api/rios/export?tpl=W_sovm"))
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(xlsx.read_first_sheet(self.c.call("GET", "/api/rios/export?tpl=W_osnrab"))), 1)
        # такой же ID у другого — нельзя
        t2 = self.c.call("POST", "/api/staff", {"last_name": "Новиков", "first_name": "Иван"})["id"]
        self.c.call("PUT", "/api/rios/card/staff/%d" % t2, {"uid": U1}, expect=400)
        self.c.call("PUT", "/api/staff/%d" % self.t1, {"last_name": "Ковалёв", "first_name": "Пётр", "active": False})
        d = (TODAY - DT.timedelta(days=2)).isoformat()
        self.c.call("POST", "/api/classes/%d/leave" % self.a, {"student_id": self.s3, "date": d, "left_school": True, "reason": "переезд"})
        D = self.c.call("GET", "/api/rios/departed?since=2026-01-01")
        kinds = sorted(r[0] for r in D["rows"])
        self.assertEqual(kinds, ["Обучающийся", "Работник"])
        self.assertTrue(any(r[6] == "переезд" for r in D["rows"]))
        S_ = self.c.call("GET", "/api/rios")
        self.assertEqual(S_["students"]["with_uid"], 2)                                       # Ёлкина выбыла
        self.assertEqual([s["tpl"] for s in S_["students"]["steps"]][0], "S_start")

    def test_5_create_missing(self):
        U4, U5 = "1a2b3c4d-0000-4000-8000-000000000004", "1a2b3c4d-0000-4000-8000-000000000005"
        data = rios.build_template("S_start", [["Новикова", "Ольга", "Игоревна", "15.06.2014", U4]])
        P = self.c.call("POST", "/api/rios/preview", {"tpl": "S_start", "data": b64(data)})
        row = P["rows"][0]
        self.assertIsNone(row["match"])
        self.assertIn(self.a, [c["id"] for c in P["classes"]])
        # без класса учащегося не создаём
        r = self.c.call("POST", "/api/rios/apply", {"token": P["token"], "confirm": True, "manual": {str(row["row"]): "new"}})
        self.assertEqual(r["created"], 0)
        P = self.c.call("POST", "/api/rios/preview", {"tpl": "S_start", "data": b64(data)})
        r = self.c.call("POST", "/api/rios/apply", {"token": P["token"], "confirm": True, "manual": {str(row["row"]): "new"},
                                                    "create": {str(row["row"]): self.a}})
        self.assertEqual(r["created"], 1)
        st = self.c.call("GET", "/api/classes/%d/students" % self.a)
        st = st.get("students", st) if isinstance(st, dict) else st
        n = [x for x in st if x["last_name"] == "Новикова"]
        self.assertEqual(len(n), 1)
        card = self.c.call("GET", "/api/rios/card/students/%d" % n[0]["id"])
        self.assertEqual(card["uid"], U4)
        # повторная загрузка того же файла находит её по ID, дубля нет
        P = self.c.call("POST", "/api/rios/preview", {"tpl": "S_start", "data": b64(data)})
        self.assertEqual(P["rows"][0]["how"], "uid")
        # специалист создаётся без класса
        data = rios.build_template("W_start", [["Сидоров", "Олег", "", "01.01.1990", "основная работа", "25.08.2020", U5]])
        P = self.c.call("POST", "/api/rios/preview", {"tpl": "W_start", "data": b64(data)})
        r = self.c.call("POST", "/api/rios/apply", {"token": P["token"], "confirm": True, "manual": {str(P["rows"][0]["row"]): "new"}})
        self.assertEqual(r["created"], 1)
        staff = self.c.call("GET", "/api/staff")
        staff = staff.get("staff", staff) if isinstance(staff, dict) else staff
        sd = [x for x in staff if x["last_name"] == "Сидоров"][0]
        self.assertEqual(sd.get("hire_date"), "2020-08-25")
        self.assertEqual(sd.get("birth_date"), "1990-01-01")


if __name__ == "__main__":
    unittest.main()
