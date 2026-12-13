# -*- coding: utf-8 -*-
"""Версия 1.7.2: автообновление (логика без сети и без Windows) и сборка окна управления."""
import io
import json
import os
import struct
import sys
import tempfile
import threading
import types
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schoolgrade import selfupdate as U  # noqa: E402


def fake_exe(size=4096):
    pe = b"MZ" + b"\0" * 58 + struct.pack("<I", 64) + b"PE\0\0" + b"\0" * (size - 68)
    return pe


class Resp(io.BytesIO):
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class SelfUpdateTest(unittest.TestCase):
    def test_versions_and_assets(self):
        self.assertTrue(U.version_tuple("1.7.10") > U.version_tuple("v1.7.2"))
        self.assertEqual(U.version_tuple(""), (0,))
        assets = [{"name": "SchoolGrade_1_7_2_x86.zip"}, {"name": "SchoolGrade_1_7_2_x64.zip"}, {"name": "notes.txt"}]
        self.assertEqual(U.pick_asset(assets, "SchoolGrade", "x64")["name"], "SchoolGrade_1_7_2_x64.zip")
        self.assertEqual(U.pick_asset(assets, "SchoolGrade", "x86")["name"], "SchoolGrade_1_7_2_x86.zip")
        self.assertEqual(U.pick_asset([{"name": "SchoolGrade_1_7_2.zip"}], "SchoolGrade", "x64")["name"], "SchoolGrade_1_7_2.zip")
        self.assertIsNone(U.pick_asset([{"name": "SchoolGrade_x86.zip"}], "SchoolGrade", "x64"))
        self.assertIsNone(U.pick_asset([], "SchoolGrade", "x64"))

    def test_check(self):
        info = {"tag_name": "v1.8.0", "name": "1.8", "published_at": "2026-12-20T10:00:00Z", "body": "Новое",
                "html_url": "https://github.com/x/y/releases/1",
                "assets": [{"name": "SchoolGrade_1_8_x64.zip", "browser_download_url": "http://h/z.zip", "size": 10}]}
        res = U.check("SchoolGrade", "x/y", "1.7.1", opener=lambda rq, timeout: Resp(json.dumps(info).encode()), arch="x64")
        self.assertTrue(res["newer"])
        self.assertEqual(res["latest"], "1.8.0")
        self.assertEqual(res["asset"]["url"], "http://h/z.zip")
        res = U.check("SchoolGrade", "x/y", "1.8.0", opener=lambda rq, timeout: Resp(json.dumps(info).encode()), arch="x64")
        self.assertFalse(res["newer"])

        def boom(rq, timeout):
            raise OSError("нет сети")
        with self.assertRaises(U.UpdateError):
            U.check("SchoolGrade", "x/y", "1.7.1", opener=boom)

    def test_download_and_stage(self):
        d = tempfile.mkdtemp()
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w") as z:
            z.writestr("SchoolGrade/SchoolGrade.exe", fake_exe(8192))
            z.writestr("SchoolGrade/firewall_open_port.bat", "echo 1")
        data = zbuf.getvalue()

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass
        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:%d/a.zip" % srv.server_port
            dest = os.path.join(d, "a.zip")
            seen = []
            n = U.download(url, dest, lambda a, b: seen.append((a, b)), expected=len(data))
            self.assertEqual(n, len(data))
            self.assertEqual(seen[-1], (len(data), len(data)))
            with self.assertRaises(U.UpdateError):
                U.download(url, dest + "2", expected=len(data) + 5)
            self.assertFalse(os.path.exists(dest + "2.part"))
            with self.assertRaises(U.UpdateError):
                U.download(url, dest + "3", cancel=lambda: True)
        finally:
            srv.shutdown()
        target = os.path.join(d, "SchoolGrade.exe")
        new = U.stage(dest, "SchoolGrade", target, min_size=1024)
        self.assertEqual(new, target + ".new")
        self.assertTrue(U.is_pe_exe(new))
        with self.assertRaises(U.UpdateError):               # слишком маленький файл
            U.stage(dest, "SchoolGrade", target, min_size=10 ** 7)
        self.assertFalse(os.path.exists(new))
        with self.assertRaises(U.UpdateError):               # нет нужного exe
            U.stage(dest, "OtherApp", target, min_size=1)

    def test_stage_rejects_bad(self):
        d = tempfile.mkdtemp()
        bad = os.path.join(d, "x.zip")
        open(bad, "wb").write(b"not a zip")
        with self.assertRaises(U.UpdateError):
            U.stage(bad, "SchoolGrade", os.path.join(d, "e.exe"))
        z = os.path.join(d, "y.zip")
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("SchoolGrade.exe", b"hello" * 1000)
        with self.assertRaises(U.UpdateError):               # не PE
            U.stage(z, "SchoolGrade", os.path.join(d, "e.exe"), min_size=100)

    def test_script(self):
        t = U.make_script(r"C:\SG\SchoolGrade.exe", r"C:\SG\SchoolGrade.exe.new", 4321)
        self.assertIn("4321", t)
        self.assertIn('move /Y %NEW% %EXE%', t)
        self.assertIn('start "" %EXE%', t)
        self.assertIn("\r\n", t)
        t.encode("ascii")                                    # без кириллицы в служебных строках
        t2 = U.make_script(r"C:\SG\SchoolGrade.exe", r"C:\SG\SchoolGrade.exe.new", 1, ["sc stop SchoolGrade"], ["sc start SchoolGrade"])
        self.assertLess(t2.index("sc stop"), t2.index("move /Y"))
        self.assertLess(t2.index("move /Y"), t2.index("sc start"))

    def test_launch_with_runner(self):
        d = tempfile.mkdtemp()
        got = {}
        U.launch("@echo off\r\n", d, elevated=True, runner=lambda p, e: got.update(p=p, e=e) or p)
        self.assertTrue(os.path.exists(got["p"]) and got["e"])

    def test_env(self):
        os.environ["_PYI_APPLICATION_HOME_DIR"] = "x"
        os.environ["_MEIPASS2"] = "y"
        try:
            env = U.clean_env()
            self.assertNotIn("_PYI_APPLICATION_HOME_DIR", env)
            self.assertNotIn("_MEIPASS2", env)
        finally:
            os.environ.pop("_PYI_APPLICATION_HOME_DIR", None)
            os.environ.pop("_MEIPASS2", None)

    def test_not_frozen(self):
        ok, why = U.can_update()
        self.assertFalse(ok)
        self.assertTrue(why)


class AutostartTest(unittest.TestCase):
    """Автозапуск: задание планировщика (для exe «в один файл» служба Windows работать не может) и режим --headless."""

    def test_task_definition(self):
        from schoolgrade import winservice as W
        exe, args = W.task_command(r"C:\\Data", 8080)
        self.assertIn("--headless", args)
        self.assertIn("--port 8080", args)
        xml = W.task_xml(r"C:\\SG\\SchoolGrade.exe", args, r"C:\\SG")
        self.assertIn("<BootTrigger>", xml)
        self.assertIn("S-1-5-18", xml)                       # от имени SYSTEM, без входа пользователя
        self.assertIn("&quot;", xml)                         # кавычки в аргументах экранированы
        self.assertEqual(W.TASK_NAME, "SchoolGrade")
        self.assertEqual(W.kind(), "")

    def test_headless_runs_server(self):
        import socket
        import subprocess
        import time
        import urllib.request
        d = tempfile.mkdtemp()
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        p = subprocess.Popen([sys.executable, "-m", "schoolgrade.main", "--headless", "--data", d, "--port", str(port), "--local"],
                             cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            ok = False
            for _ in range(60):
                try:
                    urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=1).read()
                    ok = True
                    break
                except Exception:
                    time.sleep(0.5)
            self.assertTrue(ok, "сервер в режиме --headless не ответил")
            self.assertTrue(os.path.exists(os.path.join(d, "service.log")))
        finally:
            p.terminate()
            try:
                p.wait(10)
            except Exception:
                p.kill()


class _W(object):
    """Заглушка виджета tkinter: принимает любые вызовы."""

    def __init__(self, *a, **k):
        pass

    def __getattr__(self, n):
        if n == "winfo_children":
            return lambda: []
        if n == "cget":
            return lambda k: "#ffffff"
        return lambda *a, **k: _W()


def install_fake_tk():
    tk = types.ModuleType("tkinter")
    for n in ("Tk", "Toplevel", "Frame", "Label", "Canvas", "Text", "Checkbutton", "Button", "LabelFrame", "PhotoImage"):
        setattr(tk, n, type(n, (_W,), {}))

    class Var(object):
        def __init__(self, value=None):
            self.v = value

        def get(self):
            return self.v

        def set(self, v):
            self.v = v
    tk.BooleanVar = Var
    tk.TclError = Exception
    ttk = types.ModuleType("tkinter.ttk")
    ttk.Progressbar = type("Progressbar", (_W,), {})
    ttk.Style = type("Style", (_W,), {})
    mb = types.ModuleType("tkinter.messagebox")
    mb.showinfo = mb.showerror = mb.askyesno = lambda *a, **k: True
    tk.ttk, tk.messagebox = ttk, mb
    old = {k: sys.modules.get(k) for k in ("tkinter", "tkinter.ttk", "tkinter.messagebox")}
    sys.modules.update({"tkinter": tk, "tkinter.ttk": ttk, "tkinter.messagebox": mb})
    return old


class WindowBuildTest(unittest.TestCase):
    def test_gui_builds(self):
        old = install_fake_tk()
        for m in [m for m in sys.modules if m.startswith("schoolgrade.winui") or m == "schoolgrade.main"]:
            del sys.modules[m]
        try:
            from schoolgrade import main
            d = tempfile.mkdtemp()
            app = types.SimpleNamespace(db=types.SimpleNamespace(backup=lambda *a: "x", close=lambda: None,
                                                                 get_setting=lambda k, d=None: d),
                                        backup_dir=d, stopped=False)
            srv = types.SimpleNamespace(stop=lambda: None)
            main.run_gui(app, srv, {"port": 8080, "host": "0.0.0.0", "open_browser": False}, d)
        finally:
            for k, v in old.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
            for m in [m for m in sys.modules if m.startswith("schoolgrade.winui") or m == "schoolgrade.main"]:
                del sys.modules[m]


if __name__ == "__main__":
    unittest.main()
