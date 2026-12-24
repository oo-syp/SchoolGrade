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
    sign_assets = {}
    for a in info.get("assets") or []:
        nm = str(a.get("name", ""))
        if nm in ("SHA256SUMS.txt", "SHA256SUMS.sig"):
            sign_assets[nm] = a.get("browser_download_url")
    return {"latest": latest, "newer": bool(latest) and version_tuple(latest) > version_tuple(current),
            "sums_url": sign_assets.get("SHA256SUMS.txt"), "sig_url": sign_assets.get("SHA256SUMS.sig"),
            "digest": (asset or {}).get("digest") or "",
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


def make_script(exe, new, pid, stop_cmds=(), start_cmds=(), log=None, tries=120, marker=None, ppid=None):
    """Текст .bat: подождать выхода программы, подменить exe, запустить заново.

    stop_cmds/start_cmds — команды остановки и запуска службы или задания планировщика (если настроен автозапуск);
    тогда скрипт запускают с правами администратора.
    marker — файл, который скрипт создаёт сразу после старта: по нему программа узнаёт, что обновление пошло.
    ppid — процесс-загрузчик PyInstaller (onefile): exe занят и им, поэтому ждём выхода обоих процессов."""
    q = lambda s: '"%s"' % s
    log = log or (exe + ".update.log")
    lines = ["@echo off", "chcp 65001 >nul", "setlocal",
             "set EXE=%s" % q(exe), "set NEW=%s" % q(new), "set LOG=%s" % q(log),
             "echo [%date% %time%] update started >> %LOG%"]
    if marker:
        lines.append("echo started> %s" % q(marker))
    for c in stop_cmds:
        lines.append("%s >> %%LOG%% 2>&1" % c)
    pids = [p for p in (pid, ppid) if p]
    for k, p in enumerate(pids):
        lines += [
            "set /a N=0",
            ":wait%d" % k,
            'tasklist /FI "PID eq %d" 2>nul | find "%d" >nul' % (p, p),
            "if not errorlevel 1 (",
            "  set /a N+=1",
            "  if %%N%% GEQ %d goto fail" % tries,
            "  ping -n 2 127.0.0.1 >nul",
            "  goto wait%d" % k,
            ")",
        ]
    lines += [
        "set /a N=0",
        ":swap",
        "if not exist %NEW% goto done",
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
    lines.append("echo [%date% %time%] program started >> %LOG%")
    lines.append(":done")
    lines.append('(goto) 2>nul & del /F /Q "%~f0"')
    return "\r\n".join(lines) + "\r\n"


def loader_pid():
    """PID процесса-загрузчика PyInstaller (onefile), если родитель — тот же exe; иначе None.

    В режиме «один файл» exe запущен дважды: загрузчик распаковывает Python во временную папку и ждёт дочерний процесс.
    Файл exe занят обоими процессами, поэтому скрипт обновления должен дождаться выхода и загрузчика."""
    if not (IS_WIN and getattr(sys, "frozen", False)):
        return None
    try:
        import ctypes
        from ctypes import wintypes
        ppid = os.getppid()
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        h = k32.OpenProcess(0x1000, False, ppid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if not k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return None
            same = os.path.normcase(os.path.abspath(buf.value)) == os.path.normcase(os.path.abspath(sys.executable))
            return ppid if same else None
        finally:
            k32.CloseHandle(h)
    except Exception:  # noqa
        return None


def clean_env():
    """Окружение без служебных переменных PyInstaller, иначе новый процесс попытается использовать временную папку старого."""
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("_PYI") or k == "_MEIPASS2":
            env.pop(k, None)
    return env


CREATE_BREAKAWAY_FROM_JOB = 0x01000000
CREATE_NEW_PROCESS_GROUP = 0x00000200
MARKER = "update_started.flag"


def _note(log, text):
    """Запись в журнал обновления со стороны программы (скрипт дописывает в тот же файл)."""
    if not log:
        return
    try:
        with open(log, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%d.%m.%Y %H:%M:%S"), text))
    except OSError:
        pass


def _wait_marker(path, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if os.path.exists(path):
            return True
        time.sleep(0.2)
    return os.path.exists(path)


def _start_process(path, workdir, breakaway):
    """Запустить .bat дочерним процессом.

    exe, собранный PyInstaller в один файл, может состоять в задании Windows (job object), которое закрывается вместе
    с программой и завершает все её дочерние процессы. Флаг CREATE_BREAKAWAY_FROM_JOB выводит cmd.exe из задания;
    если задание это запрещает, Windows вернёт ошибку, и будет выбран другой способ."""
    flags = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP | (CREATE_BREAKAWAY_FROM_JOB if breakaway else 0)
    try:
        subprocess.Popen(["cmd.exe", "/c", path], cwd=workdir, env=clean_env(), close_fds=True, creationflags=flags,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, ValueError) as e:
        raise UpdateError("cmd.exe не запустился: %s" % e)


def _start_wmi(path, workdir):
    """Запуск через WMI (Win32_Process.Create): процесс создаёт служба Windows, он не зависит от программы.
    PowerShell 2.0 и новее — есть во всех Windows 7–11."""
    cmd = 'cmd.exe /c ""%s""' % path
    ps = "$r=([wmiclass]'Win32_Process').Create('%s','%s'); exit $r.ReturnValue" % (cmd.replace("'", "''"), workdir.replace("'", "''"))
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps],
                           cwd=workdir, env=clean_env(), creationflags=CREATE_NO_WINDOW, timeout=30,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        raise UpdateError("PowerShell не запустился: %s" % e)
    if r.returncode != 0:
        raise UpdateError("WMI вернул код %s" % r.returncode)


def _start_via_shell(path, workdir, elevated):
    """Запуск через оболочку Windows (ShellExecute): процесс создаёт сама система, а не программа."""
    import ctypes
    verb = "runas" if elevated else "open"
    r = ctypes.windll.shell32.ShellExecuteW(None, verb, "cmd.exe", '/c "%s"' % path, workdir, 0)
    if r <= 32:
        if elevated:
            raise UpdateError("Обновление отменено: не получено подтверждение прав администратора.")
        raise UpdateError("Windows не запустила скрипт обновления (код %d)." % r)


def launch(script_text, workdir, elevated=False, runner=None, log=None, marker_timeout=15):
    """Записывает скрипт и запускает его отдельным процессом; runner подменяют в тестах.

    Возвращает путь к скрипту только после того, как скрипт подтвердил старт (создал файл-маркер). Если подтверждения
    нет, пробует второй способ запуска, а затем выдаёт UpdateError с путём к скрипту — его можно запустить вручную."""
    path = os.path.join(workdir, "update_%d.bat" % int(time.time()))
    marker = os.path.join(workdir, MARKER)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(script_text)
    if runner:
        return runner(path, elevated)
    _rm(marker)
    tried = []
    if elevated:
        methods = [("shell-runas", lambda: _start_via_shell(path, workdir, True))]
    else:
        methods = [("process-breakaway", lambda: _start_process(path, workdir, True)),
                   ("wmi", lambda: _start_wmi(path, workdir)),
                   ("process", lambda: _start_process(path, workdir, False))]
    for name, fn in methods:
        _note(log, "запуск скрипта %s (способ: %s)" % (path, name))
        try:
            fn()
        except UpdateError as e:
            _note(log, "ошибка запуска: %s" % e)
            tried.append(str(e))
            if elevated:
                raise
            continue
        wait = marker_timeout * (8 if elevated else 1)       # на запрос UAC пользователю нужно время
        if MARKER not in script_text or _wait_marker(marker, wait):
            _note(log, "скрипт подтвердил старт (%s)" % name)
            _rm(marker)
            return path
        _note(log, "скрипт не подтвердил старт за %d с" % wait)
        tried.append("скрипт не подтвердил старт")
    raise UpdateError("Скрипт обновления не запустился автоматически. Закройте программу и запустите вручную файл:\n%s" % path)


def fetch_small(url, timeout=15, opener=None, limit=256 * 1024):
    if not url:
        return b""
    rq = urllib.request.Request(url, headers={"User-Agent": USER_AGENT % ("updater", "1")})
    try:
        with (opener or urllib.request.urlopen)(rq, timeout=timeout) as r:
            return r.read(limit)
    except Exception as e:  # noqa
        raise UpdateError("Не удалось скачать подпись выпуска: %s" % e)


def verify(info, zip_path, public_hex=None, opener=None):
    """2.0: проверка подписи выпуска (SHA-256 + Ed25519). Без подписи обновление не ставится."""
    from . import updsign
    if public_hex is None:
        from .release_key import PUBLIC_KEY as public_hex
    sums = fetch_small(info.get("sums_url"), opener=opener)
    sig = fetch_small(info.get("sig_url"), opener=opener)
    try:
        updsign.check_file(zip_path, info["asset"]["name"], sums, sig, public_hex, info.get("digest") or None)
    except updsign.SignError as e:
        _rm(zip_path)
        raise UpdateError(str(e))
