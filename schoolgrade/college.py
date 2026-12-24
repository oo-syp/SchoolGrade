# -*- coding: utf-8 -*-
"""SchoolGrade 2.0: колледж и ВУЗ.

Подразделения (units): факультеты (в колледже — отделения) и кафедры (цикловые комиссии). Группа (класс) привязана
к факультету, преподаватель и дисциплина — к кафедре. Декан (роль dean) работает со всеми группами своего
факультета как куратор; заведующий кафедрой (роль chair) видит журналы и нагрузку преподавателей кафедры.

Сессия: у дисциплины группы в семестре (h1 / h2) задаётся форма контроля — экзамен, зачёт или дифференцированный
зачёт. Ведомость: основная сдача и до двух пересдач (attempt 1..3). Итог — последняя заполненная попытка.
Зачётная книжка студента собирает итоги всех сессий за все годы.
"""
from . import auth, grading as G, reports as R, plans
from .api import router, db, need, need_admin, need_manage, get_assignment, org_type, year_arg, now, ApiError, crypto

FORMS = {"exam": "Экзамен", "credit": "Зачёт", "diff": "Дифференцированный зачёт"}
HALVES = {"h1": "1 семестр", "h2": "2 семестр"}
CREDIT_VALUES = ["зачтено", "не зачтено", "н/я"]
ATTEMPTS = {1: "Основная сдача", 2: "Пересдача 1", 3: "Пересдача 2"}


def pass_point():
    """Наименьшая положительная отметка на экзамене: 4 из 10 (Беларусь), 3 из 5 (Россия). Можно задать в правилах."""
    rules = R.rules(db())
    v = rules.get("session_pass")
    if v:
        return min(max(int(v), 1), G.MAX)
    return 3 if G.MAX == 5 else 4


def clean_value(form, v):
    v = str(v or "").strip().lower().replace("ё", "е")
    if not v:
        return ""
    if v in ("ня", "н/я", "н", "неявка"):
        return "н/я"
    if form == "credit":
        if v in ("зач", "зач.", "зачтено", "+"):
            return "зачтено"
        if v in ("незач", "незач.", "не зачтено", "незачтено", "-"):
            return "не зачтено"
        raise ApiError(400, "Зачёт: «зачтено», «не зачтено» или «н/я»")
    need(v.isdigit() and 1 <= int(v) <= G.MAX, "Отметка: от 1 до %d или «н/я»" % G.MAX, 400)
    return str(int(v))


def is_debt(form, value):
    if not value:
        return False
    if value in ("н/я", "не зачтено"):
        return True
    if form == "credit":
        return False
    return value.isdigit() and int(value) < pass_point()


def final_of(marks):
    """Итог по попыткам: последняя заполненная."""
    best = None
    for m in sorted(marks, key=lambda x: x["attempt"]):
        if m["value"]:
            best = m
    return best


# =================================================================== подразделения
@router.route("GET", "/api/units")
def api_units(req):
    rows = db().q("SELECT u.*, st.last_name, st.first_name, st.middle_name FROM units u LEFT JOIN staff st ON st.id=u.head_staff_id "
                  "ORDER BY u.kind, u.sort, u.name COLLATE NOCASE")
    for r in rows:
        r["head"] = R.staff_short(r) if r.get("last_name") else ""
        if r["kind"] == "faculty":
            r["n_groups"] = db().val("SELECT COUNT(*) FROM classes WHERE faculty_id=?", (r["id"],))
        else:
            r["n_staff"] = db().val("SELECT COUNT(*) FROM staff WHERE chair_id=? AND active=1", (r["id"],))
        for k in ("last_name", "first_name", "middle_name"):
            r.pop(k, None)
    return rows


def _unit_data(d):
    out = {}
    if "name" in d:
        out["name"] = str(d.get("name") or "").strip()[:200]
        need(out["name"], "Укажите название", 400)
    if "short" in d:
        out["short"] = str(d.get("short") or "").strip()[:40]
    if "kind" in d:
        need(d["kind"] in ("faculty", "chair"), "Неверный вид подразделения", 400)
        out["kind"] = d["kind"]
    if "head_staff_id" in d:
        out["head_staff_id"] = int(d.get("head_staff_id") or 0) or None
    if "sort" in d:
        out["sort"] = int(d.get("sort") or 100)
    if "active" in d:
        out["active"] = 1 if d["active"] else 0
    return out


@router.route("POST", "/api/units")
def api_unit_create(req):
    need_manage(req)
    d = _unit_data(req.json())
    need(d.get("name") and d.get("kind"), "Укажите вид и название", 400)
    keys = list(d)
    uid = db().ex("INSERT INTO units(%s) VALUES(%s)" % (",".join(keys), ",".join("?" * len(keys))), [d[k] for k in keys])
    db().audit(req.user, req.ip, "unit_created", d["name"])
    return {"id": uid}


@router.route("PUT", "/api/units/:uid")
def api_unit_put(req, uid):
    need_manage(req)
    d = _unit_data(req.json())
    if d:
        db().ex("UPDATE units SET %s WHERE id=?" % ",".join(k + "=?" for k in d), [d[k] for k in d] + [int(uid)])
    return {"ok": True}


@router.route("DELETE", "/api/units/:uid")
def api_unit_del(req, uid):
    """Удаляет администратор; группы, преподаватели и пользователи остаются без подразделения."""
    need_admin(req)
    uid = int(uid)
    with db().tx():
        db().ex("UPDATE classes SET faculty_id=NULL WHERE faculty_id=?", (uid,))
        db().ex("UPDATE staff SET chair_id=NULL WHERE chair_id=?", (uid,))
        db().ex("UPDATE subjects SET chair_id=NULL WHERE chair_id=?", (uid,))
        db().ex("UPDATE users SET unit_id=NULL WHERE unit_id=?", (uid,))
        db().ex("DELETE FROM units WHERE id=?", (uid,))
    db().audit(req.user, req.ip, "unit_deleted", uid)
    return {"ok": True}


@router.route("PUT", "/api/student_word")
def api_student_word(req):
    """Как называть обучающихся: auto (по виду учреждения), pupils, students, cadets."""
    need_admin(req)
    from .terms import STUDENT_WORDS
    w = req.json().get("word") or "auto"
    need(w in STUDENT_WORDS, "Неверное значение", 400)
    db().set_setting("student_word", w)
    db().audit(req.user, req.ip, "student_word_set", w)
    return {"ok": True}


@router.route("PUT", "/api/subjects/:sid/chair")
def api_subject_chair(req, sid):
    need_manage(req)
    db().ex("UPDATE subjects SET chair_id=? WHERE id=?", (int(req.json().get("chair_id") or 0) or None, int(sid)))
    return {"ok": True}


# =================================================================== нагрузка кафедры
@router.route("GET", "/api/chair_load")
def api_chair_load(req):
    """Преподаватели кафедры и их нагрузка в учебном году. Заведующий видит свою кафедру, администрация — любую."""
    u = req.user
    unit = req.arg("unit_id", cast=int) or auth.unit_id(u)
    need(unit, "Выберите кафедру", 400)
    need(auth.can_view_all(u) or (u["role"] == "chair" and auth.unit_id(u) == unit))
    yid = year_arg(req)
    staff = db().q("SELECT * FROM staff WHERE chair_id=? AND active=1 ORDER BY last_name COLLATE NOCASE, first_name", (unit,))
    out, total = [], 0.0
    for st in staff:
        rows = db().q("SELECT a.id, a.hours, a.group_name, sb.name AS subject, c.grade, c.letter FROM assignments a "
                      "JOIN subjects sb ON sb.id=a.subject_id JOIN classes c ON c.id=a.class_id "
                      "WHERE a.teacher_id=? AND c.year_id=? ORDER BY c.grade, c.letter, sb.sort", (st["id"], yid))
        hrs = sum(float(r["hours"] or 0) for r in rows)
        total += hrs
        out.append({"id": st["id"], "name": R.fio(st, True), "position": st.get("position") or "", "hours": hrs,
                    "items": [{"id": r["id"], "subject": r["subject"], "class_name": R.class_name(r), "group": r["group_name"] or "",
                               "hours": r["hours"]} for r in rows]})
    unit_row = db().one("SELECT * FROM units WHERE id=?", (unit,)) or {}
    return {"unit": unit_row, "staff": out, "total": total}


# =================================================================== сессия
def _class_students(class_id):
    rows = db().q("SELECT s.id, s.last_name, s.first_name, s.middle_name, cs.date_out FROM class_students cs "
                  "JOIN students s ON s.id=cs.student_id WHERE cs.class_id=? ORDER BY s.last_name COLLATE NOCASE, s.first_name",
                  (int(class_id),))
    for r in rows:
        crypto.dec_row("students", r)
        r["name"] = R.fio(r, True)
        r["left"] = bool(r.get("date_out"))
    return rows


def can_edit_session(u, a):
    """Расписание сессии: администрация и декан (своих групп)."""
    return auth.can_manage(u) or int(a["class_id"]) in auth.own_class_ids(db(), u) and u["role"] == "dean"


def can_edit_marks(u, a, item):
    """Ведомость: преподаватель дисциплины, декан, администрация. Закрытую ведомость правит только администрация."""
    if auth.can_manage(u):
        return True
    if item and item["closed"]:
        return False
    return auth.can_edit_assignment(db(), u, a["id"]) or (u["role"] == "dean" and int(a["class_id"]) in auth.own_class_ids(db(), u))


@router.route("GET", "/api/session")
def api_session(req):
    """Дисциплины группы в семестре с формой контроля и сводкой по ведомости."""
    cid = req.arg("class_id", cast=int)
    half = req.arg("half") or "h1"
    need(cid and half in HALVES, "Укажите группу и семестр", 400)
    need(auth.can_view_class(db(), req.user, cid))
    studs = [s for s in _class_students(cid) if not s["left"]]
    rows = db().q("SELECT a.id, a.hours, a.group_name, a.teacher_id, sb.name AS subject, sb.sort, st.last_name AS t_last, "
                  "st.first_name AS t_first, st.middle_name AS t_middle FROM assignments a JOIN subjects sb ON sb.id=a.subject_id "
                  "LEFT JOIN staff st ON st.id=a.teacher_id WHERE a.class_id=? AND sb.category='subject' ORDER BY sb.sort, sb.name", (cid,))
    items = dict((r["assignment_id"], r) for r in db().q(
        "SELECT * FROM session_items WHERE half=? AND assignment_id IN (SELECT id FROM assignments WHERE class_id=?)", (half, cid)))
    out = []
    for r in rows:
        it = items.get(r["id"])
        entry = {"assignment_id": r["id"], "subject": r["subject"] + (" (" + r["group_name"] + ")" if r["group_name"] else ""),
                 "teacher": R.teacher_of(r), "hours": r["hours"], "item": it, "done": 0, "debts": 0}
        if it:
            marks = db().q("SELECT * FROM session_marks WHERE item_id=?", (it["id"],))
            by = {}
            for m in marks:
                by.setdefault(m["student_id"], []).append(m)
            for s in studs:
                f = final_of(by.get(s["id"], []))
                if f:
                    entry["done"] += 1
                    if is_debt(it["form"], f["value"]):
                        entry["debts"] += 1
        a = dict(r, class_id=cid)
        entry["can_edit"] = can_edit_marks(req.user, a, it)
        out.append(entry)
    c = db().one("SELECT * FROM classes WHERE id=?", (cid,))
    a0 = {"class_id": cid}
    return {"class_name": R.class_name(c), "half": half, "half_name": HALVES[half], "students": len(studs), "items": out,
            "forms": FORMS, "can_plan": can_edit_session(req.user, a0), "pass_point": pass_point(), "scale": G.MAX}


@router.route("PUT", "/api/session/item")
def api_session_item_put(req):
    """{assignment_id, half, form, date, examiner} — назначить форму контроля (пустая form — убрать из сессии)."""
    d = req.json()
    a = get_assignment(int(d.get("assignment_id") or 0))
    need(can_edit_session(req.user, a), "Сессию планирует администрация или декан", 403)
    half = d.get("half") or "h1"
    need(half in HALVES, "Неверный семестр", 400)
    form = d.get("form") or ""
    old = db().q("SELECT * FROM session_items WHERE assignment_id=? AND half=?", (a["id"], half))
    if not form:
        for it in old:
            need(not db().val("SELECT 1 FROM session_marks WHERE item_id=? AND value<>''", (it["id"],)),
                 "В ведомости уже есть отметки — сначала очистите их", 400)
            db().ex("DELETE FROM session_items WHERE id=?", (it["id"],))
        return {"ok": True}
    need(form in FORMS, "Неверная форма контроля", 400)
    date = str(d.get("date") or "")[:10]
    examiner = str(d.get("examiner") or "").strip()[:200]
    if old:
        it = old[0]
        if it["form"] != form and db().val("SELECT 1 FROM session_marks WHERE item_id=? AND value<>''", (it["id"],)):
            need((form == "credit") == (it["form"] == "credit"), "В ведомости есть отметки: зачёт нельзя сменить на экзамен и наоборот", 400)
        db().ex("UPDATE session_items SET form=?, date=?, examiner=? WHERE id=?", (form, date, examiner, it["id"]))
        iid = it["id"]
    else:
        iid = db().ex("INSERT INTO session_items(assignment_id,half,form,date,examiner) VALUES(?,?,?,?,?)",
                      (a["id"], half, form, date, examiner))
    db().audit(req.user, req.ip, "session_item", "%s %s %s" % (a["id"], half, form))
    return {"id": iid}


def _item(iid):
    it = db().one("SELECT * FROM session_items WHERE id=?", (int(iid),))
    need(it, "Ведомость не найдена", 404)
    return it


@router.route("GET", "/api/session/item/:iid")
def api_session_sheet(req, iid):
    """Ведомость: студенты группы и отметки по попыткам."""
    it = _item(iid)
    a = get_assignment(it["assignment_id"])
    need(auth.can_view_class(db(), req.user, a["class_id"]))
    marks = db().q("SELECT * FROM session_marks WHERE item_id=?", (it["id"],))
    by = {}
    for m in marks:
        by.setdefault(m["student_id"], {})[m["attempt"]] = m
    rows = []
    for s in _class_students(a["class_id"]):
        mm = by.get(s["id"], {})
        if s["left"] and not mm:
            continue
        f = final_of(list(mm.values()))
        rows.append({"student_id": s["id"], "name": s["name"], "left": s["left"],
                     "attempts": dict((str(k), {"value": v["value"], "date": v["date"]}) for k, v in mm.items()),
                     "final": f["value"] if f else "", "debt": bool(f and is_debt(it["form"], f["value"]))})
    school = db().get_setting("school", {}) or {}
    return {"item": it, "form_name": FORMS[it["form"]], "half_name": HALVES.get(it["half"], it["half"]),
            "subject": a["subject"], "class_name": a["class_name"], "teacher": a["teacher"], "hours": a["hours"],
            "rows": rows, "can_edit": can_edit_marks(req.user, a, it), "can_close": can_edit_session(req.user, a),
            "values": CREDIT_VALUES if it["form"] == "credit" else [str(i) for i in range(1, G.MAX + 1)] + ["н/я"],
            "pass_point": pass_point(), "attempts": ATTEMPTS, "school": school.get("Наименование", "")}


@router.route("PUT", "/api/session/item/:iid/marks")
def api_session_marks(req, iid):
    """{marks: [{student_id, attempt, value, date}]}"""
    it = _item(iid)
    a = get_assignment(it["assignment_id"])
    need(can_edit_marks(req.user, a, it), "Ведомость может заполнять преподаватель дисциплины, декан или администрация" +
         ("; ведомость закрыта" if it["closed"] else ""), 403)
    allowed = set(s["id"] for s in _class_students(a["class_id"]))
    n = 0
    with db().tx():
        for m in req.json().get("marks") or []:
            sid, att = int(m.get("student_id") or 0), int(m.get("attempt") or 1)
            need(sid in allowed, "Студент не из этой группы", 400)
            need(att in ATTEMPTS, "Неверная попытка", 400)
            v = clean_value(it["form"], m.get("value"))
            if att > 1 and v:
                prev = db().val("SELECT value FROM session_marks WHERE item_id=? AND student_id=? AND attempt=?", (it["id"], sid, att - 1))
                need(prev and is_debt(it["form"], prev), "Пересдача — только после неудовлетворительного результата или неявки", 400)
            date = str(m.get("date") or "")[:10] or (it["date"] if att == 1 else now()[:10])
            db().ex("INSERT INTO session_marks(item_id,student_id,attempt,value,date,updated_by,updated_at) VALUES(?,?,?,?,?,?,?) "
                    "ON CONFLICT(item_id,student_id,attempt) DO UPDATE SET value=excluded.value, date=excluded.date, "
                    "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                    (it["id"], sid, att, v, date, req.user["id"], now()))
            n += 1
    db().audit(req.user, req.ip, "session_marks", "%s: %d" % (it["id"], n))
    return {"ok": True, "saved": n}


@router.route("POST", "/api/session/item/:iid/close")
def api_session_close(req, iid):
    it = _item(iid)
    a = get_assignment(it["assignment_id"])
    need(can_edit_session(req.user, a), "Закрывает ведомость администрация или декан", 403)
    closed = 1 if req.json().get("closed", True) else 0
    if not closed:
        need(auth.can_manage(req.user), "Открыть закрытую ведомость может только администрация", 403)
    db().ex("UPDATE session_items SET closed=? WHERE id=?", (closed, it["id"]))
    db().audit(req.user, req.ip, "session_close" if closed else "session_open", it["id"])
    return {"ok": True}


@router.route("GET", "/api/session/debts")
def api_session_debts(req):
    """Задолженности по итогам сессии: группа (или все доступные группы года), семестр."""
    yid = year_arg(req)
    cid = req.arg("class_id", cast=int)
    half = req.arg("half") or ""
    classes = [cid] if cid else [c["id"] for c in db().q("SELECT id FROM classes WHERE year_id=?", (yid,))]
    classes = [c for c in classes if auth.can_view_class(db(), req.user, c)]
    out = []
    for c in classes:
        items = db().q("SELECT si.*, sb.name AS subject, a.class_id FROM session_items si JOIN assignments a ON a.id=si.assignment_id "
                       "JOIN subjects sb ON sb.id=a.subject_id WHERE a.class_id=?" + (" AND si.half=?" if half else ""),
                       (c, half) if half else (c,))
        if not items:
            continue
        studs = dict((s["id"], s) for s in _class_students(c) if not s["left"])
        cname = R.class_name(db().one("SELECT * FROM classes WHERE id=?", (c,)))
        for it in items:
            by = {}
            for m in db().q("SELECT * FROM session_marks WHERE item_id=?", (it["id"],)):
                by.setdefault(m["student_id"], []).append(m)
            for sid, s in studs.items():
                f = final_of(by.get(sid, []))
                if f and is_debt(it["form"], f["value"]):
                    out.append({"class_name": cname, "class_id": c, "student": s["name"], "student_id": sid, "subject": it["subject"],
                                "form": FORMS[it["form"]], "half": HALVES.get(it["half"], ""), "value": f["value"],
                                "attempt": ATTEMPTS[f["attempt"]], "item_id": it["id"]})
    out.sort(key=lambda r: (r["class_name"], r["student"], r["subject"]))
    return {"rows": out}


@router.route("GET", "/api/students/:sid/record_book")
def api_record_book(req, sid):
    """Зачётная книжка: итоги всех сессий студента по годам и семестрам."""
    sid = int(sid)
    cls = db().q("SELECT c.*, y.name AS year_name, y.start_date FROM class_students cs JOIN classes c ON c.id=cs.class_id "
                 "JOIN years y ON y.id=c.year_id WHERE cs.student_id=? ORDER BY y.start_date", (sid,))
    need(cls, "Студент не найден", 404)
    need(any(auth.can_view_class(db(), req.user, c["id"]) for c in cls))
    st = crypto.dec_row("students", db().one("SELECT * FROM students WHERE id=?", (sid,)))
    terms = []
    for c in cls:
        for half in ("h1", "h2"):
            rows = db().q("SELECT si.*, sb.name AS subject, a.hours, a.teacher_id, s2.last_name AS t_last, s2.first_name AS t_first, "
                          "s2.middle_name AS t_middle FROM session_items si JOIN assignments a ON a.id=si.assignment_id "
                          "JOIN subjects sb ON sb.id=a.subject_id LEFT JOIN staff s2 ON s2.id=a.teacher_id "
                          "WHERE a.class_id=? AND si.half=? ORDER BY si.form, sb.sort", (c["id"], half))
            lines = []
            for it in rows:
                f = final_of(db().q("SELECT * FROM session_marks WHERE item_id=? AND student_id=?", (it["id"], sid)))
                lines.append({"subject": it["subject"], "form": FORMS[it["form"]], "hours": it["hours"],
                              "value": f["value"] if f else "", "date": f["date"] if f else "", "attempt": f["attempt"] if f else 0,
                              "examiner": it["examiner"] or R.teacher_of(it), "debt": bool(f and is_debt(it["form"], f["value"]))})
            if lines:
                terms.append({"year": c["year_name"], "course": c["grade"], "class_name": R.class_name(c), "half": HALVES[half],
                              "lines": lines})
    return {"student": R.fio(st, True), "terms": terms}


def professional():
    return plans.is_professional(org_type())
