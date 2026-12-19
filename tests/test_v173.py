# -*- coding: utf-8 -*-
"""SchoolGrade 1.7.3: импорт сотрудников (учителей) из Excel/CSV."""
import base64
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_pulse as T  # noqa: E402
from schoolgrade import xlsx, staffimport as SI  # noqa: E402


def b64(b):
    return base64.b64encode(b).decode("ascii")


class StaffImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        T.PulseTest.setUpClass.__func__(cls)
        cls.adm = T.Client(cls.base)
        cls.adm.call("POST", "/api/login", {"login": "admin", "password": "Secret123"})

    @classmethod
    def tearDownClass(cls):
        T.PulseTest.tearDownClass.__func__(cls)

    def imp(self, rows, name="s.xlsx", **kw):
        data = xlsx.build([{"name": "Лист", "headers": rows[0], "rows": rows[1:]}])
        d = {"filename": name, "data": b64(data)}
        d.update(kw)
        return self.adm.call("POST", "/api/staff/import", d)

    def test_01_preview_and_commit(self):
        rows = [["ФИО", "Должность", "Предметы", "Дата рождения", "Дата приёма", "Пол", "Телефон", "E-mail"],
                ["Соколова Анна Ивановна", "Учитель", "Химия, биология", "14.02.1984", "01.09.2008", "Женский", "+375291112233", "sokolova@school.by"],
                ["Лебедев Олег", "Учитель", "История", "1970-05-03", "", "м", "", "не почта"],
                ["", "Учитель", "", "", "", "", "", ""],
                ["Соколова Анна Ивановна", "Дубль", "", "", "", "", "", ""]]
        r = self.imp(rows)
        self.assertTrue(r["header"])
        self.assertEqual(r["counts"], {"new": 2, "exists": 0, "dup": 1, "error": 1})
        st = [x["status"] for x in r["rows"]]
        self.assertEqual(st, ["new", "new", "error", "dup"])      # строка без фамилии — ошибка, повтор — пропуск
        sok = r["rows"][0]["rec"]
        self.assertEqual((sok["last_name"], sok["first_name"], sok["middle_name"]), ("Соколова", "Анна", "Ивановна"))
        self.assertEqual(sok["birth_date"], "1984-02-14")
        self.assertEqual(sok["gender"], "ж")
        self.assertTrue(r["rows"][1]["warns"])             # неверная почта
        before = len(self.adm.call("GET", "/api/staff"))
        c = self.imp(rows, commit=True)
        self.assertEqual((c["added"], c["updated"], c["skipped"]), (2, 0, 2))
        after = self.adm.call("GET", "/api/staff")
        self.assertEqual(len(after), before + 2)
        names = [s["last_name"] for s in after]
        self.assertIn("Соколова", names)
        self.assertIn("Лебедев", names)

    def test_02_existing_skip_and_update(self):
        rows = [["Фамилия", "Имя", "Отчество", "Должность", "Категория", "Телефон"],
                ["Кузнецова", "Ольга", "Павловна", "Учитель", "высшая", ""]]
        self.imp(rows, commit=True)
        rows2 = [["Фамилия", "Имя", "Отчество", "Должность", "Категория", "Телефон"],
                 ["кузнецова", "ольга", "павловна", "Завуч", "", "+375291234567"]]
        r = self.imp(rows2)
        self.assertEqual(r["rows"][0]["status"], "exists")
        c = self.imp(rows2, commit=True)                   # по умолчанию существующих пропускаем
        self.assertEqual((c["added"], c["updated"], c["skipped"]), (0, 0, 1))
        c = self.imp(rows2, commit=True, existing="update")
        self.assertEqual((c["added"], c["updated"], c["skipped"]), (0, 1, 0))
        s = [x for x in self.adm.call("GET", "/api/staff") if x["last_name"] == "Кузнецова"]
        self.assertEqual(len(s), 1)
        self.assertEqual(s[0]["position"], "Завуч")
        self.assertEqual(s[0]["category"], "высшая")        # пустая ячейка не стирает данные
        self.assertEqual(s[0]["phone"], "+375291234567")

    def test_03_csv_without_header_and_excel_dates(self):
        csv_data = "Орлова Нина Сергеевна;Учитель;Музыка\nВолков Иван;Учитель;ИЗО\n".encode("cp1251")
        r = self.adm.call("POST", "/api/staff/import", {"filename": "list.csv", "data": b64(csv_data)})
        self.assertFalse(r["header"])
        self.assertEqual([x["status"] for x in r["rows"]], ["new", "new"])
        self.assertEqual(r["rows"][0]["rec"]["subjects_text"], "Музыка")
        self.assertEqual(SI._date("45000")[0], "2023-03-15")
        self.assertEqual(SI._date("5.1.85")[0], "1985-01-05")
        self.assertTrue(SI._date("вчера")[1])

    def test_04_template_and_rights(self):
        raw = self.adm.call("GET", "/api/staff/import/template")
        self.assertEqual(raw[:2], b"PK")
        rows = xlsx.read_first_sheet(raw)
        self.assertIn("Фамилия", [str(c) for c in rows[0]])
        r = self.adm.call("POST", "/api/staff/import", {"filename": "t.xlsx", "data": b64(raw)})   # шаблон читается обратно
        self.assertEqual(r["counts"]["error"], 0)
        self.adm.call("POST", "/api/staff/import", {"filename": "x.xlsx", "data": ""}, expect=400)
        self.adm.call("POST", "/api/staff/import", {"filename": "x.pdf", "data": b64(b"%PDF-1.4")}, expect=400)
        anon = T.Client(self.base)
        anon.call("POST", "/api/staff/import", {"filename": "x.csv", "data": b64(b"a;b")}, expect=401)

    def test_05_ui_import_dialog(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception:
            self.skipTest("нет playwright")
        import tempfile
        rows = [["ФИО", "Должность", "Предметы"], ["Тестова Вера Ильинична", "Учитель", "Литература"], ["Тестов Павел", "Учитель", "Труд"]]
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "teachers.xlsx")
        with open(path, "wb") as f:
            f.write(xlsx.build([{"name": "Лист", "headers": rows[0], "rows": rows[1:]}]))
        errors = []
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            page = br.new_context(viewport={"width": 1280, "height": 800}).new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            T.ui_login(page, self.base, "admin", "Secret123")
            page.evaluate("location.hash='#/staff'")
            page.wait_for_selector("text=Импорт из Excel")
            page.click("text=Импорт из Excel")
            with page.expect_file_chooser() as fc:
                page.click("text=Выбрать файл")
            fc.value.set_files(path)
            page.wait_for_selector("text=будет добавлен")
            self.assertIn("Новых: 2", page.inner_text(".modal"))
            page.screenshot(path="/tmp/claude-0/-home-claude/2b35a239-9e3b-533e-990b-4b426b786a6f/scratchpad/staffimp.png")
            page.click(".modal button.pri:has-text('Импортировать')")
            page.wait_for_selector("text=Тестова Вера")
            br.close()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
