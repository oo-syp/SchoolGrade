# -*- coding: utf-8 -*-
"""Выпуск SchoolGrade / SchoolTest (2.0): ключ подписи, архивы x86/x64, SHA256SUMS и подпись Ed25519.

Вызывается из build.bat; можно и вручную (из папки проекта):
  python tools\\release.py write-key  <пакет>            — записать открытый ключ в <пакет>\\release_key.py
                                                          (если ключа ещё нет — создать его, см. ниже);
  python tools\\release.py package    <Программа> <пакет> — собрать dist\\release\\: <Программа>_<версия>_x86.zip,
                                                          <Программа>_<версия>_x64.zip (если собран) и <Программа>.exe (32 бит);
  python tools\\release.py sign                         — посчитать SHA256SUMS.txt и подписать его (SHA256SUMS.sig);
  python tools\\release.py verify                       — проверить подпись готового выпуска.

Закрытый ключ хранится ТОЛЬКО на компьютере автора: %USERPROFILE%\\SchoolRelease\\syp_release_ed25519.key
(или путь из переменной SYP_RELEASE_KEY). Он общий для SchoolGrade и SchoolTest. Сделайте копию на флешку:
если ключ потерять, установленные программы 2.0 не примут обновления, подписанные новым ключом.
"""
import base64
import os
import re
import shutil
import sys
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def _updsign():
    for pkg in ("schoolgrade", "schooltest"):
        if os.path.exists(os.path.join(HERE, pkg, "updsign.py")):
            mod = __import__(pkg + ".updsign", fromlist=["updsign"])
            return mod
    raise SystemExit("Не найден updsign.py")


def key_path():
    p = os.environ.get("SYP_RELEASE_KEY")
    if p:
        return p
    home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    return os.path.join(home, "SchoolRelease", "syp_release_ed25519.key")


def load_or_create_key():
    p = key_path()
    if os.path.exists(p):
        with open(p, "r", encoding="ascii") as f:
            seed = bytes.fromhex(f.read().strip())
        if len(seed) != 32:
            raise SystemExit("Файл ключа повреждён: %s" % p)
        return seed, False
    os.makedirs(os.path.dirname(p), exist_ok=True)
    seed = os.urandom(32)
    with open(p, "w", encoding="ascii") as f:
        f.write(seed.hex() + "\n")
    print("=" * 70)
    print(" СОЗДАН НОВЫЙ КЛЮЧ ПОДПИСИ ВЫПУСКОВ:")
    print("   " + p)
    print(" Сделайте его копию (флешка, сейф). Не выкладывайте его в интернет и в репозиторий.")
    print(" Без этого файла следующие обновления программ 2.0 не установятся автоматически.")
    print("=" * 70)
    return seed, True


def version_of(pkg):
    with open(os.path.join(HERE, pkg, "__init__.py"), encoding="utf-8") as f:
        m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', f.read())
    return m.group(1) if m else "0.0.0"


def write_key(pkg):
    U = _updsign()
    seed, _ = load_or_create_key()
    pub = U.public_key(seed).hex()
    path = os.path.join(HERE, pkg, "release_key.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write('# -*- coding: utf-8 -*-\n"""Открытый ключ Ed25519 для проверки подписи выпусков. Записан автоматически при сборке\n'
                '(build.bat → tools/release.py write-key). Пустая строка — сборка без ключа: автоматическое обновление недоступно."""\n'
                'PUBLIC_KEY = "%s"\n' % pub)
    print("Открытый ключ записан в %s: %s" % (path, pub))


def package(app, pkg):
    ver = version_of(pkg)
    out = os.path.join(HERE, "dist", "release")
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    extra = [p for p in ("firewall_open_port.bat",) if os.path.exists(os.path.join(HERE, p))]
    made = []
    for arch in ("x86", "x64"):
        exe = os.path.join(HERE, "dist", arch, app + ".exe")
        if not os.path.exists(exe):
            print("[i] %s: нет сборки %s — архив не создан" % (arch, exe))
            continue
        zp = os.path.join(out, "%s_%s_%s.zip" % (app, ver, arch))
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(exe, app + ".exe")
            for e in extra:
                z.write(os.path.join(HERE, e), e)
        made.append(zp)
        if arch == "x86":
            shutil.copy(exe, os.path.join(out, app + ".exe"))
    if not made:
        raise SystemExit("Нет собранных exe в dist\\x86 и dist\\x64")
    for p in sorted(os.listdir(out)):
        print("  dist\\release\\" + p)


def sign():
    U = _updsign()
    out = os.path.join(HERE, "dist", "release")
    files = [(n, os.path.join(out, n)) for n in sorted(os.listdir(out)) if n.lower().endswith((".zip", ".exe"))]
    if not files:
        raise SystemExit("В dist\\release нет файлов для подписи")
    seed, _ = load_or_create_key()
    sums = U.make_sums(files)
    with open(os.path.join(out, U.SUMS), "wb") as f:
        f.write(sums)
    with open(os.path.join(out, U.SIG), "w", encoding="ascii") as f:
        f.write(base64.b64encode(U.sign(seed, sums)).decode("ascii") + "\n")
    print("Подписано: %s и %s (%d файлов)" % (U.SUMS, U.SIG, len(files)))
    verify()


def verify():
    U = _updsign()
    out = os.path.join(HERE, "dist", "release")
    seed, _ = load_or_create_key()
    pub = U.public_key(seed).hex()
    with open(os.path.join(out, U.SUMS), "rb") as f:
        sums = f.read()
    with open(os.path.join(out, U.SIG), "rb") as f:
        sig = f.read()
    for name in U.parse_sums(sums):
        U.check_file(os.path.join(out, name), name, sums, sig, pub)
    print("Проверка подписи: ОК")


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "write-key":
        write_key(argv[1])
    elif cmd == "package":
        package(argv[1], argv[2])
    elif cmd == "sign":
        sign()
    elif cmd == "verify":
        verify()
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
