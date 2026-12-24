# -*- coding: utf-8 -*-
"""Оформление окна управления (tkinter) в стиле программ: спокойные цвета, карточки, плоские кнопки.

Только стандартная библиотека; работает на Windows 7–11. Модуль не знает о сервере — он даёт виджеты и
диалог обновления, а окно собирает main.py."""
import os
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk

from . import selfupdate

FONT = "Segoe UI"
MONO = "Consolas"


class Theme:
    def __init__(self, accent, accent_hover, accent_soft):
        self.accent, self.accent_hover, self.accent_soft = accent, accent_hover, accent_soft
        self.bg = "#f2f3f5"
        self.card = "#ffffff"
        self.line = "#e1e3e8"
        self.text = "#1c1c1e"
        self.muted = "#6b7280"
        self.ok = "#1f9d55"
        self.warn = "#b26a00"
        self.bad = "#c2362f"
        self.btn = "#e9ebef"
        self.btn_hover = "#dde0e6"


GRADE = Theme("#2f6fdb", "#2860c0", "#e4edfb")
TEST = Theme("#1f9d63", "#188552", "#e0f3ea")


class FlatButton(tk.Label):
    """Плоская кнопка: kind = 'primary' | 'secondary' | 'danger' | 'link'. Работает с мышью и клавиатурой."""

    def __init__(self, parent, th, text, command, kind="secondary", width=None, bold=False):
        self.th, self.kind, self.command, self._enabled = th, kind, command, True
        bg = parent.cget("bg")
        super().__init__(parent, text=text, cursor="hand2", takefocus=1, padx=14, pady=7, bd=0,
                         font=(FONT, 9, "bold" if bold or kind == "primary" else "normal"), width=width or 0,
                         highlightthickness=1, highlightbackground=bg, highlightcolor=th.accent)
        self._bg_parent = bg
        self._paint(False)
        self.bind("<Enter>", lambda e: self._paint(True))
        self.bind("<Leave>", lambda e: self._paint(False))
        self.bind("<Button-1>", self._click)
        self.bind("<Return>", self._click)
        self.bind("<space>", self._click)

    def _colors(self, hover):
        t = self.th
        if self.kind == "primary":
            return ("#ffffff", t.accent_hover if hover else t.accent)
        if self.kind == "danger":
            return ("#ffffff", "#a82d27") if hover else ("#ffffff", t.bad)
        if self.kind == "link":
            return (t.accent_hover if hover else t.accent, self._bg_parent)
        return (t.text, t.btn_hover if hover else t.btn)

    def _paint(self, hover):
        fg, bg = self._colors(hover and self._enabled)
        if not self._enabled:
            fg = "#9aa0a8"
            bg = self._bg_parent if self.kind == "link" else self.th.btn
        self.configure(fg=fg, bg=bg)

    def _click(self, _e=None):
        if self._enabled and self.command:
            self.command()

    def set_enabled(self, on):
        self._enabled = bool(on)
        self.configure(cursor="hand2" if on else "arrow")
        self._paint(False)

    def set_text(self, t):
        self.configure(text=t)


class Card(tk.Frame):
    """Белая карточка с тонкой рамкой и необязательным заголовком."""

    def __init__(self, parent, th, title=None, pad=14):
        super().__init__(parent, bg=th.line, bd=0)
        self.th = th
        self.inner = tk.Frame(self, bg=th.card)
        self.inner.pack(fill="both", expand=True, padx=1, pady=1)
        self.body = tk.Frame(self.inner, bg=th.card)
        self.body.pack(fill="both", expand=True, padx=pad, pady=pad)
        if title:
            tk.Label(self.body, text=title, bg=th.card, fg=th.text, font=(FONT, 10, "bold")).pack(anchor="w", pady=(0, 8))


class StatusPill(tk.Frame):
    """Цветной кружок и подпись состояния сервера."""

    def __init__(self, parent, th):
        super().__init__(parent, bg=parent.cget("bg"))
        self.th = th
        self.dot = tk.Canvas(self, width=12, height=12, bg=parent.cget("bg"), highlightthickness=0)
        self.dot.pack(side="left", padx=(0, 7))
        self._oval = self.dot.create_oval(1, 1, 11, 11, fill=th.ok, outline="")
        self.lbl = tk.Label(self, text="", bg=parent.cget("bg"), fg=th.text, font=(FONT, 10, "bold"))
        self.lbl.pack(side="left")

    def set(self, text, level="ok"):
        col = {"ok": self.th.ok, "warn": self.th.warn, "bad": self.th.bad}.get(level, self.th.ok)
        self.dot.itemconfigure(self._oval, fill=col)
        self.lbl.configure(text=text)


def app_icon(root, path, size=64):
    """PNG-значок для шапки (Tk 8.6 читает PNG). Возвращает PhotoImage или None; ссылку нужно сохранить."""
    try:
        img = tk.PhotoImage(file=path)
        k = max(1, img.width() // size)
        return img.subsample(k, k) if k > 1 else img
    except Exception:
        return None


def header(parent, th, name, subtitle, version, icon_img=None):
    f = tk.Frame(parent, bg=th.bg)
    if icon_img is not None:
        lab = tk.Label(f, image=icon_img, bg=th.bg, bd=0)
        lab.image = icon_img
        lab.pack(side="left", padx=(0, 14))
    box = tk.Frame(f, bg=th.bg)
    box.pack(side="left", fill="x", expand=True)
    row = tk.Frame(box, bg=th.bg)
    row.pack(anchor="w")
    tk.Label(row, text=name, bg=th.bg, fg=th.text, font=(FONT, 22, "bold")).pack(side="left")
    tk.Label(row, text=" v" + version, bg=th.bg, fg=th.muted, font=(FONT, 10)).pack(side="left", pady=(10, 0))
    tk.Label(box, text=subtitle, bg=th.bg, fg=th.muted, font=(FONT, 10)).pack(anchor="w")
    return f


def url_rows(parent, th, urls, on_copy):
    """Список адресов: основной выделен, на каждый — кнопка «Копировать»."""
    for w in list(parent.winfo_children()):
        w.destroy()
    for i, u in enumerate(urls):
        row = tk.Frame(parent, bg=th.accent_soft if i == 0 else th.card, highlightthickness=1,
                       highlightbackground=th.line)
        row.pack(fill="x", pady=2)
        tk.Label(row, text=u, bg=row.cget("bg"), fg=th.text, font=(MONO, 10), anchor="w").pack(side="left", padx=10, pady=6)
        if i == 0:
            tk.Label(row, text="основной", bg=row.cget("bg"), fg=th.accent, font=(FONT, 8, "bold")).pack(side="left")
        FlatButton(row, th, "Копировать", lambda u=u: on_copy(u), kind="link").pack(side="right", padx=4)


def style_progress(th):
    st = ttk.Style()
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    st.configure("App.Horizontal.TProgressbar", troughcolor=th.btn, background=th.accent, bordercolor=th.btn,
                 lightcolor=th.accent, darkcolor=th.accent, thickness=10)
    return "App.Horizontal.TProgressbar"


def center(win, parent, w, h):
    try:
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 3
        win.geometry("%dx%d+%d+%d" % (w, h, max(0, x), max(0, y)))
    except tk.TclError:
        win.geometry("%dx%d" % (w, h))


class Updater:
    """Баннер «Доступна новая версия» и диалог обновления. hooks — словарь функций из main.py:
        before_apply()   — резервная копия и остановка сервера (вызывается перед запуском скрипта замены);
        autostart()      — None или (stop_cmds, start_cmds) для службы/задания планировщика;
        quit()           — закрыть окно и завершить программу;
        data_dir         — папка данных."""

    def __init__(self, root, th, app, repo, version, hooks, slot):
        self.root, self.th, self.app, self.repo, self.version, self.hooks = root, th, app, repo, version, hooks
        self.info = None
        self.q = queue.Queue()
        self.banner = tk.Frame(slot, bg="#fff7e0", highlightthickness=1, highlightbackground="#f0d98c")
        self.banner_lbl = tk.Label(self.banner, text="", bg="#fff7e0", fg="#5c4300", font=(FONT, 9, "bold"))
        self.banner_lbl.pack(side="left", padx=12, pady=8)
        FlatButton(self.banner, th, "Обновить", self.open_dialog, kind="primary").pack(side="right", padx=8, pady=4)
        self.progress_style = style_progress(th)

    # ---- проверка
    def check(self, silent, done=None):
        """Запрос в фоне. silent=True — при ошибке и отсутствии новой версии ничего не показывать."""
        def work():
            try:
                self.q.put(("ok", selfupdate.check(self.app, self.repo, self.version), silent, done))
            except selfupdate.UpdateError as e:
                self.q.put(("err", str(e), silent, done))
        threading.Thread(target=work, daemon=True).start()
        self.root.after(200, self._poll)

    def _poll(self):
        try:
            kind, data, silent, done = self.q.get_nowait()
        except queue.Empty:
            self.root.after(200, self._poll)
            return
        if done:
            done()
        if kind == "err":
            if not silent:
                self._msg("Обновление", data)
            return
        self.info = data
        if data["newer"]:
            self.banner_lbl.configure(text="Доступна версия %s (у вас %s)" % (data["latest"], self.version))
            self.banner.pack(fill="x", pady=(0, 10))
            if not silent:
                self.open_dialog()
        else:
            self.banner.pack_forget()
            if not silent:
                self._msg("Обновление", "Установлена последняя версия (%s)." % self.version)

    def _msg(self, title, text):
        from tkinter import messagebox
        messagebox.showinfo(title, text, parent=self.root)

    # ---- диалог
    def open_dialog(self):
        info = self.info
        if not info or not info["newer"]:
            return self.check(False)
        th = self.th
        win = tk.Toplevel(self.root)
        win.title("Обновление %s" % self.app)
        win.configure(bg=th.bg)
        win.transient(self.root)
        win.resizable(False, False)
        center(win, self.root, 520, 470)
        win.grab_set()
        pad = tk.Frame(win, bg=th.bg)
        pad.pack(fill="both", expand=True, padx=20, pady=18)
        tk.Label(pad, text="Версия %s" % info["latest"], bg=th.bg, fg=th.text, font=(FONT, 16, "bold")).pack(anchor="w")
        sub = "Сейчас установлена %s" % self.version + (" · выпущена %s" % info["published"] if info["published"] else "")
        tk.Label(pad, text=sub, bg=th.bg, fg=th.muted, font=(FONT, 9)).pack(anchor="w", pady=(0, 10))
        card = Card(pad, th, "Что нового")
        card.pack(fill="both", expand=True)
        txt = tk.Text(card.body, height=9, wrap="word", font=(FONT, 9), bd=0, bg=th.card, fg=th.text, relief="flat")
        txt.pack(fill="both", expand=True)
        txt.insert("1.0", info["notes"] or "Описание изменений не указано. Подробности — на странице релиза.")
        txt.configure(state="disabled")
        ok, why = selfupdate.can_update()
        if not info["asset"]:
            ok, why = False, "В релизе нет архива для вашей версии Windows (%s)." % selfupdate.arch_name()
        status = tk.Label(pad, text=why if not ok else "Перед заменой будет создана резервная копия данных. Программа закроется и запустится снова.",
                          bg=th.bg, fg=th.warn if not ok else th.muted, font=(FONT, 9), wraplength=470, justify="left")
        status.pack(anchor="w", pady=(10, 4))
        bar = ttk.Progressbar(pad, style=self.progress_style, mode="determinate", maximum=100)
        row = tk.Frame(pad, bg=th.bg)
        row.pack(fill="x", pady=(6, 0))
        later = FlatButton(row, th, "Позже", win.destroy)
        later.pack(side="right")
        go = FlatButton(row, th, "Обновить сейчас", None, kind="primary")
        go.pack(side="right", padx=(0, 8))
        if not ok:
            go.set_text("Открыть страницу релиза")
            go.command = lambda: (webbrowser.open(info["url"]), win.destroy())
            return
        cancel = {"v": False}

        def start():
            go.set_enabled(False)
            later.set_text("Отмена")
            later.command = lambda: cancel.__setitem__("v", True)
            bar.pack(fill="x", before=row)
            self._run(win, info, status, bar, cancel, later)
        go.command = start

    def _run(self, win, info, status, bar, cancel, later):
        q = queue.Queue()
        exe = sys.executable
        data_dir = self.hooks["data_dir"]
        tmpdir = os.path.join(data_dir, "update")
        os.makedirs(tmpdir, exist_ok=True)
        zpath = os.path.join(tmpdir, info["asset"]["name"])

        def work():
            try:
                def prog(d, t):
                    q.put(("p", d, t))
                selfupdate.download(info["asset"]["url"], zpath, prog, expected=info["asset"]["size"], cancel=lambda: cancel["v"])
                q.put(("s", "Проверка подписи выпуска…"))
                selfupdate.verify(info, zpath)
                q.put(("s", "Распаковка…"))
                new = selfupdate.stage(zpath, self.app, exe)
                q.put(("done", new))
            except selfupdate.UpdateError as e:
                q.put(("err", str(e)))
            except Exception as e:  # noqa
                q.put(("err", "Непредвиденная ошибка: %s" % e))

        def poll():
            try:
                while True:
                    m = q.get_nowait()
                    if m[0] == "p":
                        d, t = m[1], m[2]
                        if t:
                            bar["value"] = d * 100.0 / t
                        status.configure(text="Загрузка: %.1f МБ%s" % (d / 1048576.0, " из %.1f МБ" % (t / 1048576.0) if t else ""), fg=self.th.muted)
                    elif m[0] == "s":
                        status.configure(text=m[1])
                    elif m[0] == "err":
                        status.configure(text=m[1], fg=self.th.bad)
                        later.set_text("Закрыть")
                        later.command = win.destroy
                        return
                    elif m[0] == "done":
                        return self._apply(win, m[1], status)
            except queue.Empty:
                pass
            win.after(150, poll)
        threading.Thread(target=work, daemon=True).start()
        poll()

    def _apply(self, win, new, status):
        status.configure(text="Подготовка к перезапуску…", fg=self.th.muted)
        win.update_idletasks()
        try:
            auto = self.hooks["autostart"]()
            self.hooks["before_apply"]()
            exe = sys.executable
            stop, start = auto if auto else ((), ())
            log = os.path.join(self.hooks["data_dir"], "update.log")
            marker = os.path.join(self.hooks["data_dir"], selfupdate.MARKER)
            text = selfupdate.make_script(exe, new, os.getpid(), stop, start, log=log, marker=marker, ppid=selfupdate.loader_pid())
            status.configure(text="Запуск обновления…", fg=self.th.muted)
            win.update_idletasks()
            selfupdate.launch(text, self.hooks["data_dir"], elevated=bool(auto), log=log)
        except selfupdate.UpdateError as e:
            status.configure(text=str(e), fg=self.th.bad)
            return
        except Exception as e:  # noqa
            status.configure(text="Не удалось запустить обновление: %s" % e, fg=self.th.bad)
            return
        self.hooks["quit"]()
