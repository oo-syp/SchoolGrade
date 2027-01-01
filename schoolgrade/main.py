# -*- coding: utf-8 -*-
"""Точка входа SchoolGrade: запуск сервера и окна управления.

  SchoolGrade.exe                 — окно управления сервером (по умолчанию)
  SchoolGrade.exe --nogui         — без окна (служба / консоль)
  SchoolGrade.exe --port 8090     — другой порт
  SchoolGrade.exe --data D:\\SG    — папка с данными
  SchoolGrade.exe --local         — доступ только с этого компьютера
  SchoolGrade.exe --headless      — сервер без окна (автозапуск через планировщик заданий)
  SchoolGrade.exe --service       — запуск диспетчером служб Windows (вручную не использовать)
  SchoolGrade.exe --service-install / --service-remove / --service-start / --service-stop  (права администратора)
"""
import argparse
import json
import os
import sys
import threading
import time
import webbrowser

from . import APP_NAME, APP_VERSION, APP_ORG, APP_AUTHOR, APP_CITY_YEAR
from . import api, auth, winservice
from .db import Database, DEFAULT_SUBJECTS, SUBJECT_SHORT
from .server import ServerThread, local_addresses


def resource_dir():
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, "static")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


def default_data_dir():
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cand = os.path.join(base, "SchoolGrade_data")
    try:
        if not os.path.isdir(cand):
            os.makedirs(cand)
        test = os.path.join(cand, ".write_test")
        with open(test, "w") as f:
            f.write("1")
        os.remove(test)
        return cand
    except OSError:
        appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
        cand = os.path.join(appdata, "SchoolGrade")
        if not os.path.isdir(cand):
            os.makedirs(cand)
        return cand


def load_config(data_dir):
    path = os.path.join(data_dir, "config.json")
    cfg = {"port": 8080, "host": "0.0.0.0", "open_browser": True, "backup_keep": 30}
    try:
        with open(path, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(data_dir, cfg):
    try:
        with open(os.path.join(data_dir, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def init_app(data_dir, verbose=False):
    db = Database(os.path.join(data_dir, "schoolgrade.db"))
    auth.ensure_admin(db)
    if db.val("SELECT COUNT(*) FROM subjects") == 0 and db.get_setting("org_type"):
        # предметы заводятся после выбора типа организации (api_org_type_put),
        # но если тип уже выбран, а предметов нет — наполнить базовым набором
        for i, name in enumerate(DEFAULT_SUBJECTS):
            db.ex("INSERT INTO subjects(name,short,sort,category) VALUES(?,?,?,'subject')",
                  (name, SUBJECT_SHORT.get(name, ""), (i + 1) * 10))
    app = api.App(db, data_dir, resource_dir(), verbose)
    api.APP["app"] = app
    api.R.rules(db)          # включить шкалу оценивания (5/10 баллов) из правил школы
    return app


def backup_loop(app, keep):
    while not getattr(app, "stopped", False):
        try:
            last = app.db.get_setting("last_auto_backup", 0) or 0
            if time.time() - float(last) > 24 * 3600:
                app.db.backup(app.backup_dir, "auto")
                app.db.prune_backups(app.backup_dir, keep)
                app.db.set_setting("last_auto_backup", time.time())
        except Exception as e:  # noqa
            sys.stderr.write("Ошибка резервного копирования: %s\n" % e)
        for _ in range(360):
            if getattr(app, "stopped", False):
                return
            time.sleep(10)


def urls(port, host):
    if host in ("127.0.0.1", "localhost"):
        return ["http://127.0.0.1:%d" % port]
    from . import v15
    return v15.addresses(port) + ["http://127.0.0.1:%d" % port]


def _refs_background(app):
    """2.1: проверка справочников при запуске программы и затем раз в сутки (администратору открывать программу не нужно)."""
    try:
        from . import api
        api.refs().start_background()
    except Exception as e:  # noqa — справочник не должен мешать запуску
        sys.stderr.write("Справочники: %s\n" % e)


def start_server(app, cfg):
    """Запустить HTTP/HTTPS-сервер. Бросает OSError, если порт занят."""
    srv = ServerThread(app, cfg["host"], int(cfg["port"]))
    app.port = int(cfg["port"])
    from . import v15
    v15.apply_tls()
    srv.start()
    _refs_background(app)
    return srv


def run_gui(app, srv, cfg, data_dir):
    """app/srv равны None, если сервер уже работает как служба Windows — окно тогда только управляет службой."""
    import tkinter as tk
    from tkinter import messagebox

    st = {"app": app, "srv": srv}
    root = tk.Tk()
    root.title("%s %s — сервер" % (APP_NAME, APP_VERSION))
    root.geometry("680x820")
    root.minsize(620, 760)
    try:
        ico = os.path.join(resource_dir(), "icon.ico")
        if os.path.exists(ico):
            root.iconbitmap(ico)
    except Exception:
        pass
    from . import winui
    th = winui.GRADE
    bg = th.bg
    root.configure(bg=bg)
    outer = tk.Frame(root, bg=bg)
    outer.pack(fill="both", expand=True, padx=20, pady=16)
    icon_img = winui.app_icon(root, os.path.join(resource_dir(), "icon-192.png"))
    winui.header(outer, th, APP_NAME, 'Учёт результатов учебной деятельности учащихся', APP_VERSION, icon_img).pack(fill="x")
    upd_slot = tk.Frame(outer, bg=bg)
    upd_slot.pack(fill="x", pady=(10, 0))
    stat_card = winui.Card(outer, th)
    stat_card.pack(fill="x", pady=(8, 0))
    pill = winui.StatusPill(stat_card.body, th)
    pill.pack(anchor="w")
    tk.Label(stat_card.body, text='Адреса для входа (по имени компьютера — первый в списке):', bg=th.card, fg=th.muted, font=("Segoe UI", 9), justify="left").pack(anchor="w", pady=(8, 4))
    box = tk.Frame(stat_card.body, bg=th.card)
    box.pack(fill="x")
    toast_lbl = tk.Label(stat_card.body, text="", bg=th.card, fg=th.ok, font=("Segoe UI", 9))
    toast_lbl.pack(anchor="w")

    def toast(text):
        toast_lbl.config(text=text)
        root.after(2500, lambda: toast_lbl.config(text=""))

    def copy_one(u):
        root.clipboard_clear()
        root.clipboard_append(u)
        toast("Адрес скопирован")

    def fill_urls():
        try:
            lst = urls(cfg["port"], cfg["host"])
        except Exception:  # noqa — служба ещё не создала базу
            lst = ["http://127.0.0.1:%d" % cfg["port"]]
        winui.url_rows(box, th, lst, copy_one)

    def primary_url():
        return urls(cfg["port"], cfg["host"])[0]

    def copy_url():
        copy_one(primary_url())

    fill_urls()
    ctl = winui.Card(outer, th, "Управление")
    ctl.pack(fill="x", pady=(10, 0))
    btns = tk.Frame(ctl.body, bg=th.card)
    btns.pack(fill="x")

    def open_browser():
        webbrowser.open("http://127.0.0.1:%d" % cfg["port"])

    def backup_now():
        if not st["app"]:
            messagebox.showinfo(APP_NAME, "Сервер работает как служба. Резервную копию можно создать в программе: Администрирование → Резервные копии.")
            return
        try:
            p = st["app"].db.backup(st["app"].backup_dir, "manual")
            messagebox.showinfo(APP_NAME, "Резервная копия создана:\n" + p)
        except Exception as e:
            messagebox.showerror(APP_NAME, str(e))

    def open_folder():
        try:
            os.startfile(data_dir)  # Windows
        except AttributeError:
            webbrowser.open("file://" + data_dir)

    def reset_admin():
        if not st["app"]:
            messagebox.showinfo(APP_NAME, "Сервер работает как служба. Для сброса пароля временно отключите автозапуск.")
            return
        if not messagebox.askyesno(APP_NAME, "Сбросить пароль пользователя admin?\n"
                                             "Будет создан временный пароль, который нужно сменить при входе."):
            return
        pw = auth.reset_admin(st["app"].db)
        st["app"].db.audit(None, "127.0.0.1", "admin_reset", "из окна сервера")
        win = tk.Toplevel(root)
        win.title(APP_NAME)
        win.configure(bg=bg)
        tk.Label(win, text="Логин: admin\nВременный пароль:", bg=bg, font=("Segoe UI", 10)).pack(padx=20, pady=(14, 4))
        e = tk.Entry(win, font=("Consolas", 14), justify="center", width=14)
        e.insert(0, pw)
        e.configure(state="readonly")
        e.pack(padx=20)
        tk.Label(win, text="Запишите его — после закрытия окна он больше не будет показан.", bg=bg, fg="#a33",
                 font=("Segoe UI", 8)).pack(padx=20, pady=6)
        tk.Button(win, text="Закрыть", command=win.destroy, width=12).pack(pady=(0, 12))

    def service_on():
        return winservice.status() != "none"

    def quit_app():
        if service_on():
            messagebox.showinfo(APP_NAME, "Включён автозапуск (служба Windows или задание планировщика), поэтому закрыть программу крестиком нельзя.\n\n"
                                "Остановить сервер можно только в «Диспетчере задач» (от имени администратора) "
                                "или в services.msc (служба «SchoolGrade»).")
            return
        if messagebox.askyesno(APP_NAME, "Остановить сервер? Пользователи в сети потеряют доступ."):
            if st["srv"]:
                st["srv"].stop()
            if st["app"]:
                st["app"].stopped = True
                st["app"].db.close()
            if st.get("tray"):
                st["tray"].stop()
            root.destroy()

    def check_updates():
        upd.check(False)

    def support():
        import struct
        import urllib.parse
        school = ""
        try:
            school = (st["app"].db.get_setting("school", {}) or {}).get("Наименование", "") if st["app"] else ""
        except Exception:  # noqa
            pass
        webbrowser.open(_support_base(data_dir) + "?" + urllib.parse.urlencode(
            {"from": "schoolgrade", "ver": APP_VERSION, "bits": 64 if struct.calcsize("P") == 8 else 32, "school": school}))

    items = [("Открыть программу", open_browser, "primary"), ("Копировать адрес", copy_url, "secondary"),
             ("Резервная копия", backup_now, "secondary"), ("Папка с данными", open_folder, "secondary"),
             ("Сбросить пароль", reset_admin, "secondary"), ("Проверить обновления", check_updates, "secondary"),
             ("Техподдержка", support, "secondary"), ("Остановить", quit_app, "danger")]
    for i, (text, cmd, kind) in enumerate(items):
        winui.FlatButton(btns, th, text, cmd, kind=kind).grid(row=i // 3, column=i % 3, padx=3, pady=3, sticky="ew")
    for c in range(3):
        btns.grid_columnconfigure(c, weight=1, uniform="b")

    # --- служба Windows
    svc_card = winui.Card(outer, th, "Автозапуск")
    svc_card.pack(fill="x", pady=(10, 0))
    svc = svc_card.body
    var = tk.BooleanVar(value=service_on())
    chk = tk.Checkbutton(svc, text="Запускать при старте Windows (автозагрузка)", variable=var, bg=th.card, activebackground=th.card, fg=th.text,
                         selectcolor=th.card, font=("Segoe UI", 10))
    chk.pack(anchor="w")
    svc_lbl = tk.Label(svc, text="", bg=th.card, fg=th.muted, font=("Segoe UI", 9), justify="left", wraplength=560)
    svc_lbl.pack(anchor="w")
    tk.Label(svc, text="Сервер запускается при включении компьютера, до входа пользователя в систему. Пока автозапуск включён, окно "
                       "нельзя закрыть крестиком; остановить сервер можно в «Диспетчере задач» (от администратора) или в «Планировщике заданий».", bg=th.card, fg=th.muted, font=("Segoe UI", 8), justify="left", wraplength=560).pack(anchor="w", pady=(2, 8))

    def refresh_svc():
        s = winservice.status()
        k = winservice.kind() if s != "none" else "none"
        names = {"none": "выключен", "running": "включён, работает", "stopped": "включён, но сервер остановлен", "pending": "запускается…"}
        how = {"service": " (служба Windows)", "task": " (задание планировщика)"}.get(k, "")
        svc_lbl.config(text="Автозапуск: " + names.get(s, s) + how + ("" if winservice.IS_WIN else " (только в Windows)"))
        pill.set("Сервер работает в фоне (автозапуск)" if s in ("running", "pending") else
                 ("Автозапуск включён, но сервер остановлен" if s == "stopped" else "Сервер работает"),
                 "warn" if s == "stopped" else "ok")

    def restart_local():
        try:
            if st["app"] is None:
                st["app"] = init_app(data_dir)
                threading.Thread(target=backup_loop, args=(st["app"], int(cfg.get("backup_keep", 30))), daemon=True).start()
            st["srv"] = start_server(st["app"], cfg)
        except OSError as e:
            messagebox.showerror(APP_NAME, "Не удалось запустить сервер: %s" % e)

    def stop_local():
        if st["srv"]:
            st["srv"].stop()
            st["srv"] = None
        if st["app"]:
            st["app"].stopped = True
            st["app"].db.close()
            st["app"] = None

    def apply_service():
        want, now = var.get(), service_on()
        if not winservice.IS_WIN:
            messagebox.showinfo(APP_NAME, "Службы Windows доступны только в Windows.")
            var.set(False)
            return
        if want == now and not (want and winservice.status() == "stopped"):
            messagebox.showinfo(APP_NAME, "Изменений нет.")
            return                                   # если автозапуск установлен, но остановлен — «Применить» переустанавливает его
        base = '--data "%s" --port %d' % (data_dir, int(cfg["port"]))
        if want:
            stop_local()                       # освободить порт для службы
            code = winservice.run_elevated("--service-install " + base)
            for _ in range(60):
                if winservice.status() == "running":
                    break
                time.sleep(0.5)
            if winservice.status() == "running":
                from . import tray
                tray.register(APP_NAME, cfg["port"], data_dir)
                tray.start_detached(cfg["port"], data_dir)
                messagebox.showinfo(APP_NAME, "Автозапуск настроен, сервер работает в фоне и будет стартовать вместе с компьютером "
                                    "(до входа пользователя в систему).\n\nВ области уведомлений (рядом с часами) появится значок программы: "
                                    "через него можно открыть программу, а закрыть её — только с логином и паролем администратора.")
            else:
                var.set(False)
                why = ""
                try:
                    with open(os.path.join(data_dir, "service_cmd.log"), encoding="utf-8") as f:
                        why = f.read().strip()
                except OSError:
                    pass
                if code is None:
                    why = "Запрос прав администратора отклонён или не подтверждён."
                messagebox.showerror(APP_NAME, "Автозапуск настроить не удалось.\n\n%s\n\nПодробности: файл service.log и service_cmd.log в папке данных." % (why or "Причина неизвестна."))
                restart_local()
        else:
            code = winservice.run_elevated("--service-remove")
            if winservice.status() == "none":
                from . import tray
                tray.unregister(APP_NAME)
                messagebox.showinfo(APP_NAME, "Служба удалена. Сервер продолжает работать из этого окна.")
                restart_local()
            else:
                var.set(True)
                messagebox.showerror(APP_NAME, "Службу удалить не удалось (нужны права администратора).")
        refresh_svc()

    winui.FlatButton(svc, th, "Применить", apply_service, kind="primary").pack(anchor="w")
    refresh_svc()
    tk.Label(outer, text="Данные: %s" % data_dir, bg=bg, fg=th.muted, font=("Segoe UI", 8), wraplength=600, justify="left").pack(anchor="w", pady=(10, 0))
    tk.Label(outer, text="%s · Разработчик: %s · %s" % (APP_ORG, APP_AUTHOR, APP_CITY_YEAR), bg=bg, fg=th.muted,
             font=("Segoe UI", 8), wraplength=600, justify="left").pack(anchor="w", pady=(2, 0))

    # --- обновление из окна
    def autostart_cmds():
        k = winservice.kind()
        if k == "service":
            return (["sc stop SchoolGrade"], ["sc start SchoolGrade"])
        if k == "task":
            return (["schtasks /End /TN \"SchoolGrade\""], ["schtasks /Run /TN \"SchoolGrade\""])
        return None

    def before_apply():
        if st["app"]:
            try:
                st["app"].db.backup(st["app"].backup_dir, "before_update")
            except Exception:  # noqa — копия не критична для замены exe
                pass
        stop_local()

    def quit_now():
        root.destroy()
        os._exit(0)

    upd = winui.Updater(root, th, APP_NAME, "oo-syp/SchoolGrade", APP_VERSION,
                        {"data_dir": data_dir, "autostart": autostart_cmds, "before_apply": before_apply, "quit": quit_now}, upd_slot)

    def silent_check():
        try:
            if st["app"] and not st["app"].db.get_setting("update_check", True):
                return
        except Exception:  # noqa
            pass
        upd.check(True)
    root.after(2500, silent_check)
    root.protocol("WM_DELETE_WINDOW", quit_app)
    # 2.0: запущено просто как exe (без автозапуска) — при сворачивании окно уходит с панели задач в значок у часов
    try:
        from . import tray as _tray
        st["tray"] = _tray.attach_window(root, APP_NAME, os.path.join(resource_dir(), "icon.ico"),
                                         lambda: st["app"] is not None and not service_on(),
                                         {"open": open_browser, "support": support, "quit": quit_app})
    except Exception:  # noqa — без значка окно просто сворачивается как обычно
        st["tray"] = None
    def tick():
        refresh_svc()
        root.after(5000, tick)
    root.after(5000, tick)
    if cfg.get("open_browser", True):
        root.after(800, open_browser)
    root.mainloop()


def _safe_streams():
    """Вывод в консоль не должен ронять сервер: на Windows с некириллической
    кодовой страницей (или при перенаправлении в файл) print() с русским
    текстом вызывал UnicodeEncodeError."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")
        except Exception:
            pass


def _service_cmd(args, data_dir, cfg):
    """Команды управления службой (выполняются с правами администратора)."""
    if args.service_install:
        ok, msg = winservice.install(data_dir, int(cfg["port"]))
    elif args.service_remove:
        ok, msg = winservice.remove()
    elif args.service_start:
        ok, msg = winservice.start()
    else:
        ok, msg = winservice.stop()
    print(msg)
    try:    # окно программы показывает причину, если запрос выполнялся в отдельном процессе с правами администратора
        with open(os.path.join(data_dir, "service_cmd.log"), "w", encoding="utf-8") as f:
            f.write(("OK: " if ok else "ОШИБКА: ") + msg + "\n")
    except OSError:
        pass
    return 0 if ok else 1


def run_headless(data_dir, cfg):
    """Сервер без окна (автозапуск через планировщик заданий): журнал в service.log, работает до завершения процесса."""
    log = open(os.path.join(data_dir, "service.log"), "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log
    cfg["open_browser"] = False
    print("%s: запуск сервера без окна" % time.strftime("%Y-%m-%d %H:%M:%S"))
    app = init_app(data_dir)
    srv = None
    for attempt in range(30):        # порт может быть занят ещё не закрытым окном — ждём и пробуем снова
        try:
            srv = start_server(app, cfg)
            break
        except OSError as e:
            print("порт %s занят (%s), повтор %d" % (cfg["port"], e, attempt + 1))
            time.sleep(2)
    if srv is None:
        return 1
    threading.Thread(target=backup_loop, args=(app, int(cfg.get("backup_keep", 30))), daemon=True).start()
    print("%s: сервер запущен, порт %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), cfg["port"]))

    def on_shutdown():          # «Закрыть программу» в значке (после проверки администратора)
        print("%s: остановлен администратором из значка" % time.strftime("%Y-%m-%d %H:%M:%S"))
        app.stopped = True
        srv.stop()
        app.db.close()
        os._exit(0)
    app.on_shutdown = on_shutdown
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        srv.stop()
    return 0


def run_as_service(data_dir, cfg):
    log = open(os.path.join(data_dir, "service.log"), "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log
    holder = {}

    def start():
        app = init_app(data_dir)
        holder["app"] = app
        holder["srv"] = start_server(app, cfg)
        app.on_shutdown = lambda: (stop(), os._exit(0))
        threading.Thread(target=backup_loop, args=(app, int(cfg.get("backup_keep", 30))), daemon=True).start()
        print("%s: служба запущена, порт %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), cfg["port"]))

    def stop():
        holder["app"].stopped = True
        holder["srv"].stop()
        holder["app"].db.close()
        print("%s: служба остановлена" % time.strftime("%Y-%m-%d %H:%M:%S"))

    winservice.run_service(start, stop)
    return 0


def _support_base(data_dir):
    """Адрес формы техподдержки: из справочника (список «links») или встроенный на syp.by."""
    from . import refs as _rf
    return _rf.link_offline(data_dir, "support")


def _support_url(data_dir):
    def url():
        import struct
        import urllib.parse
        school = ""
        try:
            import sqlite3
            c = sqlite3.connect(os.path.join(data_dir, "schoolgrade.db"))
            v = c.execute("SELECT value FROM settings WHERE key='school'").fetchone()
            c.close()
            school = (json.loads(v[0]) or {}).get("Наименование", "") if v else ""
        except Exception:  # noqa
            pass
        return _support_base(data_dir) + "?" + urllib.parse.urlencode(
            {"from": "schoolgrade", "ver": APP_VERSION, "bits": 64 if struct.calcsize("P") == 8 else 32, "school": school})
    return url


def main(argv=None):
    _safe_streams()
    ap = argparse.ArgumentParser(prog=APP_NAME)
    ap.add_argument("--port", type=int)
    ap.add_argument("--data")
    ap.add_argument("--local", action="store_true", help="доступ только с этого компьютера")
    ap.add_argument("--nogui", action="store_true")
    ap.add_argument("--nobrowser", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--service", action="store_true", help="запуск диспетчером служб Windows")
    ap.add_argument("--service-install", action="store_true")
    ap.add_argument("--service-remove", action="store_true")
    ap.add_argument("--headless", action="store_true", help="сервер без окна (автозапуск через планировщик)")
    ap.add_argument("--service-start", action="store_true")
    ap.add_argument("--service-stop", action="store_true")
    ap.add_argument("--tray", action="store_true", help="значок в области уведомлений (при автозапуске)")
    args = ap.parse_args(argv)

    data_dir = os.path.abspath(args.data) if args.data else default_data_dir()
    if not os.path.isdir(data_dir):
        os.makedirs(data_dir)
    cfg = load_config(data_dir)
    if args.port:
        cfg["port"] = args.port
    winservice.set_port(cfg["port"])
    if args.local:
        cfg["host"] = "127.0.0.1"
    if args.nobrowser:
        cfg["open_browser"] = False
    if args.tray:
        from . import tray
        return tray.run(APP_NAME, cfg["port"], "X-SchoolGrade", os.path.join(resource_dir(), "icon.ico"), support_url=_support_url(data_dir))
    if args.service_install or args.service_remove or args.service_start or args.service_stop:
        return _service_cmd(args, data_dir, cfg)
    if args.service:
        cfg["open_browser"] = False
        return run_as_service(data_dir, cfg)
    if args.headless:
        return run_headless(data_dir, cfg)
    save_config(data_dir, cfg)

    if winservice.status() in ("running", "pending"):
        # сервер уже работает как служба — окно только показывает адреса и управляет службой
        if args.nogui:
            print("SchoolGrade уже работает как служба Windows.")
            return 0
        try:
            run_gui(None, None, cfg, data_dir)
        except Exception as e:  # noqa
            print("Окно недоступно (%s). SchoolGrade работает как служба Windows." % e)
        return 0

    app = init_app(data_dir, args.verbose)
    try:
        srv = start_server(app, cfg)
    except OSError as e:
        msg = ("Не удалось запустить сервер на порту %s (%s).\n"
               "Возможно, SchoolGrade уже запущен — откройте http://127.0.0.1:%s в браузере." % (cfg["port"], e, cfg["port"]))
        if not args.nogui:
            try:
                import tkinter as tk
                from tkinter import messagebox
                r = tk.Tk(); r.withdraw()
                messagebox.showerror(APP_NAME, msg)
                webbrowser.open("http://127.0.0.1:%s" % cfg["port"])
            except Exception:
                print(msg)
        else:
            print(msg)
        return 1
    threading.Thread(target=backup_loop, args=(app, int(cfg.get("backup_keep", 30))), daemon=True).start()

    if args.nogui:
        print("%s %s запущен. Данные: %s" % (APP_NAME, APP_VERSION, data_dir))
        for u in urls(cfg["port"], cfg["host"]):
            print("  " + u)
        print("Ctrl+C — остановить")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            srv.stop()
        return 0
    try:
        run_gui(app, srv, cfg, data_dir)
    except Exception as e:  # нет графической среды
        print("Окно недоступно (%s), работа в консольном режиме." % e)
        for u in urls(cfg["port"], cfg["host"]):
            print("  " + u)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            srv.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
