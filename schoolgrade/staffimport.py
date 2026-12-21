# -*- coding: utf-8 -*-
"""SchoolGrade 1.7.3: импорт сотрудников (учителей) списком из таблицы Excel / CSV.

Столбцы распознаются по заголовкам (порядок любой). ФИО можно дать одним столбцом или тремя.
Сначала выполняется предпросмотр: кто будет добавлен, кто уже есть в списке и в каких строках есть ошибки.
Запись выполняется отдельным запросом; уже существующих сотрудников (совпадение ФИО) можно пропустить
или дополнить данными из файла (пустые ячейки существующие данные не стирают).
"""
import base64
import datetime as DT
import re

from . import crypto, ktp as KTP, xlsx
from .api import router, db, need, insert, update, strip_hidden, out_entity, need_manage, FileResponse, XLSX_CT

# (поле, заголовок шаблона, допустимые названия столбцов в файле)
COLUMNS = [
    ("fio", "ФИО", ["фио", "ф и о", "сотрудник", "работник", "учитель", "педагог", "фамилия имя отчество", "фамилия, имя, отчество"]),
    ("last_name", "Фамилия", ["фамилия"]),
    ("first_name", "Имя", ["имя"]),
    ("middle_name", "Отчество", ["отчество"]),
    ("position", "Должность", ["должность", "занимаемая должность", "профессия"]),
    ("subjects_text", "Преподаваемые предметы", ["предметы", "преподаваемые предметы", "предмет", "дисциплины", "преподаваемый предмет"]),
    ("education", "Образование", ["образование", "уровень образования"]),
    ("category", "Квалификационная категория", ["категория", "квалификационная категория", "квалификация"]),
    ("degree", "Учёная степень", ["ученая степень", "степень"]),
    ("title", "Почётное звание", ["звание", "почетное звание", "ученое звание"]),
    ("gender", "Пол", ["пол"]),
    ("birth_date", "Дата рождения", ["дата рождения", "дата рожд", "рождение", "родился"]),
    ("hire_date", "Дата приёма на работу", ["дата приема", "дата приема на работу", "принят", "дата найма", "дата приема в учреждение"]),
    ("phone", "Телефон", ["телефон", "тел", "мобильный", "контактный телефон", "номер телефона"]),
    ("email", "Эл. почта", ["email", "e mail", "эл почта", "электронная почта", "почта"]),
    ("pc_skill", "Владение ПК", ["владение пк", "пк", "компьютер", "владение компьютером"]),
    ("note", "Примечание", ["примечание", "заметки", "комментарий", "прочее"]),
]
FIELD_LABEL = dict((c[0], c[1]) for c in COLUMNS)
SYN = {}
for _f, _lbl, _names in COLUMNS:
    for _n in [_lbl] + _names:
        SYN[re.sub(r"[^a-zа-я0-9 ]", "", _n.lower().replace("ё", "е").replace(".", " ")).strip()] = _f
        SYN[re.sub(r"\s+", " ", re.sub(r"[^a-zа-я0-9 ]", " ", _n.lower().replace("ё", "е"))).strip()] = _f


def _norm_head(s):
    s = (s or "").lower().replace("ё", "е")
    s = re.sub(r"[^a-zа-я0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def detect_columns(row):
    """Вернуть список полей по заголовкам или None, если строка не похожа на заголовок."""
    fields = [SYN.get(_norm_head(c)) for c in row]
    known = [f for f in fields if f]
    strong = [f for f in known if f in ("fio", "last_name") and _norm_head(row[fields.index(f)]) in ("фио", "ф и о", "фамилия", "фамилия имя отчество")]
    if len(known) < 2 and not strong:
        # одна ячейка вроде «Учитель» в файле из одного столбца — заголовок, если ниже идут ФИО (2–3 слова)
        if len(row) == 1 and known == ["fio"] and len(_norm_head(row[0]).split()) == 1:
            return ["fio"]
        return None
    return fields


def _date(v):
    v = (v or "").strip()
    if not v:
        return "", None
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[ T]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?$", v)   # ГГГГ-ММ-ДД, можно со временем
    if m:
        try:
            return DT.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat(), None
        except ValueError:
            return "", "неверная дата «{}»".format(v)
    m = re.match(r"^(\d{1,2})[./\- ](\d{1,2})[./\- ](\d{2,4})(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?$", v)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000 if y < 30 else 1900
        try:
            return DT.date(y, mo, d).isoformat(), None
        except ValueError:
            return "", "неверная дата «{}»".format(v)
    if re.match(r"^\d{5}(\.\d+)?$", v):                      # числовая дата Excel (дробная часть — время)
        try:
            return (DT.date(1899, 12, 30) + DT.timedelta(days=int(float(v)))).isoformat(), None
        except (ValueError, OverflowError):
            pass
    return "", "дата «{}» не распознана (нужен формат ДД.ММ.ГГГГ)".format(v)


def _gender(v):
    s = (v or "").strip().lower()
    if not s:
        return "", None
    if s[0] in ("м", "m") or s.startswith("муж"):
        return "м", None
    if s[0] in ("ж", "f") or s.startswith("жен"):
        return "ж", None
    return "", "пол «{}» не распознан".format(v)


def _split_fio(v):
    parts = (v or "").replace(",", " ").split()
    if not parts:
        return "", "", ""
    return parts[0], parts[1] if len(parts) > 1 else "", " ".join(parts[2:])


def _key(last, first, middle):
    return " ".join(x.strip().lower().replace("ё", "е") for x in (last, first, middle) if x and x.strip())


def parse(rows):
    """Разобрать строки таблицы в записи сотрудников. Возвращает (записи, заголовок_найден, поля_столбцов)."""
    rows = [r for r in rows if any((c or "").strip() for c in r)]
    need(rows, "Файл пустой", 400)
    cols = detect_columns(rows[0])
    header = cols is not None
    if header:
        rows = rows[1:]
    else:
        cols = ["fio", "position", "subjects_text"] if len(rows[0]) <= 3 and len(rows[0]) > 0 else \
            ["last_name", "first_name", "middle_name", "position", "subjects_text", "education", "category"]
    out = []
    for n, r in enumerate(rows, start=2 if header else 1):
        raw = {}
        for i, f in enumerate(cols):
            if f and i < len(r) and (r[i] or "").strip():
                v = r[i].strip()
                raw[f] = (raw.get(f, "") + " " + v).strip() if f in ("note", "subjects_text") and f in raw else v
        warns = []
        rec = {}
        if raw.get("fio"):
            rec["last_name"], rec["first_name"], rec["middle_name"] = _split_fio(raw["fio"])
        for f in ("last_name", "first_name", "middle_name"):
            if raw.get(f) and not rec.get(f):
                rec[f] = raw[f]
        if raw.get("last_name") and " " in raw["last_name"] and not raw.get("first_name") and not raw.get("fio"):
            rec["last_name"], rec["first_name"], rec["middle_name"] = _split_fio(raw["last_name"])
        for f in ("position", "subjects_text", "education", "category", "degree", "title", "phone", "email", "pc_skill", "note"):
            if raw.get(f):
                rec[f] = raw[f]
        for f in ("birth_date", "hire_date"):
            if raw.get(f):
                v, w = _date(raw[f])
                if v:
                    rec[f] = v
                if w:
                    warns.append(FIELD_LABEL[f] + ": " + w)
        if raw.get("gender"):
            v, w = _gender(raw["gender"])
            if v:
                rec["gender"] = v
            if w:
                warns.append(w)
        if rec.get("email") and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", rec["email"]):
            warns.append("похоже, неверный адрес почты «{}»".format(rec["email"]))
        out.append({"line": n, "rec": rec, "warns": warns})
    return out, header, cols


def analyse(items):
    """Определить, кто новый, кто уже есть в списке и кто повторяется в самом файле."""
    existing = {}
    for r in db().q("SELECT * FROM staff"):
        r = out_entity("staff", dict(r))
        existing.setdefault(_key(r.get("last_name"), r.get("first_name"), r.get("middle_name")), r["id"])
    seen = set()
    for it in items:
        rec = it["rec"]
        if not (rec.get("last_name") or "").strip():
            it["status"], it["msg"] = "error", "не указана фамилия"
            continue
        if not (rec.get("first_name") or "").strip():
            it["warns"].append("не указано имя")
        k = _key(rec.get("last_name"), rec.get("first_name"), rec.get("middle_name"))
        if k in seen:
            it["status"], it["msg"] = "dup", "повтор в файле — пропущено"
        elif k in existing:
            it["status"], it["existing_id"], it["msg"] = "exists", existing[k], "уже есть в списке сотрудников"
        else:
            it["status"], it["msg"] = "new", ""
        seen.add(k)
    return items


def _read(req):
    d = req.json()
    data = base64.b64decode(d.get("data", "") or "")
    need(data, "Файл не получен", 400)
    try:
        rows = KTP.read_table(d.get("filename") or "", data)
    except KTP.KtpError as e:
        need(False, str(e), 400)
    except Exception:
        need(False, "Не удалось прочитать файл. Подойдут .xlsx, .xls и .csv", 400)
    return d, rows


@router.route("POST", "/api/staff/import")
def api_staff_import(req):
    """Предпросмотр (commit=false) или запись (commit=true) списка сотрудников из файла."""
    need_manage(req)
    d, rows = _read(req)
    items, header, cols = parse(rows)
    analyse(items)
    mode = d.get("existing") or "skip"          # skip | update
    if not d.get("commit"):
        cnt = {"new": 0, "exists": 0, "dup": 0, "error": 0}
        for it in items:
            cnt[it["status"]] += 1
        return {"header": header, "columns": [FIELD_LABEL.get(c, "") if c != "fio" else "ФИО" for c in cols],
                "counts": cnt, "rows": items[:500], "total": len(items)}
    added = updated = skipped = 0
    with db().tx():
        for it in items:
            rec = dict(it["rec"])
            if it["status"] in ("error", "dup"):
                skipped += 1
                continue
            rec = strip_hidden("staff", rec)
            if it["status"] == "exists":
                if mode != "update":
                    skipped += 1
                    continue
                for f in ("last_name", "first_name", "middle_name"):
                    rec.pop(f, None)
                if rec:
                    crypto.enc_row("staff", rec)
                    update("staff", it["existing_id"], rec)
                updated += 1
                continue
            rec.setdefault("first_name", "")
            rec["active"] = 1
            crypto.enc_row("staff", rec)
            insert("staff", rec)
            added += 1
    db().audit(req.user, req.ip, "staff_imported", {"added": added, "updated": updated, "skipped": skipped})
    return {"added": added, "updated": updated, "skipped": skipped}


@router.route("GET", "/api/staff/import/template")
def api_staff_template(req):
    need_manage(req)
    heads = [c[1] for c in COLUMNS if c[0] != "fio"]
    example = [["Иванова", "Мария", "Петровна", "Учитель", "Математика, физика", "высшее", "первая", "", "", "ж",
                "12.03.1980", "01.09.2005", "+375 29 000-00-00", "ivanova@school.example", "уверенное", ""],
               ["Петров", "Сергей", "Иванович", "Учитель", "Физическая культура и здоровье", "высшее", "высшая", "", "", "м",
                "05.11.1975", "15.08.1999", "", "", "базовое", ""]]
    hint = ["Обязательно указана только фамилия (имя и отчество желательны). Столбцы можно переставлять и удалять лишние.",
            "ФИО можно записать и одним столбцом «ФИО»: тогда столбцы «Фамилия», «Имя», «Отчество» не нужны.",
            "Даты — в формате ДД.ММ.ГГГГ. Пол — «м» или «ж». Первая строка таблицы — заголовки столбцов.",
            "Уже имеющихся сотрудников программа находит по ФИО: их можно пропустить или дополнить данными из файла."]
    data = xlsx.build([
        {"name": "Сотрудники", "headers": heads, "rows": example, "widths": [16, 14, 16, 18, 30, 14, 16, 14, 14, 6, 14, 18, 20, 26, 14, 20]},
        {"name": "Подсказка", "headers": ["Как заполнять"], "rows": [[h] for h in hint], "widths": [110]}])
    return FileResponse(data, "Шаблон_сотрудники.xlsx", XLSX_CT)
