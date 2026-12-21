# -*- coding: utf-8 -*-
"""Запуск SchoolGrade как службы Windows — без pywin32, только ctypes и штатные sc.exe.

  SchoolGrade.exe --service            — точка входа, которую вызывает диспетчер служб (вручную не запускать)
  SchoolGrade.exe --service-install    — зарегистрировать службу «SchoolGrade» (автозапуск) и запустить (нужны права администратора)
  SchoolGrade.exe --service-remove     — остановить и удалить службу
  SchoolGrade.exe --service-start / --service-stop

Из окна программы эти команды выполняются через запрос повышения прав (UAC).

ВАЖНО (1.6.1): exe, собранный PyInstaller в режиме «один файл», не может быть настоящей службой — процесс, который запускает
диспетчер служб, это загрузчик, а Python работает в дочернем процессе и не может подключиться к диспетчеру (служба
«установлена, но остановлена»). Поэтому для «одного файла» автозапуск делается заданием планировщика (запуск при старте
системы от имени SYSTEM, без входа пользователя) — для пользователя результат тот же. Для сборки «папкой» и запуска из
исходников остаётся настоящая служба; если она не стартовала, автоматически включается задание планировщика."""
import ctypes
import os
import subprocess
import sys
import threading
import time

SERVICE_NAME = "SchoolGrade"
DISPLAY_NAME = "SchoolGrade — сервер электронного журнала"
TASK_NAME = "SchoolGrade"
DESCRIPTION = "Сервер SchoolGrade (учёт успеваемости, расписание, экраны-киоски). Запускается до входа пользователя в систему."

IS_WIN = sys.platform.startswith("win")
CREATE_NO_WINDOW = 0x08000000


def _sc(*args):
    if not IS_WIN:
        return 1, ""
    try:
        r = subprocess.run(["sc.exe"] + list(args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW)
        return r.returncode, r.stdout.decode("cp866", "replace")
    except OSError as e:
        return 1, str(e)


PORT = {"n": 8080}


def set_port(n):
    PORT["n"] = int(n)


def _port_open(port=None, timeout=0.6):
    import socket
    try:
        c = socket.create_connection(("127.0.0.1", int(port or PORT["n"])), timeout)
        c.close()
        return True
    except OSError:
        return False


def service_status():
    """Состояние настоящей службы: 'none', 'running', 'stopped', 'pending'."""
    if not IS_WIN:
        return "none"
    code, out = _sc("query", SERVICE_NAME)
    if code == 1060 or "1060" in out:
        return "none"
    if "RUNNING" in out:
        return "running"
    if "STOPPED" in out:
        return "stopped"
    if "PENDING" in out:
        return "pending"
    return "none" if code else "stopped"


def _schtasks(*args):
    if not IS_WIN:
        return 1, ""
    try:
        r = subprocess.run(["schtasks.exe"] + list(args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW)
        return r.returncode, r.stdout.decode("cp866", "replace")
    except OSError as e:
        return 1, str(e)


def task_exists():
    return _schtasks("/Query", "/TN", TASK_NAME)[0] == 0


def status():
    """'none' — автозапуск не настроен, 'running', 'stopped', 'pending'. Учитывает и службу, и задание планировщика."""
    s = service_status()
    if s != "none":
        return s
    if IS_WIN and task_exists():
        return "running" if _port_open() else "stopped"
    return "none"


def kind():
    """Чем настроен автозапуск: 'service', 'task' или ''."""
    if service_status() != "none":
        return "service"
    if IS_WIN and task_exists():
        return "task"
    return ""


def is_onefile():
    """Собран ли exe в режиме «один файл» (тогда настоящая служба невозможна — см. docstring)."""
    if not getattr(sys, "frozen", False):
        return False
    mp = getattr(sys, "_MEIPASS", "")
    if not mp:
        return False
    exe_dir = os.path.normcase(os.path.abspath(os.path.dirname(sys.executable)))
    mp = os.path.normcase(os.path.abspath(mp))
    return not (mp == exe_dir or os.path.dirname(mp) == exe_dir)


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _command(data_dir, port):
    if getattr(sys, "frozen", False):
        base = '"%s"' % sys.executable
    else:
        base = '"%s" -m schoolgrade.main' % sys.executable
    return '%s --service --data "%s" --port %d' % (base, data_dir, port)


def _xml_escape(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def task_xml(exe, arguments, workdir):
    """XML задания планировщика: запуск при старте системы от SYSTEM, без ограничения времени, перезапуск при сбое."""
    return """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>%s</Description></RegistrationInfo>
  <Triggers><BootTrigger><Enabled>true</Enabled></BootTrigger></Triggers>
  <Principals><Principal id="Author"><UserId>S-1-5-18</UserId><RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
    <RestartOnFailure><Interval>PT1M</Interval><Count>999</Count></RestartOnFailure>
  </Settings>
  <Actions Context="Author"><Exec><Command>%s</Command><Arguments>%s</Arguments><WorkingDirectory>%s</WorkingDirectory></Exec></Actions>
</Task>""" % (_xml_escape(DESCRIPTION), _xml_escape(exe), _xml_escape(arguments), _xml_escape(workdir))


def task_command(data_dir, port):
    """(exe, аргументы) для автозапуска без окна: сервер работает в фоне и пишет service.log."""
    if getattr(sys, "frozen", False):
        exe, pre = sys.executable, ""
    else:
        exe, pre = sys.executable, "-m schoolgrade.main "
    return exe, '%s--headless --data "%s" --port %d' % (pre, data_dir, port)


def install_task(data_dir, port):
    exe, args = task_command(data_dir, port)
    _schtasks("/End", "/TN", TASK_NAME)
    _schtasks("/Delete", "/TN", TASK_NAME, "/F")
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".xml")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(b"\xff\xfe" + task_xml(exe, args, os.path.dirname(exe)).encode("utf-16-le"))
        code, out = _schtasks("/Create", "/TN", TASK_NAME, "/XML", path, "/F")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    if code:
        return False, "Не удалось создать задание планировщика: " + out.strip()
    _schtasks("/Run", "/TN", TASK_NAME)
    for _ in range(40):
        if _port_open(port):
            return True, "Автозапуск настроен (задание планировщика «%s»), сервер запущен" % TASK_NAME
        time.sleep(0.5)
    return False, "Задание создано, но сервер не ответил на порту %d. Смотрите service.log в папке данных." % port


def install_service(data_dir, port):
    code, out = _sc("create", SERVICE_NAME, "binPath=", _command(data_dir, port), "start=", "auto", "DisplayName=", DISPLAY_NAME)
    if code:
        return False, "Не удалось создать службу: " + out.strip()
    _sc("description", SERVICE_NAME, DESCRIPTION)
    _sc("failure", SERVICE_NAME, "reset=", "86400", "actions=", "restart/5000/restart/5000/restart/30000")
    code, out = _sc("start", SERVICE_NAME)
    if code and "1056" not in out:
        return False, "Служба создана, но не запустилась: " + out.strip()
    for _ in range(40):
        if _port_open(port):
            return True, "Служба установлена и запущена"
        if service_status() == "stopped":
            break
        time.sleep(0.5)
    return False, "Служба не перешла в рабочее состояние"


def install(data_dir, port):
    """Выполняется с правами администратора. Возвращает (ok, сообщение)."""
    if not IS_WIN:
        return False, "Службы Windows доступны только в Windows"
    remove()
    if is_onefile():
        return install_task(data_dir, port)          # «один файл» не может быть службой
    ok, msg = install_service(data_dir, port)
    if ok:
        return ok, msg
    _sc("stop", SERVICE_NAME)
    _sc("delete", SERVICE_NAME)
    time.sleep(1)
    ok2, msg2 = install_task(data_dir, port)          # запасной путь
    if ok2:
        return True, msg2 + " (служба Windows не запустилась: %s)" % msg
    return False, "%s; запасной способ: %s" % (msg, msg2)


def remove():
    msgs = []
    if service_status() != "none":
        _sc("stop", SERVICE_NAME)
        for _ in range(20):
            if service_status() in ("stopped", "none"):
                break
            time.sleep(0.5)
        code, out = _sc("delete", SERVICE_NAME)
        msgs.append("Служба удалена" if code == 0 else out.strip())
    if task_exists():
        _schtasks("/End", "/TN", TASK_NAME)
        code, out = _schtasks("/Delete", "/TN", TASK_NAME, "/F")
        msgs.append("Задание планировщика удалено" if code == 0 else out.strip())
    return True, "; ".join(msgs) or "Автозапуск не настроен"


def start():
    if kind() == "task":
        code, out = _schtasks("/Run", "/TN", TASK_NAME)
        return code == 0, out.strip()
    code, out = _sc("start", SERVICE_NAME)
    return (code == 0 or "1056" in out), out.strip()


def stop():
    if kind() == "task":
        code, out = _schtasks("/End", "/TN", TASK_NAME)
        return code == 0, out.strip()
    code, out = _sc("stop", SERVICE_NAME)
    return (code == 0 or "1062" in out), out.strip()


def run_elevated(args):
    """Запустить этот же exe с правами администратора (окно UAC) и дождаться завершения. Возвращает код выхода или None."""
    if not IS_WIN:
        return None
    from ctypes import wintypes

    class SEI(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
                    ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD),
                    ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]
    if getattr(sys, "frozen", False):
        exe, params = sys.executable, args
    else:
        exe, params = sys.executable, "-m schoolgrade.main " + args
    sei = SEI()
    sei.cbSize = ctypes.sizeof(SEI)
    sei.fMask = 0x00000040          # SEE_MASK_NOCLOSEPROCESS
    sei.lpVerb, sei.lpFile, sei.lpParameters, sei.nShow = "runas", exe, params, 0
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
        return None                 # пользователь отказал в UAC
    ctypes.windll.kernel32.WaitForSingleObject(sei.hProcess, 180000)
    code = wintypes.DWORD()
    ctypes.windll.kernel32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(sei.hProcess)
    return code.value


# ------------------------------------------------------------------ сама служба (диспетчер служб Windows)
def run_service(start_server, stop_server):
    """Вызывается в процессе, запущенном диспетчером служб. start_server() запускает сервер, stop_server() останавливает."""
    if not IS_WIN:
        raise RuntimeError("Только для Windows")
    from ctypes import wintypes
    adv = ctypes.WinDLL("advapi32", use_last_error=True)

    SERVICE_WIN32_OWN_PROCESS = 0x10
    START_PENDING, RUNNING, STOP_PENDING, STOPPED = 2, 4, 3, 1
    ACCEPT_STOP, ACCEPT_SHUTDOWN = 0x1, 0x4
    CTRL_STOP, CTRL_SHUTDOWN = 1, 5

    class STATUS(ctypes.Structure):
        _fields_ = [("dwServiceType", wintypes.DWORD), ("dwCurrentState", wintypes.DWORD), ("dwControlsAccepted", wintypes.DWORD),
                    ("dwWin32ExitCode", wintypes.DWORD), ("dwServiceSpecificExitCode", wintypes.DWORD),
                    ("dwCheckPoint", wintypes.DWORD), ("dwWaitHint", wintypes.DWORD)]

    HANDLER = ctypes.WINFUNCTYPE(None, wintypes.DWORD)
    MAIN = ctypes.WINFUNCTYPE(None, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR))

    class ENTRY(ctypes.Structure):
        _fields_ = [("lpServiceName", wintypes.LPWSTR), ("lpServiceProc", MAIN)]

    adv.RegisterServiceCtrlHandlerW.restype = wintypes.HANDLE
    adv.RegisterServiceCtrlHandlerW.argtypes = [wintypes.LPCWSTR, HANDLER]
    adv.SetServiceStatus.argtypes = [wintypes.HANDLE, ctypes.POINTER(STATUS)]
    stop_evt = threading.Event()
    state = {"h": None, "checkpoint": 0}

    def report(cur, accepted=0, hint=0, code=0):
        st = STATUS(SERVICE_WIN32_OWN_PROCESS, cur, accepted, code, 0, state["checkpoint"], hint)
        state["checkpoint"] = state["checkpoint"] + 1 if cur in (START_PENDING, STOP_PENDING) else 0
        adv.SetServiceStatus(state["h"], ctypes.byref(st))

    def handler(ctrl):
        if ctrl in (CTRL_STOP, CTRL_SHUTDOWN):
            report(STOP_PENDING, 0, 15000)
            stop_evt.set()

    h_cb = HANDLER(handler)

    def svc_main(argc, argv):
        state["h"] = adv.RegisterServiceCtrlHandlerW(SERVICE_NAME, h_cb)
        report(START_PENDING, 0, 20000)
        try:
            start_server()
        except Exception as e:  # noqa
            report(STOPPED, 0, 0, 1)
            sys.stderr.write("Ошибка запуска службы: %s\n" % e)
            return
        report(RUNNING, ACCEPT_STOP | ACCEPT_SHUTDOWN)
        stop_evt.wait()
        try:
            stop_server()
        finally:
            report(STOPPED)

    m_cb = MAIN(svc_main)
    table = (ENTRY * 2)(ENTRY(SERVICE_NAME, m_cb), ENTRY())   # последняя запись — нулевая (ENTRY(None, None) ctypes не принимает)
    adv.StartServiceCtrlDispatcherW.argtypes = [ctypes.POINTER(ENTRY)]
    if not adv.StartServiceCtrlDispatcherW(table):
        raise RuntimeError("Не удалось подключиться к диспетчеру служб (запуск возможен только как служба): код %d" % ctypes.get_last_error())
