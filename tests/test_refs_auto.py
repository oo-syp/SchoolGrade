# -*- coding: utf-8 -*-
"""2.1: адреса сервисов из справочника, подпись выпуска справочника и автоустановка (schoolgrade)."""
import base64
import copy
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schoolgrade import refs as RF  # noqa: E402
from schoolgrade import updsign as U  # noqa: E402

STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "schoolgrade", "static")
SEED = bytes(range(32))
OTHER_SEED = bytes(range(1, 33))
PUB = U.public_key(SEED).hex()


class FakeDb(object):
    def __init__(self):
        self.c = sqlite3.connect(":memory:", check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        self.s = {}
        self.log = []

    def ex(self, sql, p=()):
        self.c.execute(sql, p)
        self.c.commit()

    def q(self, sql, p=()):
        return [dict(r) for r in self.c.execute(sql, p).fetchall()]

    def one(self, sql, p=()):
        r = self.c.execute(sql, p).fetchone()
        return dict(r) if r else None

    def val(self, sql, p=()):
        r = self.c.execute(sql, p).fetchone()
        return r[0] if r else None

    def get_setting(self, k, d=None):
        return self.s.get(k, d)

    def set_setting(self, k, v):
        self.s[k] = v

    def audit(self, user, ip, action, details=""):
        self.log.append((action, details))


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def release(doc_bytes, sig=None, tag="2027.01.02", with_sig_asset=True):
    """Поддельный GitHub: opener(req, timeout)."""
    assets = [{"name": "school_refs.json", "browser_download_url": "https://dl.test/school_refs.json"}]
    if with_sig_asset:
        assets.append({"name": "school_refs.json.sig", "browser_download_url": "https://dl.test/school_refs.json.sig"})
    info = json.dumps({"tag_name": "v" + tag, "body": "тест", "assets": assets}).encode("utf-8")

    def opener(req, timeout=10):
        url = req.full_url
        if "api.github.com" in url:
            return Resp(info)
        if url.endswith("school_refs.json.sig"):
            if sig is None:
                raise OSError("404")
            return Resp(sig)
        if url.endswith("school_refs.json"):
            return Resp(doc_bytes)
        raise OSError("unexpected " + url)
    return opener


def newer_doc(version="2027.01.02", mutate=None):
    with open(os.path.join(STATIC, "school_refs.json"), encoding="utf-8") as f:
        d = json.load(f)
    d["version"] = version
    d["lists"]["subjects"]["items"].append({"code": "subj.by.999", "name": "Новый предмет 2031", "countries": ["BY", "RU"], "kind": "lesson"})
    if mutate:
        mutate(d)
    return d


def raw_of(d):
    return json.dumps(d, ensure_ascii=False, indent=1).encode("utf-8")


def sig_of(raw, seed=SEED):
    return base64.b64encode(U.sign(seed, raw)) + b"\n"


class RefsAuto(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = FakeDb()
        self.R = RF.Refs(self.db, self.tmp, STATIC, "Test", "2.1.0", {})
        self.R.public_key = PUB

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # --------------------------------------------------------- адреса
    def test_links_from_bundled_list(self):
        self.assertEqual(self.R.link("programs"), "https://media.syp.by/programs/")
        self.assertEqual(self.R.link("tests_catalog"), "https://media.syp.by/programs/tests")
        self.assertEqual(self.R.link("support"), "https://id.syp.by/support.php")

    def test_fallback_when_list_missing(self):
        self.R._cache = (None, {"format": "schoolrefs", "schema": 1, "version": "1", "lists": {}})
        self.R.data = lambda: {"lists": {}}
        self.assertEqual(self.R.link("support"), RF.LINK_DEFAULTS["support"])
        self.assertEqual(self.R.link("tests_catalog", "https://x.syp.by/t"), "https://x.syp.by/t")
        self.assertTrue(RF.LINK_DEFAULTS["support"].startswith("https://id.syp.by"))

    def test_link_changed_by_new_release(self):
        d = newer_doc(mutate=lambda d: d["lists"]["links"]["items"][2].update(url="https://help.syp.by/form.php"))
        self.R.opener = release(raw_of(d), sig_of(raw_of(d)))
        self.assertTrue(self.R.check_remote()["installed"])
        self.assertEqual(self.R.link("support"), "https://help.syp.by/form.php")
        self.assertEqual(self.R.link("programs"), "https://media.syp.by/programs/")

    def test_url_validation(self):
        ok = ["https://syp.by", "https://media.syp.by/programs/", "https://ID.SYP.BY/support.php"]
        bad = ["http://syp.by", "https://evilsyp.by", "https://syp.by.evil.com/", "https://syp.by@evil.com/",
               "https://evil.com/?u=syp.by", "javascript:alert(1)", "https://syp.by:8443/", "//syp.by", "", "https://syp.by/ x",
               "https://syp.by/\"onclick", "ftp://syp.by"]
        for u in ok:
            self.assertTrue(RF.safe_url(u), u)
        for u in bad:
            self.assertFalse(RF.safe_url(u), u)

    def test_foreign_domain_rejected(self):
        d = newer_doc(mutate=lambda d: d["lists"]["links"]["items"][0].update(url="https://evil.example.com/programs/"))
        raw = raw_of(d)
        with self.assertRaises(RF.RefsError):
            RF.validate(d)
        self.R.opener = release(raw, sig_of(raw))      # даже с верной подписью
        with self.assertRaises(RF.RefsError):
            self.R.check_remote()
        self.assertIsNone(self.R.pending())
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "refs", "school_refs.json")))
        self.assertEqual(self.R.link("programs"), "https://media.syp.by/programs/")
        with self.assertRaises(RF.RefsError):
            self.R.upload(d)

    def test_bad_url_in_bundled_data_ignored(self):
        d = copy.deepcopy(self.R.data())
        d["lists"]["links"]["items"][0]["url"] = "http://syp.by/"
        self.assertEqual(RF.pick_link(d, "programs"), "")

    def test_link_offline(self):
        self.assertEqual(RF.link_offline(self.tmp, "support"), RF.LINK_DEFAULTS["support"])
        os.makedirs(os.path.join(self.tmp, "refs"))
        d = newer_doc(mutate=lambda d: d["lists"]["links"]["items"][2].update(url="https://help.syp.by/f.php"))
        with open(os.path.join(self.tmp, "refs", "school_refs.json"), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        self.assertEqual(RF.link_offline(self.tmp, "support"), "https://help.syp.by/f.php")

    def test_links_list_hidden_from_admin_lists(self):
        self.assertNotIn("links", [m["key"] for m in self.R.lists_meta()])
        with self.assertRaises(RF.RefsError):
            self.R.add_custom("links", "Свой адрес")

    # --------------------------------------------------------- автоустановка
    def test_auto_install_on_signed(self):
        d = newer_doc()
        raw = raw_of(d)
        self.R.opener = release(raw, sig_of(raw))
        self.assertTrue(self.db.get_setting("refs_auto_install", True))      # по умолчанию включено
        r = self.R.check_remote()
        self.assertTrue(r.get("installed"))
        self.assertEqual(self.R.data()["version"], "2027.01.02")
        self.assertIsNone(self.R.pending())
        self.assertIn("Новый предмет 2031", self.R.names("subjects"))
        self.assertIn("refs_auto_installed", [a for a, _ in self.db.log])
        n = self.R.notice_for_user()
        self.assertEqual(n["version"], "2027.01.02")
        self.assertEqual(self.R.status()["notice"]["version"], "2027.01.02")
        self.R.dismiss_notice()
        self.assertIsNone(self.R.notice_for_user())
        self.assertNotIn("_signed", self.R.data())

    def test_auto_install_off_waits(self):
        self.db.set_setting("refs_auto_install", False)
        d = newer_doc()
        raw = raw_of(d)
        self.R.opener = release(raw, sig_of(raw))
        r = self.R.check_remote()
        self.assertFalse(r.get("installed"))
        self.assertTrue(r["signed"])
        self.assertEqual(self.R.data()["version"], "2027.01.01")
        self.assertEqual(self.R.pending()["version"], "2027.01.02")
        self.assertTrue(self.R.status()["pending"]["signed"])
        self.assertIsNone(self.R.notice_for_user())
        self.assertEqual(self.R.accept_pending()["version"], "2027.01.02")
        self.assertEqual(self.R.data()["version"], "2027.01.02")

    def test_wrong_signature_waits(self):
        raw = raw_of(newer_doc())
        self.R.opener = release(raw, sig_of(raw, OTHER_SEED))
        r = self.R.check_remote()
        self.assertFalse(r.get("installed"))
        self.assertFalse(r["signed"])
        self.assertEqual(self.R.data()["version"], "2027.01.01")
        self.assertFalse(self.R.status()["pending"]["signed"])
        self.assertEqual(self.db.log, [])

    def test_tampered_file_waits(self):
        raw = raw_of(newer_doc())
        sig = sig_of(raw)
        tampered = raw.replace("Новый предмет 2031".encode("utf-8"), "Новый предмет 2032".encode("utf-8"))
        self.R.opener = release(tampered, sig)
        self.assertFalse(self.R.check_remote().get("installed"))
        self.assertFalse(self.R.pending().get("_signed"))

    def test_unsigned_waits(self):
        raw = raw_of(newer_doc())
        for opener in (release(raw, None), release(raw, None, with_sig_asset=False), release(raw, b"not base64 !!")):
            self.R.opener = opener
            r = self.R.check_remote()
            self.assertFalse(r.get("installed"))
            self.assertEqual(self.R.data()["version"], "2027.01.01")
            self.assertIsNotNone(self.R.pending())

    def test_signed_flag_in_remote_file_is_ignored(self):
        d = newer_doc()
        d["_signed"] = True
        raw = raw_of(d)
        self.R.opener = release(raw, None)
        self.assertFalse(self.R.check_remote().get("installed"))
        self.assertFalse(self.R.pending().get("_signed"))

    def test_build_without_public_key_never_auto_installs(self):
        self.R.public_key = ""
        raw = raw_of(newer_doc())
        self.R.opener = release(raw, sig_of(raw))
        self.assertFalse(self.R.check_remote().get("installed"))
        self.assertFalse(self.R.status()["signature_check"])
        self.assertIsNotNone(self.R.pending())

    def test_older_release_not_installed(self):
        raw = raw_of(newer_doc(version="2026.12.01"))
        self.R.opener = release(raw, sig_of(raw), tag="2026.12.01")
        self.assertFalse(self.R.check_remote()["newer"])
        self.assertEqual(self.R.data()["version"], "2027.01.01")

    def test_custom_items_not_merged_automatically(self):
        code = self.R.add_custom("subjects", "Новый предмет 2031")
        raw = raw_of(newer_doc())
        self.R.opener = release(raw, sig_of(raw))
        self.assertTrue(self.R.check_remote().get("installed"))
        self.assertEqual(self.db.val("SELECT COUNT(*) FROM ref_custom WHERE code=?", (code,)), 1)
        m = self.R.merge_candidates()
        self.assertEqual([x["custom_code"] for x in m], [code])
        self.assertEqual(self.R.notice_for_user()["merge"], 1)
        self.assertEqual(self.db.log[0][1]["merge"], 1)

    def test_declined_version_is_not_installed_again(self):
        self.db.set_setting("refs_auto_install", False)
        raw = raw_of(newer_doc())
        self.R.opener = release(raw, sig_of(raw))
        self.R.check_remote()
        self.R.decline_pending()
        self.db.set_setting("refs_auto_install", True)
        self.assertTrue(self.R.check_remote().get("declined"))
        self.assertEqual(self.R.data()["version"], "2027.01.01")

    def test_auto_check_runs_at_start_and_daily(self):
        raw = raw_of(newer_doc())
        self.R.opener = release(raw, sig_of(raw))
        self.assertTrue(self.R.auto_check(startup=True))
        for _ in range(100):
            if not self.R._checking:
                break
            time.sleep(0.05)
        self.assertEqual(self.R.data()["version"], "2027.01.02")
        self.assertFalse(self.R.auto_check())                    # в тот же день — не чаще раза в сутки
        self.assertTrue(self.R.auto_check(startup=True))        # а при запуске программы — снова
        for _ in range(100):
            if not self.R._checking:
                break
            time.sleep(0.05)
        self.db.set_setting("refs_auto_check", False)
        self.assertFalse(self.R.auto_check(startup=True))       # проверка отключена администратором

    def test_background_loop_starts_once(self):
        self.R.opener = release(raw_of(newer_doc()), None)
        self.assertTrue(self.R.start_background(first_delay=3600))
        self.assertFalse(self.R.start_background(first_delay=3600))


if __name__ == "__main__":
    unittest.main()
