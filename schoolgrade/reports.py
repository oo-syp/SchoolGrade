# -*- coding: utf-8 -*-
"""Отчёты и аналитика. Каждый отчёт возвращает dict:
{title, subtitle, headers, rows, widths, footer, name} — одинаково для показа
в интерфейсе, печати и выгрузки в Excel."""
from . import grading as G
from . import crypto

def level_cols():
    """Столбцы уровней (от высокого к низкому) для текущей шкалы: [(код, «9–10»), …]."""
    return [(code, "{}–{}".format(a, b) if a != b else str(a)) for code, _n, (a, b) in reversed(G.LEVELS)]


def asc_levels():
    return [(code, name) for code, name, _r in G.LEVELS]


def fio(s, full=False):
    if full:
        return " ".join(x for x in [s.get("last_name"), s.get("first_name"), s.get("middle_name")] if x)
    return " ".join(x for x in [s.get("last_name"), s.get("first_name")] if x)


def staff_short(s):
    if not s or not s.get("last_name"):
        return ""
    ini = "".join((x[0] + ".") for x in [s.get("first_name"), s.get("middle_name")] if x)
    return "{} {}".format(s["last_name"], ini).strip()


def year_kinds(db, y):
    """Виды отметок года: по схеме года + периоды другой схемы, если у каких-то предметов свой вид аттестации."""
    sc = (y or {}).get("scheme") or "quarters"
    other = "halves" if sc == "quarters" else "quarters"
    extra = bool(y) and bool(db.val("SELECT 1 FROM assignments a JOIN classes c ON c.id=a.class_id WHERE c.year_id=? AND a.scheme=? LIMIT 1",
                                    (y["id"], other)))
    return G.schemes_kinds([sc, other] if extra else [sc]) + G.FINAL_KINDS


def eff_scheme_of(db, a, y=None):
    """Вид аттестации предмета: свой (assignments.scheme) или как у учебного года."""
    if a.get("scheme") in ("quarters", "halves"):
        return a["scheme"]
    if y is None:
        y = db.one("SELECT scheme FROM years WHERE id=?", (a.get("year_id"),)) if a.get("year_id") else None
    return (y or {}).get("scheme") or "quarters"


def period_for_extract(db, year_id, kinds, date_to, date_from=""):
    """Период (из kinds), в который засчитывается выписка: содержащий дату окончания, иначе пересекающийся."""
    ps = [p for p in db.q("SELECT * FROM periods WHERE year_id=?", (year_id,)) if p["kind"] in kinds and p["start_date"]]
    for p in ps:
        if p["start_date"] <= date_to <= p["end_date"]:
            return p
    over = [p for p in ps if p["start_date"] <= date_to and (date_from or date_to) <= p["end_date"]]
    return over[-1] if over else None


def extract_values(db, a, student_ids, period, y=None):
    """{student_id: [значения выписок по предмету за период]} — учитываются при выставлении отметки за период.
    a: строка нагрузки с year_id."""
    out = {}
    if not period or not student_ids:
        return out
    kinds = [k for k, _ in G.period_kinds(eff_scheme_of(db, a, y))]
    for r in db.q("SELECT e.student_id, e.date_from, e.date_to, m.value FROM extract_marks m JOIN extracts e ON e.id=m.extract_id "
                  "WHERE m.assignment_id=? ORDER BY e.date_to, m.id", (a["id"],)):
        if r["student_id"] not in student_ids:
            continue
        p = period_for_extract(db, a["year_id"], kinds, r["date_to"], r["date_from"])
        if p and p["id"] == period["id"]:
            out.setdefault(r["student_id"], []).append(r["value"])
    return out


def class_name(c):
    return "{}{}".format(c["grade"], (" «" + c["letter"] + "»") if c.get("letter") else "")


def fmt(x, nd=1):
    if x is None:
        return ""
    if isinstance(x, float):
        s = ("{:." + str(nd) + "f}").format(x)
        return s.replace(".", ",")
    return x


def rules(db):
    r = dict(G.DEFAULT_RULES)
    r.update(db.get_setting("rules", {}) or {})
    r["grade_scale"] = 5 if int(r.get("grade_scale") or 10) == 5 else 10
    G.configure(r)
    if int(r.get("kz_min_point") or 0) > G.MAX:
        r["kz_min_point"] = G.default_kz()
    return r


def school_name(db):
    p = db.get_setting("school", {}) or {}
    return p.get("Наименование") or "Учреждение образования"


# ------------------------------------------------------------- выборки
def class_students(db, class_id, include_left=False):
    sql = ("SELECT s.*, cs.date_in, cs.date_out, cs.year_result FROM class_students cs "
           "JOIN students s ON s.id=cs.student_id WHERE cs.class_id=? ")
    if not include_left:
        sql += "AND (cs.date_out IS NULL OR cs.date_out='') "
    sql += "ORDER BY s.last_name COLLATE NOCASE, s.first_name COLLATE NOCASE"
    return [crypto.dec_row("students", r) for r in db.q(sql, (class_id,))]


def _year_of_assignment(db, a):
    return db.val("SELECT year_id FROM classes WHERE id=?", (a["class_id"],))


def assignment_students(db, a, include_left=False):
    """Учащиеся нагрузки в порядке журнала.
    - Обычный предмет: весь класс или (если задан состав) подгруппа.
    - Кружок/факультатив (1.6.1): состав задаётся списком и может включать учащихся из РАЗНЫХ классов этого учебного года.
    - Порядок: ручной (таблица journal_order), новые учащиеся — в конец по алфавиту; без ручного порядка — по алфавиту.
    - include_left: добавить выбывших (у них left=True, date_out) — для показа серым в журнале.
    Каждому учащемуся добавляются class_id/class_label (класс, в котором он учится в этом году) и left."""
    sub = db.q("SELECT student_id FROM assignment_students WHERE assignment_id=?", (a["id"],))
    yid = _year_of_assignment(db, a)
    if sub:
        ids = [r["student_id"] for r in sub]
        rows = db.q("SELECT s.*, cs.date_in, cs.date_out, cs.year_result, cs.class_id AS _cid, c.grade AS _g, c.letter AS _l "
                    "FROM students s JOIN class_students cs ON cs.student_id=s.id JOIN classes c ON c.id=cs.class_id "
                    "WHERE c.year_id=? AND s.id IN (%s) ORDER BY (cs.class_id=?) DESC" % ",".join("?" * len(ids)),
                    [yid] + ids + [a["class_id"]])
        seen, studs = set(), []
        for r in rows:                      # учащийся мог числиться в двух классах года — берём «домашний» класс нагрузки, иначе первый
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            r = crypto.dec_row("students", r)
            r["class_id"], r["class_label"] = r.pop("_cid"), class_name({"grade": r.pop("_g"), "letter": r.pop("_l")})
            studs.append(r)
        studs.sort(key=lambda s: ((s.get("last_name") or "").lower(), (s.get("first_name") or "").lower()))
    else:
        studs = class_students(db, a["class_id"], include_left=True)
        cl = class_name(get_class(db, a["class_id"]) or {"grade": 0, "letter": ""})
        for s in studs:
            s["class_id"], s["class_label"] = a["class_id"], cl
    for s in studs:
        s["left"] = bool(s.get("date_out"))
    if not include_left:
        studs = [s for s in studs if not s["left"]]
    return apply_order(db, a["id"], studs)


def apply_order(db, aid, studs):
    pos = dict((r["student_id"], r["pos"]) for r in db.q("SELECT student_id, pos FROM journal_order WHERE assignment_id=?", (aid,)))
    if not pos:
        return studs
    big = max(pos.values()) + 1
    return sorted(studs, key=lambda s: (pos.get(s["id"], big), (s.get("last_name") or "").lower(), (s.get("first_name") or "").lower()))


def class_assignments(db, class_id, graded_only=False):
    sql = ("SELECT a.*, sb.name AS subject, sb.sort, sb.short, sb.category, st.last_name AS t_last, st.first_name AS t_first, "
           "st.middle_name AS t_middle FROM assignments a JOIN subjects sb ON sb.id=a.subject_id "
           "LEFT JOIN staff st ON st.id=a.teacher_id WHERE a.class_id=? ")
    if graded_only:
        sql += "AND sb.category='subject' "
    sql += "ORDER BY sb.sort, sb.name, a.group_name"
    return db.q(sql, (class_id,))


def teacher_of(a):
    return staff_short({"last_name": a.get("t_last"), "first_name": a.get("t_first"), "middle_name": a.get("t_middle")})


def finals_map(db, class_id, kind):
    """{(student_id, subject_id): value} — по всем группам предмета."""
    rows = db.q("SELECT f.student_id, a.subject_id, f.value, f.excused FROM final_marks f "
                "JOIN assignments a ON a.id=f.assignment_id WHERE a.class_id=? AND f.kind=?", (class_id, kind))
    return {(r["student_id"], r["subject_id"]): r["value"] for r in rows}


def subjects_of_class(db, class_id):
    """Учебные предметы класса (без факультативов и объединений по интересам)."""
    seen, out = set(), []
    for a in class_assignments(db, class_id, graded_only=True):
        if a["subject_id"] not in seen:
            seen.add(a["subject_id"])
            out.append(a)
    return out


def kind_title(db, kind):
    return G.kind_name(kind)


def year_of_class(db, class_id):
    return db.one("SELECT y.* FROM years y JOIN classes c ON c.year_id=y.id WHERE c.id=?", (class_id,))


def get_class(db, class_id):
    c = db.one("SELECT c.*, st.last_name, st.first_name, st.middle_name FROM classes c "
               "LEFT JOIN staff st ON st.id=c.teacher_id WHERE c.id=?", (class_id,))
    if c:
        c["teacher"] = staff_short(c)
    return c


# ------------------------------------------------------------- отчёты
def class_sheet(db, class_id, kind):
    """Сводная ведомость: учащиеся × предметы (+ поведение, показатели)."""
    c = get_class(db, class_id)
    y = year_of_class(db, class_id)
    subs = subjects_of_class(db, class_id)
    studs = class_students(db, class_id)
    fm = finals_map(db, class_id, kind)
    beh = {r["student_id"]: r["value"] for r in db.q("SELECT student_id,value FROM behavior WHERE class_id=? AND kind=?", (class_id, kind))}
    rl = rules(db)
    headers = ["№", "Фамилия, имя"] + [s["short"] or s["subject"] for s in subs] + ["Поведение", "Ср. балл", "КЗ %", "СОУ %", "Уровень"]
    rows = []
    for i, s in enumerate(studs):
        vals = [fm.get((s["id"], sb["subject_id"]), "") for sb in subs]
        st = G.stats(vals, rl)
        rows.append([i + 1, fio(s)] + vals + [beh.get(s["id"], ""), fmt(st["avg"], 2), fmt(st["kz"]), fmt(st["sou"]),
                                             G.level_name(G.student_level(vals))])
    # итоговая строка по предметам
    if studs:
        avg_row = ["", "Средний балл"]
        for sb in subs:
            st = G.stats([fm.get((s["id"], sb["subject_id"]), "") for s in studs], rl)
            avg_row.append(fmt(st["avg"], 2))
        avg_row += ["", "", "", "", ""]
        rows.append(avg_row)
    return {
        "name": "Ведомость " + class_name(c),
        "title": "Сводная ведомость результатов учебной деятельности: {} класс, {}".format(class_name(c), kind_title(db, kind).lower()),
        "subtitle": "{}\n{} учебный год. Классный руководитель: {}".format(school_name(db), y["name"] if y else "", c.get("teacher") or "—"),
        "headers": headers, "rows": rows,
        "widths": [4, 26] + [7] * len(subs) + [10, 8, 7, 7, 16],
        "vertical_from": 2, "vertical_to": 2 + len(subs),
    }


def _level_cells(st):
    out = []
    for code, _ in level_cols():
        out += [st["levels"][code], fmt(st["levels_pct"][code])]
    return out


def _level_headers():
    h = []
    for code, lbl in level_cols():
        h += [lbl, "%"]
    return h


def class_subjects(db, class_id, kind):
    """Анализ по предметам в классе (как лист «Класс» в «Старт ШКОЛА»)."""
    c = get_class(db, class_id)
    y = year_of_class(db, class_id)
    rl = rules(db)
    studs = class_students(db, class_id)
    fm = finals_map(db, class_id, kind)
    headers = ["№", "Предмет", "Учитель", "Уч-ся", "Аттест.", "н/а", "осв.", "зач.", "незач."] + _level_headers() + ["Ср. балл", "КЗ %", "СОУ %"]
    rows = []
    teachers = {}
    for a in class_assignments(db, class_id):
        teachers.setdefault(a["subject_id"], [])
        t = teacher_of(a)
        if t and t not in teachers[a["subject_id"]]:
            teachers[a["subject_id"]].append(t)
    all_vals = []
    for i, sb in enumerate(subjects_of_class(db, class_id)):
        vals = [fm.get((s["id"], sb["subject_id"]), "") for s in studs]
        all_vals += vals
        st = G.stats(vals, rl)
        o = st["other"]
        rows.append([i + 1, sb["subject"], ", ".join(teachers.get(sb["subject_id"], [])), len(studs), st["count"],
                     o[G.NOT_ATT], o[G.EXEMPT], o[G.PASS], o[G.FAIL]] + _level_cells(st) + [fmt(st["avg"], 2), fmt(st["kz"]), fmt(st["sou"])])
    st = G.stats(all_vals, rl)
    o = st["other"]
    rows.append(["", "ИТОГО по классу", "", len(studs), st["count"], o[G.NOT_ATT], o[G.EXEMPT], o[G.PASS], o[G.FAIL]]
                + _level_cells(st) + [fmt(st["avg"], 2), fmt(st["kz"]), fmt(st["sou"])])
    return {
        "name": "Предметы " + class_name(c),
        "title": "Результаты учебной деятельности по предметам: {} класс, {}".format(class_name(c), kind_title(db, kind).lower()),
        "subtitle": "{}\n{} учебный год. Классный руководитель: {}".format(school_name(db), y["name"] if y else "", c.get("teacher") or "—"),
        "headers": headers, "rows": rows,
        "widths": [4, 28, 20, 6, 7, 5, 5, 5, 6] + [5, 6] * len(G.LEVELS) + [8, 7, 7],
        "footer": ["КЗ — качество знаний (доля отметок {}–{} баллов); СОУ — степень обученности учащихся.".format(rl["kz_min_point"], G.MAX)],
    }


def class_students_report(db, class_id, kind):
    c = get_class(db, class_id)
    y = year_of_class(db, class_id)
    rl = rules(db)
    studs = class_students(db, class_id)
    fm = finals_map(db, class_id, kind)
    subs = subjects_of_class(db, class_id)
    headers = ["№", "Фамилия, имя", "Отметок", "Ср. балл", "КЗ %", "СОУ %", "Уровень", "н/а", "Мин.", "Макс."]
    rows = []
    for i, s in enumerate(studs):
        vals = [fm.get((s["id"], sb["subject_id"]), "") for sb in subs]
        st = G.stats(vals, rl)
        pts = [int(v) for v in vals if G.is_point(v)]
        rows.append([i + 1, fio(s), st["count"], fmt(st["avg"], 2), fmt(st["kz"]), fmt(st["sou"]),
                     G.level_name(G.student_level(vals)), st["other"][G.NOT_ATT],
                     min(pts) if pts else "", max(pts) if pts else ""])
    rows.sort(key=lambda r: -(float(str(r[3]).replace(",", ".")) if r[3] != "" else -1))
    for i, r in enumerate(rows):
        r[0] = i + 1
    return {
        "name": "Учащиеся " + class_name(c),
        "title": "Рейтинг учащихся: {} класс, {}".format(class_name(c), kind_title(db, kind).lower()),
        "subtitle": "{}\n{} учебный год".format(school_name(db), y["name"] if y else ""),
        "headers": headers, "rows": rows, "widths": [4, 30, 8, 8, 7, 7, 18, 5, 5, 5],
        "footer": ["Уровень учащегося определяется по самой низкой отметке."],
    }


def school_summary(db, year_id, kind):
    """Успеваемость по классам и параллелям школы."""
    rl = rules(db)
    y = db.one("SELECT * FROM years WHERE id=?", (year_id,))
    classes = db.q("SELECT * FROM classes WHERE year_id=? ORDER BY grade, letter", (year_id,))
    headers = ["Класс", "Кл. руководитель", "Уч-ся", "Отметок"] + _level_headers() + ["н/а", "Ср. балл", "КЗ %", "СОУ %", "Уч-ся на 9–10", "Уч-ся с н/а или 1–2"]
    rows = []
    total_vals, total_n, total_ex, total_bad = [], 0, 0, 0
    by_grade = {}
    for c in classes:
        cc = get_class(db, c["id"])
        studs = class_students(db, c["id"])
        fm = finals_map(db, c["id"], kind)
        vals = list(v for (sid, _), v in fm.items() if any(s["id"] == sid for s in studs))
        st = G.stats(vals, rl)
        ex = bad = 0
        for s in studs:
            sv = [v for (sid, _), v in fm.items() if sid == s["id"]]
            lv = G.student_level(sv)
            if lv == "high" and all(G.is_point(v) or v in (G.PASS, G.EXEMPT, G.NOT_STUDIED) for v in sv):
                ex += 1
            if G.NOT_ATT in sv or lv == "low":
                bad += 1
        rows.append([class_name(c), cc.get("teacher") or "", len(studs), st["count"]] + _level_cells(st)
                    + [st["other"][G.NOT_ATT], fmt(st["avg"], 2), fmt(st["kz"]), fmt(st["sou"]), ex, bad])
        g = by_grade.setdefault(c["grade"], {"vals": [], "n": 0, "ex": 0, "bad": 0})
        g["vals"] += vals; g["n"] += len(studs); g["ex"] += ex; g["bad"] += bad
        total_vals += vals; total_n += len(studs); total_ex += ex; total_bad += bad
    prow = []
    for grade in sorted(by_grade):
        g = by_grade[grade]
        st = G.stats(g["vals"], rl)
        prow.append(["{} классы".format(grade), "", g["n"], st["count"]] + _level_cells(st)
                    + [st["other"][G.NOT_ATT], fmt(st["avg"], 2), fmt(st["kz"]), fmt(st["sou"]), g["ex"], g["bad"]])
    st = G.stats(total_vals, rl)
    total = ["ИТОГО по учреждению", "", total_n, st["count"]] + _level_cells(st) + [st["other"][G.NOT_ATT], fmt(st["avg"], 2), fmt(st["kz"]), fmt(st["sou"]), total_ex, total_bad]
    return {
        "name": "Школа",
        "title": "Результаты учебной деятельности по учреждению образования, {}".format(kind_title(db, kind).lower()),
        "subtitle": "{}\n{} учебный год".format(school_name(db), y["name"] if y else ""),
        "headers": headers, "rows": rows + ([[""] * len(headers)] if prow else []) + prow + [total],
        "widths": [14, 22, 6, 8] + [5, 6] * 5 + [5, 8, 7, 7, 9, 10],
    }


def parallel_subjects(db, year_id, grade, kind):
    """Аналитика по предметам в параллели (как «Предметы-1ч» в «Старт ШКОЛА»)."""
    rl = rules(db)
    y = db.one("SELECT * FROM years WHERE id=?", (year_id,))
    classes = db.q("SELECT * FROM classes WHERE year_id=? AND grade=? ORDER BY letter", (year_id, grade))
    data = {}
    order = {}
    for c in classes:
        studs = set(s["id"] for s in class_students(db, c["id"]))
        fm = finals_map(db, c["id"], kind)
        for sb in subjects_of_class(db, c["id"]):
            order[sb["subject_id"]] = (sb["sort"], sb["subject"])
            d = data.setdefault(sb["subject_id"], [])
            d += [v for (sid, subj), v in fm.items() if subj == sb["subject_id"] and sid in studs]
    headers = ["Предмет", "Отметок"] + _level_headers() + ["н/а"] + [str(p) for p in range(G.MAX, 0, -1)] + ["Ср. балл", "КЗ %", "СОУ %"]
    rows = []
    for sid in sorted(order, key=lambda k: order[k]):
        st = G.stats(data[sid], rl)
        rows.append([order[sid][1], st["count"]] + _level_cells(st) + [st["other"][G.NOT_ATT]]
                    + [st["by_point"][p] for p in range(G.MAX, 0, -1)] + [fmt(st["avg"], 2), fmt(st["kz"]), fmt(st["sou"])])
    return {
        "name": "Параллель {}".format(grade),
        "title": "Аналитическая информация по предметам: {}-е классы, {}".format(grade, kind_title(db, kind).lower()),
        "subtitle": "{}\n{} учебный год, классов в параллели: {}".format(school_name(db), y["name"] if y else "", len(classes)),
        "headers": headers, "rows": rows,
        "widths": [28, 8] + [5, 6] * len(G.LEVELS) + [5] + [4] * G.MAX + [8, 7, 7],
    }




def school_subjects(db, year_id, kind):
    """Аналитическая информация по предметам в целом по учреждению
    (как «Аналитическая информация по предметам» в «Старт ШКОЛА»)."""
    rl = rules(db)
    y = db.one("SELECT * FROM years WHERE id=?", (year_id,))
    classes = db.q("SELECT * FROM classes WHERE year_id=? ORDER BY grade, letter", (year_id,))
    data, order, nstud = {}, {}, {}
    for c in classes:
        studs = set(s["id"] for s in class_students(db, c["id"]))
        fm = finals_map(db, c["id"], kind)
        for sb in subjects_of_class(db, c["id"]):
            order[sb["subject_id"]] = (sb["sort"], sb["subject"])
            data.setdefault(sb["subject_id"], [])
            vals = [v for (sid, subj), v in fm.items() if subj == sb["subject_id"] and sid in studs]
            data[sb["subject_id"]] += vals
            nstud[sb["subject_id"]] = nstud.get(sb["subject_id"], 0) + len(studs)
    headers = ["Предмет", "Уч-ся"]
    for _, lbl in asc_levels():
        headers += [lbl, "%"]
    headers += ["Ср. балл", "СОУ %", "КЗ %"]
    rows = []
    tot = []
    for sid in sorted(order, key=lambda k: order[k]):
        st = G.stats(data[sid], rl)
        tot += data[sid]
        row = [order[sid][1], nstud.get(sid, 0)]
        for code, _ in asc_levels():
            row += [st["levels"][code], fmt(st["levels_pct"][code])]
        rows.append(row + [fmt(st["avg"], 2), fmt(st["sou"]), fmt(st["kz"])])
    st = G.stats(tot, rl)
    trow = ["ИТОГО по школе", ""]
    for code, _ in asc_levels():
        trow += [st["levels"][code], fmt(st["levels_pct"][code])]
    rows.append(trow + [fmt(st["avg"], 2), fmt(st["sou"]), fmt(st["kz"])])
    return {
        "name": "Предметы (школа)",
        "title": "Аналитическая информация по предметам: {}".format(kind_title(db, kind).lower()),
        "subtitle": "{}\n{} учебный год".format(school_name(db), y["name"] if y else ""),
        "headers": headers, "rows": rows,
        "widths": [28, 6] + [6, 6] * 5 + [8, 7, 7],
    }


def levels_par_headers():
    return (["Параллель", "К-во учащихся"] + sum([[lbl + ", к-во", "%"] for _, lbl in asc_levels()], [])
            + ["Средний балл", "СОУ", "Качество знаний"])


def _pct(n, total):
    return fmt(100.0 * n / total, 2) if (n and total) else ""


def _parallel_levels_rows(db, classes, grades, kind, rl):
    """Строки «параллель × уровни» за один период (как в «Старт ШКОЛА»).
    Учащийся относится к уровню по самой низкой отметке; учитываются
    учащиеся, у которых есть балльные отметки за период."""
    per = {g: {"n": 0, "lv": dict((c, 0) for c, _ in asc_levels()), "vals": []} for g in grades}
    for c in classes:
        if c["grade"] not in per:
            per[c["grade"]] = {"n": 0, "lv": dict((x, 0) for x, _ in asc_levels()), "vals": []}
        p = per[c["grade"]]
        subj = set(sb["subject_id"] for sb in subjects_of_class(db, c["id"]))
        fm = finals_map(db, c["id"], kind)
        for s in class_students(db, c["id"]):
            vals = [v for (sid, sb), v in fm.items() if sid == s["id"] and sb in subj]
            lv = G.student_level(vals)
            if lv:
                p["n"] += 1
                p["lv"][lv] += 1
            p["vals"] += vals
    rows = []
    tot = {"n": 0, "lv": dict((c, 0) for c, _ in asc_levels()), "vals": []}
    for g in sorted(per):
        p = per[g]
        st = G.stats(p["vals"], rl)
        row = [g, p["n"]]
        for code, _ in asc_levels():
            row += [p["lv"][code], _pct(p["lv"][code], p["n"])]
            tot["lv"][code] += p["lv"][code]
        row += [fmt(st["avg"], 2), fmt(st["sou"], 2), fmt(st["kz"], 2)] if st["count"] else ["", "", ""]
        rows.append(row)
        tot["n"] += p["n"]
        tot["vals"] += p["vals"]
    st = G.stats(tot["vals"], rl)
    trow = ["Итого по школе", tot["n"]]
    for code, _ in asc_levels():
        trow += [tot["lv"][code], _pct(tot["lv"][code], tot["n"])]
    trow += [fmt(st["avg"], 2), fmt(st["sou"], 2), fmt(st["kz"], 2)] if st["count"] else ["", "", ""]
    rows.append(trow)
    return rows


def levels_by_parallel(db, year_id, kind):
    """Успеваемость по параллелям по уровням: за один период или
    сводно за все периоды года (kind='all') — блоками, как в «Старт ШКОЛА»."""
    from . import plans
    rl = rules(db)
    y = db.one("SELECT * FROM years WHERE id=?", (year_id,)) or {}
    classes = db.q("SELECT * FROM classes WHERE year_id=? ORDER BY grade, letter", (year_id,))
    lo, hi = plans.org_range(db.get_setting("org_type") or "secondary")
    grades = list(range(lo, hi + 1))
    sub = "{}\n{} учебный год".format(school_name(db), y.get("name", ""))
    base = {"headers": levels_par_headers(), "widths": [16, 9] + [7, 7] * len(G.LEVELS) + [9, 8, 9],
            "footer": ["Уровень учащегося определяется по самой низкой отметке; % — от количества учащихся параллели, имеющих отметки. "
                       "Средний балл, СОУ и качество знаний (доля отметок {}–{}) — по всем отметкам параллели.".format(rl["kz_min_point"], G.MAX)]}
    if kind != "all":
        rep = dict(base)
        rep.update({"name": "Уровни по параллелям",
                    "title": "Из них имеют оценки (по уровням): {}".format(kind_title(db, kind).lower()),
                    "subtitle": sub, "rows": _parallel_levels_rows(db, classes, grades, kind, rl)})
        return rep
    rows = []
    for k, nm in G.all_kinds(y.get("scheme") or "quarters"):
        rows.append({"group": "Из них имеют оценки (по уровням): " + nm.lower()})
        rows += _parallel_levels_rows(db, classes, grades, k, rl)
    rep = dict(base)
    rep.update({"name": "Уровни по параллелям (год)",
                "title": "Успеваемость по параллелям по уровням за все периоды",
                "subtitle": sub, "rows": rows, "repeat_headers": True})
    return rep


def clubs_attendance(db, year_id, category):
    """Посещаемость факультативов (ФЗ) или объединений по интересам (ОпИ).
    Считается по записям в журнале (пропуски «н»)."""
    y = db.one("SELECT * FROM years WHERE id=?", (year_id,))
    cat_name = G.CATEGORIES.get(category, category)
    rows = []
    q = db.q("SELECT a.id AS aid, a.group_name, sb.name AS subject, c.id AS cid, c.grade, c.letter "
             "FROM assignments a JOIN subjects sb ON sb.id=a.subject_id JOIN classes c ON c.id=a.class_id "
             "WHERE c.year_id=? AND sb.category=? ORDER BY sb.name, c.grade, c.letter", (year_id, category))
    for a in q:
        studs = assignment_students(db, {"id": a["aid"], "class_id": a["cid"]})
        lessons = db.val("SELECT COUNT(*) FROM lessons WHERE assignment_id=?", (a["aid"],)) or 0
        absent = db.val("SELECT COUNT(*) FROM marks m JOIN lessons l ON l.id=m.lesson_id "
                        "WHERE l.assignment_id=? AND m.value='н'", (a["aid"],)) or 0
        left = db.val("SELECT COUNT(DISTINCT m.student_id) FROM marks m JOIN lessons l ON l.id=m.lesson_id "
                      "WHERE l.assignment_id=? AND m.value='выб'", (a["aid"],)) or 0
        rows.append([a["subject"] + (" (" + a["group_name"] + ")" if a["group_name"] else ""),
                     class_name({"grade": a["grade"], "letter": a["letter"]}), len(studs), lessons, absent, left])
    return {
        "name": cat_name,
        "title": "Посещаемость: {}".format(cat_name.lower()),
        "subtitle": "{}\n{} учебный год".format(school_name(db), y["name"] if y else ""),
        "headers": ["Занятие", "Класс", "Участников", "Проведено", "Пропусков «н»", "Выбыло"],
        "rows": rows, "widths": [34, 10, 11, 11, 13, 9],
        "footer": ["Учитываются записи в журнале по занятиям данной категории."],
    }


def lists_report(db, year_id, kind):
    """Списки учащихся по уровням: на 9–10, на 7–10, неуспевающие, не аттестованные."""
    y = db.one("SELECT * FROM years WHERE id=?", (year_id,))
    classes = db.q("SELECT * FROM classes WHERE year_id=? ORDER BY grade, letter", (year_id,))
    groups = {"high": [], "suf": [], "one56": [], "low": [], "na": []}
    lv = dict((code, rng) for code, _n, rng in G.LEVELS)
    hi_min, suf_min, low_max = lv["high"][0], lv["suf"][0], lv["low"][1]
    mid = lv.get("mid")  # средний уровень есть только в 10-балльной шкале
    for c in classes:
        subs = {sb["subject_id"]: sb["subject"] for sb in subjects_of_class(db, c["id"])}
        fm = finals_map(db, c["id"], kind)
        for s in class_students(db, c["id"]):
            items = [(subs.get(subj, ""), v) for (sid, subj), v in fm.items() if sid == s["id"]]
            vals = [v for _, v in items]
            pts = [int(v) for v in vals if G.is_point(v)]
            name = [class_name(c), fio(s)]
            nas = [n for n, v in items if v == G.NOT_ATT]
            lows = ["{} ({})".format(n, v) for n, v in items if G.is_point(v) and int(v) <= low_max]
            if nas:
                groups["na"].append(name + [", ".join(nas)])
            if lows:
                groups["low"].append(name + [", ".join(lows)])
            if pts and not nas and not lows:
                mn = min(pts)
                if mn >= hi_min:
                    groups["high"].append(name + [""])
                elif mn >= suf_min:
                    groups["suf"].append(name + [""])
                if mid:
                    c56 = [n for n, v in items if G.is_point(v) and mid[0] <= int(v) <= mid[1]]
                    if len(c56) == 1 and all(int(v) >= suf_min for v in vals if G.is_point(v) and not (mid[0] <= int(v) <= mid[1])):
                        groups["one56"].append(name + [c56[0]])
    def rg(a, b):
        return str(a) if a == b else "{}–{}".format(a, b)
    titles = [("high", "Учащиеся, имеющие отметки только {} баллов (высокий уровень)".format(rg(hi_min, G.MAX))),
              ("suf", "Учащиеся, имеющие отметки {} баллов (достаточный и высокий уровни)".format(rg(suf_min, G.MAX)))]
    if mid:
        titles.append(("one56", "Учащиеся с одной отметкой {} баллов (резерв)".format(rg(mid[0], mid[1]))))
    titles += [("low", "Учащиеся, имеющие отметки {} баллов (низкий уровень)".format(rg(1, low_max))),
               ("na", "Учащиеся, не аттестованные по предметам (н/а)")]
    rows = []
    for code, t in titles:
        rows.append(["", t + " — " + str(len(groups[code])), "", ""])
        for i, r in enumerate(groups[code]):
            rows.append([i + 1] + r)
        rows.append(["", "", "", ""])
    return {
        "name": "Списки",
        "title": "Списки учащихся по результатам: {}".format(kind_title(db, kind).lower()),
        "subtitle": "{}\n{} учебный год".format(school_name(db), y["name"] if y else ""),
        "headers": ["№", "Класс", "Фамилия, имя", "Предметы"], "rows": rows,
        "widths": [5, 10, 32, 60], "group_rows": True,
    }


def student_card(db, student_id, year_id):
    """Табель / информация для законных представителей."""
    s = db.one("SELECT * FROM students WHERE id=?", (student_id,))
    y = db.one("SELECT * FROM years WHERE id=?", (year_id,))
    c = db.one("SELECT c.* FROM classes c JOIN class_students cs ON cs.class_id=c.id WHERE cs.student_id=? AND c.year_id=? "
               "ORDER BY (cs.date_out='' OR cs.date_out IS NULL) DESC LIMIT 1", (student_id, year_id))
    kinds = year_kinds(db, y)
    headers = ["Предмет"] + [n for _, n in kinds]
    rows = []
    if c:
        for a in class_assignments(db, c["id"]):
            fm = {r["kind"]: r["value"] for r in db.q("SELECT kind,value FROM final_marks WHERE assignment_id=? AND student_id=?", (a["id"], student_id))}
            if a.get("group_name"):
                if db.q("SELECT 1 FROM assignment_students WHERE assignment_id=?", (a["id"],)) and \
                        not db.q("SELECT 1 FROM assignment_students WHERE assignment_id=? AND student_id=?", (a["id"], student_id)):
                    continue
            rows.append([a["subject"]] + [fm.get(k, "") for k, _ in kinds])
        beh = {r["kind"]: r["value"] for r in db.q("SELECT kind,value FROM behavior WHERE class_id=? AND student_id=?", (c["id"], student_id))}
        rows.append(["Поведение"] + [beh.get(k, "") for k, _ in kinds])
        absent = db.val("SELECT COUNT(*) FROM marks m JOIN lessons l ON l.id=m.lesson_id JOIN assignments a ON a.id=l.assignment_id "
                        "WHERE a.class_id=? AND m.student_id=? AND m.value='н'", (c["id"], student_id))
    else:
        absent = 0
    return {
        "name": "Табель",
        "title": "Сведения о результатах учебной деятельности учащегося",
        "subtitle": "{}\nУчащийся: {}, {} класс, {} учебный год".format(
            school_name(db), fio(s, True), class_name(c) if c else "—", y["name"] if y else ""),
        "headers": headers, "rows": rows, "widths": [34] + [11] * len(kinds),
        "footer": ["Пропущено уроков (по данным журнала): {}".format(absent), "",
                   "Классный руководитель ____________________        Законный представитель ____________________"],
    }


def attendance(db, class_id, date_from, date_to):
    c = get_class(db, class_id)
    studs = class_students(db, class_id)
    rows = []
    args = [class_id]
    cond = ""
    if date_from:
        cond += " AND l.date>=?"; args.append(date_from)
    if date_to:
        cond += " AND l.date<=?"; args.append(date_to)
    cnt = {r["student_id"]: r["n"] for r in db.q(
        "SELECT m.student_id, COUNT(*) AS n FROM marks m JOIN lessons l ON l.id=m.lesson_id "
        "JOIN assignments a ON a.id=l.assignment_id WHERE a.class_id=? AND m.value='н'" + cond + " GROUP BY m.student_id", args)}
    total_lessons = db.val("SELECT COUNT(*) FROM lessons l JOIN assignments a ON a.id=l.assignment_id WHERE a.class_id=?" + cond, args) or 0
    for i, s in enumerate(studs):
        n = cnt.get(s["id"], 0)
        rows.append([i + 1, fio(s), n, fmt(n * 100.0 / total_lessons) if total_lessons else ""])
    rows.append(["", "ИТОГО", sum(cnt.values()), ""])
    return {
        "name": "Пропуски " + class_name(c),
        "title": "Пропуски учебных занятий: {} класс".format(class_name(c)),
        "subtitle": "{}\nПериод: {} — {}. Проведено уроков (записей в журнале): {}".format(school_name(db), date_from or "начало", date_to or "конец", total_lessons),
        "headers": ["№", "Фамилия, имя", "Пропущено уроков", "% от проведённых"],
        "rows": rows, "widths": [4, 30, 14, 14],
    }


def teacher_report(db, staff_id, year_id, kind):
    rl = rules(db)
    t = db.one("SELECT * FROM staff WHERE id=?", (staff_id,))
    y = db.one("SELECT * FROM years WHERE id=?", (year_id,))
    asg = db.q("SELECT a.*, sb.name AS subject, c.grade, c.letter FROM assignments a JOIN subjects sb ON sb.id=a.subject_id "
               "JOIN classes c ON c.id=a.class_id WHERE a.teacher_id=? AND c.year_id=? ORDER BY c.grade, c.letter, sb.sort", (staff_id, year_id))
    headers = ["Класс", "Предмет", "Группа", "Часов", "Уч-ся", "Отметок"] + _level_headers() + ["н/а", "Ср. балл", "КЗ %", "СОУ %"]
    rows = []
    allv = []
    for a in asg:
        studs = set(s["id"] for s in assignment_students(db, a))
        vals = [r["value"] for r in db.q("SELECT student_id,value FROM final_marks WHERE assignment_id=? AND kind=?", (a["id"], kind)) if r["student_id"] in studs]
        allv += vals
        st = G.stats(vals, rl)
        rows.append([class_name(a), a["subject"], a["group_name"], a["hours"], len(studs), st["count"]] + _level_cells(st)
                    + [st["other"][G.NOT_ATT], fmt(st["avg"], 2), fmt(st["kz"]), fmt(st["sou"])])
    st = G.stats(allv, rl)
    rows.append(["ИТОГО", "", "", sum(float(a["hours"] or 0) for a in asg), "", st["count"]] + _level_cells(st)
                + [st["other"][G.NOT_ATT], fmt(st["avg"], 2), fmt(st["kz"]), fmt(st["sou"])])
    return {
        "name": "Учитель",
        "title": "Результаты учебной деятельности учащихся по учителю: {}".format(staff_short(t)),
        "subtitle": "{}\n{} учебный год, {}".format(school_name(db), y["name"] if y else "", kind_title(db, kind).lower()),
        "headers": headers, "rows": rows, "widths": [8, 26, 10, 6, 6, 8] + [5, 6] * 5 + [5, 8, 7, 7],
    }


def students_list(db, class_id):
    c = get_class(db, class_id)
    rows = []
    for i, s in enumerate(class_students(db, class_id)):
        rows.append([i + 1, fio(s, True), s.get("birth_date", ""), s.get("gender", ""), s.get("address", ""),
                     s.get("parents", ""), s.get("parents_phone", ""), s.get("health_group", ""), s.get("pe_group", "")])
    return {
        "name": "Список " + class_name(c),
        "title": "Список учащихся {} класса".format(class_name(c)),
        "subtitle": school_name(db) + "\nКлассный руководитель: " + (c.get("teacher") or "—"),
        "headers": ["№", "ФИО", "Дата рождения", "Пол", "Адрес", "Законные представители", "Телефон", "Группа здоровья", "Группа по физкультуре"],
        "rows": rows, "widths": [4, 32, 12, 5, 30, 30, 14, 10, 12],
        "footer": ["Документ содержит персональные данные (Закон Республики Беларусь «О защите персональных данных»)."],
    }


# ------------------------------------------------------------- контроль накопляемости
ACC_ISSUES = [
    ("few", "Мало текущих отметок"),
    ("stale", "Давно нет записей в журнале"),
    ("missing", "Не выставлена отметка за период"),
    ("deviation", "Отметка за период расходится со средним баллом"),
]


def _period(db, year_id, kind):
    return db.one("SELECT * FROM periods WHERE year_id=? AND kind=?", (year_id, kind)) or {}


def current_kind(db, year_id, today=None):
    """Текущая четверть (полугодие) по датам; после окончания последней — последняя."""
    import datetime
    today = today or datetime.date.today().isoformat()
    ps = [p for p in db.q("SELECT * FROM periods WHERE year_id=? AND start_date<>'' ORDER BY start_date", (year_id,))
          if p["kind"] in ("q1", "q2", "q3", "q4", "h1", "h2")]
    cur = ps[0]["kind"] if ps else "q1"
    for p in ps:
        if p["start_date"] <= today:
            cur = p["kind"]
    return cur


def accumulation(db, year_id, kind, assignments, journal_on, stale_days=14, today=None):
    """Контроль накопляемости отметок по списку нагрузок (assignments — строки
    assignments с полями subject, class_id, hours, teacher_*).
    Возвращает отчёт: строки «класс — предмет — проблема — учащиеся»."""
    import datetime
    rl = rules(db)
    today = today or datetime.date.today().isoformat()
    p = _period(db, year_id, kind)
    ps, pe = p.get("start_date") or "", p.get("end_date") or ""
    started = bool(ps) and ps <= today
    ended = bool(pe) and pe < today
    days_left = None
    if pe and not ended:
        try:
            days_left = (datetime.date.fromisoformat(pe) - datetime.date.fromisoformat(max(today, ps or today))).days
        except ValueError:
            days_left = None
    stale_border = (datetime.date.fromisoformat(today) - datetime.timedelta(days=stale_days)).isoformat()
    rows, counts = [], dict((k, 0) for k, _ in ACC_ISSUES)
    classes = {}
    for a in sorted(assignments, key=lambda x: (x.get("grade") or 0, x.get("letter") or "", x.get("subject") or "")):
        if (a.get("category") or "subject") != "subject" or a.get("eval_type") not in (None, "", "points"):
            continue
        if (a.get("grade") or 0) <= 2:   # I–II классы — безотметочное обучение
            continue
        if a["class_id"] not in classes:
            classes[a["class_id"]] = get_class(db, a["class_id"])
        cname = class_name(classes[a["class_id"]])
        studs = assignment_students(db, a)
        if not studs:
            continue
        teacher = teacher_of(a)
        subj = a["subject"] + (" (" + a["group_name"] + ")" if a.get("group_name") else "")
        need = rl["min_marks_quarter_1h"] if (a.get("hours") and float(a["hours"]) <= 1) else rl["min_marks_quarter"]
        cur = {}
        last_date = ""
        if journal_on and ps and pe:
            lessons = db.q("SELECT id, date FROM lessons WHERE assignment_id=? AND date>=? AND date<=?", (a["id"], ps, pe))
            last_date = max([l["date"] for l in lessons] or [""])
            if lessons:
                ph = ",".join("?" * len(lessons))
                for m in db.q("SELECT student_id, value FROM marks WHERE lesson_id IN (%s)" % ph, [l["id"] for l in lessons]):
                    cur.setdefault(m["student_id"], []).append(m["value"])
            # 1) мало текущих отметок
            # пока период идёт, ожидаемый минимум растёт пропорционально прошедшему времени;
            # полный минимум — за 10 дней до окончания и позже
            expect = need
            if started and not ended and days_left is not None and days_left > 10:
                try:
                    total = (datetime.date.fromisoformat(pe) - datetime.date.fromisoformat(ps)).days or 1
                    expect = int(need * (total - days_left) / float(total))
                except ValueError:
                    expect = need
            if started and expect > 0:
                few = []
                for s in studs:
                    pts = [v for v in cur.get(s["id"], []) if G.is_point(v)]
                    if len(pts) < expect:
                        few.append("%s — %d" % (fio(s), len(pts)))
                if few:
                    note = ("нужно не менее %d" % need if expect >= need else
                            "к этой дате ожидается не менее %d из %d" % (expect, need)) + \
                        (", до конца периода %d дн." % days_left if days_left is not None else "")
                    rows.append([cname, subj, teacher, "Мало текущих отметок (%s)" % note, len(few), "; ".join(few)])
                    counts["few"] += len(few)
            # 2) давно нет записей
            if started and not ended and ps <= stale_border and (not last_date or last_date < stale_border):
                rows.append([cname, subj, teacher, "Нет записей в журнале более %d дней" % stale_days, "",
                             "последний урок: " + (_ru_date(last_date) if last_date else "уроков в этом периоде нет")])
                counts["stale"] += 1
        # 3) не выставлена отметка за период / 4) расхождение
        fin = dict((r["student_id"], r) for r in db.q("SELECT student_id, value, excused FROM final_marks WHERE assignment_id=? AND kind=?",
                                                       (a["id"], kind)))
        if ended:
            miss = [fio(s) for s in studs if s["id"] not in fin]
            if miss:
                rows.append([cname, subj, teacher, "Не выставлена отметка за период", len(miss), "; ".join(miss)])
                counts["missing"] += len(miss)
        if journal_on:
            dev = []
            for s in studs:
                f = fin.get(s["id"])
                pts = [int(v) for v in cur.get(s["id"], []) if G.is_point(v)]
                if f and G.is_point(f["value"]) and len(pts) >= 2:
                    avg = sum(pts) / float(len(pts))
                    if abs(int(f["value"]) - avg) > 1.0:
                        dev.append("%s — %s при среднем %s" % (fio(s), f["value"], fmt(avg, 2)))
            if dev:
                rows.append([cname, subj, teacher, "Отметка за период расходится со средним баллом текущих более чем на 1", len(dev), "; ".join(dev)])
                counts["deviation"] += len(dev)
    head = "{}\n{} учебный год, {}".format(school_name(db), (db.one("SELECT name FROM years WHERE id=?", (year_id,)) or {}).get("name", ""),
                                         kind_title(db, kind).lower())
    if ps and pe:
        head += " ({} — {}){}".format(_ru_date(ps), _ru_date(pe), "" if not days_left else ", до окончания %d дн." % days_left)
    return {
        "name": "Накопляемость отметок",
        "title": "Контроль накопляемости отметок",
        "subtitle": head,
        "headers": ["Класс", "Предмет", "Учитель", "Замечание", "Уч-ся", "Кого касается"],
        "rows": rows or [["", "", "", "Замечаний нет", "", ""]],
        "widths": [8, 22, 18, 34, 6, 70],
        "counts": counts,
        "issue_names": dict(ACC_ISSUES),
        "footer": ["Минимум текущих отметок для отметки за период: {} (для предметов 1 ч в неделю — {}); настраивается в "
                   "«Администрирование → Настройки и правила». Отметка за период проверяется на отсутствие после окончания периода. "
                   "I–II классы (безотметочное обучение) не проверяются."
                   .format(rl["min_marks_quarter"], rl["min_marks_quarter_1h"])] if journal_on else
                  ["Электронный журнал отключён: проверяется только наличие отметок за период после его окончания. I–II классы (безотметочное обучение) не проверяются."],
    }


def _ru_date(d):
    p = (d or "").split("-")
    return "%s.%s.%s" % (p[2], p[1], p[0]) if len(p) == 3 else (d or "")


# ------------------------------------------------------------- табель для родителей
def report_cards(db, class_id, kinds=None, student_ids=None):
    """Данные для печати табелей успеваемости класса: по одному на учащегося."""
    c = get_class(db, class_id)
    y = db.one("SELECT * FROM years WHERE id=?", (c["year_id"],)) or {}
    all_k = year_kinds(db, y)
    names = dict(all_k)
    kinds = [k for k in (kinds or [k for k, _ in all_k]) if k in names]
    periods = dict((p["kind"], p) for p in db.q("SELECT * FROM periods WHERE year_id=?", (c["year_id"],)))
    studs = class_students(db, class_id)
    if student_ids:
        want = set(int(x) for x in student_ids)
        studs = [s for s in studs if s["id"] in want]
    asg = class_assignments(db, class_id, graded_only=True)
    groups = {}
    for a in asg:
        ids = [r["student_id"] for r in db.q("SELECT student_id FROM assignment_students WHERE assignment_id=?", (a["id"],))]
        groups[a["id"]] = set(ids) if ids else None
    fm = {}
    for r in db.q("SELECT f.assignment_id, f.student_id, f.kind, f.value FROM final_marks f JOIN assignments a ON a.id=f.assignment_id "
                  "WHERE a.class_id=?", (class_id,)):
        fm[(r["assignment_id"], r["student_id"], r["kind"])] = r["value"]
    beh = dict(((r["student_id"], r["kind"]), r["value"]) for r in
               db.q("SELECT student_id, kind, value FROM behavior WHERE class_id=?", (class_id,)))
    # пропуски по данным журнала за каждый период
    absent = {}
    for k in kinds:
        p = periods.get(k) or {}
        if p.get("start_date") and p.get("end_date"):
            for r in db.q("SELECT m.student_id, COUNT(*) n FROM marks m JOIN lessons l ON l.id=m.lesson_id "
                          "JOIN assignments a ON a.id=l.assignment_id WHERE a.class_id=? AND m.value='н' "
                          "AND l.date>=? AND l.date<=? GROUP BY m.student_id", (class_id, p["start_date"], p["end_date"])):
                absent[(r["student_id"], k)] = r["n"]
    year_absent = dict((r["student_id"], r["n"]) for r in db.q(
        "SELECT m.student_id, COUNT(*) n FROM marks m JOIN lessons l ON l.id=m.lesson_id JOIN assignments a ON a.id=l.assignment_id "
        "WHERE a.class_id=? AND m.value='н' GROUP BY m.student_id", (class_id,)))
    has_journal = bool(db.val("SELECT 1 FROM lessons l JOIN assignments a ON a.id=l.assignment_id WHERE a.class_id=? LIMIT 1", (class_id,)))
    teacher = db.one("SELECT * FROM staff WHERE id=?", (c.get("teacher_id"),)) if c.get("teacher_id") else None
    school = db.get_setting("school", {}) or {}
    out = []
    for s in studs:
        rows = []
        for a in asg:
            g = groups.get(a["id"])
            if g is not None and s["id"] not in g:
                continue
            marks = dict((k, fm.get((a["id"], s["id"], k), "")) for k in kinds)
            rows.append({"subject": a["subject"], "marks": marks})
        avg = {}
        for k in kinds:
            pts = [int(r["marks"][k]) for r in rows if G.is_point(r["marks"][k])]
            avg[k] = fmt(sum(pts) / float(len(pts)), 1) if pts else ""
        ab = {}
        for k in kinds:
            if k in ("year", "exam", "final"):
                ab[k] = year_absent.get(s["id"], 0) if k == "year" else ""
            else:
                ab[k] = absent.get((s["id"], k), 0)
        out.append({"id": s["id"], "name": fio(s, True), "gender": s.get("gender") or "", "rows": rows, "avg": avg, "absent": ab,
                    "behavior": dict((k, beh.get((s["id"], k), "")) for k in kinds)})
    return {
        "school": school_name(db), "director": school.get("Директор", ""), "year": y.get("name", ""),
        "class": class_name(c), "teacher": fio(teacher, True) if teacher else "",
        "kinds": [{"kind": k, "name": names[k]} for k in kinds], "students": out, "has_journal": has_journal,
        "all_kinds": [{"kind": k, "name": n} for k, n in all_k],
    }


# ------------------------------------------------------------- выполнение программы (КТП)
def _hrs(x):
    """Часы для отчёта: 1,5 / 12 (без «,0»)."""
    if x is None:
        return ""
    return fmt(float(x), 1).replace(",0", "")


def ktp_progress(db, year_id, assignments, today=None):
    import datetime
    today = today or datetime.date.today().isoformat()
    rows = []
    tot = {"items": 0, "hours": 0.0, "plan": 0.0, "done": 0, "lag": 0.0}
    no_ktp = 0
    classes = {}
    for a in sorted(assignments, key=lambda x: (x.get("grade") or 0, x.get("letter") or "", x.get("subject") or "")):
        if a["class_id"] not in classes:
            classes[a["class_id"]] = get_class(db, a["class_id"])
        items = db.q("SELECT hours, planned_date FROM ktp WHERE assignment_id=?", (a["id"],))
        done = db.val("SELECT COUNT(*) FROM lessons WHERE assignment_id=? AND date<=?", (a["id"], today)) or 0
        unlinked = db.val("SELECT COUNT(*) FROM lessons WHERE assignment_id=? AND date<=? AND ktp_id IS NULL", (a["id"], today)) or 0
        subj = a["subject"] + (" (" + a["group_name"] + ")" if a.get("group_name") else "")
        if not items:
            no_ktp += 1
            rows.append([class_name(classes[a["class_id"]]), subj, teacher_of(a), "КТП не загружено", "", "", done, "", ""])
            continue
        hours = sum(float(i["hours"] or 0) for i in items)
        dated = [i for i in items if i["planned_date"]]
        plan = sum(float(i["hours"] or 0) for i in dated if i["planned_date"] <= today) if dated else None
        lag = (plan - done) if plan is not None else None
        rows.append([class_name(classes[a["class_id"]]), subj, teacher_of(a), len(items), _hrs(hours),
                     "" if plan is None else _hrs(plan), done,
                     "" if lag is None or lag <= 0 else _hrs(lag), unlinked or ""])
        tot["items"] += len(items)
        tot["hours"] += hours
        tot["plan"] += plan or 0
        tot["done"] += done
        tot["lag"] += lag if lag and lag > 0 else 0
    rows.append(["ИТОГО", "", "", tot["items"], _hrs(tot["hours"]), _hrs(tot["plan"]),
                 tot["done"], _hrs(tot["lag"]) if tot["lag"] else "", ""])
    y = db.one("SELECT name FROM years WHERE id=?", (year_id,)) or {}
    return {
        "name": "Выполнение программы",
        "title": "Выполнение учебных программ по календарно-тематическому планированию",
        "subtitle": "{}\n{} учебный год, на {}".format(school_name(db), y.get("name", ""), _ru_date(today)),
        "headers": ["Класс", "Предмет", "Учитель", "Тем в КТП", "Часов по КТП", "По плану на дату, ч", "Проведено уроков",
                    "Отставание, ч", "Уроков без темы КТП"],
        "widths": [8, 24, 18, 9, 9, 11, 10, 10, 11],
        "rows": rows,
        "footer": ["«По плану на дату» считается по датам в КТП; если даты не указаны, столбец пуст. Предметов без КТП: %d." % no_ktp],
    }


# ------------------------------------------------------------- конструктор отчётов (1.6.1)
BUILDER_TYPES = [
    ("avg_class", "Средний балл: классы × предметы"),
    ("avg_student", "Средний балл: учащиеся × предметы"),
    ("quality", "Успеваемость, качество знаний и СОУ по предметам"),
    ("distribution", "Распределение отметок (1–10) по предметам"),
    ("teacher", "Учебная деятельность по учителям"),
]


def builder_report(db, year_id, rtype, class_ids, subject_ids, date_from, date_to, title_period=""):
    """Отчёт по текущим отметкам журнала за период для выбранных классов и предметов.
    Учитываются только отметки в баллах (1–10); пропуски, зачёты и т.п. в средний балл не входят."""
    rl = rules(db)
    class_ids = [int(x) for x in class_ids]
    classes = {c["id"]: c for c in db.q("SELECT * FROM classes WHERE year_id=? ORDER BY grade, letter", (year_id,)) if c["id"] in class_ids}
    cids = sorted(classes, key=lambda i: (classes[i]["grade"], classes[i]["letter"] or ""))
    sub_rows = db.q("SELECT * FROM subjects WHERE category='subject' OR category IS NULL OR category='' ORDER BY sort, name")
    if subject_ids:
        want = set(int(x) for x in subject_ids)
        sub_rows = [s for s in sub_rows if s["id"] in want]
    subs = {s["id"]: s for s in sub_rows}
    base = {"name": "Отчёт_" + rtype, "subtitle": "{}\n{} — {}{}".format(
        school_name(db), "период", "", "")}
    per = "{} – {}".format(date_from or "…", date_to or "…") if (date_from or date_to) else "весь учебный год"
    if title_period:
        per = title_period + " (" + per + ")"
    base["subtitle"] = "{}\n{}".format(school_name(db), per)
    if not cids or not subs:
        base.update({"title": dict(BUILDER_TYPES).get(rtype, "Отчёт"), "headers": ["Нет данных"], "rows": [],
                     "footer": ["Выберите хотя бы один класс и один предмет."]})
        return base
    sql = ("SELECT m.value, m.student_id, a.class_id, a.subject_id, a.teacher_id, a.id AS aid FROM marks m "
           "JOIN lessons l ON l.id=m.lesson_id JOIN assignments a ON a.id=l.assignment_id "
           "WHERE a.class_id IN (%s) AND a.subject_id IN (%s)" % (",".join("?" * len(cids)), ",".join("?" * len(subs))))
    args = list(cids) + list(subs)
    if date_from:
        sql += " AND l.date>=?"
        args.append(date_from)
    if date_to:
        sql += " AND l.date<=?"
        args.append(date_to)
    data = db.q(sql, args)
    marks = [r for r in data if G.is_point(r["value"])]

    def avg(vals):
        pts = [int(v) for v in vals]
        return round(sum(pts) / float(len(pts)), 2) if pts else None

    scols = sorted(subs, key=lambda i: (subs[i]["sort"] if subs[i].get("sort") is not None else 0, subs[i]["name"]))
    scols = [i for i in scols if any(r["subject_id"] == i for r in marks)] or scols
    if rtype == "avg_class":
        headers = ["Класс"] + [subs[i]["short"] or subs[i]["name"] for i in scols] + ["Средний балл по классу"]
        rows, colv = [], {i: [] for i in scols}
        for c in cids:
            line, allv = [class_name(classes[c])], []
            for i in scols:
                v = [r["value"] for r in marks if r["class_id"] == c and r["subject_id"] == i]
                line.append(fmt(avg(v), 2) if v else "")
                allv += v
                colv[i] += v
            line.append(fmt(avg(allv), 2) if allv else "")
            rows.append(line)
        tot = ["По выбранным классам"] + [fmt(avg(colv[i]), 2) if colv[i] else "" for i in scols]
        every = [v for i in scols for v in colv[i]]
        tot.append(fmt(avg(every), 2) if every else "")
        rows.append(tot)
        base.update({"title": "Средний балл по классам и предметам", "headers": headers, "rows": rows,
                     "widths": [18] + [10] * len(scols) + [14],
                     "footer": ["Средний балл — среднее арифметическое текущих отметок в баллах за период; ячейка пуста, если отметок нет."]})
    elif rtype == "avg_student":
        headers = ["№", "Учащийся", "Класс"] + [subs[i]["short"] or subs[i]["name"] for i in scols] + ["Средний балл"]
        rows, n = [], 0
        for c in cids:
            for s in class_students(db, c):
                n += 1
                line, allv = [n, fio(s), class_name(classes[c])], []
                for i in scols:
                    v = [r["value"] for r in marks if r["student_id"] == s["id"] and r["subject_id"] == i]
                    line.append(fmt(avg(v), 2) if v else "")
                    allv += v
                line.append(fmt(avg(allv), 2) if allv else "")
                rows.append(line)
        base.update({"title": "Средний балл учащихся по предметам", "headers": headers, "rows": rows,
                     "widths": [5, 30, 10] + [9] * len(scols) + [12],
                     "footer": ["Учитываются текущие отметки в баллах за выбранный период."]})
    elif rtype == "quality":
        headers = ["Класс", "Предмет", "Отметок", "Средний балл", "Качество знаний, %", "СОУ, %", "Уровень"]
        rows = []
        for c in cids:
            for i in scols:
                v = [r["value"] for r in marks if r["class_id"] == c and r["subject_id"] == i]
                if not v:
                    continue
                st = G.stats(v, rl)
                lv = G.level_name(G.level_of(int(round(st["avg"])))) if st["avg"] else ""
                rows.append([class_name(classes[c]), subs[i]["name"], st["count"], fmt(st["avg"], 2), fmt(st["kz"], 1), fmt(st["sou"], 1), lv])
        base.update({"title": "Успеваемость, качество знаний и СОУ", "headers": headers, "rows": rows, "widths": [12, 26, 10, 12, 14, 10, 18],
                     "footer": ["Качество знаний — доля отметок {}–{} баллов; СОУ — степень обученности учащихся (по весам отметок).".format(rl["kz_min_point"], G.MAX)]})
    elif rtype == "distribution":
        headers = ["Класс", "Предмет"] + [str(p) for p in range(1, G.MAX + 1)] + ["Всего"]
        rows = []
        for c in cids:
            for i in scols:
                v = [int(r["value"]) for r in marks if r["class_id"] == c and r["subject_id"] == i]
                if not v:
                    continue
                rows.append([class_name(classes[c]), subs[i]["name"]] + [v.count(p) or "" for p in range(1, G.MAX + 1)] + [len(v)])
        base.update({"title": "Распределение отметок по предметам", "headers": headers, "rows": rows,
                     "widths": [12, 26] + [6] * 10 + [8], "footer": ["Количество отметок каждого балла за выбранный период."]})
    else:   # teacher
        names = {t["id"]: staff_short(t) for t in db.q("SELECT * FROM staff")}
        headers = ["Учитель", "Предмет", "Класс", "Уроков проведено", "Отметок", "Средний балл", "Качество знаний, %"]
        agg = {}
        for a in db.q("SELECT a.* FROM assignments a WHERE a.class_id IN (%s) AND a.subject_id IN (%s)" % (",".join("?" * len(cids)), ",".join("?" * len(subs))), list(cids) + list(subs)):
            q = "SELECT COUNT(*) FROM lessons WHERE assignment_id=?"
            qa = [a["id"]]
            if date_from:
                q += " AND date>=?"
                qa.append(date_from)
            if date_to:
                q += " AND date<=?"
                qa.append(date_to)
            agg[a["id"]] = (a, db.val(q, qa))
        rows = []
        for aid, (a, nl) in sorted(agg.items(), key=lambda kv: (names.get(kv[1][0]["teacher_id"], "яя"), kv[1][0]["subject_id"], kv[1][0]["class_id"])):
            v = [r["value"] for r in marks if r["aid"] == aid]
            st = G.stats(v, rl) if v else None
            sg = subs[a["subject_id"]]["name"] + (" (" + a["group_name"] + ")" if a.get("group_name") else "")
            rows.append([names.get(a["teacher_id"], "— не назначен —"), sg, class_name(classes[a["class_id"]]), nl, len(v),
                         fmt(st["avg"], 2) if st else "", fmt(st["kz"], 1) if st else ""])
        base.update({"title": "Учебная деятельность по учителям", "headers": headers, "rows": rows, "widths": [24, 26, 10, 12, 10, 12, 14],
                     "footer": ["Количество уроков — по журналу за период; средний балл и качество знаний — по текущим отметкам в баллах."]})
    return base


# ================================================================ 1.6.2: сводная ведомость успеваемости класса с анализом
def _summary_bands():
    """Строки «Всего на x–MAX» нарастающие: самая низкая отметка учащегося не ниже x.
    «Из них» — по самой низкой отметке: «на 7–10» (низшая ровно 7), «на 8–10» (низшая 8), «на 9–10» (низшая 9–10)."""
    if G.MAX == 5:
        return [("Всего на 4–5", (4, 5), [("из них на 4–5", (4, 4)), ("из них на 5", (5, 5))]),
                ("Всего на 3–5", (3, 5), [])]
    return [("Всего на 7–10", (7, 10), [("из них на 7–10", (7, 7)), ("из них на 8–10", (8, 8)), ("из них на 9–10", (9, 10))]),
            ("Всего на 5–10", (5, 10), []),
            ("Всего на 3–10", (3, 10), [])]


def _crit(a, b):
    return "низшая отметка {}".format(_rng(a, b))


def _rng(a, b):
    return str(a) if a == b else "{}–{}".format(a, b)


def _calc_final(db, a, student_id, period, rl, y):
    """Расчётная отметка за период по текущим отметкам и выпискам (если итоговая ещё не выставлена)."""
    vals = [r["value"] for r in db.q(
        "SELECT m.value FROM marks m JOIN lessons l ON l.id=m.lesson_id WHERE l.assignment_id=? AND m.student_id=? "
        "AND l.date>=? AND l.date<=? ORDER BY l.date", (a["id"], student_id, period["start_date"], period["end_date"]))]
    vals += extract_values(db, a, {student_id}, period, y).get(student_id, [])
    r = G.suggest_period_mark(vals, a.get("hours"), rl)
    return (r or {}).get("value") or ""


def class_summary(db, class_id, kind, deviation=2, use_calc=True, dev_dir="both"):
    """Отметки по всем предметам за период + количественная характеристика класса (для завуча)."""
    c = get_class(db, class_id)
    y = year_of_class(db, class_id) or {}
    rl = rules(db)
    subs = [s for s in subjects_of_class(db, class_id) if s["eval_type"] in ("points", "pass")]
    studs = class_students(db, class_id)
    fm = {}
    for f in db.q("SELECT f.student_id, a.subject_id, f.value FROM final_marks f JOIN assignments a ON a.id=f.assignment_id "
                  "WHERE a.class_id=? AND f.kind=?", (class_id, kind)):
        fm[(f["student_id"], f["subject_id"])] = f["value"]
    # предметы, по которым период не предусмотрен видом аттестации (например, полугодия вместо четвертей)
    skip = set()
    asg = class_assignments(db, class_id, graded_only=True)
    period = db.one("SELECT * FROM periods WHERE year_id=? AND kind=?", (c["year_id"], kind))
    if kind in [k for k, _ in G.period_kinds("quarters") + G.period_kinds("halves")]:
        for a in asg:
            a["year_id"] = c["year_id"]
            if kind not in [k for k, _ in G.period_kinds(eff_scheme_of(db, a, y))]:
                skip.add(a["subject_id"])
    calc_used = 0
    if use_calc and period and period["start_date"] and kind in [k for k, _ in G.period_kinds("quarters") + G.period_kinds("halves")]:
        by_subj = {}
        for a in asg:
            by_subj.setdefault(a["subject_id"], []).append(a)
        for s in studs:
            for sb in subs:
                if sb["subject_id"] in skip or (s["id"], sb["subject_id"]) in fm or sb["eval_type"] != "points":
                    continue
                for a in by_subj.get(sb["subject_id"], []):
                    grp = set(r["student_id"] for r in db.q("SELECT student_id FROM assignment_students WHERE assignment_id=?", (a["id"],)))
                    if grp and s["id"] not in grp:
                        continue
                    v = _calc_final(db, a, s["id"], period, rl, y)
                    if v:
                        fm[(s["id"], sb["subject_id"])] = v
                        calc_used += 1
                    break
    n_sub = len(subs)
    pts_levels = [code for code, _n, _r in G.LEVELS]
    mark_rows = []
    pupils = []
    for i, s in enumerate(studs):
        vals = [("" if sb["subject_id"] in skip else fm.get((s["id"], sb["subject_id"]), "")) for sb in subs]
        pts = [int(v) for v in vals if G.is_point(v)]
        st = G.stats(vals, rl)
        avg = (sum(pts) / float(len(pts))) if pts else None
        rnd = min(pts) if pts else None   # группировка — по самой низкой отметке учащегося за период
        # выделяющиеся отметки: отличаются от среднего по остальным предметам ученика не меньше чем на порог
        odd = []
        if len(pts) >= 3 and deviation:
            for j, v in enumerate(vals):
                if not G.is_point(v):
                    continue
                others = [int(x) for k, x in enumerate(vals) if k != j and G.is_point(x)]
                oavg = sum(others) / float(len(others))
                d = int(v) - oavg
                if (d <= -deviation) or (dev_dir == "both" and d >= deviation):
                    odd.append((j, int(v), oavg, d))
        pupils.append({"s": s, "vals": vals, "pts": pts, "avg": avg, "rnd": rnd, "st": st, "odd": odd})
        odd_txt = "; ".join("{} {} (при СБ {})".format(subs[j]["short"] or subs[j]["subject"], v, fmt(round(o, 1)))
                            for j, v, o, d in odd)
        mark_rows.append([i + 1, fio(s)] + vals + [st["count"], fmt(st["avg"], 2), fmt(st["sou"]), fmt(st["kz"]),
                                                    (G.level_name(G.level_of(rnd)) if rnd else ""), len(odd) or "", odd_txt])
    headers = ["№", "Фамилия, имя"] + [sb["short"] or sb["subject"] for sb in subs] + \
              ["Отметок", "СБ", "СОУ %", "КЗ %", "Уровень", "Выдел.", "Выделяющиеся отметки"]
    ncol_tail = 7
    width = len(headers)

    def pad(label, *cells):
        row = ["", label] + list(cells)
        return row + [""] * (width - len(row))

    rows = list(mark_rows)
    rated = [p for p in pupils if p["pts"]]
    if studs:
        rows.append({"group": "Показатели по предметам"})
        for p in range(G.MAX, 0, -1):
            rows.append(pad("Количество отметок «{}»".format(p),
                            *[(sum(1 for x in pupils if x["vals"][j] == str(p)) or "") for j in range(n_sub)]))
        sub_st = [G.stats([x["vals"][j] for x in pupils], rl) for j in range(n_sub)]
        rows.append(pad("Средний балл (СБ)", *[fmt(t["avg"], 2) for t in sub_st]))
        rows.append(pad("СОУ, %", *[fmt(t["sou"]) for t in sub_st]))
        rows.append(pad("Качество знаний, %", *[fmt(t["kz"]) for t in sub_st]))
        rows.append(pad("Выделяющихся отметок", *[(sum(1 for x in pupils for o in x["odd"] if o[0] == j) or "") for j in range(n_sub)]))

        total = len(studs)
        n_att = len(rated)
        pc = lambda n: fmt(round(n * 100.0 / n_att, 1)) if n_att else ""
        rows.append({"group": "Количественная характеристика класса"})
        rows.append(pad("Показатель", "Кол-во", "%", "Критерий"))
        rows.append(pad("Всего детей", total, "", ""))
        rows.append(pad("Аттестовано (есть отметки)", n_att, "", ""))
        for title, (a, b), subs_b in _summary_bands():
            n = sum(1 for p in rated if a <= p["rnd"] <= b)
            rows.append(pad(title, n, pc(n), _crit(a, b)))
            for t2, (a2, b2) in subs_b:
                n2 = sum(1 for p in rated if a2 <= p["rnd"] <= b2)
                rows.append(pad("    " + t2, n2, pc(n2), _crit(a2, b2)))
        rows.append({"group": "Уровни учебных достижений"})
        rows.append(pad("Уровень", "Кол-во", "%", "Баллы"))
        for code, name, (a, b) in reversed(G.LEVELS):
            n = sum(1 for p in rated if a <= p["rnd"] <= b)
            rows.append(pad(name, n, pc(n), _rng(a, b)))
        allv = [v for p in pupils for v in p["vals"]]
        t_all = G.stats(allv, rl)
        rows.append({"group": "Общие показатели класса"})
        rows.append(pad("СБ класса", fmt(t_all["avg"], 2)))
        rows.append(pad("СОУ, %", fmt(t_all["sou"])))
        rows.append(pad("Качество знаний, %", fmt(t_all["kz"])))
        odd_n = sum(len(p["odd"]) for p in pupils)
        rows.append({"group": "Выделяющиеся отметки (для анализа)"})
        rows.append(pad("Всего выделяющихся отметок", odd_n))
        rows.append(pad("Учащихся с такими отметками", sum(1 for p in pupils if p["odd"])))
        rows.append(pad("Порог отличия от СБ по остальным предметам", fmt(float(deviation), 1) if deviation else "не учитывается"))
    foot = ["СБ — средний балл; СОУ — степень обученности; КЗ — качество знаний (доля отметок {}–{}).".format(rl["kz_min_point"], G.MAX),
            "«Всего на x–{}» — учащиеся, у которых самая низкая отметка за период не ниже x; «из них» — по самой низкой отметке (7, 8, 9–10). Уровень учащегося — тоже по самой низкой отметке.".format(G.MAX)]
    if deviation:
        foot.append("Выделяющаяся отметка — отличается от среднего балла учащегося по остальным предметам не менее чем на {}{}.".format(
            deviation, "" if dev_dir == "both" else " в меньшую сторону"))
    if calc_used:
        foot.append("Для {} отметок итоговая за период ещё не выставлена — использована расчётная (по текущим отметкам и выпискам).".format(calc_used))
    if skip:
        foot.append("Не учтены предметы с другим видом аттестации: " + ", ".join(
            sb["short"] or sb["subject"] for sb in subs if sb["subject_id"] in skip) + ".")
    return {
        "name": "Сводка " + class_name(c),
        "title": "Сводная ведомость успеваемости с анализом: {} класс, {}".format(class_name(c), kind_title(db, kind).lower()),
        "subtitle": "{}\n{} учебный год. Классный руководитель: {}".format(school_name(db), y.get("name", ""), c.get("teacher") or "—"),
        "headers": headers, "rows": rows,
        "widths": [4, 26] + [6] * n_sub + [8, 7, 7, 7, 15, 6, 46],
        "vertical_from": 2, "vertical_to": 2 + n_sub,
        "footer": foot,
    }
