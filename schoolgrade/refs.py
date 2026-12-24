# -*- coding: utf-8 -*-
"""Справочники СЮП (SchoolRefs) — общий модуль SchoolGrade и SchoolTest (файл одинаковый в обеих программах).

Откуда берутся списки:
  * общий справочник — файл school_refs.json. Вместе с программой идёт копия (static/school_refs.json);
    принятое администратором обновление лежит в <папка данных>/refs/school_refs.json и действует, если оно новее;
  * свои пункты учреждения — таблица ref_custom в базе программы. Обновление общего справочника их не трогает;
  * скрытые общие пункты — таблица ref_hidden (общий пункт удалить нельзя, только скрыть).

Обновление: раз в сутки (когда администратор открывает программу) спрашиваем GitHub о последнем выпуске
oo-syp/SchoolRefs. Новый файл кладём в refs/pending.json и показываем администратору: «Принять» или «Отклонить».
Файл можно загрузить и вручную. После принятия ищем свои пункты, совпадающие по названию с новыми общими,
и предлагаем их объединить: данные переносятся на общий пункт, свой удаляется.

Значения в базе программы хранятся названиями (как и раньше), поэтому «Заменить на…» — это замена текста
в полях, перечисленных в usage (словарь «список → [(таблица, столбец)]» задаёт программа).
"""
import json
import os
import re
import threading
import time
import urllib.request

REPO = "oo-syp/SchoolRefs"
FILE_NAME = "school_refs.json"
CHECK_EVERY = 24 * 3600

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ref_custom (
    id INTEGER PRIMARY KEY,
    list TEXT NOT NULL,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    extra TEXT NOT NULL DEFAULT '{}',
    created TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS ref_hidden (
    list TEXT NOT NULL,
    code TEXT NOT NULL,
    PRIMARY KEY (list, code)
);
"""


class RefsError(Exception):
    """Понятная администратору причина отказа."""


def version_tuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v or ""))) or (0,)


def norm(s):
    return re.sub(r"\s+", " ", str(s or "").replace("ё", "е").replace("Ё", "Е")).strip().lower()


def validate(d):
    """Проверяет, что это файл справочника СЮП; возвращает его же."""
    if not isinstance(d, dict) or d.get("format") != "schoolrefs":
        raise RefsError("Это не файл справочника SchoolRefs (нет признака format: schoolrefs).")
    if int(d.get("schema") or 0) != 1:
        raise RefsError("Файл справочника другой схемы (%s). Обновите программу." % d.get("schema"))
    if not isinstance(d.get("lists"), dict) or not d.get("version"):
        raise RefsError("В файле справочника нет списков или номера выпуска.")
    for key, lst in d["lists"].items():
        if not isinstance(lst, dict) or not isinstance(lst.get("items"), list):
            raise RefsError("Список «%s» повреждён." % key)
        for it in lst["items"]:
            if not isinstance(it, dict) or not it.get("code") or not it.get("name"):
                raise RefsError("В списке «%s» есть пункт без кода или названия." % key)
    return d


class Refs(object):
    """Справочник для одной программы. db — объект базы (q, one, val, ex, get_setting, set_setting)."""

    def __init__(self, db, data_dir, static_dir, app_name="SchoolGrade", app_version="", usage=None):
        self.db, self.data_dir, self.static_dir = db, data_dir, static_dir
        self.app_name, self.app_version = app_name, app_version
        self.usage = usage or {}
        self.lock = threading.Lock()
        self._cache = None          # (ключ файла, данные)
        self._checking = False
        for stmt in SCHEMA_SQL.split(";"):
            if stmt.strip():
                db.ex(stmt)

    # ------------------------------------------------------------ файлы
    @property
    def dir(self):
        return os.path.join(self.data_dir, "refs")

    def _path_local(self):
        return os.path.join(self.dir, FILE_NAME)

    def _path_pending(self):
        return os.path.join(self.dir, "pending.json")

    def _path_bundled(self):
        return os.path.join(self.static_dir, FILE_NAME)

    @staticmethod
    def _read(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return validate(json.load(f))
        except (OSError, ValueError, RefsError):
            return None

    def data(self):
        """Действующий общий справочник: принятое обновление, если оно новее копии из программы."""
        paths = [p for p in (self._path_local(), self._path_bundled()) if os.path.exists(p)]
        key = tuple((p, os.path.getmtime(p)) for p in paths)
        with self.lock:
            if self._cache and self._cache[0] == key:
                return self._cache[1]
        best = None
        for p in paths:
            d = self._read(p)
            if d and (best is None or version_tuple(d["version"]) > version_tuple(best["version"])):
                best = d
        best = best or {"format": "schoolrefs", "schema": 1, "version": "0", "date": "", "countries": {}, "lists": {}}
        with self.lock:
            self._cache = (key, best)
        return best

    def pending(self):
        d = self._read(self._path_pending())
        if d and version_tuple(d["version"]) > version_tuple(self.data()["version"]):
            return d
        return None

    # ------------------------------------------------------------ чтение списков
    def country(self):
        c = self.db.get_setting("country", "BY") or "BY"
        return c if c in ("BY", "RU") else "BY"

    def lists_meta(self):
        d = self.data()
        out = []
        for key, lst in d["lists"].items():
            out.append({"key": key, "title": lst.get("title") or key, "description": lst.get("description") or ""})
        return out

    def items(self, key, country=None, hidden=False, obsolete=False):
        """Пункты списка для страны: общие (без скрытых и устаревших, если не просили) + свои."""
        country = country or self.country()
        lst = self.data()["lists"].get(key) or {"items": []}
        hid = set(r["code"] for r in self.db.q("SELECT code FROM ref_hidden WHERE list=?", (key,)))
        out = []
        for it in lst["items"]:
            cs = it.get("countries") or ["BY", "RU"]
            if country not in cs:
                continue
            is_old = bool(it.get("obsolete"))
            is_hid = it["code"] in hid
            if (is_old and not obsolete) or (is_hid and not hidden):
                continue
            row = dict(it)
            row["custom"] = False
            row["hidden"] = is_hid
            row["obsolete"] = is_old
            out.append(row)
        for r in self.db.q("SELECT * FROM ref_custom WHERE list=? ORDER BY name", (key,)):
            row = {"code": r["code"], "name": r["name"], "custom": True, "hidden": False, "obsolete": False,
                   "created": r["created"], "created_by": r["created_by"]}
            try:
                row.update({k: v for k, v in json.loads(r["extra"] or "{}").items() if k not in row})
            except ValueError:
                pass
            out.append(row)
        return out

    def names(self, key, country=None):
        seen, out = set(), []
        for it in self.items(key, country):
            n = norm(it["name"])
            if n not in seen:
                seen.add(n)
                out.append(it["name"])
        return out

    def find(self, key, code):
        for it in self.items(key, hidden=True, obsolete=True):
            if it["code"] == code:
                return it
        return None

    def status(self):
        d = self.data()
        p = self.pending()
        return {"version": d.get("version"), "date": d.get("date"), "country": self.country(),
                "countries": d.get("countries") or {"BY": "Беларусь", "RU": "Россия"},
                "source": "update" if os.path.exists(self._path_local()) and
                          (self._read(self._path_local()) or {}).get("version") == d.get("version") else "bundled",
                "pending": {"version": p["version"], "date": p.get("date"), "notes": p.get("notes", "")} if p else None,
                "auto_check": bool(self.db.get_setting("refs_auto_check", True)),
                "last_check": self.db.get_setting("refs_last_check", "") or "",
                "last_error": self.db.get_setting("refs_last_error", "") or "",
                "declined": self.db.get_setting("refs_declined", "") or "",
                "custom_count": self.db.val("SELECT COUNT(*) FROM ref_custom") or 0,
                "hidden_count": self.db.val("SELECT COUNT(*) FROM ref_hidden") or 0}

    # ------------------------------------------------------------ использование пункта в данных программы
    def usage_count(self, key, name):
        total = 0
        for table, col in self.usage.get(key, []):
            if table.startswith("setting:"):
                v = self.db.get_setting(table[8:], {}) or {}
                total += 1 if norm(v.get(col)) == norm(name) and name else 0
            else:
                total += self.db.val("SELECT COUNT(*) FROM %s WHERE TRIM(%s)=?" % (table, col), (name.strip(),)) or 0
        return total

    def _rename_usage(self, key, old, new):
        n = 0
        for table, col in self.usage.get(key, []):
            if table.startswith("setting:"):
                sk = table[8:]
                v = self.db.get_setting(sk, {}) or {}
                if norm(v.get(col)) == norm(old):
                    v[col] = new
                    self.db.set_setting(sk, v)
                    n += 1
            else:
                cur = self.db.val("SELECT COUNT(*) FROM %s WHERE TRIM(%s)=?" % (table, col), (old.strip(),)) or 0
                if cur:
                    self.db.ex("UPDATE %s SET %s=? WHERE TRIM(%s)=?" % (table, col, col), (new, old.strip()))
                    n += cur
        return n

    # ------------------------------------------------------------ свои пункты
    def add_custom(self, key, name, extra=None, user=""):
        name = re.sub(r"\s+", " ", str(name or "")).strip()
        if key not in self.data()["lists"]:
            raise RefsError("Нет такого списка.")
        if not name or len(name) > 200:
            raise RefsError("Укажите название пункта (до 200 знаков).")
        for it in self.items(key, hidden=True):
            if norm(it["name"]) == norm(name):
                if it["hidden"]:
                    raise RefsError("Такой пункт уже есть в общем справочнике, но скрыт. Покажите его снова вместо добавления своего.")
                raise RefsError("Пункт «%s» уже есть в списке." % it["name"])
        n = (self.db.val("SELECT MAX(id) FROM ref_custom") or 0) + 1
        code = "my.%s.%03d" % (key, n)
        while self.db.val("SELECT 1 FROM ref_custom WHERE code=?", (code,)):
            n += 1
            code = "my.%s.%03d" % (key, n)
        self.db.ex("INSERT INTO ref_custom(list,code,name,extra,created,created_by) VALUES(?,?,?,?,?,?)",
                   (key, code, name, json.dumps(extra or {}, ensure_ascii=False), time.strftime("%Y-%m-%d %H:%M"), user or ""))
        return code

    def rename_custom(self, code, name):
        r = self.db.one("SELECT * FROM ref_custom WHERE code=?", (code,))
        if not r:
            raise RefsError("Свой пункт не найден.")
        name = re.sub(r"\s+", " ", str(name or "")).strip()
        if not name:
            raise RefsError("Укажите название.")
        for it in self.items(r["list"], hidden=True):
            if it["code"] != code and norm(it["name"]) == norm(name):
                raise RefsError("Пункт «%s» уже есть в списке." % it["name"])
        self.db.ex("UPDATE ref_custom SET name=? WHERE code=?", (name, code))
        return self._rename_usage(r["list"], r["name"], name)

    def delete_custom(self, code):
        r = self.db.one("SELECT * FROM ref_custom WHERE code=?", (code,))
        if not r:
            raise RefsError("Свой пункт не найден.")
        used = self.usage_count(r["list"], r["name"])
        if used:
            raise RefsError("Пункт «%s» используется (%d). Выберите «Заменить на…»: данные перейдут на другой пункт, "
                            "а этот будет удалён." % (r["name"], used))
        self.db.ex("DELETE FROM ref_custom WHERE code=?", (code,))
        return True

    def replace_custom(self, code, target_code):
        """Переносит данные со своего пункта на другой пункт того же списка и удаляет свой."""
        r = self.db.one("SELECT * FROM ref_custom WHERE code=?", (code,))
        if not r:
            raise RefsError("Свой пункт не найден.")
        if target_code == code:
            raise RefsError("Выберите другой пункт.")
        tgt = self.find(r["list"], target_code)
        if not tgt:
            raise RefsError("Пункт для замены не найден.")
        moved = self._rename_usage(r["list"], r["name"], tgt["name"])
        self.db.ex("DELETE FROM ref_custom WHERE code=?", (code,))
        if tgt.get("hidden"):
            self.db.ex("DELETE FROM ref_hidden WHERE list=? AND code=?", (r["list"], target_code))
        return {"moved": moved, "target": tgt["name"]}

    def set_hidden(self, key, code, hidden):
        lst = self.data()["lists"].get(key) or {"items": []}
        if not any(it["code"] == code for it in lst["items"]):
            raise RefsError("Скрыть можно только пункт общего справочника; свой пункт удаляется.")
        if hidden:
            self.db.ex("INSERT OR IGNORE INTO ref_hidden(list,code) VALUES(?,?)", (key, code))
        else:
            self.db.ex("DELETE FROM ref_hidden WHERE list=? AND code=?", (key, code))

    def merge_candidates(self):
        """Свои пункты, совпадающие по названию с общими (после обновления) — предложить объединить."""
        out = []
        country = self.country()
        for r in self.db.q("SELECT * FROM ref_custom ORDER BY list, name"):
            lst = self.data()["lists"].get(r["list"]) or {"items": []}
            for it in lst["items"]:
                if country in (it.get("countries") or ["BY", "RU"]) and norm(it["name"]) == norm(r["name"]):
                    out.append({"list": r["list"], "list_title": lst.get("title") or r["list"], "custom_code": r["code"],
                                "custom_name": r["name"], "common_code": it["code"], "common_name": it["name"],
                                "used": self.usage_count(r["list"], r["name"])})
                    break
        return out

    # ------------------------------------------------------------ обновление общего справочника
    def _install(self, d):
        os.makedirs(self.dir, exist_ok=True)
        tmp = self._path_local() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, self._path_local())
        with self.lock:
            self._cache = None

    def accept_pending(self):
        p = self.pending()
        if not p:
            raise RefsError("Нет обновления, ожидающего решения.")
        self._install(p)
        try:
            os.remove(self._path_pending())
        except OSError:
            pass
        self.db.set_setting("refs_declined", "")
        return {"version": p["version"], "merge": self.merge_candidates()}

    def decline_pending(self):
        p = self.pending()
        if p:
            self.db.set_setting("refs_declined", p["version"])
        try:
            os.remove(self._path_pending())
        except OSError:
            pass
        return True

    def upload(self, d):
        """Файл, загруженный администратором вручную, применяется сразу (если он не старее действующего)."""
        validate(d)
        cur = self.data()["version"]
        if version_tuple(d["version"]) < version_tuple(cur):
            raise RefsError("Загруженный выпуск %s старее действующего %s." % (d["version"], cur))
        self._install(d)
        try:
            os.remove(self._path_pending())
        except OSError:
            pass
        return {"version": d["version"], "merge": self.merge_candidates()}

    def check_remote(self, timeout=10, opener=None, force=False):
        """Спрашивает GitHub о последнем выпуске; новый файл сохраняет как ожидающий решения администратора."""
        op = opener or urllib.request.urlopen
        ua = {"User-Agent": "%s/%s" % (self.app_name, self.app_version), "Accept": "application/vnd.github+json"}
        self.db.set_setting("refs_last_check", time.strftime("%Y-%m-%d %H:%M"))
        try:
            with op(urllib.request.Request("https://api.github.com/repos/%s/releases/latest" % REPO, headers=ua), timeout=timeout) as r:
                info = json.loads(r.read().decode("utf-8"))
            tag = (info.get("tag_name") or "").lstrip("vV")
            cur = self.data()["version"]
            if not tag or version_tuple(tag) <= version_tuple(cur):
                self.db.set_setting("refs_last_error", "")
                return {"newer": False, "latest": tag or cur}
            if not force and tag == (self.db.get_setting("refs_declined", "") or ""):
                self.db.set_setting("refs_last_error", "")
                return {"newer": False, "latest": tag, "declined": True}
            asset = None
            for a in info.get("assets") or []:
                if str(a.get("name", "")).lower() == FILE_NAME:
                    asset = a
                    break
            url = asset["browser_download_url"] if asset else \
                "https://raw.githubusercontent.com/%s/%s/%s" % (REPO, info.get("tag_name"), FILE_NAME)
            with op(urllib.request.Request(url, headers={"User-Agent": ua["User-Agent"]}), timeout=timeout * 3) as r:
                raw = r.read(20 * 1024 * 1024 + 1)
            if len(raw) > 20 * 1024 * 1024:
                raise RefsError("Файл справочника слишком большой.")
            d = validate(json.loads(raw.decode("utf-8")))
            d.setdefault("notes", (info.get("body") or "").strip()[:4000])
            os.makedirs(self.dir, exist_ok=True)
            with open(self._path_pending(), "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
            self.db.set_setting("refs_last_error", "")
            return {"newer": True, "latest": d["version"]}
        except RefsError as e:
            self.db.set_setting("refs_last_error", str(e))
            raise
        except Exception as e:  # noqa — нет сети, лимит GitHub
            msg = "Не удалось связаться с GitHub (%s)." % e
            self.db.set_setting("refs_last_error", msg)
            raise RefsError(msg)

    def auto_check(self):
        """Раз в сутки — в фоне, не задерживая ответ; вызывается, когда администратор открывает программу."""
        if self._checking or not self.db.get_setting("refs_auto_check", True):
            return False
        last = self.db.get_setting("refs_last_check_ts", 0) or 0
        if time.time() - float(last) < CHECK_EVERY:
            return False
        self._checking = True
        self.db.set_setting("refs_last_check_ts", time.time())

        def run():
            try:
                self.check_remote()
            except Exception:  # noqa — ошибка уже записана в refs_last_error
                pass
            finally:
                self._checking = False
        threading.Thread(target=run, daemon=True).start()
        return True

    def pending_for_user(self):
        """Показывать администратору новость об обновлении, если он её ещё не отклонил."""
        p = self.pending()
        if not p or p["version"] == (self.db.get_setting("refs_declined", "") or ""):
            return None
        return {"version": p["version"], "date": p.get("date")}

