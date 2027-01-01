# -*- coding: utf-8 -*-
"""Архивы исходников для выпуска (вызывается из build.bat после сборки).

    py -3.8-32 tools\\make_archives.py SchoolGrade schoolgrade [предыдущий_архив_исходников.zip]

Результат в dist\\release:
  <Имя>_<версия>_source.zip   — все файлы проекта (для вас: build.bat и BUILD.md внутри);
  <Имя>_<версия>_github.zip   — то же БЕЗ build.bat и BUILD.md: этот архив выкладывают в репозиторий на GitHub;
  <Имя>_<версия>_changed.zip  — только файлы, изменившиеся с прошлого выпуска (если указан предыдущий архив
                                 исходников; без build.bat и BUILD.md) — для обновления репозитория.
В архивах верхняя папка называется как программа; не попадают .venv*, build, dist, wheels, __pycache__, *.pyc, *.db,
папки данных (*_data) и журналы.
"""
import hashlib
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = ("__pycache__", "build", "dist", "wheels", ".git")
SKIP_NAMES = ("prev_source.zip",)
SKIP_EXT = (".pyc", ".pyo", ".db", ".db-wal", ".db-shm", ".log")
NOT_FOR_GITHUB = ("build.bat", "BUILD.md")


def files():
    out = []
    for base, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".venv") and not d.endswith("_data")]
        for n in names:
            if n in SKIP_NAMES or n.lower().endswith(SKIP_EXT):
                continue
            full = os.path.join(base, n)
            out.append((os.path.relpath(full, ROOT).replace(os.sep, "/"), full))
    return sorted(out)


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def write_zip(dest, top, items):
    if os.path.exists(dest):
        os.remove(dest)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, full in items:
            z.write(full, top + "/" + rel)
    print("  %s  (%d файлов)" % (dest, len(items)))


def old_digests(zip_path, top):
    res = {}
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            if n.endswith("/"):
                continue
            rel = n.split("/", 1)[1] if "/" in n else n
            res[rel] = hashlib.sha256(z.read(n)).hexdigest()
    return res


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    top, pkg = sys.argv[1], sys.argv[2]
    prev = sys.argv[3] if len(sys.argv) > 3 else None
    with open(os.path.join(ROOT, pkg, "__init__.py"), "r", encoding="utf-8") as f:
        ver = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', f.read()).group(1)
    out = os.path.join(ROOT, "dist", "release")
    os.makedirs(out, exist_ok=True)
    allf = files()
    gh = [(r, p) for r, p in allf if r not in NOT_FOR_GITHUB]
    stem = os.path.join(out, "%s_%s" % (top, ver.replace(".", "_")))
    print("Архивы исходников:")
    write_zip(stem + "_source.zip", top, allf)
    write_zip(stem + "_github.zip", top, gh)
    if prev:
        if not os.path.exists(prev):
            sys.exit("Нет файла предыдущего архива: %s" % prev)
        old = old_digests(prev, top)
        changed = [(r, p) for r, p in gh if old.get(r) != digest(p)]
        gone = sorted(r for r in old if r not in dict(allf) and r not in NOT_FOR_GITHUB)
        write_zip(stem + "_changed.zip", top, changed)
        if gone:
            print("  Удалены с прошлого выпуска (удалите в репозитории): " + ", ".join(gone))


if __name__ == "__main__":
    main()
