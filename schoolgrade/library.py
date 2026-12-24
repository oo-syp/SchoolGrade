# -*- coding: utf-8 -*-
"""SchoolGrade 2.0, этап 8: обмен с программой для библиотеки SchoolLibrary (формат версии 1).

Соединение открывает SchoolLibrary, SchoolGrade только отвечает (ключ отдельный от SchoolTest, заголовок
X-SchoolGrade-Key):
  GET  /api/ext/library/ping     — проверка связи
  GET  /api/ext/library/people   — специалисты, классы, учащиеся (с выбывшими и переводами), предметы, нагрузка
  POST /api/ext/library/loans    — выданные учебники и задолженности (полный снимок, заменяет прежний)
Без сети — те же документы файлами: .sgpeople.json (SG → SL) и .slloans.json (SL → SG).

В интерфейсе: классный руководитель видит свои классы, «Учительская» и руководство — любой класс.
Изменить сведения о выдаче в SchoolGrade нельзя: их источник — SchoolLibrary.
Не передаются: адрес, телефон, личный номер, здоровье, семья, льготы, причина выбытия, отметки.
"""
import base64
import datetime as DT
import hmac
import json
import secrets
import time
import uuid

from . import APP_VERSION, auth, reports as R
from .api import router, db, need, need_admin, current_year, now, ApiError, FileResponse

API = 1
STATES = {"issued": "выдан", "missing": "не выдан", "own": "свой", "lost": "утерян, не возмещён"}


def install_uid():
    """Постоянный номер этой установки SchoolGrade (source_id). Создаётся один раз."""
    v = db().get_setting("install_uid", "")
    if not v:
        v = str(uuid.uuid4())
        db().set_setting("install_uid", v)
    return v


def _settings():
    return db().get_setting("schoollibrary", {}) or {}


def _need_key(req):
    st = _settings()
    key = req.headers.get("X-SchoolGrade-Key") or ""
    if not st.get("enabled") or not st.get("key") or not hmac.compare_digest(key, st["key"]):
        db().audit(None, req.ip, "library_denied", "")
        raise ApiError(403, "Неверный ключ доступа SchoolLibrary или связь выключена")


def _year_start(y):
    if y.get("start_date"):
        return y["start_date"]
    try:
        return "%s-09-01" % int(str(y.get("name") or "")[:4])
    except ValueError:
        return time.strftime("%Y-09-01")


def _shift_years(d, n):
    try:
        x = DT.date.fromisoformat(d)
        return x.replace(year=x.year - n).isoformat()
    except ValueError:
        return d


# ------------------------------------------------------------------ списки SG → SL
def people_payload(left_years=2):
    y = current_year()
    need(y, "Не создан учебный год", 400)
    left_years = max(1, min(int(left_years or 2), 20))
    cutoff = _shift_years(_year_start(y), left_years - 1)
    staff = [{"id": s["id"], "last_name": s["last_name"], "first_name": s["first_name"] or "",
              "middle_name": s.get("middle_name") or "", "position": s.get("position") or "", "active": bool(s["active"])}
             for s in db().q("SELECT id,last_name,first_name,middle_name,position,active FROM staff ORDER BY last_name, first_name")]
    classes = []
    cls_ids = []
    for c in db().q("SELECT * FROM classes WHERE year_id=? ORDER BY grade, letter", (y["id"],)):
        cls_ids.append(c["id"])
        classes.append({"id": c["id"], "year_id": c["year_id"], "grade": c["grade"], "letter": c["letter"] or "",
                        "name": R.class_name(c), "teacher_id": c["teacher_id"]})
    # место каждого учащегося в классах текущего года
    rows = {}
    if cls_ids:
        ph = ",".join("?" * len(cls_ids))
        for r in db().q("SELECT student_id, class_id, date_in, date_out FROM class_students WHERE class_id IN (%s)" % ph, tuple(cls_ids)):
            rows.setdefault(r["student_id"], []).append(r)
    students = []
    for s in db().q("SELECT id,last_name,first_name,middle_name,birth_date,status,left_date FROM students ORDER BY last_name, first_name"):
        mine = rows.get(s["id"], [])
        cur = [r for r in mine if not r["date_out"]]
        active = s["status"] == "active" and bool(cur)
        if not active:
            ld = s.get("left_date") or ""
            if not mine and not (ld and ld >= cutoff):
                continue
            if ld and ld < cutoff:
                continue
        item = {"id": s["id"], "last_name": s["last_name"], "first_name": s["first_name"] or "",
                "middle_name": s.get("middle_name") or "", "birth_date": s.get("birth_date") or "",
                "class_id": cur[0]["class_id"] if active else None,
                "status": "active" if active else "left", "left_date": "" if active else (s.get("left_date") or "")}
        if active:
            prev = sorted([r for r in mine if r["date_out"] and r["class_id"] != cur[0]["class_id"]], key=lambda r: r["date_out"])
            if prev:
                item["moved"] = {"from_class_id": prev[-1]["class_id"], "date": cur[0]["date_in"] or prev[-1]["date_out"]}
        students.append(item)
    subjects = [{"id": r["id"], "name": r["name"]} for r in db().q("SELECT id,name FROM subjects WHERE active=1 ORDER BY sort, name")]
    load = []
    if cls_ids:
        ph = ",".join("?" * len(cls_ids))
        load = [{"class_id": r["class_id"], "subject_id": r["subject_id"], "teacher_id": r["teacher_id"], "group": r["group_name"] or ""}
                for r in db().q("SELECT class_id,subject_id,teacher_id,group_name FROM assignments WHERE class_id IN (%s) ORDER BY class_id" % ph,
                                tuple(cls_ids))]
    return {"format": "schoolgrade-library-people", "version": 1, "app": "SchoolGrade " + APP_VERSION,
            "source_id": install_uid(), "school": R.school_name(db()), "year": y.get("name") or "", "year_id": y["id"],
            "left_years": left_years, "exported": time.strftime("%Y-%m-%d %H:%M"),
            "staff": staff, "classes": classes, "students": students, "subjects": subjects, "load": load}


# ------------------------------------------------------------------ сведения SL → SG
def _clean_book(b, keys):
    out = {}
    for k in keys:
        v = b.get(k)
        if k == "subject_id":
            out[k] = int(v) if isinstance(v, int) or (isinstance(v, str) and v.isdigit()) else None
        else:
            out[k] = str(v if v is not None else "")[:300]
    return out


def save_loans(doc, user=None, ip=None, via="network"):
    need(isinstance(doc, dict) and doc.get("format") == "schoollibrary-loans", "Это не файл сведений SchoolLibrary", 400)
    if doc.get("source_id") and doc["source_id"] != install_uid():
        db().audit(user, ip, "library_loans_foreign", {"source_id": str(doc.get("source_id"))[:60]})
        raise ApiError(409, "Сведения подготовлены для другой установки SchoolGrade (другой source_id). Данные не изменены.")
    studs = doc.get("students")
    need(isinstance(studs, list), "Нет списка учащихся", 400)
    known = set(r["id"] for r in db().q("SELECT id FROM students"))
    rows, unknown = [], []
    for s in studs:
        try:
            sid = int(s.get("id"))
        except (TypeError, ValueError):
            continue
        if sid not in known:
            unknown.append(sid)
            continue
        tb = [_clean_book(b, ("title", "subject_id", "state", "issued", "due")) for b in (s.get("textbooks") or []) if isinstance(b, dict)]
        tb = [b for b in tb if b["state"] in STATES]
        od = [_clean_book(b, ("title", "due")) for b in (s.get("overdue") or []) if isinstance(b, dict)]
        rows.append((sid, json.dumps(tb, ensure_ascii=False), json.dumps(od, ensure_ascii=False)))
    received = time.strftime("%Y-%m-%d %H:%M")
    con = db()
    with con.tx():
        con.ex("DELETE FROM library_loans")
        for r in rows:
            con.ex("INSERT INTO library_loans(student_id, textbooks, overdue) VALUES(?,?,?)", r)
        con.set_setting("library_state", {"received": received, "app": str(doc.get("app") or "")[:60],
                                          "exported": str(doc.get("exported") or "")[:20], "via": via,
                                          "students": len(rows), "unknown": len(unknown)})
    db().audit(user, ip, "library_loans", {"saved": len(rows), "unknown": len(unknown), "via": via})
    return {"saved": len(rows), "unknown": unknown, "received": received}


# ------------------------------------------------------------------ сеть
@router.route("GET", "/api/ext/library/ping", public=True)
def ext_ping(req):
    _need_key(req)
    y = current_year() or {}
    return {"app": "SchoolGrade", "version": APP_VERSION, "api": API, "school": R.school_name(db()),
            "year": y.get("name") or "", "source_id": install_uid()}


@router.route("GET", "/api/ext/library/people", public=True)
def ext_people(req):
    _need_key(req)
    st = _settings()
    st["last_people"] = now()
    db().set_setting("schoollibrary", st)
    return people_payload(req.arg("left_years", cast=int) or 2)


@router.route("POST", "/api/ext/library/loans", public=True)
def ext_loans(req):
    _need_key(req)
    return save_loans(req.json(), None, req.ip, "network")


# ------------------------------------------------------------------ интерфейс SchoolGrade
@router.route("GET", "/api/library/settings")
def lib_settings(req):
    need_admin(req)
    st = _settings()
    if not st.get("key"):
        st["key"] = secrets.token_urlsafe(18)
        db().set_setting("schoollibrary", st)
    return {"enabled": bool(st.get("enabled")), "key": st["key"], "source_id": install_uid(),
            "last_people": st.get("last_people") or "", "state": db().get_setting("library_state", {}) or {}}


@router.route("PUT", "/api/library/settings")
def lib_settings_put(req):
    need_admin(req)
    st = _settings()
    d = req.json()
    if "enabled" in d:
        st["enabled"] = bool(d["enabled"])
    if d.get("new_key") or not st.get("key"):
        st["key"] = secrets.token_urlsafe(18)
    db().set_setting("schoollibrary", st)
    db().audit(req.user, req.ip, "library_settings", {"enabled": bool(st.get("enabled")), "new_key": bool(d.get("new_key"))})
    return lib_settings(req)


@router.route("GET", "/api/library/people_file")
def lib_people_file(req):
    need_admin(req)
    data = json.dumps(people_payload(req.arg("left_years", cast=int) or 2), ensure_ascii=False, indent=1).encode("utf-8")
    db().audit(req.user, req.ip, "library_people_file", "")
    return FileResponse(data, "Списки_SchoolGrade_%s.sgpeople.json" % time.strftime("%Y%m%d"), "application/json")


@router.route("POST", "/api/library/loans_file")
def lib_loans_file(req):
    need_admin(req)
    try:
        doc = json.loads(base64.b64decode(req.json().get("data") or "").decode("utf-8-sig"))
    except Exception:
        raise ApiError(400, "Это не файл сведений SchoolLibrary")
    return save_loans(doc, req.user, req.ip, "file")


def _allowed_classes(u):
    y = current_year()
    if not y:
        return []
    cls = db().q("SELECT * FROM classes WHERE year_id=? ORDER BY grade, letter", (y["id"],))
    if auth.can_view_all(u) or auth.can_manage(u):
        return cls
    own = auth.own_class_ids(db(), u)
    return [c for c in cls if c["id"] in own]


@router.route("GET", "/api/library/classes")
def lib_classes(req):
    cls = _allowed_classes(req.user)
    need(cls, "Сведения о библиотеке видят классный руководитель, «Учительская» и администрация")
    st = db().get_setting("library_state", {}) or {}
    return {"classes": [{"id": c["id"], "name": R.class_name(c)} for c in cls], "state": st}


@router.route("GET", "/api/library/class/:cid")
def lib_class(req, cid):
    cid = int(cid)
    need(any(c["id"] == cid for c in _allowed_classes(req.user)))
    loans = {r["student_id"]: r for r in db().q("SELECT * FROM library_loans")}
    subj = {r["id"]: r["name"] for r in db().q("SELECT id,name FROM subjects")}
    out = []
    for s in R.class_students(db(), cid):
        r = loans.get(s["id"])
        tb = json.loads(r["textbooks"]) if r else []
        od = json.loads(r["overdue"]) if r else []
        for b in tb:
            b["subject"] = subj.get(b.get("subject_id")) or ""
            b["state_name"] = STATES.get(b["state"], b["state"])
        out.append({"id": s["id"], "name": R.fio(s), "textbooks": tb, "overdue": od,
                    "issued": sum(1 for b in tb if b["state"] == "issued"),
                    "missing": sum(1 for b in tb if b["state"] == "missing"),
                    "lost": sum(1 for b in tb if b["state"] == "lost"), "has_data": bool(r)})
    return {"students": out, "state": db().get_setting("library_state", {}) or {}}


def student_debts(sid):
    """Долги учащегося перед библиотекой — для окна выбытия."""
    r = db().one("SELECT * FROM library_loans WHERE student_id=?", (int(sid),))
    if not r:
        return None
    tb = [b for b in json.loads(r["textbooks"]) if b.get("state") in ("issued", "lost")]
    od = json.loads(r["overdue"])
    return {"textbooks": tb, "overdue": od} if (tb or od) else None


@router.route("GET", "/api/library/student/:sid")
def lib_student(req, sid):
    sid = int(sid)
    cls = set(c["id"] for c in _allowed_classes(req.user))
    in_cls = db().val("SELECT COUNT(*) FROM class_students WHERE student_id=? AND class_id IN (%s)" % (",".join(str(i) for i in cls) or "0"), (sid,))
    need(in_cls or auth.can_admin(req.user))
    return {"debts": student_debts(sid), "state": db().get_setting("library_state", {}) or {}}
