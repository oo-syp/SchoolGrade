# -*- coding: utf-8 -*-
"""Версия 2.0: страна, мастер первого запуска, справочники со своими пунктами, удаление учётки DEV."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from schoolgrade import main as M, server as S, refs as RF, auth  # noqa: E402
from test_v13 import Client  # noqa: E402


class FakeResp(object):
    def __init__(self, body):
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")

    def read(self, n=-1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class V20Test(unittest.TestCase):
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

    def test_01_wizard_sets_country_type_name(self):
        me = self.c.call("GET", "/api/me")
        self.assertEqual(me["org_type"], "")
        self.c.call("PUT", "/api/org_type", {"org_type": "secondary", "country": "BY", "name": "ГУО «Средняя школа № 5»"})
        me = self.c.call("GET", "/api/me")
        self.assertEqual(me["country"], "BY")
        self.assertEqual(me["school"]["Наименование"], "ГУО «Средняя школа № 5»")
        self.assertIn("в учреждении образования", me["dicts"]["study_form"])
        self.assertIn("Английский язык", me["dicts"]["foreign"])
        self.assertTrue(any("общего среднего" in x for x in me["dicts"]["inst_type"]))

    def test_02_country_filters_lists(self):
        self.c.call("PUT", "/api/country", {"country": "RU"})
        ru = self.c.call("GET", "/api/me")["dicts"]
        self.c.call("PUT", "/api/country", {"country": "BY"})
        by = self.c.call("GET", "/api/me")["dicts"]
        self.assertNotEqual(ru["inst_type"], by["inst_type"])
        self.assertEqual(self.c.call("PUT", "/api/country", {"country": "XX"}, expect=400)["error"], "Неверная страна")

    def test_03_custom_items_hide_replace(self):
        c = self.c
        code = c.call("POST", "/api/refs/custom", {"list": "study_forms", "name": "дистанционное обучение"})["code"]
        self.assertTrue(code.startswith("my.study_forms."))
        c.call("POST", "/api/refs/custom", {"list": "study_forms", "name": "Дистанционное  обучение"}, expect=400)
        c.call("POST", "/api/refs/custom", {"list": "study_forms", "name": "НА ДОМУ"}, expect=400)
        self.assertIn("дистанционное обучение", c.call("GET", "/api/me")["dicts"]["study_form"])
        # учащийся с этим пунктом: удалить нельзя, только заменить
        if not c.call("GET", "/api/me")["current_year"]:
            c.call("POST", "/api/years", {"start_year": 2026})
        cid = c.call("POST", "/api/classes", {"grade": 5, "letter": "А"})["id"]
        sid = c.call("POST", "/api/students", {"class_id": cid, "last_name": "Тестов", "first_name": "Тест",
                                               "study_form": "дистанционное обучение"})["id"]
        err = c.call("DELETE", "/api/refs/custom/" + code, expect=400)["error"]
        self.assertIn("Заменить на", err)
        lst = c.call("GET", "/api/refs/list/study_forms")
        mine = [x for x in lst["items"] if x["code"] == code][0]
        self.assertEqual(mine["used"], 1)
        home = [x for x in lst["items"] if x["name"] == "на дому"][0]
        r = c.call("POST", "/api/refs/custom/%s/replace" % code, {"target": home["code"]})
        self.assertEqual(r["moved"], 1)
        self.assertEqual(c.call("GET", "/api/students/%d" % sid)["student"]["study_form"], "на дому")
        # общий пункт: только скрыть
        c.call("PUT", "/api/refs/hidden", {"list": "study_forms", "code": home["code"], "hidden": True})
        self.assertNotIn("на дому", c.call("GET", "/api/me")["dicts"]["study_form"])
        c.call("PUT", "/api/refs/hidden", {"list": "study_forms", "code": home["code"], "hidden": False})
        self.assertIn("на дому", c.call("GET", "/api/me")["dicts"]["study_form"])
        c.call("PUT", "/api/refs/hidden", {"list": "study_forms", "code": "my.study_forms.999", "hidden": True}, expect=400)
        # неиспользуемый свой пункт удаляется
        code2 = c.call("POST", "/api/refs/custom", {"list": "study_forms", "name": "сетевая форма"})["code"]
        c.call("DELETE", "/api/refs/custom/" + code2)
        self.assertNotIn("сетевая форма", c.call("GET", "/api/me")["dicts"]["study_form"])

    def test_04_upload_and_merge(self):
        c = self.c
        code = c.call("POST", "/api/refs/custom", {"list": "equipment", "name": "Документ-камера"})["code"]
        d = json.load(open(os.path.join(self.app.static_dir, RF.FILE_NAME), encoding="utf-8"))
        old = d["version"]
        d["version"] = "2099.01.01"
        d["lists"]["equipment"]["items"].append({"code": "equip.99", "name": "документ-камера", "countries": ["BY", "RU"]})
        r = c.call("POST", "/api/refs/upload", {"data": d})
        self.assertEqual(r["version"], "2099.01.01")
        self.assertEqual([m["custom_code"] for m in r["merge"]], [code])
        c.call("POST", "/api/refs/custom/%s/replace" % code, {"target": "equip.99"})
        self.assertEqual(c.call("GET", "/api/refs")["custom_count"], 0)
        # старый выпуск не ставится, чужой файл тоже
        d["version"] = old
        self.assertIn("старее", c.call("POST", "/api/refs/upload", {"data": d}, expect=400)["error"])
        c.call("POST", "/api/refs/upload", {"data": {"format": "other"}}, expect=400)

    def test_05_remote_check_pending_accept_decline(self):
        R_ = RF.Refs(self.app.db, self.tmp, self.app.static_dir, usage={})
        cur = R_.data()
        newer = dict(cur)
        newer["version"] = "2100.01.01"

        def opener(rq, timeout=0):
            if "api.github.com" in rq.full_url:
                return FakeResp({"tag_name": "v2100.01.01", "body": "Новые предметы",
                                 "assets": [{"name": "school_refs.json", "browser_download_url": "https://example/x.json"}]})
            return FakeResp(newer)
        self.assertTrue(R_.check_remote(opener=opener)["newer"])
        self.assertEqual(R_.pending()["version"], "2100.01.01")
        self.assertEqual(R_.pending_for_user()["version"], "2100.01.01")
        R_.decline_pending()
        self.assertIsNone(R_.pending())
        # отклонённый выпуск при автоматической проверке больше не предлагается
        self.assertTrue(R_.check_remote(opener=opener).get("declined"))
        self.assertTrue(R_.check_remote(opener=opener, force=True)["newer"])
        r = R_.accept_pending()
        self.assertEqual(r["version"], "2100.01.01")
        self.assertEqual(R_.data()["version"], "2100.01.01")

        def broken(rq, timeout=0):
            raise OSError("нет сети")
        with self.assertRaises(RF.RefsError):
            R_.check_remote(opener=broken)
        self.assertIn("нет сети", self.app.db.get_setting("refs_last_error"))

    def test_05b_server_shutdown_from_tray(self):
        self.assertIn("окном", self.c.call("POST", "/api/server/shutdown", {}, expect=400)["error"])
        called = []
        self.app.on_shutdown = lambda: called.append(1)
        self.c.call("POST", "/api/server/shutdown", {})
        import time as _t
        _t.sleep(0.8)
        self.assertEqual(called, [1])
        del self.app.on_shutdown

    def test_06_dev_account_removed(self):
        db = self.app.db
        h, s = auth.hash_password("x" * 12)
        db.ex("INSERT INTO users(login,pw_hash,pw_salt,full_name,role) VALUES('DEV',?,?,'Системная учётная запись','admin')", (h, s))
        auth.ensure_admin(db)
        self.assertIsNone(db.one("SELECT id FROM users WHERE login='DEV'"))
        pw = auth.reset_admin(db)
        self.assertGreaterEqual(len(pw), 8)
        self.assertEqual(db.val("SELECT must_change FROM users WHERE login='admin'"), 1)


    def test_00_refs_21(self):
        """2.1: переключатель автоустановки, адрес техподдержки из справочника, сообщение и совпадения."""
        c = self.c
        me = c.call("GET", "/api/me")
        self.assertEqual(me["support_url"], "https://id.syp.by/support.php")
        self.assertIsNone(me.get("refs_notice"))
        st = c.call("GET", "/api/refs")
        self.assertTrue(st["auto_install"])
        self.assertTrue(st["auto_check"])
        self.assertEqual(st["links"]["tests_catalog"], "https://media.syp.by/programs/tests")
        c.call("PUT", "/api/refs/settings", {"auto_install": False})
        st = c.call("GET", "/api/refs")
        self.assertFalse(st["auto_install"])
        self.assertTrue(st["auto_check"])
        c.call("PUT", "/api/refs/settings", {"auto_install": True})
        self.assertEqual(c.call("GET", "/api/refs/merge")["merge"], [])
        c.call("POST", "/api/refs/notice/dismiss", {})


class Sign20(unittest.TestCase):
    def test_ed25519_rfc8032_vector(self):
        from schoolgrade import updsign as U
        sk = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
        self.assertEqual(U.public_key(sk).hex(), "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        sig = U.sign(sk, b"")
        self.assertTrue(sig.hex().startswith("e5564300c360ac729086e2cc806e828a"))
        self.assertTrue(U.verify(U.public_key(sk), b"", sig))
        self.assertFalse(U.verify(U.public_key(sk), b"x", sig))

    def test_release_check(self):
        import base64
        from schoolgrade import updsign as U
        d = tempfile.mkdtemp()
        zp = os.path.join(d, "SchoolGrade_2.0.1_x86.zip")
        with open(zp, "wb") as f:
            f.write(b"PK" + os.urandom(2000))
        sk = os.urandom(32)
        pub = U.public_key(sk).hex()
        sums = U.make_sums([("SchoolGrade_2.0.1_x86.zip", zp)])
        sig = base64.b64encode(U.sign(sk, sums))
        U.check_file(zp, "SchoolGrade_2.0.1_x86.zip", sums, sig, pub)
        with self.assertRaises(U.SignError):
            U.check_file(zp, "SchoolGrade_2.0.1_x86.zip", sums, b"", pub)            # нет подписи
        with self.assertRaises(U.SignError):
            U.check_file(zp, "SchoolGrade_2.0.1_x86.zip", sums, sig, U.public_key(os.urandom(32)).hex())   # чужой ключ
        with self.assertRaises(U.SignError):
            U.check_file(zp, "SchoolGrade_2.0.1_x86.zip", sums, sig, "")             # сборка без ключа
        with open(zp, "ab") as f:
            f.write(b"x")
        with self.assertRaises(U.SignError):
            U.check_file(zp, "SchoolGrade_2.0.1_x86.zip", sums, sig, pub)            # архив подменён

    def test_qr_and_tray_files(self):
        st = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "schoolgrade", "static")
        html = open(os.path.join(st, "index.html"), encoding="utf-8").read()
        self.assertIn("qr.js", html)
        from schoolgrade import tray
        self.assertIn("--tray", tray.tray_command(8080))




if __name__ == "__main__":
    unittest.main()
