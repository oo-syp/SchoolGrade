# -*- coding: utf-8 -*-
"""SchoolGrade 2.0, этап 8: обмен с РИОС (ГАИС «Информационное ядро РИОС») по шаблонам xlsx.

14 шаблонов: 7 для обучающихся и 7 для работников. В РИОС шаблоны загружаются по порядку: сначала стартовый
(ФИО, дата рождения), затем каждый базовый. Скачанный из РИОС шаблон уже содержит «Уникальный ID» — постоянный
номер человека в РИОС; SchoolGrade хранит его в карточке и дальше сопоставляет людей по нему.

Правила (решения автора 24.12.2026):
  * обмен двусторонний для всех шаблонов; выгружает и загружает только администратор;
  * без ID человек ищется по ФИО и дате рождения, не найденных сопоставляют вручную из списка;
  * при загрузке значения в SchoolGrade заменяются, но только после подтверждения («Уверены?»), пустые ячейки не стирают;
  * РИОС хранит только параллель, не класс: выгружается параллель, при загрузке класс в SchoolGrade не меняется,
    несовпадения параллели показываются списком;
  * выбытия и увольнения (дата, причина) в шаблонах нет: их вносят в РИОС вручную по списку «Выбывшие и уволенные».
Сведения, которых нет в обычной карточке, хранятся в зашифрованном поле extra (ключ "rios").
"""
import base64
import datetime as DT
import io
import json
import re
import secrets
import time
import zipfile
from xml.sax.saxutils import escape

from . import auth, crypto, reports as R, xlsx
from .api import router, db, need, need_admin, current_year, ApiError, FileResponse, XLSX_CT
from .rios_lists import TEMPLATES

UID = "Уникальный ID"
SOVM = "Совместительство: "

STUDENT_STEPS = [("S_start", "Стартовый шаблон"), ("S_osn", "Основные сведения"), ("S_obshie", "Общие сведения"),
                 ("S_oso", "О получающем ОСО"), ("S_do18", "До 18 лет"), ("S_dop", "Дополнительные сведения"),
                 ("S_contacts", "Контакты")]
STAFF_STEPS = [("W_start", "Стартовый шаблон"), ("W_osn", "Основные сведения"), ("W_obshie", "Общие данные"),
               ("W_osnrab", "Основная работа"), ("W_sovm", "Совместительство"), ("W_dop", "Дополнительные сведения"),
               ("W_contacts", "Контакты")]
NAMES = dict(STUDENT_STEPS + STAFF_STEPS)

BOOLS = {"Необходимость в общежитии", "Подлежит воинскому учету", "Обучение на дому", "Обучение по индивидуальному плану",
         "Группа продленного дня", "Посещает пункт коррекционно-педагогической помощи",
         "Есть нарушения физического и (или) психического развития", "Подлежит учету в БД ДОбПР", "Подлежит учету в БД ДсОПФР",
         "Получает специальное образование", "Преподает общеобразовательные предметы в 5-11 классах",
         "Должность соответствует специальности по диплому", "На замене декретного отпуска"}
INTS = {"Текущий класс (параллель)", "Общий стаж в годах на 1 января текущего года", "Педстаж в годах на 1 января текущего года"}
LIST_OF = {"Инвалидность (группа)": "disabilityGroups", "Воинский учет": "relatingWithArmys", "Cтупень ОСО": "levels",
           "Форма получения образования": "educationForms", "Тип текущего класса": "classTypes",
           "Группа по состоянию здоровья": "healthGroups", "Уровень основного образования": "educationLevels",
           "Язык обучения": "languages", "Пол": "genders", "Гражданство (подданство)": "citizenships",
           "Форма трудоустройства": "formOfEmployments", "Статус, связанный с возрастом": "statusByAges",
           "Основное образование": "primaryEducations", "Ученая степень": "academicDegrees",
           "Отрасль науки для ученой степени": "academicDegreeBranchOfSciences", "Ученое звание": "academicTitles",
           "Специальность для ученого звания": "academicTitlePositions", "Группа (категория) персонала": "groupOfPersonals",
           "Текущая должность": "сurrentPositions", "Рабочий день на основной работе": "workingDays",
           "Категория по должности": "categories"}
# поля обычной карточки, которые совпадают с колонками РИОС
STUDENT_COLS = {"Фамилия": "last_name", "Имя": "first_name", "Отчество": "middle_name", "Дата рождения": "birth_date",
                "Пол": "gender", "Идентификационный номер": "personal_no", "Контактный телефон ЗПР": "parents_phone",
                "Сведения о ЗПР": "parents", "Группа по состоянию здоровья": "health_group", "Язык обучения": "language1"}
STAFF_COLS = {"Фамилия": "last_name", "Имя": "first_name", "Отчество": "middle_name", "Дата рождения": "birth_date",
              "Дата приема на работу": "hire_date", "Пол": "gender", "Мобильный телефон": "phone", "Электронная почта": "email",
              "Текущая должность": "position", "Категория по должности": "category", "Ученая степень": "degree",
              "Ученое звание": "title", "Основное образование": "education"}
# поля карточки РИОС у специалиста, которых нет в шаблонах (для списка «Выбывшие и уволенные»)
STAFF_EXTRA = ["Дата увольнения", "Причина увольнения"]
ROMAN = {"I": "1", "II": "2", "III": "3", "IV": "4", "V": "5"}
PREVIEWS = {}


# ------------------------------------------------------------------ справка о шаблонах
def lists():
    out = {}
    for t in TEMPLATES.values():
        out.update(t["lists"])
    return out


def kind_of(tpl):
    return "staff" if tpl.startswith("W_") else "students"


def key_of(tpl, header):
    """Ключ хранения значения: у совместительства свои должность, категория и т. п."""
    if tpl == "W_sovm" and header not in ("Фамилия", "Имя", "Отчество", UID):
        return SOVM + header
    return header


def ftype(header):
    h = header.replace(SOVM, "")
    if h in BOOLS:
        return "bool"
    if h in INTS:
        return "int"
    if h.startswith("Дата") or h.startswith("Срок действия"):
        return "date"
    if h in LIST_OF:
        return "list"
    return "text"


def card_fields(kind):
    """Поля карточки РИОС (то, чего нет в обычной карточке), по шаблонам — для формы в интерфейсе."""
    steps = STAFF_STEPS if kind == "staff" else STUDENT_STEPS
    cols = STAFF_COLS if kind == "staff" else STUDENT_COLS
    L = lists()
    out, seen = [], set()
    for tpl, name in steps:
        for hd in TEMPLATES[tpl]["headers"]:
            k = key_of(tpl, hd)
            if hd in ("Фамилия", "Имя", "Отчество", UID) or k in seen:
                continue
            if k in cols and tpl != "W_sovm":
                continue
            if kind == "students" and hd == "Текущий класс (параллель)":
                continue
            seen.add(k)
            out.append({"key": k, "label": hd, "group": name, "type": ftype(hd), "options": L.get(LIST_OF.get(hd), [])})
    if kind == "staff":
        for k in STAFF_EXTRA:
            out.append({"key": k, "label": k, "group": "Увольнение (в РИОС вносится вручную)", "type": ftype(k), "options": []})
    return out


# ------------------------------------------------------------------ преобразования значений
def _norm(s):
    return re.sub(r"\s+", " ", str(s or "").replace("ё", "е").replace("Ё", "Е")).strip().lower()


def to_iso(v):
    v = str(v or "").strip()
    if not v:
        return ""
    if re.match(r"^\d{4}-\d{2}-\d{2}", v):
        return v[:10]
    m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{2,4})", v)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000 if y < 50 else 1900
        try:
            return DT.date(y, mo, d).isoformat()
        except ValueError:
            return ""
    if re.match(r"^\d+(\.\d+)?$", v):      # число Excel
        n = int(float(v))
        if 1 < n < 80000:
            return (DT.date(1899, 12, 30) + DT.timedelta(days=n)).isoformat()
    return ""


def _d(iso):
    iso = iso or ""
    return "%s.%s.%s" % (iso[8:10], iso[5:7], iso[:4]) if re.match(r"^\d{4}-\d{2}-\d{2}", iso) else iso


def excel_serial(iso):
    try:
        return (DT.date.fromisoformat(iso[:10]) - DT.date(1899, 12, 30)).days
    except (ValueError, TypeError):
        return None


def to_bool(v):
    n = _norm(v)
    if n in ("да", "1", "true", "yes", "+"):
        return "Да"
    if n in ("нет", "0", "false", "no", "-"):
        return "Нет"
    return ""


def fit_list(header, v):
    """Значение из списка шаблона (без учёта регистра и «ё»), иначе как есть."""
    opts = lists().get(LIST_OF.get(header.replace(SOVM, "")), [])
    n = _norm(v)
    for o in opts:
        if _norm(o) == n:
            return o
    return str(v or "").strip()


def clean(header, v):
    t = ftype(header)
    if t == "date":
        return to_iso(v)
    if t == "bool":
        return to_bool(v)
    if t == "int":
        s = str(v or "").strip().replace(",", ".")
        try:
            return str(int(float(s))) if s else ""
        except ValueError:
            return ""
    if t == "list":
        return fit_list(header, v)
    return re.sub(r"\s+", " ", str(v or "")).strip()


# SG ↔ РИОС для полей обычной карточки
def sg_to_rios(header, v, kind):
    v = v or ""
    if header == "Пол":
        return {"м": "мужской", "ж": "женский"}.get(v, fit_list(header, v) if v else "")
    if header == "Группа по состоянию здоровья" and v:
        n = ROMAN.get(v.strip().upper(), v.strip())
        return "%s группа здоровья" % n if n.isdigit() else fit_list(header, v)
    if header == "Язык обучения" and v:
        n = _norm(v)
        if n.startswith("рус"):
            return "Русский"
        if n.startswith("бел"):
            return "Белорусский"
        return "Другой (иностранный)"
    if ftype(header) == "list":
        return fit_list(header, v)
    return v


def rios_to_sg(header, v, kind, old=""):
    if not v:
        return ""
    if header == "Пол":
        return {"мужской": "м", "женский": "ж"}.get(_norm(v), "")
    if header == "Группа по состоянию здоровья":
        m = re.match(r"^(\d)", v.strip())
        inv = {b: a for a, b in ROMAN.items()}
        return inv.get(m.group(1), v) if m else v
    if header == "Язык обучения":
        # не затирать «белорусский» словом «Белорусский»: сравнение без регистра
        if old and sg_to_rios(header, old, kind) == v:
            return old
        return {"Русский": "русский", "Белорусский": "белорусский"}.get(v, old or v)
    if header in ("Основное образование", "Ученая степень", "Ученое звание", "Категория по должности", "Текущая должность") and old:
        if _norm(old) == _norm(v):
            return old
    return v


# ------------------------------------------------------------------ люди и их значения
def _extra(row):
    try:
        e = json.loads(row.get("extra") or "{}")
    except ValueError:
        e = {}
    return e if isinstance(e, dict) else {}


def _rios(row):
    r = _extra(row).get("rios")
    return r if isinstance(r, dict) else {}


def people(kind, active_only=False):
    """Все люди вида kind: {id: row (расшифрованная) + _grade, _class, _date_in}."""
    out = {}
    if kind == "staff":
        for r in db().q("SELECT * FROM staff ORDER BY last_name, first_name"):
            r = crypto.dec_row("staff", dict(r))
            if active_only and not r["active"]:
                continue
            out[r["id"]] = r
        return out
    y = current_year()
    place = {}
    if y:
        for r in db().q("SELECT cs.student_id, cs.date_in, c.grade, c.letter, c.id AS class_id, c.year_id FROM class_students cs "
                        "JOIN classes c ON c.id=cs.class_id WHERE c.year_id=? AND (cs.date_out IS NULL OR cs.date_out='')", (y["id"],)):
            place[r["student_id"]] = r
    first_in = {r["student_id"]: r["d"] for r in db().q("SELECT student_id, MIN(NULLIF(date_in,'')) AS d FROM class_students GROUP BY student_id")}
    for r in db().q("SELECT * FROM students ORDER BY last_name, first_name"):
        r = crypto.dec_row("students", dict(r))
        p = place.get(r["id"])
        if active_only and (not p or r["status"] != "active"):
            continue
        r["_grade"] = p["grade"] if p else None
        r["_class"] = R.class_name({"grade": p["grade"], "letter": p["letter"]}) if p else ""
        r["_sort"] = (p["grade"], p["letter"]) if p else (99, "")
        r["_date_in"] = first_in.get(r["id"]) or ""
        out[r["id"]] = r
    return out


def value_of(kind, row, tpl, header):
    """Значение человека для колонки шаблона (как оно будет выгружено)."""
    rv = _rios(row)
    k = key_of(tpl, header)
    if header == UID:
        return rv.get("uid", "")
    cols = STAFF_COLS if kind == "staff" else STUDENT_COLS
    if k in cols:
        return sg_to_rios(header, row.get(cols[k]) or "", kind)
    if kind == "students":
        if header == "Текущий класс (параллель)":
            return str(row.get("_grade") or "")
        if k in rv and rv[k] != "":
            return rv[k]
        g = row.get("_grade")
        if header == "Cтупень ОСО" and g:
            return lists()["levels"][0 if g <= 4 else 1 if g <= 9 else 2]
        if header == "Дата зачисления":
            return row.get("_date_in") or ""
        if header == "Уровень основного образования":
            return "Общее среднее образование"
        return ""
    if k in rv and rv[k] != "":
        return rv[k]
    if header == "Форма трудоустройства" and tpl == "W_start":
        return "основная работа"
    return ""


def _sovm(row):
    return _norm(_rios(row).get("Форма трудоустройства")) == "работа по совместительству"


def rows_for(tpl, only_new=False):
    kind = kind_of(tpl)
    P = people(kind, active_only=True)
    items = list(P.values())
    if kind == "students":
        items.sort(key=lambda r: (r["_sort"], _norm(r["last_name"]), _norm(r["first_name"])))
    if tpl == "W_sovm":
        items = [r for r in items if _sovm(r) or any(k.startswith(SOVM) and v for k, v in _rios(r).items())]
    elif tpl == "W_osnrab":
        items = [r for r in items if not _sovm(r)]
    if only_new:
        items = [r for r in items if not _rios(r).get("uid")]
    return kind, items


# ------------------------------------------------------------------ выгрузка xlsx в виде шаблона РИОС
_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="1"><numFmt numFmtId="164" formatCode="dd\\.mm\\.yyyy"/></numFmts>
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""


def _c(ref, v, style=0, num=False):
    if v is None or v == "":
        return ""
    if num:
        return '<c r="%s" s="%d"><v>%s</v></c>' % (ref, style, v)
    return '<c r="%s" s="%d" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, style, escape(str(v)))


def build_template(tpl, data_rows):
    """Книга как у РИОС: Sheet1 (шапка в 1-й строке, данные со 2-й), пустые Sheet2, Sheet3, затем листы списков.
    Даты — числами с форматом дд.мм.гггг, «Да/Нет» и списки — с проверкой данных."""
    headers = TEMPLATES[tpl]["headers"]
    list_names = []
    for hd in headers:
        ln = LIST_OF.get(hd)
        if ln and ln in TEMPLATES[tpl]["lists"] and ln not in list_names:
            list_names.append(ln)
    sheets = ["Sheet1", "Sheet2", "Sheet3"] + list_names
    n = max(len(data_rows) + 1, 2)
    rows_xml = ['<row r="1">' + "".join(_c("%s1" % xlsx._col(i), hd, 1) for i, hd in enumerate(headers)) + "</row>"]
    for ri, vals in enumerate(data_rows, start=2):
        cells = []
        for i, hd in enumerate(headers):
            v, ref, t = vals[i], "%s%d" % (xlsx._col(i), ri), ftype(hd)
            if t == "date" and v:
                s = excel_serial(v)
                cells.append(_c(ref, s, 2, True) if s is not None else _c(ref, v))
            elif t == "int" and str(v).isdigit():
                cells.append(_c(ref, v, 0, True))
            elif hd in ("Идентификационный номер",) or "телефон" in hd.lower():
                cells.append(_c(ref, v, 3))
            else:
                cells.append(_c(ref, v))
        rows_xml.append('<row r="%d">%s</row>' % (ri, "".join(cells)))
    dv = []
    for i, hd in enumerate(headers):
        col = xlsx._col(i)
        sq = "%s2:%s%d" % (col, col, max(n, 200))
        if ftype(hd) == "bool":
            dv.append('<dataValidation type="list" allowBlank="1" showErrorMessage="1" sqref="%s"><formula1>"Да,Нет"</formula1></dataValidation>' % sq)
        ln = LIST_OF.get(hd)
        if ln in list_names:
            cnt = len(TEMPLATES[tpl]["lists"][ln])
            dv.append('<dataValidation type="list" allowBlank="1" showErrorMessage="1" sqref="%s"><formula1>%s!$A$1:$A$%d</formula1></dataValidation>'
                      % (sq, escape(ln), cnt))
    widths = "".join('<col min="%d" max="%d" width="%d" customWidth="1"/>' % (i + 1, i + 1, max(12, min(45, len(hd) + 4)))
                     for i, hd in enumerate(headers))
    ws = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
          '<cols>%s</cols><sheetData>%s</sheetData>%s</worksheet>'
          % (widths, "".join(rows_xml), ('<dataValidations count="%d">%s</dataValidations>' % (len(dv), "".join(dv))) if dv else "")]
    empty = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
    ws += [empty, empty]
    for ln in list_names:
        vals = TEMPLATES[tpl]["lists"][ln]
        ws.append('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                  + "".join('<row r="%d">%s</row>' % (j + 1, _c("A%d" % (j + 1), v)) for j, v in enumerate(vals)) + "</sheetData></worksheet>")
    bio = io.BytesIO()
    z = zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED)
    k = len(sheets)
    z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
               '<Default Extension="xml" ContentType="application/xml"/>'
               '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
               '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
               + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1) for i in range(k))
               + '</Types>')
    z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
               + "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(s), i + 1, i + 1) for i, s in enumerate(sheets))
               + '</sheets></workbook>')
    z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               + "".join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1) for i in range(k))
               + '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>' % (k + 1))
    z.writestr("xl/styles.xml", _STYLES)
    for i, x in enumerate(ws):
        z.writestr("xl/worksheets/sheet%d.xml" % (i + 1), x)
    z.close()
    return bio.getvalue()


def export_rows(tpl, only_new=False):
    kind, items = rows_for(tpl, only_new)
    headers = TEMPLATES[tpl]["headers"]
    return [[value_of(kind, r, tpl, hd) for hd in headers] for r in items]


# ------------------------------------------------------------------ загрузка: разбор и сопоставление
def _fio(r):
    return " ".join(x for x in (r.get("last_name"), r.get("first_name"), r.get("middle_name")) if x)


def parse(tpl, data):
    try:
        rows = xlsx.read_first_sheet(data)
    except Exception:
        raise ApiError(400, "Не удалось прочитать файл. Нужен файл .xlsx, скачанный из РИОС.")
    need(rows, "Файл пустой", 400)
    headers = [str(x or "").strip() for x in rows[0]]
    want = TEMPLATES[tpl]["headers"]
    if headers[:len(want)] != want:
        # подсказать, какой это шаблон
        guess = [NAMES[k] + (" (обучающиеся)" if k.startswith("S_") else " (работники)")
                 for k, t in TEMPLATES.items() if headers[:len(t["headers"])] == t["headers"]]
        raise ApiError(400, "Это не шаблон «%s»: колонки не совпадают.%s" % (NAMES[tpl], (" Похоже на: " + ", ".join(guess) + ".") if guess else ""))
    out = []
    for i, r in enumerate(rows[1:], start=2):
        vals = {hd: (r[j] if j < len(r) else "") for j, hd in enumerate(want)}
        if not str(vals.get("Фамилия") or "").strip():
            continue
        out.append({"row": i, "vals": {hd: clean(hd, v) for hd, v in vals.items()}})
    return out


def match_rows(kind, parsed):
    P = people(kind)
    by_uid, by_fd, by_f = {}, {}, {}
    for pid, r in P.items():
        u = _rios(r).get("uid")
        if u:
            by_uid[u.lower()] = pid
        f = _norm(_fio(r))
        by_fd.setdefault((f, r.get("birth_date") or ""), []).append(pid)
        by_f.setdefault(f, []).append(pid)
    used = {}
    for it in parsed:
        v = it["vals"]
        f = _norm(" ".join(x for x in (v.get("Фамилия"), v.get("Имя"), v.get("Отчество")) if x))
        uid = (v.get(UID) or "").lower()
        pid, how, cands = None, "", []
        if uid and uid in by_uid:
            pid, how = by_uid[uid], "uid"
        elif v.get("Дата рождения") and len(by_fd.get((f, v["Дата рождения"]), [])) == 1:
            pid, how = by_fd[(f, v["Дата рождения"])][0], "fio_birth"
        elif not v.get("Дата рождения") and len(by_f.get(f, [])) == 1:
            pid, how = by_f[f][0], "fio"
        else:
            cands = by_fd.get((f, v.get("Дата рождения") or ""), []) or by_f.get(f, [])
        if pid and uid and _rios(P[pid]).get("uid") and _rios(P[pid]).get("uid").lower() != uid:
            it["conflict"] = "У этого человека в SchoolGrade другой Уникальный ID: %s" % _rios(P[pid])["uid"]
            pid, how = None, ""
        if pid and pid in used:
            it["conflict"] = "Совпадает с человеком из строки %d" % used[pid]
            pid, how = None, ""
        if pid:
            used[pid] = it["row"]
        it["match"], it["how"], it["candidates"] = pid, how, cands
    return P


def changes_for(kind, tpl, it, row):
    """Что изменится в карточке человека row по строке шаблона."""
    out = []
    cols = STAFF_COLS if kind == "staff" else STUDENT_COLS
    rv = _rios(row)
    for hd, new in it["vals"].items():
        if new == "" or hd == "Текущий класс (параллель)":
            continue
        k = key_of(tpl, hd)
        if hd == UID:
            if not rv.get("uid"):
                out.append({"key": "uid", "label": UID, "old": "", "new": new})
            continue
        if hd in ("Фамилия", "Имя", "Отчество") and it.get("how") != "uid":
            continue
        if k in cols and tpl != "W_sovm":
            old = row.get(cols[k]) or ""
            nv = rios_to_sg(hd, new, kind, old)
            if nv and nv != old:
                out.append({"key": "col:" + cols[k], "label": hd, "old": old, "new": nv})
        else:
            old = rv.get(k, "")
            if new != old:
                out.append({"key": "rios:" + k, "label": hd, "old": old, "new": new})
    return out


def preview(tpl, data, user):
    kind = kind_of(tpl)
    parsed = parse(tpl, data)
    P = match_rows(kind, parsed)
    rows, mism = [], []
    for it in parsed:
        v = it["vals"]
        row = {"row": it["row"], "fio": " ".join(x for x in (v.get("Фамилия"), v.get("Имя"), v.get("Отчество")) if x),
               "birth": v.get("Дата рождения", ""), "uid": v.get(UID, ""), "how": it["how"], "conflict": it.get("conflict", ""),
               "match": None, "changes": [],
               "candidates": [{"id": c, "name": _fio(P[c]), "birth": P[c].get("birth_date") or "", "cls": P[c].get("_class", "")} for c in it["candidates"]]}
        if it["match"]:
            p = P[it["match"]]
            row["match"] = {"id": p["id"], "name": _fio(p), "birth": p.get("birth_date") or "", "cls": p.get("_class", "")}
            row["changes"] = changes_for(kind, tpl, it, p)
            g = v.get("Текущий класс (параллель)")
            if kind == "students" and g and str(p.get("_grade") or "") != g:
                mism.append({"row": it["row"], "fio": row["fio"], "rios": g, "sg": p.get("_class") or "нет класса в текущем году"})
        rows.append(row)
        row["grade"] = v.get("Текущий класс (параллель)", "") if kind == "students" else ""
    token = secrets.token_urlsafe(12)
    PREVIEWS[token] = {"tpl": tpl, "parsed": parsed, "user": user["id"], "t": time.time()}
    for k in [k for k, v in PREVIEWS.items() if time.time() - v["t"] > 3600]:
        PREVIEWS.pop(k, None)
    _state(tpl, {"checked": time.strftime("%Y-%m-%d %H:%M"), "mismatch": mism})
    return {"token": token, "tpl": tpl, "name": NAMES[tpl], "kind": kind, "rows": rows, "mismatch": mism,
            "classes": year_classes() if kind == "students" else [],
            "people": [{"id": p["id"], "name": _fio(p), "birth": p.get("birth_date") or "", "cls": p.get("_class", "")}
                       for p in sorted(P.values(), key=lambda r: _norm(_fio(r)))]}


def year_classes():
    """Классы текущего учебного года — куда можно зачислить созданного из РИОС учащегося."""
    y = current_year()
    if not y:
        return []
    out = [{"id": r["id"], "grade": r["grade"], "name": R.class_name(r)}
           for r in db().q("SELECT id, grade, letter FROM classes WHERE year_id=?", (y["id"],))]
    out.sort(key=lambda c: (c["grade"] or 0, c["name"]))
    return out


def _create_person(kind, it, class_id):
    """Новый человек по строке шаблона РИОС: ФИО сразу, остальное — как при обычной замене значений.
    Учащийся зачисляется в выбранный класс текущего года (РИОС знает только параллель)."""
    v = it["vals"]
    data = {"last_name": v.get("Фамилия") or "", "first_name": v.get("Имя") or "", "middle_name": v.get("Отчество") or ""}
    table = "staff" if kind == "staff" else "students"
    crypto.enc_row(table, data)
    keys = list(data)
    pid = db().ex("INSERT INTO %s(%s) VALUES(%s)" % (table, ",".join(keys), ",".join("?" * len(keys))), [data[k] for k in keys])
    if kind == "students":
        date_in = v.get("Дата зачисления") or time.strftime("%Y-%m-%d")
        db().ex("INSERT INTO class_students(class_id,student_id,date_in) VALUES(?,?,?)", (class_id, pid, date_in))
    return pid


def _save_person(kind, pid, changes):
    table = "staff" if kind == "staff" else "students"
    row = db().one("SELECT * FROM %s WHERE id=?" % table, (pid,))
    row = crypto.dec_row(table, dict(row))
    ext = _extra(row)
    rv = ext.get("rios") if isinstance(ext.get("rios"), dict) else {}
    sets = {}
    for ch in changes:
        k = ch["key"]
        if k == "uid":
            rv["uid"] = ch["new"]
        elif k.startswith("rios:"):
            rv[k[5:]] = ch["new"]
        elif k.startswith("col:"):
            sets[k[4:]] = ch["new"]
    ext["rios"] = rv
    sets["extra"] = json.dumps(ext, ensure_ascii=False)
    crypto.enc_row(table, sets)
    db().ex("UPDATE %s SET %s WHERE id=?" % (table, ", ".join("%s=?" % c for c in sets)), tuple(sets.values()) + (pid,))


def apply(token, manual, skip, user, ip, create=None):
    pv = PREVIEWS.get(token)
    need(pv and pv["user"] == user["id"], "Предпросмотр устарел: загрузите файл ещё раз", 400)
    tpl = pv["tpl"]
    kind = kind_of(tpl)
    P = people(kind)
    skip = set(int(x) for x in (skip or []))
    manual = {int(k): ("new" if v == "new" else int(v) if v else None) for k, v in (manual or {}).items()}
    create = {int(k): (int(v) if v else None) for k, v in (create or {}).items()}
    classes = {c["id"] for c in year_classes()} if kind == "students" else set()
    used = set()
    saved, fields, created = 0, 0, 0
    with db().tx():
        for it in pv["parsed"]:
            if it["row"] in skip:
                continue
            if manual.get(it["row"]) == "new":
                if it.get("match"):
                    continue
                cid = create.get(it["row"])
                if kind == "students" and cid not in classes:
                    continue
                pid = _create_person(kind, it, cid)
                P[pid] = people(kind)[pid] if kind == "students" else crypto.dec_row("staff", dict(db().one("SELECT * FROM staff WHERE id=?", (pid,))))
                created += 1
                used.add(pid)
                ch = changes_for(kind, tpl, dict(it, how="new"), P[pid])
                if ch:
                    _save_person(kind, pid, ch)
                    fields += len(ch)
                continue
            pid = manual.get(it["row"], it.get("match"))
            if not pid or pid not in P or pid in used:
                continue
            used.add(pid)
            if it["row"] in manual:
                it = dict(it, how="manual")
                uid = (it["vals"].get(UID) or "").lower()
                cur = (_rios(P[pid]).get("uid") or "").lower()
                if uid and cur and uid != cur:
                    continue
            ch = changes_for(kind, tpl, it, P[pid])
            if ch:
                _save_person(kind, pid, ch)
                saved += 1
                fields += len(ch)
    PREVIEWS.pop(token, None)
    _state(tpl, {"imported": time.strftime("%Y-%m-%d %H:%M"), "imported_people": saved, "created_people": created})
    db().audit(user, ip, "rios_import", {"tpl": tpl, "people": saved, "created": created, "fields": fields})
    return {"saved": saved, "created": created, "fields": fields}


def _state(tpl, upd):
    st = db().get_setting("rios_state", {}) or {}
    s = st.get(tpl) or {}
    s.update(upd)
    st[tpl] = s
    db().set_setting("rios_state", st)


# ------------------------------------------------------------------ API
@router.route("GET", "/api/rios")
def api_rios(req):
    need_admin(req)
    st = db().get_setting("rios_state", {}) or {}
    out = {}
    for kind, steps in (("students", STUDENT_STEPS), ("staff", STAFF_STEPS)):
        P = people(kind, active_only=True)
        with_uid = sum(1 for r in P.values() if _rios(r).get("uid"))
        out[kind] = {"total": len(P), "with_uid": with_uid, "steps": []}
        for tpl, name in steps:
            _, items = rows_for(tpl)
            out[kind]["steps"].append(dict({"tpl": tpl, "name": name, "rows": len(items)}, **(st.get(tpl) or {})))
    return out


@router.route("GET", "/api/rios/export")
def api_rios_export(req):
    need_admin(req)
    tpl = req.arg("tpl") or ""
    need(tpl in TEMPLATES, "Неизвестный шаблон", 400)
    only_new = req.arg("only_new") == "1"
    data = build_template(tpl, export_rows(tpl, only_new))
    _state(tpl, {"exported": time.strftime("%Y-%m-%d %H:%M")})
    db().audit(req.user, req.ip, "rios_export", {"tpl": tpl, "only_new": only_new})
    who = "Обучающиеся" if tpl.startswith("S_") else "Работники"
    return FileResponse(data, "РИОС_%s_%s_%s.xlsx" % (who, NAMES[tpl].replace(" ", "_"), time.strftime("%Y%m%d")), XLSX_CT)


@router.route("POST", "/api/rios/preview")
def api_rios_preview(req):
    need_admin(req)
    d = req.json()
    tpl = d.get("tpl") or ""
    need(tpl in TEMPLATES, "Неизвестный шаблон", 400)
    try:
        data = base64.b64decode(d.get("data") or "")
    except Exception:
        raise ApiError(400, "Файл не прочитан")
    return preview(tpl, data, req.user)


@router.route("POST", "/api/rios/apply")
def api_rios_apply(req):
    need_admin(req)
    d = req.json()
    need(d.get("confirm") is True, "Подтвердите замену значений", 400)
    return apply(d.get("token"), d.get("manual") or {}, d.get("skip") or [], req.user, req.ip, d.get("create") or {})


@router.route("GET", "/api/rios/card/:kind/:pid")
def api_rios_card(req, kind, pid):
    need(kind in ("students", "staff"), "Неизвестный вид", 404)
    need(auth.can_manage(req.user) or auth.can_admin(req.user))
    table = kind
    row = db().one("SELECT * FROM %s WHERE id=?" % table, (int(pid),))
    need(row, "Не найдено", 404)
    row = crypto.dec_row(table, dict(row))
    rv = _rios(row)
    return {"uid": rv.get("uid", ""), "values": {k: v for k, v in rv.items() if k != "uid"}, "fields": card_fields(kind),
            "can_edit_uid": auth.can_admin(req.user)}


@router.route("PUT", "/api/rios/card/:kind/:pid")
def api_rios_card_put(req, kind, pid):
    need(kind in ("students", "staff"), "Неизвестный вид", 404)
    need(auth.can_manage(req.user) or auth.can_admin(req.user))
    pid = int(pid)
    need(db().one("SELECT id FROM %s WHERE id=?" % kind, (pid,)), "Не найдено", 404)
    d = req.json()
    allowed = {f["key"]: f["label"] for f in card_fields(kind)}
    ch = []
    for k, v in (d.get("values") or {}).items():
        if k in allowed:
            ch.append({"key": "rios:" + k, "new": clean(allowed[k], v) if v not in (None, "") else ""})
    if "uid" in d and auth.can_admin(req.user):
        u = str(d.get("uid") or "").strip()
        need(not u or re.match(r"^[0-9A-Za-z-]{8,64}$", u), "Уникальный ID — как в РИОС, например 1a2b3c4d-…", 400)
        if u:
            other = [r for r in people(kind).values() if (_rios(r).get("uid") or "").lower() == u.lower() and r["id"] != pid]
            need(not other, "Этот Уникальный ID уже у другого человека: %s" % (_fio(other[0]) if other else ""), 400)
        ch.append({"key": "uid", "new": u})
    with db().tx():
        _save_person(kind, pid, ch)
    db().audit(req.user, req.ip, "rios_card", {"kind": kind, "id": pid, "fields": len(ch)})
    return {"ok": True}


@router.route("GET", "/api/rios/departed")
def api_rios_departed(req):
    """Выбывшие учащиеся и уволенные специалисты: в РИОС вносятся вручную."""
    need_admin(req)
    y = current_year()
    since = req.arg("since") or ((y or {}).get("start_date") or time.strftime("%Y-09-01"))
    rows = []
    last_cls = {}
    for r in db().q("SELECT cs.student_id, c.grade, c.letter, cs.date_out FROM class_students cs JOIN classes c ON c.id=cs.class_id "
                    "ORDER BY cs.date_out"):
        last_cls[r["student_id"]] = R.class_name({"grade": r["grade"], "letter": r["letter"]})
    for r in people("students").values():
        if r["status"] == "active" or (r.get("left_date") or "") < since:
            continue
        rows.append(["Обучающийся", _fio(r), _d(r.get("birth_date")), _rios(r).get("uid", ""), last_cls.get(r["id"], ""),
                     _d(r.get("left_date")), r.get("left_reason") or ""])
    for r in people("staff").values():
        rv = _rios(r)
        if r["active"]:
            continue
        dd = rv.get("Дата увольнения") or ""
        if dd and dd < since:
            continue
        rows.append(["Работник", _fio(r), _d(r.get("birth_date")), rv.get("uid", ""), r.get("position") or "", _d(dd), rv.get("Причина увольнения") or ""])
    rows.sort(key=lambda x: (x[0], to_iso(x[5]) or "9999", x[1]))
    rep = {"name": "Выбывшие и уволенные", "title": "Выбывшие и уволенные с %s" % since,
           "subtitle": "В шаблонах РИОС выбытия и увольнения нет: внесите дату и причину в карточку человека в РИОС вручную.",
           "headers": ["Кто", "ФИО", "Дата рождения", "Уникальный ID", "Класс / должность", "Дата", "Причина"],
           "rows": rows, "widths": [14, 34, 14, 40, 22, 12, 34]}
    if req.arg("format") == "xlsx":
        return FileResponse(xlsx.build([rep]), "РИОС_выбывшие_%s.xlsx" % time.strftime("%Y%m%d"), XLSX_CT)
    return dict(rep, since=since)
