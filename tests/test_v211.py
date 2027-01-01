# -*- coding: utf-8 -*-
"""2.1: предметы учреждения и справочник предметов (ref_code), подсказки из справочников в карточках."""
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from schoolgrade import main as M, server as S, subjref as SR, plans  # noqa: E402
from schoolgrade import api as A  # noqa: E402
from test_v13 import Client  # noqa: E402
import test_pulse as T  # noqa: E402


class Subj21(unittest.TestCase):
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
        c.call("PUT", "/api/org_type", {"org_type": "secondary", "country": "BY", "name": "Школа 1"})
        c.call("POST", "/api/years", {"start_year": 2026})

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def q(self, sql, a=()):
        return self.app.db.q(sql, a)

    # ------------------------------------------------------------ справочник: названия
    def test_01_plan_names_are_in_refs(self):
        names = set(A.refs().names("subjects", "BY"))
        norm = set(SR.norm_name(n) for n in names)
        for nm in plans.all_plan_subjects():
            self.assertIn(SR.norm_name(nm), norm, nm)
        for nm in ("Белорусский язык", "Белорусская литература", "Мая Радзіма – Беларусь"):
            self.assertIn(nm, names)
        self.assertNotIn("Беларуская мова", names)

    def test_02_norm(self):
        self.assertEqual(SR.norm_name("  МАТЕМАТИКА "), SR.norm_name("математика"))
        self.assertEqual(SR.norm_name("Мая Радзiма – Беларусь"), SR.norm_name("Мая Радзіма – Беларусь"))
        self.assertEqual(SR.norm_name("Ёлка"), SR.norm_name("елка"))

    # ------------------------------------------------------------ привязка существующих
    def test_03_existing_subjects_are_bound_by_name(self):
        db = self.app.db
        before = db.val("SELECT COUNT(*) FROM subjects")
        self.assertGreater(before, 10)
        ids = {}
        for nm in ("  математика ", "Мая Радзiма – Беларусь", "Кружок робототехники"):
            ids[nm] = db.ex("INSERT INTO subjects(name,short,sort,category) VALUES(?,?,?,'subject')", (nm, "", 900))
        rows = self.c.call("GET", "/api/subjects")
        by = dict((r["id"], r) for r in rows)
        self.assertEqual(len(rows), before + 3)                                    # ничего не удалено и не добавлено
        m = by[ids["  математика "]]
        self.assertEqual(m["name"], "  математика ")                              # название не менялось
        self.assertTrue(m["in_refs"] and m["ref_code"].startswith("subj."))
        self.assertTrue(by[ids["Мая Радзiма – Беларусь"]]["in_refs"])
        self.assertFalse(by[ids["Кружок робототехники"]]["in_refs"])
        self.assertTrue(all(r["in_refs"] for r in rows if r["id"] not in (ids["Кружок робототехники"],)))   # предметы плана привязаны
        un = self.c.call("GET", "/api/subjects/unbound")["subjects"]
        self.assertEqual([x["name"] for x in un], ["Кружок робототехники"])

    def test_04_manual_bind_and_unbind(self):
        sid = [x["id"] for x in self.c.call("GET", "/api/subjects/unbound")["subjects"]][0]
        with self.assertRaises(Exception):
            self.c.call("PUT", "/api/subjects/%d/bind" % sid, {"name": "Нет такого предмета"})
        self.c.call("PUT", "/api/subjects/%d/bind" % sid, {"name": "Информатика"})
        row = [r for r in self.c.call("GET", "/api/subjects") if r["id"] == sid][0]
        self.assertTrue(row["in_refs"])
        self.assertEqual(row["name"], "Кружок робототехники")
        self.c.call("PUT", "/api/subjects/%d/bind" % sid, {"code": ""})
        self.assertEqual(self.c.call("GET", "/api/subjects/unbound")["subjects"][0]["id"], sid)
        self.c.call("PUT", "/api/subjects/%d" % sid, {"name": "Кружок робототехники", "short": "Робот."})   # имя не менялось
        self.assertEqual(self.c.call("GET", "/api/subjects/unbound")["subjects"][0]["id"], sid)

    # ------------------------------------------------------------ создание предмета
    def test_05_create_from_refs_and_free_text(self):
        r = self.c.call("POST", "/api/subjects", {"name": "Адаптивная физическая культура", "category": "subject", "eval_type": "points", "sort": 500})
        self.assertTrue(r["in_refs"])
        row = self.q("SELECT * FROM subjects WHERE id=?", (r["id"],))[0]
        self.assertTrue(row["ref_code"])
        r = self.c.call("POST", "/api/subjects", {"name": "Шахматы для начинающих", "category": "subject", "eval_type": "points", "sort": 500})
        self.assertFalse(r["in_refs"])                                           # свободный текст разрешён, но помечается
        self.assertEqual(self.q("SELECT ref_code FROM subjects WHERE id=?", (r["id"],))[0]["ref_code"], "")
        r2 = self.c.call("PUT", "/api/subjects/%d" % r["id"], {"name": "Физика"})
        self.assertTrue(r2["in_refs"])

    def test_06_custom_refs_item_binds(self):
        code = A.refs().add_custom("subjects", "Краеведение школы")
        r = self.c.call("POST", "/api/subjects", {"name": "краеведение  школы", "category": "subject", "eval_type": "points", "sort": 500})
        self.assertTrue(r["in_refs"])
        self.assertEqual(self.q("SELECT ref_code FROM subjects WHERE id=?", (r["id"],))[0]["ref_code"], code)

    # ------------------------------------------------------------ типовой план не плодит дубли
    def test_07_autoload_reuses_existing(self):
        db = self.app.db
        cid = self.c.call("POST", "/api/classes", {"grade": 5, "letter": "А"})["id"]
        db.ex("UPDATE subjects SET name='МАТЕМАТИКА' WHERE name='Математика'")
        n = db.val("SELECT COUNT(*) FROM subjects")
        self.c.call("POST", "/api/classes/%d/autoload" % cid, {})
        names = [r["name"] for r in self.q("SELECT name FROM subjects")]
        self.assertEqual(len([x for x in names if x.lower() == "математика"]), 1)
        self.assertEqual(db.val("SELECT COUNT(*) FROM subjects"), n)

    # ------------------------------------------------------------ поля из справочников
    def test_08_dicts_and_new_fields(self):
        me = self.c.call("GET", "/api/me")
        for k in ("family_traits", "development_disorders", "disability_groups", "class_types",
                  "study_levels", "education_levels", "equipment"):
            self.assertTrue(me["dicts"][k], k)
        self.assertEqual(me["dicts"]["class_profiles"], [])            # список профилей в справочнике только для России
        cid = self.c.call("POST", "/api/classes", {"grade": 7, "letter": "Б", "profile": "гуманитарный", "class_type": "Вечерние классы",
                                                   "study_level": "Углубленный", "edu_level": "II ступень — базовое образование"})["id"]
        row = self.q("SELECT * FROM classes WHERE id=?", (cid,))[0]
        self.assertEqual((row["class_type"], row["study_level"], row["edu_level"]), ("Вечерние классы", "Углубленный", "II ступень — базовое образование"))
        self.c.call("PUT", "/api/classes/%d" % cid, {"study_level": "Базовый"})
        self.assertEqual(self.q("SELECT study_level FROM classes WHERE id=?", (cid,))[0]["study_level"], "Базовый")
        sid = self.c.call("POST", "/api/students", {"class_id": cid, "last_name": "Петров", "first_name": "Пётр",
                                                    "social": "Малообеспеченная; Замещающая", "dev_disorder": "нарушения зрения",
                                                    "disability_group": "ребёнок-инвалид"})["id"]
        raw = self.q("SELECT dev_disorder, disability_group, social FROM students WHERE id=?", (sid,))[0]
        self.assertTrue(raw["dev_disorder"].startswith("\x01sg1:"))              # чувствительные поля обфусцируются
        self.assertTrue(raw["disability_group"].startswith("\x01sg1:"))
        st = self.c.call("GET", "/api/students/%d" % sid)["student"]
        self.assertEqual((st["dev_disorder"], st["disability_group"]), ("нарушения зрения", "ребёнок-инвалид"))
        self.assertEqual(st["social"], "Малообеспеченная; Замещающая")

    def test_09_passport_equipment(self):
        r = self.c.call("GET", "/api/school")
        flat = [k for g in r["fields"] for k in g[1]]
        self.assertIn("Виды оборудования", flat)
        self.c.call("PUT", "/api/school", {"Виды оборудования": "Проектор; Принтер"})
        self.assertEqual(self.c.call("GET", "/api/school")["school"]["Виды оборудования"], "Проектор; Принтер")

    # ------------------------------------------------------------ миграция схемы
    def test_10_migration_from_schema_10(self):
        from schoolgrade.db import Database, SCHEMA_VERSION
        self.assertEqual(SCHEMA_VERSION, 11)
        p = os.path.join(tempfile.mkdtemp(), "old.db")
        d = Database(p)
        d.ex("INSERT INTO subjects(name,short,sort,category) VALUES('Математика','',1,'subject')")
        d.ex("INSERT INTO students(last_name,first_name,social) VALUES('Иванов','Иван','многодетная')")
        d.conn.close()
        con = sqlite3.connect(p)                                                   # превращаем базу в «2.0.0»
        con.execute("UPDATE meta SET value='10' WHERE key='schema'")
        for t, c in (("subjects", "ref_code"), ("students", "dev_disorder"), ("students", "disability_group"),
                     ("classes", "class_type"), ("classes", "study_level"), ("classes", "edu_level")):
            con.execute("ALTER TABLE %s DROP COLUMN %s" % (t, c))
        con.commit()
        con.close()
        d = Database(p)
        self.assertEqual(d.val("SELECT value FROM meta WHERE key='schema'"), "11")
        self.assertEqual(d.val("SELECT name FROM subjects"), "Математика")
        self.assertEqual(d.val("SELECT ref_code FROM subjects"), "")
        self.assertEqual(d.val("SELECT COUNT(*) FROM students"), 1)
        d.ex("UPDATE classes SET class_type='' WHERE 0")

    # ------------------------------------------------------------ интерфейс
    def test_11_ui(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception:
            self.skipTest("нет playwright")
        errors = []
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            page = br.new_context(viewport={"width": 1280, "height": 900}).new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            T.ui_login(page, self.base, "admin", "Secret123")
            # предметы: подсказка из справочника, свободный текст, предупреждение
            page.evaluate("location.hash='#/subjects'")
            page.wait_for_selector("text=Привязать к справочнику")          # «Кружок робототехники» не в справочнике
            self.assertIn("нет в справочнике", page.inner_text("main, #main, body"))
            page.click("button.pri:has-text('Предмет')")
            page.wait_for_selector(".modal input[list='dl-name']")
            opts = page.eval_on_selector_all("#dl-name option", "els => els.map(e => e.value)")
            self.assertIn("Адаптивная физическая культура" if "Адаптивная физическая культура" not in
                          [r["name"] for r in self.q("SELECT name FROM subjects")] else "Белорусская литература (интеграция)", opts)
            self.assertNotIn("Математика", opts)                           # уже созданные предметы в подсказке не показываются
            page.fill(".modal input[list='dl-name']", "Юный шахматист")
            page.click(".modal button.pri")
            page.wait_for_selector("text=нет в справочнике. Предмет сохранён")
            self.assertTrue(self.q("SELECT 1 FROM subjects WHERE name='Юный шахматист'"))
            page.wait_for_selector("text=Юный шахматист")
            # привязка вручную
            page.click("text=Привязать к справочнику")
            page.wait_for_selector(".modal input[list='dl-bind']")
            page.locator(".modal input[list='dl-bind']").first.fill("Информатика")
            page.click(".modal button.pri:has-text('Привязать')")
            page.wait_for_selector("text=Привязано: 1")
            # паспорт: оборудование из справочника
            page.evaluate("location.hash='#/school'")
            page.wait_for_selector("input[data-k='Виды оборудования']")
            page.select_option("input[data-k='Виды оборудования'] + select", "Бегущая строка")
            self.assertEqual(page.input_value("input[data-k='Виды оборудования']").split("; ")[-1], "Бегущая строка")
            # карточка учащегося: подсказки
            page.evaluate("location.hash='#/students'")
            page.wait_for_selector("text=Учащиеся")
            page.click("a:has-text('Петров')")
            page.wait_for_selector(".modal")
            txt = page.inner_text(".modal")
            for label in ("Нарушения развития", "Группа инвалидности", "Социальный статус / льготы"):
                self.assertIn(label, txt)
            self.assertEqual(page.input_value(".modal label:has-text('Нарушения развития') input"), "нарушения зрения")
            page.select_option(".modal label:has-text('Социальный статус') select", "Находится в СОП")
            self.assertTrue(page.input_value(".modal label:has-text('Социальный статус') input").endswith("Находится в СОП"))
            page.evaluate("document.querySelectorAll('.modal-bg').forEach(function (e) { e.remove(); })")
            page.evaluate("location.hash='#/classes'")
            page.wait_for_selector("text=Классы")
            page.click("button.pri:has-text('Класс')")
            page.wait_for_selector(".modal")
            txt = page.inner_text(".modal")
            for label in ("Тип класса", "Уровень изучения предметов", "Ступень образования"):
                self.assertIn(label, txt)
            br.close()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
