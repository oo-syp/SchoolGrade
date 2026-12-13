# -*- coding: utf-8 -*-
"""Обновление программы из окна: проверка релиза на GitHub, загрузка ZIP, замена exe и перезапуск.

Порядок работы (Windows, exe собран PyInstaller):
  1. check()        — спрашивает GitHub о последнем релизе и выбирает ZIP нужной разрядности;
  2. download()     — скачивает архив во временную папку внутри папки данных (с отображением хода);
  3. stage()        — достаёт из архива новый exe и кладёт его рядом с текущим под именем «<имя>.exe.new»,
                      проверяя, что это действительно исполняемый файл Windows подходящего размера;
  4. launch()       — пишет вспомогательный .bat и запускает его отдельным процессом. Скрипт ждёт, пока
                      текущий exe освободится, подменяет его новым и запускает программу заново. Если замена
                      не удалась — запускает прежнюю версию, ничего не теряя.
Работающий exe в Windows заменить нельзя, поэтому замену делает отдельный скрипт после выхода программы.
Папка с данными (база, резервные копии, сертификаты) при обновлении не затрагивается.
"""
import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.request
import zipfile

CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
IS_WIN = os.name == "nt"
MIN_EXE_SIZE = 3 * 1024 * 1024        # настоящий exe с Python заведомо больше
USER_AGENT = "%s-updater/%s"


class UpdateError(Exception):
    """Понятная пользователю причина, по которой обновить не удалось."""


def version_tuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def arch_name():
    """'x64' для 64-разрядного процесса, иначе 'x86' (так названы архивы релизов)."""
    return "x64" if struct.calcsize("P") * 8 == 64 else "x86"


def pick_asset(assets, app, arch):
    """Выбирает ZIP релиза: сначала «<App>…<arch>…zip», затем любой ZIP с названием программы, затем единственный ZIP."""
    zips = [a for a in assets or [] if str(a.get("name", "")).lower().endswith(".zip")]
    rx = re.compile(re.escape(app) + r".*" + re.escape(arch) + r".*\.zip$", re.I)
    for a in zips:
        if rx.search(a["name"]):
            return a
    other = "x86" if arch == "x64" else "x64"
    same = [a for a in zips if app.lower() in a["name"].lower() and other not in a["name"].lower()]
    if same:
        return same[0]
    if len(zips) == 1 and other not in zips[0]["name"].lower():
        return zips[0]
    return None


def check(app, repo, current, timeout=8, opener=None, arch=None):
    """Возвращает словарь: latest, newer, name, published, notes, url (страница релиза), asset (dict или None)."""
    url = "https://api.github.com/repos/%s/releases/latest" % repo
    rq = urllib.request.Request(url, headers={"User-Agent": "%s/%s" % (app, current), "Accept": "application/vnd.github+json"})
    try:
        with (opener or urllib.request.urlopen)(rq, timeout=timeout) as r:
            info = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa — нет сети, прокси, лимит GitHub, нет релизов
        raise UpdateError("Не удалось связаться с GitHub. Проверьте подключение к интернету. (%s)" % e)
    latest = (info.get("tag_name") or "").lstrip("vV")
    asset = pick_asset(info.get("assets"), app, arch or arch_name())
    return {"latest": latest, "newer": bool(latest) and version_tuple(latest) > version_tuple(current),
            "name": info.get("name") or latest, "published": (info.get("published_at") or "")[:10],
            "notes": (info.get("body") or "").strip(), "url": info.get("html_url") or "https://github.com/%s/releases/latest" % repo,
            "asset": ({"name": asset["name"], "url": asset.get("browser_download_url"), "size": int(asset.get("size") or 0)}
                      if asset else None)}


def can_update():
    """(можно ли заменить exe автоматически, причина отказа)."""
    if not getattr(sys, "frozen", False):
        return False, "Программа запущена из исходников, а не из exe. Скачайте новую версию вручную."
    if not IS_WIN:
        return False, "Автоматическое обновление работает только в Windows."
    d = os.path.dirname(sys.executable)
    if not os.access(d, os.W_OK):
        return False, "Нет прав на запись в папку программы (%s). Переместите программу, например, в C:\\SchoolGrade." % d
    return True, ""


def download(url, dest, progress=None, expected=0, timeout=20, opener=None, cancel=None):
    """Скачивает файл в dest частями; progress(done, total). Возвращает размер. При ошибке частичный файл удаляется."""
    rq = urllib.request.Request(url, headers={"User-Agent": USER_AGENT % ("updater", "1")})
    tmp = dest + ".part"
    done = 0
    try:
        with (opener or urllib.request.urlopen)(rq, timeout=timeout) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or expected or 0)
            while True:
                if cancel and cancel():
                    raise UpdateError("Загрузка отменена.")
                chunk = r.read(64 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if expected and done != expected:
            raise UpdateError("Архив скачан не полностью (%d из %d байт). Повторите попытку." % (done, expected))
        if done < 1024:
            raise UpdateError("Получен пустой файл.")
        os.replace(tmp, dest)
        return done
    except UpdateError:
        _rm(tmp)
        raise
    except Exception as e:  # noqa
        _rm(tmp)
        raise UpdateError("Ошибка загрузки: %s" % e)


def _rm(p):
    try:
        os.remove(p)
    except OSError:
        pass


def is_pe_exe(path):
    """Грубая проверка: файл начинается с «MZ» и содержит заголовок PE."""
    try:
        with open(path, "rb") as f:
            head = f.read(64)
            if head[:2] != b"MZ" or len(head) < 64:
                return False
            off = struct.unpack("<I", head[60:64])[0]
            f.seek(off)
            return f.read(4) == b"PE\x00\x00"
    except OSError:
        return False


def stage(zip_path, app, target_exe, min_size=MIN_EXE_SIZE):
    """Достаёт «<app>.exe» из архива в «<target_exe>.new». Возвращает путь к нему."""
    try:
        z = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile:
        raise UpdateError("Скачанный файл не является ZIP-архивом.")
    with z:
        want = (app + ".exe").lower()
        cand = [n for n in z.namelist() if n.replace("\\", "/").split("/")[-1].lower() == want and not n.endswith("/")]
        if not cand:
            raise UpdateError("В архиве нет файла %s.exe." % app)
        new = target_exe + ".new"
        with z.open(cand[0]) as src, open(new, "wb") as dst:
            while True:
                b = src.read(256 * 1024)
                if not b:
                    break
                dst.write(b)
    if os.path.getsize(new) < min_size or not is_pe_exe(new):
        _rm(new)
        raise UpdateError("Файл в архиве не похож на программу Windows (повреждён?). Обновление отменено.")
    return new


def make_script(exe, new, pid, stop_cmds=(), start_cmds=(), log=None, tries=120):
    """Текст .bat: подождать выхода программы, подменить exe, запустить заново.

    stop_cmds/start_cmds — команды остановки и запуска службы или задания планировщика (если настроен автозапуск);
    тогда скрипт запускают с правами администратора."""
    q = lambda s: '"%s"' % s
    log = log or (exe + ".update.log")
    lines = ["@echo off", "chcp 65001 >nul", "setlocal",
             "set EXE=%s" % q(exe), "set NEW=%s" % q(new), "set LOG=%s" % q(log),
             "echo [%%date%% %%time%%] update started > %LOG%"]
    for c in stop_cmds:
        lines.append("%s >> %%LOG%% 2>&1" % c)
    lines += [
        "set /a N=0",
        ":wait",
        'tasklist /FI "PID eq %d" 2>nul | find "%d" >nul' % (pid, pid),
        "if not errorlevel 1 (",
        "  set /a N+=1",
        "  if %%N%% GEQ %d goto fail" % tries,
        "  ping -n 2 127.0.0.1 >nul",
        "  goto wait",
        ")",
        "set /a N=0",
        ":swap",
        "move /Y %NEW% %EXE% >> %LOG% 2>&1",
        "if not errorlevel 1 goto ok",
        "set /a N+=1",
        "if %%N%% GEQ %d goto fail" % tries,
        "ping -n 2 127.0.0.1 >nul",
        "goto swap",
        ":ok",
        "echo [%date% %time%] exe replaced >> %LOG%",
        "goto run",
        ":fail",
        "echo [%date% %time%] replace failed, starting previous version >> %LOG%",
        "del /F /Q %NEW% >nul 2>&1",
        ":run",
    ]
    for c in start_cmds:
        lines.append("%s >> %%LOG%% 2>&1" % c)
    lines.append('start "" %EXE%')
    lines.append('(goto) 2>nul & del /F /Q "%~f0"')
    return "\r\n".join(lines) + "\r\n"


def clean_env():
    """Окружение без служебных переменных PyInstaller, иначе новый процесс попытается использовать временную папку старого."""
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("_PYI") or k == "_MEIPASS2":
            env.pop(k, None)
    return env


def launch(script_text, workdir, elevated=False, runner=None):
    """Записывает и запускает скрипт отдельным процессом. runner подменяют в тестах."""
    path = os.path.join(workdir, "update_%d.bat" % int(time.time()))
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(script_text)
    if runner:
        return runner(path, elevated)
    if elevated:
        import ctypes
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", '/c "%s"' % path, workdir, 0)
        if r <= 32:
            raise UpdateError("Обновление отменено: не получено подтверждение прав администратора.")
    else:
        subprocess.Popen(["cmd.exe", "/c", path], cwd=workdir, env=clean_env(), close_fds=True,
                         creationflags=CREATE_NO_WINDOW | DETACHED_PROCESS)
    return path
