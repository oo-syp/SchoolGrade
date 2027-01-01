# -*- coding: utf-8 -*-
"""SchoolGrade 2.0, этап 7: центр уведомлений, комментарии к отметкам, заметки об ученике, чек-лист закрытия
периода, «Что нового», журнал входов, проверка готовности, сводка мониторинга по учителям и напоминания.

Уведомления не хранятся заранее, а вычисляются из данных при каждом запросе (кеш 1 минута на пользователя):
уведомление пропадает само, как только причина устранена. В базе хранится только то, что человек скрыл или отложил
(notify_state), и напоминания завуча учителю (notify_msgs). Пока администратор не задал порог события, событие не
проверяется: значений по умолчанию нет.
"""
import datetime as DT
import json
import os
import re
import socket
import time

from . import APP_VERSION, auth, grading as G, reports as R
from .api import (router, db, need, need_admin, need_manage, now, current_year, year_arg, get_assignment,
                  ApiError, table_response, APP)

# ================================================================== события уведомлений
# id, кому (teacher | classteacher | manage), название, параметры порога [(ключ, подпись)], куда ведёт
EVENTS = [
    ("ktp_lag", "teacher", "Отставание от КТП", [("a", "на сколько уроков")], "#/ktp"),
    ("period_marks", "teacher", "Скоро конец периода, а отметки за период не выставлены", [("a", "за сколько дней до конца")], "#/finals"),
    ("subs", "teacher", "Замена в расписании сегодня или завтра", [], "#/subs"),
    ("class_fill", "classteacher", "Класс отстаёт по заполнению журнала", [("a", "доля незаполненных уроков за неделю, %")], "#/monitor"),
    ("absences", "classteacher", "Пропуски учащегося без уважительной причины", [("a", "сколько уроков"), ("b", "за сколько дней")], "#/classroom"),
    ("low_marks", "classteacher", "Отметки 1–2 у учащегося", [("a", "сколько отметок"), ("b", "за сколько дней")], "#/classroom"),
    ("risk", "classteacher", "Риск неаттестации перед концом периода", [("a", "за сколько дней до конца")], "#/risk"),
    ("backup_old", "manage", "Резервная копия не делалась давно", [("a", "сколько дней")], "#/admin?tab=backup"),
    ("update", "manage", "Доступно обновление программы", [], "#/about"),
    ("period_classes", "manage", "Конец периода: незакрытые отметки по классам", [("a", "за сколько дней до конца")], "#/close"),
]
EVENT_IDS = [e[0] for e in EVENTS]
CACHE_SEC = 60
_CACHE = {}


def rules():
    r = db().get_setting("notify_rules") or {}
    return r if isinstance(r, dict) else {}


def _rule(eid):
    """Включено ли событие и его пороги; None — не проверяется."""
    r = rules().get(eid) or {}
    ev = [e for e in EVENTS if e[0] == eid][0]
    if not r.get("on"):
        return None
    out = {}
    for k, _ in ev[3]:
        try:
            v = float(r.get(k))
        except (TypeError, ValueError):
            return None          # порог не задан — событие не проверяется
        if v <= 0:
            return None
        out[k] = v
    return out


@router.route("GET", "/api/notify/rules")
def api_notify_rules(req):
    need_manage(req)
    r = rules()
    return {"events": [{"id": e[0], "who": e[1], "name": e[2], "params": [{"k": k, "label": l} for k, l in e[3]],
                        "on": bool((r.get(e[0]) or {}).get("on")),
                        "values": dict((k, (r.get(e[0]) or {}).get(k)) for k, _ in e[3])} for e in EVENTS]}


@router.route("PUT", "/api/notify/rules")
def api_notify_rules_put(req):
    need_admin(req)
    d = req.json().get("events") or {}
    need(isinstance(d, dict), "Неверный запрос", 400)
    out = {}
    for e in EVENTS:
        x = d.get(e[0]) or {}
        item = {"on": bool(x.get("on"))}
        for k, label in e[3]:
            v = x.get(k)
            if v in (None, ""):
                continue
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ApiError(400, "«%s»: %s — число" % (e[2], label))
            need(0 < v <= 1000, "«%s»: %s — от 1 до 1000" % (e[2], label), 400)
            item[k] = int(v) if v == int(v) else v
        out[e[0]] = item
    db().set_setting("notify_rules", out)
    _CACHE.clear()
    db().audit(req.user, req.ip, "notify_rules", out)
    return {"ok": True}


def _today():
    return DT.date.today()


def _iso(d):
    return d.isoformat()


def _period_now(year_id, kinds=("q1", "q2", "q3", "q4", "h1", "h2")):
    t = _iso(_today())
    for p in db().q("SELECT * FROM periods WHERE year_id=? AND start_date<>'' AND end_date<>'' ORDER BY start_date", (year_id,)):
        if p["kind"] in kinds and p["start_date"] <= t <= p["end_date"]:
            return p
    return None


def _left_txt(dl):
    return "сегодня последний день периода" if dl == 0 else "до конца периода %d дн." % dl


def _days_left(p):
    try:
        return (DT.date.fromisoformat(p["end_date"]) - _today()).days
    except (TypeError, ValueError):
        return None


def _asg_rows(ids):
    if not ids:
        return []
    return db().q("SELECT a.*, sb.name AS subject, sb.category, c.grade, c.letter, c.year_id FROM assignments a JOIN subjects sb ON sb.id=a.subject_id "
                  "JOIN classes c ON c.id=a.class_id WHERE a.id IN (%s)" % ",".join("?" * len(ids)), list(ids))


def _missing_finals(a, kind):
    """Сколько учащихся без отметки за период по нагрузке."""
    studs = R.assignment_students(db(), get_assignment(a["id"]))
    have = set(r["student_id"] for r in db().q("SELECT student_id FROM final_marks WHERE assignment_id=? AND kind=?", (a["id"], kind)))
    return sum(1 for s in studs if s["id"] not in have)


def _class_name(cid):
    c = db().one("SELECT * FROM classes WHERE id=?", (cid,))
    return R.class_name(c) if c else ""


def compute(u):
    """Список уведомлений пользователя (без учёта скрытых и отложенных)."""
    out = []
    y = current_year()
    if not y:
        return out
    yid = y["id"]
    t = _today()
    mine = [a for a in _asg_rows(auth.teacher_assignment_ids(db(), u)) if a["year_id"] == yid and a["category"] == "subject"]
    own = [c for c in auth.own_class_ids(db(), u) if db().val("SELECT year_id FROM classes WHERE id=?", (c,)) == yid]
    period = _period_now(yid)

    def add(eid, key, text, sig, link, level="warn"):
        out.append({"id": eid + ":" + key, "event": eid, "text": text, "sig": str(sig), "link": link, "level": level})

    # ---- учитель
    r = _rule("ktp_lag")
    if r and mine:
        rep = R.ktp_progress(db(), yid, mine, _iso(t))
        for a in mine:
            items = db().q("SELECT hours, planned_date FROM ktp WHERE assignment_id=? AND planned_date<>'' AND planned_date<=?", (a["id"], _iso(t)))
            if not items:
                continue
            plan = sum(float(i["hours"] or 0) for i in items)
            done = db().val("SELECT COUNT(*) FROM lessons WHERE assignment_id=? AND date<=?", (a["id"], _iso(t))) or 0
            lag = int(plan - done)
            if lag >= r["a"]:
                add("ktp_lag", str(a["id"]), "%s, %s: отставание от КТП — %d ур." % (_class_name(a["class_id"]), a["subject"], lag),
                    lag, "#/ktp?aid=%d" % a["id"])
        del rep
    r = _rule("period_marks")
    if r and mine and period:
        dl = _days_left(period)
        if dl is not None and 0 <= dl <= r["a"]:
            for a in mine:
                n = _missing_finals(a, period["kind"])
                if n:
                    add("period_marks", "%d:%s" % (a["id"], period["kind"]),
                        "%s, %s: %s, без отметки за период — %d уч." % (_class_name(a["class_id"]), a["subject"], _left_txt(dl), n),
                        n, "#/finals?aid=%d" % a["id"])
    r = rules().get("subs") or {}
    sids = auth.staff_ids(db(), u)
    if r.get("on") and sids:
        ph = ",".join("?" * len(sids))
        for s in db().q("SELECT s.*, a.class_id, sb.name AS subject FROM substitutions s JOIN assignments a ON a.id=s.assignment_id "
                        "JOIN subjects sb ON sb.id=a.subject_id WHERE s.date IN (?,?) AND s.substitute_id IN (%s)" % ph,
                        [_iso(t), _iso(t + DT.timedelta(days=1))] + list(sids)):
            add("subs", str(s["id"]), "Замена %s: %s, %s, %d-й урок" % ("сегодня" if s["date"] == _iso(t) else "завтра",
                                                                       _class_name(s["class_id"]), s["subject"], s["lesson_no"] or 0),
                s["date"], "#/subs", "info")
    # ---- классный руководитель
    r = _rule("class_fill")
    if r and own:
        try:
            from .v14 import lessons_on
            d0 = t - DT.timedelta(days=7)
            for cid in own:
                plan = 0
                for i in range(7):
                    plan += len(lessons_on(yid, _iso(d0 + DT.timedelta(days=i)), " AND si.class_id=?", (cid,)))
                if not plan:
                    continue
                done = db().val("SELECT COUNT(*) FROM lessons l JOIN assignments a ON a.id=l.assignment_id WHERE a.class_id=? AND l.date>=? AND l.date<?",
                                (cid, _iso(d0), _iso(t))) or 0
                pct = max(0, int(round(100.0 * (plan - done) / plan)))
                if pct >= r["a"]:
                    add("class_fill", str(cid), "%s: за неделю не заполнено %d %% уроков" % (_class_name(cid), pct), pct // 5 * 5,
                        "#/monitor?class_id=%d" % cid)
        except Exception:  # noqa — без расписания проверка невозможна
            pass
    for eid in ("absences", "low_marks"):
        r = _rule(eid)
        if not r or not own:
            continue
        d0 = _iso(t - DT.timedelta(days=int(r["b"])))
        for cid in own:
            for s in R.class_students(db(), cid):
                if eid == "absences":
                    n = db().val("SELECT COUNT(*) FROM marks m JOIN lessons l ON l.id=m.lesson_id WHERE m.student_id=? AND m.value=? "
                                 "AND l.date>=? AND COALESCE(m.reason,'')='' AND NOT EXISTS(SELECT 1 FROM absence_days d WHERE "
                                 "d.student_id=m.student_id AND d.date=l.date AND COALESCE(d.reason,'')<>'')", (s["id"], G.ABSENT, d0)) or 0
                    text = "%s (%s): %d ур. пропущено без уважительной причины за %d дн." % (R.fio(s), _class_name(cid), n, int(r["b"]))
                else:
                    vals = [m["value"] for m in db().q("SELECT m.value FROM marks m JOIN lessons l ON l.id=m.lesson_id WHERE m.student_id=? AND l.date>=?",
                                                       (s["id"], d0))]
                    n = sum(1 for p in G.expand(vals) if p <= 2)
                    text = "%s (%s): отметок 1–2 за %d дн. — %d" % (R.fio(s), _class_name(cid), int(r["b"]), n)
                if n >= r["a"]:
                    add(eid, "%d" % s["id"], text, n, "#/student/%d" % s["id"])
    r = _rule("risk")
    if r and own and period:
        dl = _days_left(period)
        if dl is not None and 0 <= dl <= r["a"]:
            for cid in own:
                n = _risk_count(cid, period)
                if n:
                    add("risk", "%d:%s" % (cid, period["kind"]), "%s: риск неаттестации у %d уч. (мало отметок или 1–2), %s" % (
                        _class_name(cid), n, _left_txt(dl)), n, "#/risk?class_id=%d&kind=%s" % (cid, period["kind"]))
    # ---- администрация
    if auth.can_manage(u):
        r = _rule("backup_old")
        if r:
            d = APP["app"].backup_dir
            last = 0
            if os.path.isdir(d):
                for f in os.listdir(d):
                    if f.endswith(".db"):
                        last = max(last, os.stat(os.path.join(d, f)).st_mtime)
            days = int((time.time() - last) / 86400) if last else None
            if days is None or days >= r["a"]:
                add("backup_old", "1", "Резервная копия не делалась %s" % ("ни разу" if days is None else "%d дн." % days),
                    "never" if days is None else days // 7, "#/admin?tab=backup")
        if (rules().get("update") or {}).get("on"):
            from .api import _UPDATE
            res = _UPDATE.get("res") or {}
            if res.get("newer"):
                add("update", res.get("latest") or "", "Доступна новая версия SchoolGrade %s" % res.get("latest"), res.get("latest"), "#/about", "info")
        r = _rule("period_classes")
        if r and period:
            dl = _days_left(period)
            if dl is not None and 0 <= dl <= r["a"]:
                bad = []
                for c in db().q("SELECT * FROM classes WHERE year_id=? ORDER BY grade, letter", (yid,)):
                    miss = 0
                    for a in db().q("SELECT a.id FROM assignments a JOIN subjects sb ON sb.id=a.subject_id WHERE a.class_id=? AND sb.category='subject'", (c["id"],)):
                        if get_assignment(a["id"])["eval_type"] != "none":
                            miss += _missing_finals(a, period["kind"])
                    if miss:
                        bad.append(R.class_name(c))
                if bad:
                    add("period_classes", period["kind"], "%s: отметки за период выставлены не полностью в %d кл. (%s)" % (
                        _left_txt(dl).capitalize(), len(bad), ", ".join(bad[:8]) + ("…" if len(bad) > 8 else "")), len(bad), "#/close")
    # ---- напоминания завуча
    for m in db().q("SELECT * FROM notify_msgs WHERE user_id=? AND (done=0)", (u["id"],)):
        out.append({"id": "msg:%d" % m["id"], "event": "msg", "text": m["text"], "sig": "1", "link": m["link"] or "#/",
                    "level": "info", "from": m["from_name"], "at": m["created_at"]})
    return out


def _risk_count(cid, p):
    rl = R.rules(db())
    n = set()
    for a in db().q("SELECT a.id FROM assignments a JOIN subjects sb ON sb.id=a.subject_id WHERE a.class_id=? AND sb.category='subject'", (cid,)):
        a = get_assignment(a["id"])
        if a["eval_type"] != "points":
            continue
        lids = [l["id"] for l in db().q("SELECT id FROM lessons WHERE assignment_id=? AND date>=? AND date<=?", (a["id"], p["start_date"], p["end_date"]))]
        if not lids:
            continue
        need_n = rl["min_marks_quarter_1h"] if float(a["hours"] or 1) <= 1 else rl["min_marks_quarter"]
        marks = {}
        for m in db().q("SELECT student_id, value FROM marks WHERE lesson_id IN (%s)" % ",".join("?" * len(lids)), lids):
            marks.setdefault(m["student_id"], []).append(m["value"])
        for s in R.assignment_students(db(), a):
            pts = G.expand(marks.get(s["id"], []))
            avg = sum(pts) / float(len(pts)) if pts else None
            if len(pts) < need_n or (avg is not None and avg < 2.5):
                n.add(s["id"])
    return len(n)


def visible(u, items):
    st = dict((r["key"], r) for r in db().q("SELECT * FROM notify_state WHERE user_id=?", (u["id"],)))
    t = time.time()
    res = []
    for it in items:
        s = st.get(it["id"])
        if s and s["dismissed_sig"] is not None and s["dismissed_sig"] == it["sig"]:
            continue
        if s and s["until"] and s["until"] > t:
            continue
        res.append(it)
    return res


@router.route("GET", "/api/notifications")
def api_notifications(req):
    u = req.user
    c = _CACHE.get(u["id"])
    if not c or time.time() - c[0] > CACHE_SEC or req.arg("fresh"):
        try:
            items = compute(u)
        except Exception as e:  # noqa — уведомления не должны ломать программу
            items = []
            db().audit(u, req.ip, "notify_error", str(e)[:300])
        c = (time.time(), items)
        _CACHE[u["id"]] = c
    items = visible(u, c[1])
    return {"items": items, "count": len(items)}


@router.route("POST", "/api/notifications/snooze")
def api_notify_snooze(req):
    d = req.json()
    key = str(d.get("id") or "")
    need(key, "Не выбрано уведомление", 400)
    sec = {"hour": 3600, "day": 86400, "week": 7 * 86400}.get(d.get("for"), 86400)
    db().ex("INSERT INTO notify_state(user_id,key,until) VALUES(?,?,?) ON CONFLICT(user_id,key) DO UPDATE SET until=excluded.until",
            (req.user["id"], key, time.time() + sec))
    return {"ok": True}


@router.route("POST", "/api/notifications/dismiss")
def api_notify_dismiss(req):
    d = req.json()
    key = str(d.get("id") or "")
    need(key, "Не выбрано уведомление", 400)
    if key.startswith("msg:"):
        db().ex("UPDATE notify_msgs SET done=1 WHERE id=? AND user_id=?", (int(key[4:] or 0), req.user["id"]))
        _CACHE.pop(req.user["id"], None)
        return {"ok": True}
    db().ex("INSERT INTO notify_state(user_id,key,dismissed_sig) VALUES(?,?,?) ON CONFLICT(user_id,key) DO UPDATE SET dismissed_sig=excluded.dismissed_sig",
            (req.user["id"], key, str(d.get("sig") or "")))
    return {"ok": True}


@router.route("POST", "/api/notify/remind")
def api_notify_remind(req):
    """Напоминание учителю от завуча (из «Мониторинга журнала»): попадает в его центр уведомлений."""
    need_manage(req)
    d = req.json()
    text = re.sub(r"\s+", " ", str(d.get("text") or "")).strip()[:300]
    need(text, "Напишите текст напоминания", 400)
    staff_id = int(d.get("staff_id") or 0)
    users = [r["user_id"] for r in db().q("SELECT user_id FROM user_staff WHERE staff_id=?", (staff_id,))] + \
        [r["id"] for r in db().q("SELECT id FROM users WHERE staff_id=? AND active=1", (staff_id,))]
    users = sorted(set(users))
    need(users, "У этого сотрудника нет учётной записи в программе", 400)
    for uid in users:
        db().ex("INSERT INTO notify_msgs(user_id,text,link,from_name,created_at) VALUES(?,?,?,?,?)",
                (uid, text, str(d.get("link") or "#/journal")[:200], req.user.get("full_name") or req.user["login"], now()))
        _CACHE.pop(uid, None)
    db().audit(req.user, req.ip, "notify_remind", {"staff": staff_id, "text": text})
    return {"ok": True, "users": len(users)}


# ================================================================== мониторинг: сводка по учителям за неделю
@router.route("GET", "/api/reports/monitor_teachers")
def rep_monitor_teachers(req):
    need_manage(req)
    t = req.arg("to") or _iso(_today())
    f = req.arg("from") or _iso(DT.date.fromisoformat(t) - DT.timedelta(days=6))
    y = year_arg(req)
    rows, raw = [], []
    per = {}
    for a in db().q("SELECT a.*, sb.name AS subject FROM assignments a JOIN subjects sb ON sb.id=a.subject_id JOIN classes c ON c.id=a.class_id "
                    "WHERE c.year_id=? AND sb.category='subject' AND a.teacher_id IS NOT NULL", (y,)):
        p = per.setdefault(a["teacher_id"], {"asg": 0, "lessons": 0, "no_topic": 0, "no_marks": 0, "abs": 0, "last": ""})
        p["asg"] += 1
        for l in db().q("SELECT * FROM lessons WHERE assignment_id=? AND date>=? AND date<=?", (a["id"], f, t)):
            p["lessons"] += 1
            if not (l["topic"] or "").strip():
                p["no_topic"] += 1
            if not db().val("SELECT 1 FROM marks WHERE lesson_id=? AND value<>? LIMIT 1", (l["id"], G.ABSENT)):
                p["no_marks"] += 1
            p["abs"] += db().val("SELECT COUNT(*) FROM marks WHERE lesson_id=? AND value=?", (l["id"], G.ABSENT)) or 0
        last = db().val("SELECT MAX(date) FROM lessons WHERE assignment_id=?", (a["id"],)) or ""
        p["last"] = max(p["last"], last)
    for sid, p in per.items():
        st = db().one("SELECT * FROM staff WHERE id=?", (sid,))
        if not st:
            continue
        issues = []
        if not p["lessons"]:
            issues.append("нет уроков за неделю")
        if p["no_topic"]:
            issues.append("без темы: %d" % p["no_topic"])
        if p["lessons"] and p["no_marks"] == p["lessons"]:
            issues.append("нет отметок")
        raw.append({"staff_id": sid, "name": R.staff_short(st), "issues": issues})
        rows.append([R.staff_short(st), p["asg"], p["lessons"], p["no_topic"] or "", p["no_marks"] or "", p["abs"] or "",
                     R._ru_date(p["last"]) if p["last"] else "—", "; ".join(issues) or "в порядке"])
    order = sorted(range(len(rows)), key=lambda i: (not raw[i]["issues"], rows[i][0]))
    rows = [rows[i] for i in order]
    raw = [raw[i] for i in order]
    rep = {"name": "Сводка по учителям", "title": "Заполнение журнала по учителям за неделю",
           "subtitle": "%s\nПериод: %s — %s" % (R.school_name(db()), R._ru_date(f), R._ru_date(t)),
           "headers": ["Учитель", "Нагрузок", "Уроков в журнале", "Без темы", "Уроков без отметок", "Отмечено пропусков", "Последний урок", "Замечания"],
           "widths": [24, 9, 10, 9, 10, 10, 12, 36], "rows": rows}
    if req.arg("format") == "xlsx":
        return table_response(req, rep)
    rep["teachers"] = raw
    return rep


# ================================================================== комментарии к отметкам
DEFAULT_TEMPLATES = ["без тетради", "не готов(а) к уроку", "не выполнил(а) домашнее задание", "работа выполнена не полностью",
                     "отсутствовал(а) на части урока"]


def _tpl_common():
    v = db().get_setting("comment_templates")
    return v if isinstance(v, list) else list(DEFAULT_TEMPLATES)


@router.route("GET", "/api/comment_templates")
def api_tpl(req):
    mine = db().get_setting("comment_templates_u%d" % req.user["id"]) or []
    return {"common": _tpl_common(), "mine": mine, "can_edit_common": auth.can_admin(req.user)}


def _clean_list(v):
    need(isinstance(v, list), "Неверный список", 400)
    out = []
    for x in v:
        x = re.sub(r"\s+", " ", str(x or "")).strip()[:120]
        if x and x not in out:
            out.append(x)
    return out[:60]


@router.route("PUT", "/api/comment_templates")
def api_tpl_put(req):
    d = req.json()
    if "common" in d:
        need_admin(req)
        db().set_setting("comment_templates", _clean_list(d["common"]))
    if "mine" in d:
        db().set_setting("comment_templates_u%d" % req.user["id"], _clean_list(d["mine"]))
    return {"ok": True}


@router.route("PUT", "/api/marks/comment")
def api_mark_comment(req):
    """Комментарий к отметке. Видят только автор отметки и администратор; не печатается и не выгружается."""
    d = req.json()
    lid, sid = int(d.get("lesson_id") or 0), int(d.get("student_id") or 0)
    m = db().one("SELECT * FROM marks WHERE lesson_id=? AND student_id=?", (lid, sid))
    need(m, "Сначала поставьте отметку", 400)
    l = db().one("SELECT * FROM lessons WHERE id=?", (lid,))
    from .api import can_edit_on
    need(can_edit_on(req.user, l["assignment_id"], l["date"]))
    need(m["updated_by"] == req.user["id"] or auth.can_admin(req.user), "Комментарий может оставить только автор отметки")
    text = re.sub(r"\s+", " ", str(d.get("comment") or "")).strip()[:300]
    db().ex("UPDATE marks SET comment=? WHERE lesson_id=? AND student_id=?", (text, lid, sid))
    if (m["comment"] or "") != text:
        db().audit(req.user, req.ip, "mark_comment_del" if not text else "mark_comment", {"lesson": lid, "student": sid})
    return {"ok": True, "comment": text}


def journal_extras(u, a, lessons, studs):
    """Комментарии к отметкам (своим; администратору — всем) и учащиеся с заметками — для журнала."""
    out = {"comments": {}, "noted": []}
    lids = [l["id"] for l in lessons]
    if lids:
        sql = "SELECT lesson_id, student_id, comment FROM marks WHERE lesson_id IN (%s) AND COALESCE(comment,'')<>''" % ",".join("?" * len(lids))
        args = list(lids)
        if not auth.can_admin(u):
            sql += " AND updated_by=?"
            args.append(u["id"])
        for m in db().q(sql, args):
            out["comments"]["%d_%d" % (m["lesson_id"], m["student_id"])] = m["comment"]
    ids = [s["id"] for s in studs]
    if ids:
        for sid in set(r["student_id"] for r in db().q("SELECT student_id FROM student_notes WHERE student_id IN (%s)" % ",".join("?" * len(ids)), ids)):
            if _notes_visible(u, sid):
                out["noted"].append(sid)
    return out


# ================================================================== заметки об ученике
def _can_shared(u, s):
    """Общие заметки видят учителя, которые сейчас ведут у класса учащегося, и классный руководитель."""
    if auth.can_admin(u):
        return True
    if s.get("left") or not s.get("class_id"):
        return False
    if s["class_id"] in auth.own_class_ids(db(), u):
        return True
    sids = auth.staff_ids(db(), u)
    if not sids:
        return False
    return bool(db().val("SELECT 1 FROM assignments WHERE class_id=? AND teacher_id IN (%s) LIMIT 1" % ",".join("?" * len(sids)),
                         [s["class_id"]] + list(sids)))


def _notes_visible(u, sid):
    s = _student_info(sid)
    if not s:
        return False
    if db().val("SELECT 1 FROM student_notes WHERE student_id=? AND author_id=? LIMIT 1", (sid, u["id"])):
        return not s.get("left") or auth.can_admin(u)
    return _can_shared(u, s) and bool(db().val("SELECT 1 FROM student_notes WHERE student_id=? AND shared=1 LIMIT 1", (sid,)))


def _student_info(sid):
    s = db().one("SELECT id, status FROM students WHERE id=?", (sid,))
    if not s:
        return None
    s = dict(s)
    y = current_year()
    s["class_id"] = db().val("SELECT cs.class_id FROM class_students cs JOIN classes c ON c.id=cs.class_id WHERE cs.student_id=? AND c.year_id=? "
                             "AND (cs.date_out IS NULL OR cs.date_out='') ORDER BY cs.rowid DESC LIMIT 1", (sid, y["id"] if y else 0))
    s["left"] = s.get("status") != "active" or not s["class_id"]
    return s


def _can_edit_shared(u, s):
    return auth.can_admin(u) or auth.can_manage(u) or (s.get("class_id") in auth.own_class_ids(db(), u))


@router.route("GET", "/api/students/:sid/notes")
def api_notes(req, sid):
    s = _student_info(int(sid))
    need(s, "Учащийся не найден", 404)
    u = req.user
    if s["left"] and not auth.can_admin(u):
        return {"items": [], "can_shared": False, "left": True}
    shared_ok = _can_shared(u, s)
    rows = db().q("SELECT n.*, us.full_name, us.login FROM student_notes n LEFT JOIN users us ON us.id=n.author_id WHERE n.student_id=? "
                  "ORDER BY n.updated_at DESC", (s["id"],))
    items = []
    for r in rows:
        mine = r["author_id"] == u["id"]
        if not (mine or (r["shared"] and shared_ok) or auth.can_admin(u)):
            continue
        items.append({"id": r["id"], "text": r["text"], "shared": bool(r["shared"]), "author": r["full_name"] or r["login"] or "",
                      "mine": mine, "created_at": r["created_at"], "updated_at": r["updated_at"],
                      "can_edit": mine or (r["shared"] and _can_edit_shared(u, s)) or auth.can_admin(u)})
    return {"items": items, "can_shared": shared_ok, "left": s["left"]}


@router.route("POST", "/api/students/:sid/notes")
def api_note_add(req, sid):
    s = _student_info(int(sid))
    need(s, "Учащийся не найден", 404)
    need(not s["left"] or auth.can_admin(req.user), "Учащийся выбыл")
    need(auth.can_view_class(db(), req.user, s["class_id"]) or _can_shared(req.user, s))
    d = req.json()
    text = str(d.get("text") or "").strip()[:4000]
    need(text, "Напишите текст заметки", 400)
    shared = 1 if d.get("shared") else 0
    nid = db().ex("INSERT INTO student_notes(student_id,author_id,shared,text,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                  (s["id"], req.user["id"], shared, text, now(), now()))
    return {"id": nid}


def _note(nid, req):
    n = db().one("SELECT * FROM student_notes WHERE id=?", (int(nid),))
    need(n, "Заметка не найдена", 404)
    s = _student_info(n["student_id"])
    need(n["author_id"] == req.user["id"] or auth.can_admin(req.user) or (n["shared"] and _can_edit_shared(req.user, s)),
         "Изменять заметку может её автор (общую — также администрация и классный руководитель)")
    return n


@router.route("PUT", "/api/notes/:nid")
def api_note_put(req, nid):
    n = _note(nid, req)
    d = req.json()
    text = str(d.get("text") if d.get("text") is not None else n["text"]).strip()[:4000]
    need(text, "Напишите текст заметки", 400)
    shared = n["shared"] if "shared" not in d or n["author_id"] != req.user["id"] else (1 if d.get("shared") else 0)
    db().ex("UPDATE student_notes SET text=?, shared=?, updated_at=? WHERE id=?", (text, shared, now(), n["id"]))
    db().audit(req.user, req.ip, "note_edit", {"note": n["id"], "student": n["student_id"]})
    return {"ok": True}


@router.route("DELETE", "/api/notes/:nid")
def api_note_del(req, nid):
    n = _note(nid, req)
    db().ex("DELETE FROM student_notes WHERE id=?", (n["id"],))
    db().audit(req.user, req.ip, "note_delete", {"note": n["id"], "student": n["student_id"]})
    return {"ok": True}


# ================================================================== чек-лист закрытия периода
MANUAL_DEFAULT = [("printed", "Ведомости распечатаны и подписаны"), ("sent", "Данные переданы в отдел образования")]


def _close_items():
    v = db().get_setting("close_items")
    return v if isinstance(v, list) else []


@router.route("GET", "/api/close")
def api_close(req):
    """Проверки перед закрытием четверти (полугодия) или года. Учитель — по своим нагрузкам, классный руководитель — по своему классу."""
    u = req.user
    y = year_arg(req)
    kind = req.arg("kind") or R.current_kind(db(), y)
    need(kind in ("q1", "q2", "q3", "q4", "h1", "h2", "year"), "Неверный период", 400)
    from .api import _scoped_assignments
    asg = [a for a in _scoped_assignments(req, y) if a["category"] == "subject"]
    if not auth.can_view_all(u) and req.arg("scope") != "class":
        mine = auth.teacher_assignment_ids(db(), u)
        own = auth.own_class_ids(db(), u)
        asg = [a for a in asg if a["id"] in mine or a["class_id"] in own]
    p = db().one("SELECT * FROM periods WHERE year_id=? AND kind=?", (y, kind)) if kind != "year" else None
    yr = db().one("SELECT * FROM years WHERE id=?", (y,))
    d1 = (p or {}).get("start_date") or yr.get("start_date") or ""
    d2 = (p or {}).get("end_date") or yr.get("end_date") or _iso(_today())
    items = []

    def item(iid, title, ok, details, link, auto=True):
        items.append({"id": iid, "title": title, "ok": bool(ok), "details": details[:30], "more": max(0, len(details) - 30),
                      "link": link, "auto": auto})
    # отметки за период
    miss = []
    for a in asg:
        a2 = get_assignment(a["id"])
        if a2["eval_type"] == "none":
            continue
        n = _missing_finals(a, kind)
        if n:
            miss.append("%s, %s — нет у %d уч." % (R.class_name(a), a["subject"], n))
    item("finals", "Отметки за %s выставлены по всем нагрузкам" % ("год" if kind == "year" else "период"), not miss, miss, "#/finals")
    no_topic, abs_reason = [], []
    for a in asg:
        n = db().val("SELECT COUNT(*) FROM lessons WHERE assignment_id=? AND date>=? AND date<=? AND TRIM(COALESCE(topic,''))=''", (a["id"], d1, d2)) or 0
        if n:
            no_topic.append("%s, %s — %d ур." % (R.class_name(a), a["subject"], n))
    item("topics", "У проведённых уроков есть тема", not no_topic, no_topic, "#/monitor")
    rep = R.ktp_progress(db(), y, asg, min(d2, _iso(_today())))
    lag = [("%s, %s — %s ч" % (r[0], r[1], r[7])) for r in rep["rows"] if r[0] != "ИТОГО" and r[7] not in ("", None)]
    item("ktp", "Темы КТП пройдены", not lag, lag, "#/ktp")
    cls = sorted(set(a["class_id"] for a in asg))
    for cid in cls:
        n = db().val("SELECT COUNT(*) FROM marks m JOIN lessons l ON l.id=m.lesson_id JOIN assignments a ON a.id=l.assignment_id "
                     "WHERE a.class_id=? AND m.value=? AND l.date>=? AND l.date<=? AND COALESCE(m.reason,'')='' AND NOT EXISTS("
                     "SELECT 1 FROM absence_days d WHERE d.student_id=m.student_id AND d.date=l.date AND COALESCE(d.reason,'')<>'')",
                     (cid, G.ABSENT, d1, d2)) or 0
        if n:
            abs_reason.append("%s — %d пропуск(ов) без причины" % (_class_name(cid), n))
    item("absences", "У пропусков указана причина", not abs_reason, abs_reason, "#/classroom")
    if kind == "year":
        miss2 = []
        for a in asg:
            if get_assignment(a["id"])["eval_type"] == "none":
                continue
            n = _missing_finals(a, "year")
            if n:
                miss2.append("%s, %s — нет годовой у %d уч." % (R.class_name(a), a["subject"], n))
        item("year", "Годовые, экзаменационные и итоговые отметки выставлены", not miss2, miss2, "#/finals")
        nb = []
        for cid in cls:
            studs = R.class_students(db(), cid)
            have = db().val("SELECT COUNT(*) FROM behavior WHERE class_id=? AND kind='year'", (cid,)) if _has_table("behavior") else len(studs)
            if (have or 0) < len(studs):
                nb.append("%s — заполнено %d из %d" % (_class_name(cid), have or 0, len(studs)))
        item("behavior", "Заполнены «Поведение и итоги года»", not nb, nb, "#/behavior")
    if auth.can_manage(u):
        last = 0
        d = APP["app"].backup_dir
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.endswith(".db"):
                    last = max(last, os.stat(os.path.join(d, f)).st_mtime)
        changed = db().val("SELECT MAX(ts) FROM audit WHERE action IN ('marks_saved','finals_saved')") or ""
        ok = bool(last) and (not changed or time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last)) >= changed)
        item("backup", "Сделана резервная копия после последних изменений", ok,
             [] if ok else ["последняя копия: " + (time.strftime("%d.%m.%Y %H:%M", time.localtime(last)) if last else "нет")], "#/admin?tab=backup")
    done = (db().get_setting("close_manual") or {}).get("%d:%s" % (y, kind)) or {}
    for iid, title in MANUAL_DEFAULT + [(x["id"], x["title"]) for x in _close_items()]:
        st = done.get(iid)
        items.append({"id": iid, "title": title, "ok": bool(st), "details": [("отметил(а): %s, %s" % (st["by"], st["at"]))] if st else [],
                      "more": 0, "link": "", "auto": False, "custom": iid not in dict(MANUAL_DEFAULT)})
    return {"kind": kind, "items": items, "can_manual": auth.can_manage(u), "can_items": auth.can_manage(u),
            "from": d1, "to": d2, "done": sum(1 for i in items if i["ok"]), "total": len(items)}


def _has_table(name):
    return bool(db().val("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)))


@router.route("PUT", "/api/close/manual")
def api_close_manual(req):
    need_manage(req)
    d = req.json()
    y = year_arg(req) if not d.get("year_id") else int(d["year_id"])
    kind = str(d.get("kind") or "")
    iid = str(d.get("id") or "")
    need(kind and iid, "Неверный запрос", 400)
    allv = db().get_setting("close_manual") or {}
    key = "%d:%s" % (y, kind)
    cur = allv.get(key) or {}
    if d.get("done"):
        cur[iid] = {"by": req.user.get("full_name") or req.user["login"], "at": time.strftime("%d.%m.%Y %H:%M")}
    else:
        cur.pop(iid, None)
    allv[key] = cur
    db().set_setting("close_manual", allv)
    db().audit(req.user, req.ip, "close_manual", {"period": key, "item": iid, "done": bool(d.get("done"))})
    return {"ok": True}


@router.route("PUT", "/api/close/items")
def api_close_items(req):
    """Свои ручные пункты чек-листа (администратор, директор/завуч)."""
    need_manage(req)
    items = req.json().get("items") or []
    need(isinstance(items, list), "Неверный список", 400)
    out = []
    for i, x in enumerate(items):
        title = re.sub(r"\s+", " ", str((x or {}).get("title") or "")).strip()[:200]
        if title:
            out.append({"id": (x or {}).get("id") or "c%d" % int(time.time() * 1000 + i), "title": title})
    db().set_setting("close_items", out[:30])
    return {"ok": True}


# ================================================================== «Что нового» (только администратор)
CHANGES = [
    ("2.1.0", [
        "Справочники ставятся сами: переключатель «Устанавливать автоматически» (включён по умолчанию), проверка при запуске и раз в сутки.",
        "Автоматически ставится только выпуск с подписью автора; в журнале действий остаётся запись. Выпуск без подписи ждёт кнопки «Принять».",
        "Свои пункты учреждения не объединяются сами: программа показывает список совпадений.",
        "Адреса страницы программ, каталога тестов и формы техподдержки хранятся в справочнике (только https и syp.by).",
        "Предметы: название подсказывается из справочника предметов, свой текст допустим (помечается «нет в справочнике»); имеющиеся предметы привязаны к справочнику по названию.",
        "Подсказки из справочников: социальный статус, нарушения развития, группа инвалидности, тип класса, профиль, уровень изучения, ступень образования, виды оборудования.",
    ]),
    ("2.0.0", [
        "Меню по группам, свои выпадающие списки, календарь и переключатели; быстрый поиск Ctrl+K с избранным и недавними.",
        "Страна (Беларусь или Россия), мастер первого запуска и справочники со своими пунктами учреждения.",
        "Белорусский язык интерфейса и справки, краткий тур, упрощённое меню учителя, размер шрифта и плотность таблиц.",
        "Окно сервера, запущенного без автозапуска, при сворачивании уходит с панели задач в значок у часов.",
        "Колледж и ВУЗ: термины, семестры, сессия с ведомостями и пересдачами, зачётная книжка, факультеты и кафедры.",
        "Центр уведомлений с порогами, комментарии к отметкам с шаблонами, заметки об ученике.",
        "Чек-лист закрытия периода, сводка мониторинга по учителям с напоминаниями, журнал входов, проверка готовности.",
        "Журнал на планшете: крупные ячейки и ввод отметки касанием.",
        "План кабинета может менять учитель своего кабинета, печать рассадки, сетевые имена ПК для сверки в SchoolTest.",
        "Обмен с SchoolLibrary и РИОС.",
        "Обновления проверяются по контрольной сумме и подписи автора.",
    ]),
]


@router.route("GET", "/api/whatsnew")
def api_whatsnew(req):
    seen = db().get_setting("whatsnew_seen") or ""
    return {"version": APP_VERSION, "changes": [{"version": v, "items": it} for v, it in CHANGES],
            "show": auth.can_admin(req.user) and seen != APP_VERSION}


@router.route("POST", "/api/whatsnew/seen")
def api_whatsnew_seen(req):
    need_admin(req)
    db().set_setting("whatsnew_seen", APP_VERSION)
    return {"ok": True}


# ================================================================== журнал входов и подозрительных действий
MASS = 40      # отметок за одно сохранение — «массовое изменение»
DELETES = ("student_delete", "user_delete", "class_delete", "lesson_delete", "assignment_delete", "backup_restore", "staff_delete",
           "subject_delete", "year_delete")


@router.route("GET", "/api/logins")
def api_logins(req):
    need_admin(req)
    f = req.arg("from") or _iso(_today() - DT.timedelta(days=30))
    t = req.arg("to") or _iso(_today())
    kind = req.arg("kind") or "all"
    who = (req.arg("login") or "").strip().lower()
    rows = db().q("SELECT * FROM audit WHERE ts>=? AND ts<=? ORDER BY id", (f + " 00:00:00", t + " 23:59:59"))
    known = {}
    for r in db().q("SELECT login, ip, MIN(ts) AS first FROM audit WHERE action='login' GROUP BY login, ip"):
        known.setdefault(r["login"], {})[r["ip"]] = r["first"]
    fails = {}
    out = []
    for r in rows:
        a = r["action"]
        k, note = None, ""
        if a == "login_failed":
            k = "fail"
            fails[(r["login"], r["ip"])] = fails.get((r["login"], r["ip"]), 0) + 1
            n = fails[(r["login"], r["ip"])]
            note = "неверный пароль" + (" (попытка %d подряд)" % n if n > 1 else "")
        elif a == "login":
            fails.pop((r["login"], r["ip"]), None)
            first = (known.get(r["login"]) or {}).get(r["ip"])
            other = len(known.get(r["login"]) or {}) > 1
            if first == r["ts"] and other:
                k, note = "newip", "первый вход с этого компьютера"
            else:
                k, note = "login", "вход"
        elif a == "marks_saved":
            try:
                n = len(json.loads(r["details"] or "[]"))
            except ValueError:
                n = 0
            if n >= MASS:
                k, note = "mass", "массовое изменение отметок (%d+)" % n
        elif a in DELETES or a.endswith("_delete"):
            k, note = "delete", "удаление: " + a
        elif a in ("user_password_reset", "admin_reset", "password_reset"):
            k, note = "password", "сброс пароля"
        if not k:
            continue
        if kind != "all" and kind != k and not (kind == "suspicious" and k in ("fail", "newip", "mass", "delete")):
            continue
        if who and who not in (r["login"] or "").lower():
            continue
        out.append({"ts": r["ts"], "login": r["login"] or "", "ip": r["ip"] or "", "kind": k, "note": note})
    out.reverse()
    sus = sum(1 for x in out if x["kind"] in ("fail", "newip", "mass", "delete"))
    if req.arg("format") == "xlsx":
        KN = {"fail": "Неверный пароль", "newip": "Новый компьютер", "login": "Вход", "mass": "Массовое изменение", "delete": "Удаление", "password": "Пароль"}
        return table_response(req, {"name": "Журнал входов", "title": "Журнал входов и подозрительных действий",
                                    "subtitle": "%s — %s" % (R._ru_date(f), R._ru_date(t)), "headers": ["Время", "Логин", "Компьютер (IP)", "Событие", "Подробности"],
                                    "widths": [18, 16, 16, 20, 40], "rows": [[x["ts"], x["login"], x["ip"], KN.get(x["kind"], x["kind"]), x["note"]] for x in out]})
    return {"items": out[:2000], "suspicious": sus, "from": f, "to": t}


# ================================================================== проверка готовности
def _lan_ips():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            ip = info[4][0]
            if ":" not in ip and not ip.startswith("127."):
                ips.add(ip)
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        if not ip.startswith("127."):
            ips.add(ip)
    except OSError:
        pass
    return sorted(ips)


@router.route("GET", "/api/readiness")
def api_readiness(req):
    """«Всё ли работает»: адрес для других ПК, порт, сертификат, связь с SchoolTest, резервные копии, учебный год."""
    need_admin(req)
    app = APP["app"]
    checks = []

    def chk(title, state, text, fix=""):
        checks.append({"title": title, "state": state, "text": text, "fix": fix})
    from . import v15
    port = getattr(app, "port", 8080)
    https = v15.https_enabled()
    ips = [ip for ip in (v15.local_addresses() or []) if not ip.startswith("127.")] or _lan_ips()
    if ips:
        chk("Адрес для компьютеров учителей и учащихся", "ok", ", ".join("http%s://%s:%s" % ("s" if https else "", ip, port) for ip in ips),
            "Откройте этот адрес на другом компьютере школы. Если страница не открывается — разрешите программу в брандмауэре Windows (частные сети).")
    else:
        chk("Адрес для компьютеров учителей и учащихся", "warn", "Компьютер не подключён к локальной сети: программа доступна только на нём самом.",
            "Подключите компьютер к сети школы (кабель или Wi-Fi) и обновите проверку.")
    host = req.headers.get("Host", "") if hasattr(req, "headers") else ""
    if host.startswith("127.") or host.startswith("localhost"):
        chk("Проверка с другого компьютера", "info", "Сейчас программа открыта на самом сервере.",
            "Чтобы проверить доступ по сети, откройте «Проверку готовности» с компьютера учителя по адресу выше.")
    else:
        chk("Проверка с другого компьютера", "ok", "Эта страница открыта по сети: %s" % host)
    try:
        cs = v15.cert_store().status()
    except Exception:  # noqa
        cs = {}
    srv = cs.get("server")
    if srv and https:
        bad = srv.get("expired") or not srv.get("covers_host")
        chk("Сертификат HTTPS", "bad" if bad else "ok", ("действует до " + str(srv.get("not_after"))) +
            ("" if srv.get("covers_host") else "; в сертификате нет имени этого компьютера"),
            "Выпустите сертификат заново: «Администрирование → HTTPS и адрес»." if bad else "")
    else:
        chk("Сертификат HTTPS", "info", "HTTPS не включён — работа идёт по HTTP.",
            "HTTPS нужен, чтобы открывать программу на телефонах как приложение. Настройка: «Администрирование → HTTPS и адрес».")
    st = db().get_setting("schooltest") or {}
    if st.get("enabled"):
        last = db().val("SELECT MAX(ts) FROM audit WHERE action='schooltest_marks'")
        chk("Связь с SchoolTest", "ok", "включена" + ("; последние отметки из SchoolTest: " + last if last else "; отметок из SchoolTest ещё не было"),
            "В SchoolTest: «Администрирование → Связь с SchoolGrade» — адрес этого сервера и ключ.")
    else:
        chk("Связь с SchoolTest", "info", "выключена — классы и отметки передаются файлами.",
            "Включить: «Администрирование → Связь с SchoolTest».")
    d = app.backup_dir
    last = 0
    if os.path.isdir(d):
        for f in os.listdir(d):
            if f.endswith(".db"):
                last = max(last, os.stat(os.path.join(d, f)).st_mtime)
    if last and time.time() - last < 8 * 86400:
        chk("Резервные копии", "ok", "последняя: " + time.strftime("%d.%m.%Y %H:%M", time.localtime(last)))
    else:
        chk("Резервные копии", "warn" if last else "bad", "последняя: " + (time.strftime("%d.%m.%Y", time.localtime(last)) if last else "нет ни одной"),
            "Сделайте копию («Администрирование → Резервные копии») и храните её на другом носителе.")
    y = current_year()
    if not y:
        chk("Учебный год", "bad", "не создан", "Создайте учебный год: «Учреждение → Учебный год».")
    else:
        kinds = [k for k, _ in G.period_kinds(y.get("scheme") or "quarters")]
        nodates = [p["kind"] for p in db().q("SELECT * FROM periods WHERE year_id=?", (y["id"],)) if p["kind"] in kinds and (not p["start_date"] or not p["end_date"])]
        chk("Учебный год", "warn" if nodates else "ok", y["name"] + (": у периодов не заданы даты" if nodates else ""),
            "Задайте даты четвертей (полугодий) в «Учебный год»." if nodates else "")
    must = db().val("SELECT COUNT(*) FROM users WHERE active=1 AND must_change=1") or 0
    chk("Пользователи", "info" if must else "ok", ("не сменили временный пароль: %d" % must) if must else "все сменили временные пароли")
    try:
        import shutil
        free = shutil.disk_usage(app.data_dir).free / (1024.0 ** 3)
        chk("Свободное место на диске", "ok" if free > 1 else "warn", "%.1f ГБ" % free, "" if free > 1 else "Освободите место на диске с данными программы.")
    except Exception:  # noqa
        pass
    return {"checks": checks, "version": APP_VERSION, "ips": ips, "port": port}
