# -*- coding: utf-8 -*-
"""Значок в области уведомлений Windows (2.0). Общий файл SchoolGrade и SchoolTest.

WindowTray и attach_window — окно сервера, запущенного просто как exe, при сворачивании уходит в значок.

Сервер в автозапуске работает без окна (служба или задание планировщика от имени SYSTEM), поэтому пользователь
не видит, что программа запущена. Отдельный процесс «<программа>.exe --tray» запускается при входе пользователя
(ключ HKCU\\...\\Run) и показывает значок с меню:
  * Открыть программу — браузер с адресом сервера;
  * Техподдержка — форма техподдержки СЮП;
  * Закрыть программу — останавливает сервер, но только после ввода логина и пароля администратора программы
    (проверка через API сервера: /api/login, затем POST /api/server/shutdown).
Только ctypes и tkinter, без сторонних библиотек.
"""
import ctypes
import json
import os
import sys
import urllib.error
import urllib.request
import webbrowser

IS_WIN = sys.platform.startswith("win")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


# ---------------------------------------------------------------- автозапуск значка при входе пользователя
def tray_command(port, data_dir=None):
    exe = sys.executable
    if getattr(sys, "frozen", False):
        cmd = '"%s" --tray --port %d' % (exe, int(port))
    else:
        exe = exe.replace("python.exe", "pythonw.exe")
        script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run_server.py")
        cmd = '"%s" "%s" --tray --port %d' % (exe, script, int(port))
    if data_dir:
        cmd += ' --data "%s"' % data_dir
    return cmd


def register(name, port, data_dir=None):
    """Значок появится при следующем входе в Windows. Возвращает True, если удалось."""
    if not IS_WIN:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name + "Tray", 0, winreg.REG_SZ, tray_command(port, data_dir))
        return True
    except OSError:
        return False


def unregister(name):
    if not IS_WIN:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name + "Tray")
        return True
    except OSError:
        return False


def start_detached(port, data_dir=None):
    """Запустить значок сейчас (после включения автозапуска из окна программы)."""
    if not IS_WIN:
        return False
    import subprocess
    try:
        subprocess.Popen(tray_command(port, data_dir), creationflags=0x00000008 | 0x08000000, close_fds=True)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- обращение к серверу
class ServerClient(object):
    def __init__(self, port, header):
        self.base = "http://127.0.0.1:%d" % int(port)
        self.header = header          # «X-SchoolGrade» или «X-SchoolTest» — защита от CSRF у сервера
        self.cookie = ""

    def call(self, method, path, data=None, timeout=5):
        rq = urllib.request.Request(self.base + path, method=method,
                                    data=json.dumps(data).encode("utf-8") if data is not None else None)
        rq.add_header("Content-Type", "application/json")
        rq.add_header(self.header, "1")
        if self.cookie:
            rq.add_header("Cookie", self.cookie)
        try:
            with urllib.request.urlopen(rq, timeout=timeout) as r:
                c = r.headers.get("Set-Cookie")
                if c:
                    self.cookie = c.split(";", 1)[0]
                body = r.read()
                return r.status, (json.loads(body.decode("utf-8")) if body[:1] in (b"{", b"[") else {})
        except urllib.error.HTTPError as e:
            body = e.read()
            try:
                return e.code, json.loads(body.decode("utf-8"))
            except ValueError:
                return e.code, {}
        except OSError as e:
            return 0, {"error": str(e)}

    def alive(self):
        return self.call("GET", "/api/about")[0] in (200, 401)

    def shutdown(self, login, password):
        """(успех, сообщение). Сервер сам проверяет, что это администратор и что запрос с этого компьютера."""
        st, r = self.call("POST", "/api/login", {"login": login, "password": password})
        if st != 200:
            return False, r.get("error") or "Неверный логин или пароль."
        st, r = self.call("POST", "/api/server/shutdown", {})
        if st != 200:
            self.call("POST", "/api/logout", {})
            return False, r.get("error") or "Закрыть программу может только администратор."
        return True, ""


# ---------------------------------------------------------------- окно «Закрыть программу»
def ask_admin(app_name, client):
    """Спрашивает логин и пароль администратора и останавливает сервер. True — сервер остановлен."""
    import tkinter as tk
    res = {"ok": False}
    root = tk.Tk()
    root.title(app_name + " — закрыть программу")
    root.resizable(False, False)
    root.attributes("-topmost", True)
    frm = tk.Frame(root, padx=18, pady=14)
    frm.pack()
    tk.Label(frm, text="Программа работает в автозапуске для всех пользователей сети.\n"
                       "Остановить сервер может только администратор программы.", justify="left").grid(row=0, column=0, columnspan=2, sticky="w")
    tk.Label(frm, text="Логин").grid(row=1, column=0, sticky="w", pady=(10, 2))
    lg = tk.Entry(frm, width=28)
    lg.insert(0, "admin")
    lg.grid(row=1, column=1, pady=(10, 2))
    tk.Label(frm, text="Пароль").grid(row=2, column=0, sticky="w")
    pw = tk.Entry(frm, width=28, show="•")
    pw.grid(row=2, column=1)
    err = tk.Label(frm, text="", fg="#c0392b", justify="left")
    err.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def ok(_e=None):
        good, msg = client.shutdown(lg.get().strip(), pw.get())
        if good:
            res["ok"] = True
            root.destroy()
        else:
            err.config(text=msg)
            pw.delete(0, "end")

    bar = tk.Frame(frm)
    bar.grid(row=4, column=0, columnspan=2, sticky="e", pady=(10, 0))
    tk.Button(bar, text="Отмена", width=12, command=root.destroy).pack(side="right", padx=(6, 0))
    tk.Button(bar, text="Остановить сервер", width=18, command=ok).pack(side="right")
    root.bind("<Return>", ok)
    root.bind("<Escape>", lambda e: root.destroy())
    pw.focus_set()
    root.mainloop()
    return res["ok"]


# ---------------------------------------------------------------- значок (Shell_NotifyIcon через ctypes)
def run(app_name, port, header, icon_path=None, support_url=None):
    if not IS_WIN:
        print("Значок в области уведомлений доступен только в Windows.")
        return 1
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
                    ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON), ("szTip", ctypes.c_wchar * 128),
                    ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD), ("szInfo", ctypes.c_wchar * 256),
                    ("uVersion", wintypes.UINT), ("szInfoTitle", ctypes.c_wchar * 64), ("dwInfoFlags", wintypes.DWORD)]

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    user32.DefWindowProcW.restype = LRESULT
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.LoadIconW.restype = wintypes.HICON
    user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPVOID]
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.LPVOID]
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, wintypes.LPVOID]
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]

    # один значок на пользователя
    kernel32.CreateMutexW(None, False, "Local\\%sTray" % app_name)
    if ctypes.get_last_error() == 183:      # ERROR_ALREADY_EXISTS
        return 0

    WM_DESTROY, WM_COMMAND, WM_USER, WM_LBUTTONUP, WM_RBUTTONUP, WM_LBUTTONDBLCLK, WM_TIMER = 0x0002, 0x0111, 0x0400, 0x0202, 0x0205, 0x0203, 0x0113
    NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
    NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 1, 2, 4, 0x10
    CB = WM_USER + 20
    ID_OPEN, ID_SUPPORT, ID_CLOSE = 1001, 1002, 1003
    client = ServerClient(port, header)
    taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
    hinst = kernel32.GetModuleHandleW(None)
    state = {"nid": None, "alive": None}

    def tip_text():
        return ("%s — сервер работает, порт %d" if state["alive"] else "%s — сервер не отвечает (порт %d)") % (app_name, int(port))

    def add_icon(hwnd):
        hicon = None
        if icon_path and os.path.exists(icon_path):
            hicon = user32.LoadImageW(None, icon_path, 1, 0, 0, 0x10 | 0x40)   # IMAGE_ICON, LR_LOADFROMFILE | LR_DEFAULTSIZE
        if not hicon:
            hicon = user32.LoadIconW(None, ctypes.c_void_p(32512))             # IDI_APPLICATION
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd, nid.uID, nid.uFlags, nid.uCallbackMessage, nid.hIcon = hwnd, 1, NIF_MESSAGE | NIF_ICON | NIF_TIP, CB, hicon
        nid.szTip = tip_text()[:127]
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        state["nid"] = nid

    def set_tip():
        nid = state["nid"]
        if nid:
            nid.uFlags = NIF_TIP
            nid.szTip = tip_text()[:127]
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def show_menu(hwnd):
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, 0, ID_OPEN, "Открыть программу")
        if support_url:
            user32.AppendMenuW(menu, 0, ID_SUPPORT, "Техподдержка")
        user32.AppendMenuW(menu, 0x800, 0, None)                            # разделитель
        user32.AppendMenuW(menu, 0, ID_CLOSE, "Закрыть программу…")
        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(hwnd)
        user32.TrackPopupMenu(menu, 0x0020, pt.x, pt.y, 0, hwnd, None)     # TPM_RIGHTBUTTON
        user32.PostMessageW(hwnd, 0, 0, 0)
        user32.DestroyMenu(menu)

    def wndproc(hwnd, msg, wparam, lparam):
        if msg == CB:
            if lparam in (WM_RBUTTONUP, WM_LBUTTONUP):
                show_menu(hwnd)
            elif lparam == WM_LBUTTONDBLCLK:
                webbrowser.open(client.base)
            return 0
        if msg == WM_COMMAND:
            cmd = wparam & 0xFFFF
            if cmd == ID_OPEN:
                webbrowser.open(client.base)
            elif cmd == ID_SUPPORT and support_url:
                webbrowser.open(support_url() if callable(support_url) else support_url)
            elif cmd == ID_CLOSE:
                if ask_admin(app_name, client):
                    user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_TIMER:
            a = client.alive()
            if a != state["alive"]:
                state["alive"] = a
                set_tip()
            return 0
        if msg == taskbar_created:       # проводник перезапустился — вернуть значок
            add_icon(hwnd)
            return 0
        if msg == WM_DESTROY:
            if state["nid"]:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(state["nid"]))
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    proc = WNDPROC(wndproc)
    wc = WNDCLASSW()
    wc.lpfnWndProc = proc
    wc.hInstance = hinst
    wc.lpszClassName = "%sTrayWnd" % app_name
    user32.RegisterClassW(ctypes.byref(wc))
    hwnd = user32.CreateWindowExW(0, wc.lpszClassName, app_name, 0, 0, 0, 0, 0, None, None, hinst, None)
    state["alive"] = client.alive()
    add_icon(hwnd)
    user32.SetTimer(hwnd, 1, 15000, None)
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
    return 0


# ---------------------------------------------------------------- окно сервера сворачивается в значок (2.0)
class WindowTray(object):
    """Значок для окна сервера, запущенного просто как exe (без автозапуска).

    При сворачивании окно прячется с панели задач, а в области уведомлений появляется значок.
    Значок живёт в своём потоке с циклом сообщений Windows; команды меню передаются в окно tkinter
    через очередь (tkinter можно трогать только из его потока). Пункты меню: «Показать окно сервера»,
    «Открыть программу», «Техподдержка», «Закрыть программу…». Двойной щелчок — показать окно.
    """
    SHOW, OPEN, SUPPORT, QUIT = "show", "open", "support", "quit"

    def __init__(self, app_name, icon_path=None, support=True):
        import queue
        self.app_name, self.icon_path, self.support = app_name, icon_path, support
        self.queue = queue.Queue()
        self.hwnd = None
        self.visible = False
        self.ok = IS_WIN
        self._ready = None
        self._balloon_shown = False

    # вызывается из потока tkinter
    def start(self):
        if not self.ok:
            return False
        import threading
        self._ready = threading.Event()
        threading.Thread(target=self._loop, name="tray", daemon=True).start()
        self._ready.wait(3)
        return bool(self.hwnd)

    def _post(self, wparam):
        if self.hwnd:
            ctypes.windll.user32.PostMessageW(self.hwnd, 0x0400 + 21, wparam, 0)

    def show(self):
        """Показать значок (окно спрятано)."""
        self._post(1)

    def hide(self):
        """Убрать значок (окно снова на экране)."""
        self._post(2)

    def stop(self):
        self._post(3)

    def poll(self):
        out = []
        while True:
            try:
                out.append(self.queue.get_nowait())
            except Exception:
                return out

    # поток значка
    def _loop(self):
        try:
            self._run()
        except Exception:
            self.ok = False
        finally:
            if self._ready:
                self._ready.set()

    def _run(self):
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                        ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
                        ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON), ("szTip", ctypes.c_wchar * 128),
                        ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD), ("szInfo", ctypes.c_wchar * 256),
                        ("uVersion", wintypes.UINT), ("szInfoTitle", ctypes.c_wchar * 64), ("dwInfoFlags", wintypes.DWORD)]

        class POINT(ctypes.Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

        user32.DefWindowProcW.restype = LRESULT
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                           ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        user32.LoadIconW.restype = wintypes.HICON
        user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPVOID]
        user32.CreatePopupMenu.restype = wintypes.HMENU
        user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
        user32.SetMenuDefaultItem.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
        user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.LPVOID]
        user32.DestroyMenu.argtypes = [wintypes.HMENU]
        user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.RegisterWindowMessageW.restype = wintypes.UINT
        user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.PostQuitMessage.argtypes = [ctypes.c_int]
        user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        WM_DESTROY, WM_COMMAND, WM_USER, WM_LBUTTONUP, WM_RBUTTONUP, WM_LBUTTONDBLCLK = 0x0002, 0x0111, 0x0400, 0x0202, 0x0205, 0x0203
        NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
        NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 1, 2, 4, 0x10
        CB, CTRL = WM_USER + 20, WM_USER + 21
        IDS = {2001: self.SHOW, 2002: self.OPEN, 2003: self.SUPPORT, 2004: self.QUIT}
        taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        hinst = kernel32.GetModuleHandleW(None)
        st = {"nid": None}
        name = self.app_name

        def make_nid(hwnd):
            hicon = None
            if self.icon_path and os.path.exists(self.icon_path):
                hicon = user32.LoadImageW(None, self.icon_path, 1, 0, 0, 0x10 | 0x40)
            if not hicon:
                hicon = user32.LoadIconW(None, ctypes.c_void_p(32512))
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd, nid.uID, nid.uFlags, nid.uCallbackMessage, nid.hIcon = hwnd, 1, NIF_MESSAGE | NIF_ICON | NIF_TIP, CB, hicon
            nid.szTip = ("%s — сервер работает. Щёлкните, чтобы открыть окно" % name)[:127]
            return nid

        def add(hwnd):
            if st["nid"]:
                return
            nid = make_nid(hwnd)
            shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
            st["nid"] = nid
            self.visible = True
            if not self._balloon_shown:        # один раз за запуск подсказать, куда делось окно
                self._balloon_shown = True
                nid.uFlags = NIF_INFO
                nid.szInfoTitle = name[:63]
                nid.szInfo = "Сервер продолжает работать. Окно — по значку в области уведомлений."[:255]
                nid.dwInfoFlags = 1          # NIIF_INFO
                shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

        def remove():
            if st["nid"]:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(st["nid"]))
                st["nid"] = None
            self.visible = False

        def menu(hwnd):
            m = user32.CreatePopupMenu()
            user32.AppendMenuW(m, 0, 2001, "Показать окно сервера")
            user32.AppendMenuW(m, 0, 2002, "Открыть программу")
            if self.support:
                user32.AppendMenuW(m, 0, 2003, "Техподдержка")
            user32.AppendMenuW(m, 0x800, 0, None)
            user32.AppendMenuW(m, 0, 2004, "Закрыть программу…")
            user32.SetMenuDefaultItem(m, 2001, 0)
            pt = POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            user32.SetForegroundWindow(hwnd)
            user32.TrackPopupMenu(m, 0x0020, pt.x, pt.y, 0, hwnd, None)
            user32.PostMessageW(hwnd, 0, 0, 0)
            user32.DestroyMenu(m)

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == CB:
                if lparam == WM_RBUTTONUP:
                    menu(hwnd)
                elif lparam in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self.queue.put(self.SHOW)
                return 0
            if msg == WM_COMMAND:
                cmd = IDS.get(wparam & 0xFFFF)
                if cmd:
                    self.queue.put(cmd)
                return 0
            if msg == CTRL:
                if wparam == 1:
                    add(hwnd)
                elif wparam == 2:
                    remove()
                elif wparam == 3:
                    user32.DestroyWindow(hwnd)
                return 0
            if msg == taskbar_created and st["nid"]:
                st["nid"] = None
                add(hwnd)
                return 0
            if msg == WM_DESTROY:
                remove()
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        proc = WNDPROC(wndproc)
        wc = WNDCLASSW()
        wc.lpfnWndProc = proc
        wc.hInstance = hinst
        wc.lpszClassName = "%sWinTrayWnd" % name
        user32.RegisterClassW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(0, wc.lpszClassName, name, 0, 0, 0, 0, 0, None, None, hinst, None)
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        self.hwnd = None


def attach_window(root, app_name, icon_path, can_hide, actions):
    """Подключить сворачивание окна tkinter в значок.

    can_hide() — можно ли прятать сейчас (False, если включён автозапуск: тогда значок даёт процесс --tray);
    actions — {"open": ..., "support": ..., "quit": ...}, вызываются в потоке tkinter.
    Возвращает WindowTray или None (не Windows / не удалось).
    """
    if not IS_WIN:
        return None
    wt = WindowTray(app_name, icon_path, support=bool(actions.get("support")))
    if not wt.start():
        return None
    st = {"hidden": False}

    def show_window():
        st["hidden"] = False
        wt.hide()
        root.deiconify()
        root.state("normal")
        root.lift()
        try:
            root.focus_force()
        except Exception:
            pass

    def on_unmap(e):
        if e.widget is not root or st["hidden"]:
            return
        try:
            iconic = root.state() == "iconic"
        except Exception:
            return
        if iconic and can_hide():
            st["hidden"] = True
            root.withdraw()            # убрать с панели задач
            wt.show()

    def tick():
        for cmd in wt.poll():
            if cmd == WindowTray.SHOW:
                show_window()
            elif cmd == WindowTray.QUIT:
                show_window()          # подтверждение показываем поверх окна
                root.after(50, actions["quit"])
            elif actions.get(cmd):
                actions[cmd]()
        try:
            root.after(250, tick)
        except Exception:
            pass

    root.bind("<Unmap>", on_unmap, add="+")
    root.after(250, tick)
    wt.show_window = show_window
    return wt
