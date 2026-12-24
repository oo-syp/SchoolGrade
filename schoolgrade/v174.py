# -*- coding: utf-8 -*-
"""SchoolGrade 1.7.4: двойные отметки (9/8) и номера ПК учащихся с планом кабинета.

Двойная отметка
  Включается у нагрузки «класс + предмет» (подгруппа — своя нагрузка). Переключают администратор, заместитель
  директора (роль director) и классный руководитель класса. Выключение не стирает уже выставленные отметки.
  В расчётах «9/8» — две отметки (grading.points / grading.expand).

Номера ПК
  План кабинета хранится у кабинета (classrooms.plan), постоянная рассадка — у нагрузки (pc_seats), замена на
  отдельный урок — lesson_pcs. Номер ПК — свободная подпись; один ПК могут занимать несколько учащихся.
  Постоянную рассадку меняет учитель нагрузки и администрация; рассадку на урок — также заменяющий учитель в день
  замены. Администратор может отключить учёт номеров ПК для всей школы (правило pc_numbers).
"""
import json
import re

from . import auth, grading as G, reports as R
from .api import router, db, need, get_assignment, can_edit_on, now
from .v14 import need_manage

PLAN_KINDS = ("pc", "teacher", "desk", "board", "door", "window", "cabinet")
PC_MAX = 20            # длина подписи ПК
PLAN_MAX_ITEMS = 300


def pc_enabled():
    return bool(R.rules(db()).get("pc_numbers", True))


def _clean_pc(v):
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    need(len(v) <= PC_MAX, "Обозначение ПК — не длиннее %d символов" % PC_MAX, 400)
    return v


# =================================================================== двойные отметки
def can_toggle_dual(user, a):
    return auth.can_manage(user) or int(a["class_id"]) in auth.own_class_ids(db(), user)


@router.route("PUT", "/api/assignments/:aid/dual")
def api_assignment_dual(req, aid):
    """{dual: true|false} — разрешить двойные отметки (9/8) по нагрузке."""
    a = get_assignment(int(aid))
    need(can_toggle_dual(req.user, a),
         "Двойные отметки включают администратор, заместитель директора или классный руководитель", 403)
    on = bool(req.json().get("dual"))
    db().ex("UPDATE assignments SET dual=? WHERE id=?", (1 if on else 0, a["id"]))
    kept = 0
    if not on:
        kept = (db().val("SELECT COUNT(*) FROM marks m JOIN lessons l ON l.id=m.lesson_id WHERE l.assignment_id=? AND m.value LIKE '%/%' "
                         "AND m.value<>'н/а' AND m.value<>'н/и'", (a["id"],)) or 0) + \
               (db().val("SELECT COUNT(*) FROM final_marks WHERE assignment_id=? AND value LIKE '%/%' AND value NOT IN ('н/а','н/и')",
                         (a["id"],)) or 0)
    db().audit(req.user, req.ip, "dual_marks", {"assignment": a["id"], "class": a["class_name"], "subject": a["subject"],
                                                "group": a.get("group_name") or "", "dual": on})
    return {"ok": True, "dual": on, "kept": kept}


# =================================================================== план кабинета
def _num(v, lo, hi, default):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, round(x * 2) / 2.0))


def clean_plan(p):
    """Проверить и нормализовать план кабинета. Размеры — в клетках (шаг 0,5)."""
    if not p:
        return {}
    need(isinstance(p, dict), "Неверный план кабинета", 400)
    w = _num(p.get("w"), 4, 40, 12)
    h = _num(p.get("h"), 4, 30, 8)
    items = p.get("items") or []
    need(isinstance(items, list) and len(items) <= PLAN_MAX_ITEMS, "Слишком много объектов на плане", 400)
    out = []
    for it in items:
        if not isinstance(it, dict) or it.get("t") not in PLAN_KINDS:
            continue
        iw = _num(it.get("w"), 0.5, w, 1)
        ih = _num(it.get("h"), 0.5, h, 1)
        x = _num(it.get("x"), 0, w - iw, 0)
        y = _num(it.get("y"), 0, h - ih, 0)
        label = _clean_pc(it.get("label"))
        o = {"t": it["t"], "x": x, "y": y, "w": iw, "h": ih, "label": label}
        net = re.sub(r"[^\w.\-]+", "", str(it.get("net") or ""))[:63]   # 2.0: сетевое имя компьютера (для сверки в SchoolTest)
        if net and it["t"] in ("pc", "teacher"):
            o["net"] = net
        out.append(o)
    pcs = [o["label"] for o in out if o["t"] in ("pc", "teacher") and o["label"]]
    dup = sorted(set(x for x in pcs if pcs.count(x) > 1))
    need(not dup, "Одинаковые обозначения ПК на плане: " + ", ".join(dup), 400)
    return {"w": w, "h": h, "items": out}


def _plan_of(room):
    try:
        return json.loads(room["plan"]) if room and room.get("plan") else {}
    except ValueError:
        return {}


def plan_labels(plan):
    return [o["label"] for o in (plan or {}).get("items") or [] if o.get("t") in ("pc", "teacher") and o.get("label")]


def can_edit_plan(u, room_id):
    """2.0: план кабинета меняют администрация и учитель, у которого к этому кабинету привязана нагрузка с № ПК."""
    if auth.can_manage(u):
        return True
    sids = auth.staff_ids(db(), u)
    if not sids:
        return False
    ph = ",".join("?" * len(sids))
    if db().val("SELECT 1 FROM assignments WHERE pc_room_id=? AND teacher_id IN (%s) LIMIT 1" % ph, [int(room_id)] + list(sids)):
        return True
    return bool(db().val("SELECT 1 FROM schedule_items si JOIN assignments a ON a.id=si.assignment_id WHERE si.room_id=? AND a.teacher_id IN (%s) "
                         "AND EXISTS(SELECT 1 FROM pc_seats p WHERE p.assignment_id=a.id) LIMIT 1" % ph, [int(room_id)] + list(sids)))


@router.route("GET", "/api/classrooms/:rid/plan")
def api_room_plan(req, rid):
    r = db().one("SELECT * FROM classrooms WHERE id=?", (int(rid),))
    need(r, "Кабинет не найден", 404)
    return {"room": {"id": r["id"], "name": r["name"], "kind": r["kind"]}, "plan": _plan_of(r),
            "can_edit": can_edit_plan(req.user, r["id"])}


@router.route("PUT", "/api/classrooms/:rid/plan")
def api_room_plan_put(req, rid):
    r = db().one("SELECT * FROM classrooms WHERE id=?", (int(rid),))
    need(r, "Кабинет не найден", 404)
    need(can_edit_plan(req.user, r["id"]), "План кабинета меняют администрация и учитель, который ведёт в этом кабинете уроки с номерами ПК")
    plan = clean_plan(req.json().get("plan"))
    db().ex("UPDATE classrooms SET plan=? WHERE id=?", (json.dumps(plan, ensure_ascii=False) if plan else "", r["id"]))
    db().audit(req.user, req.ip, "room_plan", {"room": r["name"], "pcs": len(plan_labels(plan))})
    return {"ok": True, "plan": plan, "pcs": len(plan_labels(plan))}


# =================================================================== рассадка по ПК
def seats_of(aid):
    return dict((r["student_id"], r["pc"]) for r in db().q("SELECT student_id, pc FROM pc_seats WHERE assignment_id=?", (aid,)))


def seating_payload(class_id):
    """2.0: рассадка по ПК для SchoolTest — по каждому предмету класса, где она есть: ПК и сетевое имя с плана кабинета."""
    out = []
    for r in db().q("SELECT a.id FROM assignments a WHERE a.class_id=? AND EXISTS(SELECT 1 FROM pc_seats p WHERE p.assignment_id=a.id AND p.pc<>'')",
                    (int(class_id),)):
        a = get_assignment(r["id"])
        room_id = _default_room(a)
        room = db().one("SELECT * FROM classrooms WHERE id=?", (room_id,)) if room_id else None
        nets = dict((o["label"].lower(), o.get("net") or "") for o in (_plan_of(room).get("items") or []) if o.get("label"))
        seats = {}
        for sid, pc in seats_of(a["id"]).items():
            if pc:
                seats[str(sid)] = {"pc": pc, "net": nets.get(pc.lower(), "")}
        out.append({"assignment_id": a["id"], "subject": a["subject"], "group": a.get("group_name") or "",
                    "teacher": a.get("teacher") or "", "room": room["name"] if room else "", "seats": seats})
    return out


def lesson_seats(lesson_ids):
    if not lesson_ids:
        return {}
    out = {}
    for r in db().q("SELECT lesson_id, student_id, pc FROM lesson_pcs WHERE lesson_id IN (%s)" % ",".join("?" * len(lesson_ids)),
                    list(lesson_ids)):
        out["%d_%d" % (r["lesson_id"], r["student_id"])] = r["pc"]
    return out


def journal_info(a, lessons):
    """Данные о ПК для журнала: постоянная рассадка и замены на уроках выбранного периода."""
    if not pc_enabled():
        return None
    seats = seats_of(a["id"])
    by_lesson = lesson_seats([l["id"] for l in lessons])
    return {"seats": dict((str(k), v) for k, v in seats.items()), "lesson": by_lesson,
            "show": bool(seats or by_lesson or a.get("pc_room_id"))}


def _default_room(a):
    """Кабинет для рассадки: выбранный у нагрузки, иначе самый частый в расписании, иначе компьютерный класс."""
    if a.get("pc_room_id"):
        return a["pc_room_id"]
    r = db().one("SELECT si.room_id, COUNT(*) AS n FROM schedule_items si WHERE si.assignment_id=? AND si.room_id IS NOT NULL "
                 "GROUP BY si.room_id ORDER BY n DESC LIMIT 1", (a["id"],))
    return r["room_id"] if r else None


@router.route("GET", "/api/assignments/:aid/pcs")
def api_pcs(req, aid):
    """Рассадка по ПК: постоянная и (если указан lesson_id) на урок."""
    a = get_assignment(int(aid))
    lid = req.arg("lesson_id", cast=int)
    lesson = db().one("SELECT * FROM lessons WHERE id=? AND assignment_id=?", (lid, a["id"])) if lid else None
    need(not lid or lesson, "Урок не найден", 404)
    subs_ok = bool(lesson) and can_edit_on(req.user, a["id"], lesson["date"])
    need(auth.can_view_class(db(), req.user, a["class_id"]) or subs_ok)
    need(pc_enabled(), "Учёт номеров ПК отключён администратором", 400)
    room_id = req.arg("room_id", cast=int) or _default_room(a)
    room = db().one("SELECT * FROM classrooms WHERE id=?", (room_id,)) if room_id else None
    studs = R.assignment_students(db(), a)
    rooms = db().q("SELECT id, name, kind, plan<>'' AS has_plan FROM classrooms WHERE active=1 ORDER BY (kind='computer') DESC, sort, name")
    out = {"assignment": {"id": a["id"], "subject": a["subject"], "class_name": a["class_name"], "group_name": a.get("group_name") or "",
                          "pc_room_id": a.get("pc_room_id")},
           "rooms": rooms, "room": {"id": room["id"], "name": room["name"]} if room else None, "plan": _plan_of(room),
           "students": [{"id": s["id"], "name": R.fio(s)} for s in studs],
           "seats": dict((str(k), v) for k, v in seats_of(a["id"]).items()),
           "can_edit": auth.can_edit_assignment(db(), req.user, a["id"]), "lesson": None}
    if lesson:
        out["lesson"] = {"id": lesson["id"], "date": lesson["date"], "num": lesson["num"],
                         "seats": dict((k.split("_")[1], v) for k, v in lesson_seats([lesson["id"]]).items()),
                         "can_edit": subs_ok}
    return out


@router.route("PUT", "/api/assignments/:aid/pcs")
def api_pcs_put(req, aid):
    """Постоянная рассадка: {seats: {student_id: "ПК-3"}, room_id}. Пустое обозначение — убрать."""
    a = get_assignment(int(aid))
    need(auth.can_edit_assignment(db(), req.user, a["id"]), "Рассадку меняет учитель предмета или администрация", 403)
    need(pc_enabled(), "Учёт номеров ПК отключён администратором", 400)
    d = req.json()
    allowed = set(s["id"] for s in R.assignment_students(db(), a))
    with db().tx():
        if "room_id" in d:
            rid = int(d["room_id"] or 0) or None
            need(not rid or db().one("SELECT 1 AS x FROM classrooms WHERE id=?", (rid,)), "Кабинет не найден", 404)
            db().ex("UPDATE assignments SET pc_room_id=? WHERE id=?", (rid, a["id"]))
        for sid, pc in (d.get("seats") or {}).items():
            sid = int(sid)
            need(sid in allowed, "Учащийся не входит в класс или подгруппу", 400)
            pc = _clean_pc(pc)
            if pc:
                db().ex("INSERT INTO pc_seats(assignment_id,student_id,pc) VALUES(?,?,?) "
                        "ON CONFLICT(assignment_id,student_id) DO UPDATE SET pc=excluded.pc", (a["id"], sid, pc))
            else:
                db().ex("DELETE FROM pc_seats WHERE assignment_id=? AND student_id=?", (a["id"], sid))
    db().audit(req.user, req.ip, "pc_seats", {"assignment": a["id"], "n": len(d.get("seats") or {})})
    return {"ok": True, "seats": dict((str(k), v) for k, v in seats_of(a["id"]).items())}


@router.route("PUT", "/api/lessons/:lid/pcs")
def api_lesson_pcs_put(req, lid):
    """Рассадка на один урок: {seats: {student_id: "ПК-3" | ""}}. Пустое — как в постоянной рассадке."""
    l = db().one("SELECT * FROM lessons WHERE id=?", (int(lid),))
    need(l, "Урок не найден", 404)
    a = get_assignment(l["assignment_id"])
    need(can_edit_on(req.user, a["id"], l["date"]), "Рассадку на урок меняет учитель этого урока (в том числе заменяющий) или администрация", 403)
    need(pc_enabled(), "Учёт номеров ПК отключён администратором", 400)
    allowed = set(s["id"] for s in R.assignment_students(db(), a))
    seats = req.json().get("seats") or {}
    with db().tx():
        for sid, pc in seats.items():
            sid = int(sid)
            need(sid in allowed, "Учащийся не входит в класс или подгруппу", 400)
            pc = _clean_pc(pc)
            if pc:
                db().ex("INSERT INTO lesson_pcs(lesson_id,student_id,pc,updated_by,updated_at) VALUES(?,?,?,?,?) "
                        "ON CONFLICT(lesson_id,student_id) DO UPDATE SET pc=excluded.pc, updated_by=excluded.updated_by, "
                        "updated_at=excluded.updated_at", (l["id"], sid, pc, req.user["id"], now()))
            else:
                db().ex("DELETE FROM lesson_pcs WHERE lesson_id=? AND student_id=?", (l["id"], sid))
    db().audit(req.user, req.ip, "pc_lesson", {"lesson": l["id"], "date": l["date"], "n": len(seats)})
    return {"ok": True, "seats": dict((k.split("_")[1], v) for k, v in lesson_seats([l["id"]]).items())}


def dual_note(a):
    return "двойные отметки 9/8" if a.get("dual") else ""


__all__ = ["journal_info", "can_toggle_dual", "clean_plan", "plan_labels", "G"]
