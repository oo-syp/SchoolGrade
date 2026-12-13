# -*- coding: utf-8 -*-
"""Версия 1.7: оформление в стиле Apple, PWA, нижняя панель вкладок, печать документом."""
import json
import os
import sys
import tempfile
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_pulse as TP  # noqa: E402


class V17Test(TP.PulseTest):
    def fetch(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return r.status, r.headers, r.read()

    def test_static_files(self):
        for p, ct in (("/manifest.webmanifest", "application/manifest+json"), ("/sw.js", "application/javascript"),
                      ("/ios.css", "text/css"), ("/icon-192.png", "image/png"), ("/icon-512.png", "image/png"),
                      ("/apple-touch-icon.png", "image/png")):
            st, hd, body = self.fetch(p)
            self.assertEqual(st, 200, p)
            self.assertTrue(hd["Content-Type"].startswith(ct), (p, hd["Content-Type"]))
            self.assertTrue(body)
        self.assertEqual(self.fetch("/sw.js")[1]["Service-Worker-Allowed"], "/")
        m = json.loads(self.fetch("/manifest.webmanifest")[2].decode("utf-8"))
        self.assertEqual(m["display"], "standalone")
        self.assertTrue(any(i["purpose"] == "maskable" for i in m["icons"]))
        html = self.fetch("/")[2].decode("utf-8")
        for needle in ("/ios.css", "ios.css", "viewport-fit=cover", "manifest.webmanifest"):
            if needle in html:
                break
        else:
            self.fail("страница не подключает оформление")
        self.assertIn("viewport-fit=cover", html)
        self.assertIn("manifest.webmanifest", html)

    def test_more_sheet_and_design_switch(self):
        try:
            from playwright.sync_api import sync_playwright
        except Exception:
            self.skipTest("нет playwright")
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            ctx = br.new_context(viewport={"width": 390, "height": 800}, is_mobile=True, has_touch=True)
            p = ctx.new_page()
            TP.ui_login(p, self.base, "admin", "Secret123")
            p.click(".tabbar button[data-more]")
            p.wait_for_selector(".more-sheet a.mi")
            p.query_selector_all(".more-sheet a.mi")[2].click()
            p.wait_for_timeout(600)
            self.assertTrue(p.query_selector(".tabbar"))
            self.assertFalse(p.query_selector(".login"))
            self.assertEqual(p.evaluate("location.hash"), "#/journal")
            p.evaluate("location.hash='#/appearance'")
            p.wait_for_selector(".apr-seg")
            p.click(".apr-seg button >> nth=1")
            self.assertTrue(p.evaluate("document.getElementById('ios-css').disabled"))
            p.reload()
            p.wait_for_timeout(500)
            self.assertTrue(p.evaluate("document.getElementById('ios-css').disabled"))
            br.close()


for _n in dir(TP.PulseTest):          # унаследованные тесты «Активности» здесь не повторяем
    if _n.startswith("test_") and _n not in V17Test.__dict__:
        setattr(V17Test, _n, None)


if __name__ == "__main__":
    unittest.main()
