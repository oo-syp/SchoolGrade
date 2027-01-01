# -*- coding: utf-8 -*-
"""REST API SchoolGrade."""
import base64
import csv
import io
import json
import os
import re
import struct
import time

from . import APP_NAME, APP_VERSION, APP_ORG, APP_AUTHOR, APP_CITY_YEAR
from . import auth, grading as G, reports as R, xlsx, crypto, plans, terms as TM
from .server import ApiError, FileResponse, Router

router = Router()
XLSX_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

STAFF_FIELDS = ["last_name", "first_name", "middle_name", "position", "education", "category", "degree", "title",
                "gender", "birth_date", "hire_date", "phone", "email", "pc_skill", "subjects_text", "note", "active", "chair_id"]
STUDENT_FIELDS = ["last_name", "first_name", "middle_name", "gender", "birth_date", "personal_no", "address", "phone",
                  "arrived_from", "study_form", "health_group", "pe_group", "language1", "foreign1", "foreign2",
                  "family_type", "parents", "parents_phone", "social", "hobbies", "note", "status", "left_date", "left_reason",
                  "dev_disorder", "disability_group"]

SCHOOL_FIELDS = [
    ("Общие данные", ["Наименование", "Полное наименование", "Номер", "Подчинённость (вышестоящий орган)",
                      "Организационно-правовая форма", "Тип", "Вид", "Язык обучения и воспитания", "Специализация",
                      "Попечительский совет", "УНП"]),
    ("Контакты", ["Почтовый адрес", "Директор", "Телефон директора", "Телефон приёмной", "Факс", "Электронная почта",
                  "Сайт", "Председатель профкома", "Председатель попечительского совета"]),
    ("Оснащённость", ["Библиотечный фонд", "Количество учебных пособий", "Музей", "Пункт коррекционно-педагогической помощи",
                      "Кабинетов информатики", "Рабочих мест в кабинетах информатики", "Всего компьютеров",
                      "Мультимедийных проекторов / интерактивных панелей", "Виды оборудования", "Доступ в Интернет (скорость)",
                      "Автобусов на балансе", "Автомобилей для учебных целей"]),
    ("Здания и сооружения", ["Зданий", "Учебных помещений", "Ученических мест", "Мастерских", "Общая площадь зданий, м²",
                             "Площадь спортивного зала, м²", "Столовая (мест)", "Учащихся, получающих горячее питание",
                             "Требуется капитальный ремонт", "Площадь территории, га", "Учебно-опытный участок, га",
                             "Спортивная площадка", "Стадион", "Бассейн", "Площадка по изучению ПДД", "Тир"]),
    ("Выпускники прошлого года", ["Окончили II ступень (свидетельство об общем базовом)", "Окончили III ступень (аттестат)",
                                   "С золотой медалью", "С серебряной медалью", "Поступили в учреждения ПТО",
                                   "Поступили в учреждения ССО", "Поступили в учреждения ВО"]),
]

# 2.0: паспорт учреждения в режиме России (ИНН, КПП, ОГРН, учредитель; выпускники по уровням)
SCHOOL_FIELDS_RU = []
for _g, _f in SCHOOL_FIELDS:
    if _g == "Общие данные":
        _f = [("Учредитель" if x == "Подчинённость (вышестоящий орган)" else x) for x in _f if x != "УНП"] + ["ИНН", "КПП", "ОГРН"]
    elif _g == "Выпускники прошлого года":
        _f = ["Окончили основное общее образование (аттестат)", "Окончили среднее общее образование (аттестат)",
              "Медаль «За особые успехи в учении» I степени", "Медаль «За особые успехи в учении» II степени",
              "Поступили в организации СПО", "Поступили в вузы"]
    SCHOOL_FIELDS_RU.append((_g, _f))
YEAR_RESULT_RU = ["переведён в следующий класс", "переведён условно", "оставлен на повторное обучение",
                  "получил аттестат об основном общем образовании", "получил аттестат об основном общем образовании с отличием",
                  "получил аттестат о среднем общем образовании", "получил аттестат с медалью «За особые успехи в учении» I степени",
                  "получил аттестат с медалью «За особые успехи в учении» II степени", "выбыл", "получил справку об обучении"]
YEAR_RESULT_PRO = ["переведён на следующий курс", "переведён условно", "оставлен на повторное обучение",
                   "получил диплом", "получил диплом с отличием", "отчислен", "академический отпуск", "выбыл"]


def school_fields():
    return SCHOOL_FIELDS_RU if country() == "RU" else SCHOOL_FIELDS


DICTS = {
    "education": ["высшее", "среднее специальное", "профессионально-техническое", "общее среднее", "обучается заочно"],
    "category": ["без категории", "вторая", "первая", "высшая", "учитель-методист"],
    "degree": ["нет", "кандидат наук", "доктор наук"],
    "position": ["директор", "заместитель директора по учебной работе", "заместитель директора по воспитательной работе",
                 "учитель", "педагог-психолог", "педагог социальный", "педагог-организатор", "библиотекарь",
                 "учитель-дефектолог", "воспитатель ГПД", "руководитель по военно-патриотическому воспитанию"],
    "arrived_from": ["из семьи", "из учреждения дошкольного образования", "из другого учреждения образования",
                     "из другого района/области", "из-за рубежа"],
    "study_form": ["в учреждении образования", "на дому", "семейное обучение", "экстернат", "специальная интегрированная группа/класс"],
    "health_group": ["I", "II", "III", "IV", "V"],
    "pe_group": ["основная", "подготовительная", "специальная медицинская", "ЛФК", "освобождён"],
    "family_type": ["полная", "неполная", "многодетная", "опекунская", "приёмная", "детский дом семейного типа"],
    "year_result": ["переведён в следующий класс", "переведён условно", "оставлен на повторное обучение",
                    "получил свидетельство об общем базовом образовании", "получил свидетельство с отличием",
                    "получил аттестат об общем среднем образовании", "получил аттестат с золотой медалью",
                    "получил аттестат с серебряной медалью", "выбыл", "получил справку об обучении"],
}


class App(object):
    """Контейнер состояния: БД, пути, роутер."""
    def __init__(self, db, data_dir, static_dir, verbose=False):
        self.db, self.data_dir, self.static_dir, self.verbose = db, data_dir, static_dir, verbose
        self.router = router
        self.backup_dir = os.path.join(data_dir, "backup")
        self.guard = feature_guard
        from . import v15
        self.public_get = v15.kiosk_get
        self.port = 8080
        self.server = None


APP = {"app": None}


def db():
    return APP["app"].db


# ================================================================ helpers
def need(cond, msg="Недостаточно прав", status=403):
    if not cond:
        raise ApiError(status, msg)


def need_manage(req):
    need(auth.can_manage(req.user))


def need_admin(req):
    need(auth.can_admin(req.user))


def pick(d, fields):
    out = {}
    for f in fields:
        if f in d:
            v = d[f]
            if isinstance(v, str):
                v = v.strip()
            out[f] = v
    return out


def insert(table, data):
    keys = list(data.keys())
    return db().ex("INSERT INTO {}({}) VALUES({})".format(table, ",".join(keys), ",".join("?" * len(keys))),
                   [data[k] for k in keys])


def update(table, id_, data):
    if not data:
        return
    keys = list(data.keys())
    db().ex("UPDATE {} SET {} WHERE id=?".format(table, ",".join(k + "=?" for k in keys)),
            [data[k] for k in keys] + [id_])


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def current_year():
    y = db().one("SELECT * FROM years WHERE is_current=1 LIMIT 1")
    if not y:
        y = db().one("SELECT * FROM years ORDER BY start_date DESC LIMIT 1")
    return y


def year_arg(req):
    y = req.arg("year_id", cast=int)
    if y:
        return y
    cy = current_year()
    if not cy:
        raise ApiError(400, "Не создан учебный год")
    return cy["id"]


def locked_kind(class_id, kind):
    """Закрыт ли период для редактирования (для итоговых: если закрыт год)."""
    y = R.year_of_class(db(), class_id)
    if not y:
        return False
    p = db().one("SELECT locked FROM periods WHERE year_id=? AND kind=?", (y["id"], kind))
    return bool(p and p["locked"])


def locked_date(class_id, date):
    y = R.year_of_class(db(), class_id)
    if not y:
        return False
    return db().val("SELECT 1 FROM periods WHERE year_id=? AND locked=1 AND start_date<=? AND end_date>=?",
                    (y["id"], date, date)) is not None


# Функции, которые администратор может отключить: ключ → (название, раздел).
# journal — особый режим «только ведомости».
FEATURE_LIST = [
    ("journal", "Электронный журнал (уроки, текущие отметки, пропуски)", "Работа"),
    ("sheet", "Ведомость класса", "Работа"),
    ("finals", "Отметки по предмету", "Работа"),
    ("behavior", "Поведение и итоги года", "Работа"),
    ("cards", "Табели для родителей", "Работа"),
    ("ktp", "Тематическое планирование (КТП)", "Работа"),
    ("schedule", "Расписание уроков", "Работа"),
    ("subs", "Замены учителей", "Работа"),
    ("pulse", "Активность (SchoolPulse): события на уроке", "Работа"),
    ("clubs", "Журнал факультативов и объединений по интересам", "Работа"),
    ("classroom", "Кабинет классного руководителя", "Работа"),
    ("control", "Контроль накопляемости", "Анализ"),
    ("risk", "Прогноз и группа риска", "Анализ"),
    ("monitor", "Мониторинг заполнения журнала", "Анализ"),
    ("analysis", "Сравнительный анализ", "Анализ"),
    ("reports", "Отчёты и аналитика", "Анализ"),
    ("department", "Передача данных в отдел образования", "Анализ"),
    ("startschool", "Импорт из «Старт ШКОЛА»", "Администрирование"),
    ("schooltest", "Связь с SchoolTest", "Администрирование"),
]
DEFAULT_FEATURES = dict((k, True) for k, _n, _g in FEATURE_LIST)

# Запросы, которые закрываются вместе с функцией (страницы закрывает интерфейс)
FEATURE_PATHS = [
    (re.compile(r"^/api/sheet/"), "sheet"),
    (re.compile(r"^/api/finals/\d+$"), "finals"),
    (re.compile(r"^/api/behavior/\d+$"), "behavior"),
    (re.compile(r"^/api/classes/\d+/report_cards"), "cards"),
    (re.compile(r"^/api/(assignments/\d+/ktp|ktp/|reports/ktp_progress)"), "ktp"),
    (re.compile(r"^/api/(schedule|classrooms|duty|rooms/|alert|kiosk)"), "schedule"),
    (re.compile(r"^/api/subs"), "subs"),
    (re.compile(r"^/api/pulse"), "pulse"),
    (re.compile(r"^/api/classroom"), "classroom"),
    (re.compile(r"^/api/reports/accumulation"), "control"),
    (re.compile(r"^/api/reports/risk"), "risk"),
    (re.compile(r"^/api/reports/monitor"), "monitor"),
    (re.compile(r"^/api/reports/analysis"), "analysis"),
    (re.compile(r"^/api/(department|export/department)"), "department"),
    (re.compile(r"^/api/import/startschool"), "startschool"),
    (re.compile(r"^/api/(schooltest|ext)/"), "schooltest"),
]


def features():
    f = dict(DEFAULT_FEATURES)
    f.update(db().get_setting("features", {}) or {})
    return f


def feature_guard(path):
    """Вызывается сервером перед каждым запросом API."""
    for rx, key in FEATURE_PATHS:
        if rx.match(path):
            if not features().get(key, True):
                name = dict((k, n) for k, n, _g in FEATURE_LIST)[key]
                raise ApiError(403, "Функция «%s» отключена администратором" % name)
            return


def need_journal():
    need(features()["journal"], "Электронный журнал отключён в настройках (режим «только ведомости»)", 400)


# ----- тип организации и скрытие полей -----
# Поля, которые администратор может скрыть (кроме фамилии — она обязательна всегда)
HIDEABLE = {
    "students": [f for f in STUDENT_FIELDS if f not in ("last_name", "status", "left_date", "left_reason")],
    "staff": [f for f in STAFF_FIELDS if f not in ("last_name", "active")],
}


def org_type():
    return db().get_setting("org_type", "") or ""


def hidden_fields():
    h = db().get_setting("hidden_fields", {}) or {}
    return {"students": h.get("students") or [], "staff": h.get("staff") or []}


def strip_hidden(table, data):
    """Убрать скрытые поля из входных данных (их нельзя заполнять)."""
    for f in hidden_fields().get(table, []):
        data.pop(f, None)
    return data


def out_entity(table, row):
    """Расшифровать и убрать скрытые поля для выдачи наружу."""
    if row is None:
        return row
    crypto.dec_row(table, row)
    for f in hidden_fields().get(table, []):
        row.pop(f, None)
    return row


def is_department_mode():
    return plans.is_department(org_type())


def need_school(req):
    """Операции учреждения недоступны в режиме «Отдел образования»."""
    need(not is_department_mode(), "Недоступно в режиме «Отдел (управление) образования»", 400)


def table_response(req, rep):
    if req.arg("format") == "xlsx":
        data = xlsx.build([rep])
        fname = "{}_{}.xlsx".format(rep.get("name") or "report", time.strftime("%Y%m%d"))
        return FileResponse(data, fname.replace(" ", "_"), XLSX_CT)
    return rep


def get_assignment(aid):
    a = db().one("SELECT a.*, sb.name AS subject, sb.category, c.grade, c.letter, c.year_id, st.last_name AS t_last, "
                 "st.first_name AS t_first, st.middle_name AS t_middle FROM assignments a "
                 "JOIN subjects sb ON sb.id=a.subject_id JOIN classes c ON c.id=a.class_id "
                 "LEFT JOIN staff st ON st.id=a.teacher_id WHERE a.id=?", (aid,))
    if not a:
        raise ApiError(404, "Предмет в классе не найден")
    a["teacher"] = R.teacher_of(a)
    a["class_name"] = R.class_name(a)
    a["is_attend"] = a["category"] in G.ATTEND_CATEGORIES
    return a


def eff_scheme(a, y=None):
    """Вид аттестации предмета: свой (assignments.scheme) или как у учебного года."""
    return R.eff_scheme_of(db(), a, y)


def ensure_periods(year_id, scheme):
    """Создать недостающие периоды для вида аттестации, отличного от года (полугодия из четвертей и наоборот)."""
    y = db().one("SELECT * FROM years WHERE id=?", (year_id,))
    if not y:
        return
    have = dict((p["kind"], p) for p in db().q("SELECT * FROM periods WHERE year_id=?", (year_id,)))
    start = int((y["start_date"] or "2000")[:4]) if y.get("start_date") else 2000
    want = {}
    if scheme == "halves":
        q = [have.get(k) for k in ("q1", "q2", "q3", "q4")]
        dq = dict((k, (a, b)) for k, _n, a, b in _default_periods(start, "quarters"))
        def d(i, k, j):
            return (q[i][("start_date", "end_date")[j]] if q[i] and q[i]["start_date"] else dq[k][j])
        want = {"h1": ("1 полугодие", d(0, "q1", 0), d(1, "q2", 1)), "h2": ("2 полугодие", d(2, "q3", 0), d(3, "q4", 1))}
    else:
        want = dict((k, (n, a, b)) for k, n, a, b in _default_periods(start, "quarters"))
    for k, (n, a, b) in want.items():
        if k not in have:
            db().ex("INSERT INTO periods(year_id,kind,name,start_date,end_date,locked) VALUES(?,?,?,?,?,0)", (year_id, k, n, a, b))


def period_for_extract(year_id, kinds, date_to, date_from=""):
    return R.period_for_extract(db(), year_id, kinds, date_to, date_from)


def extract_values(a, student_ids, period):
    return R.extract_values(db(), a, student_ids, period)


def need_journal_for(a):
    """Факультативам/объединениям журнал посещения доступен всегда,
    остальным — только если электронный журнал включён."""
    if not a.get("is_attend"):
        need_journal()


# ----- 1.4: причины пропусков и замены -----
REASONS = {"б": "по болезни", "у": "по уважительной причине", "н": "без уважительной причины"}
REASON_INPUT = {"нб": "б", "ну": "у", "нн": "н", "н/б": "б", "н/у": "у", "н/н": "н"}


def split_absent(value):
    """«нб» → («н», «б»); «7» → («7», None — причина не меняется)."""
    v = str(value or "").strip().lower().replace(" ", "")
    if v in REASON_INPUT:
        return "н", REASON_INPUT[v]
    if v in ("н", "n", "y"):
        return value, ""
    return value, None


def sub_dates(user, aid):
    """Даты, когда пользователь заменяет учителя по этой нагрузке."""
    sid = auth.staff_ids(db(), user)
    if not sid:
        return set()
    ph = ",".join("?" * len(sid))
    return set(r["date"] for r in db().q("SELECT date FROM substitutions WHERE assignment_id=? AND substitute_id IN (%s)" % ph,
                                         [int(aid)] + list(sid)))


def can_edit_on(user, aid, date):
    return auth.can_edit_assignment(db(), user, aid) or date in sub_dates(user, aid)


# ================================================================ auth
@router.route("POST", "/api/login", public=True)
def api_login(req):
    d = req.json()
    token = auth.login(db(), d.get("login", ""), d.get("password", ""), req.ip)
    if not token:
        db().audit({"login": d.get("login")}, req.ip, "login_failed")
        time.sleep(0.7)
        raise ApiError(401, "Неверное имя пользователя или пароль")
    u = auth.session_user(db(), token)
    db().audit(u, req.ip, "login")
    cookie = "sg_session={}; Path=/; HttpOnly; SameSite=Strict; Max-Age={}".format(token, auth.SESSION_TTL)
    return {"ok": True}, [("Set-Cookie", cookie)]


@router.route("POST", "/api/logout", public=True)
def api_logout(req):
    if req.token:
        auth.logout(db(), req.token)
    return {"ok": True}, [("Set-Cookie", "sg_session=; Path=/; Max-Age=0")]


@router.route("GET", "/api/about", public=True)
def api_about(req):
    return {"name": APP_NAME, "version": APP_VERSION, "org": APP_ORG, "author": APP_AUTHOR, "city_year": APP_CITY_YEAR,
            "school": (db().get_setting("school", {}) or {}).get("Наименование", ""),
            "bits": 64 if struct.calcsize("P") == 8 else 32,
            "lang": db().get_setting("ui_lang", "ru") or "ru"}


@router.route("PUT", "/api/ui_lang")
def api_ui_lang(req):
    """Язык интерфейса по умолчанию (для тех, кто не выбрал язык сам в «Оформлении»)."""
    need_admin(req)
    lang = req.json().get("lang")
    if lang not in ("ru", "be"):
        raise ApiError(400, "Неверный язык")
    db().set_setting("ui_lang", lang)
    return {"ok": True}


@router.route("POST", "/api/me/tour")
def api_me_tour(req):
    """Отметка «краткий тур пройден» — хранится для каждого пользователя."""
    done = db().get_setting("tour_done", {}) or {}
    done[str(req.user["id"])] = int(time.time())
    db().set_setting("tour_done", done)
    return {"ok": True}


RELEASES = {"SchoolGrade": "https://github.com/oo-syp/SchoolGrade/releases/latest",
            "SchoolTest": "https://github.com/oo-syp/SchoolTest/releases/latest"}
_UPDATE = {"t": 0, "res": None}


def _ver(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


@router.route("GET", "/api/update_check")
def api_update_check(req):
    """Проверка новой версии на GitHub (если есть интернет). Результат кешируется на 6 часов."""
    if not db().get_setting("update_check", True):
        return {"enabled": False, "current": APP_VERSION, "url": RELEASES["SchoolGrade"]}
    if _UPDATE["res"] is None or time.time() - _UPDATE["t"] > 6 * 3600 or req.arg("force"):
        import urllib.request
        res = {"enabled": True, "current": APP_VERSION, "url": RELEASES["SchoolGrade"], "latest": None, "error": None}
        try:
            rq = urllib.request.Request("https://api.github.com/repos/oo-syp/SchoolGrade/releases/latest",
                                        headers={"User-Agent": "SchoolGrade/" + APP_VERSION, "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(rq, timeout=6) as r:
                info = json.loads(r.read().decode("utf-8"))
            res["latest"] = (info.get("tag_name") or "").lstrip("vV")
            res["name"] = info.get("name") or ""
            res["published"] = (info.get("published_at") or "")[:10]
            res["url"] = info.get("html_url") or res["url"]
        except Exception as e:  # noqa — нет интернета, прокси, нет релизов
            res["error"] = "Не удалось проверить: нет доступа к GitHub"
        res["newer"] = bool(res["latest"]) and _ver(res["latest"]) > _ver(APP_VERSION)
        _UPDATE.update(t=time.time(), res=res)
    return _UPDATE["res"]


@router.route("PUT", "/api/update_check")
def api_update_check_put(req):
    need_admin(req)
    db().set_setting("update_check", bool(req.json().get("enabled")))
    _UPDATE["res"] = None
    return {"ok": True}


@router.route("GET", "/api/me")
def api_me(req):
    u = dict(req.user)
    u["role_name"] = auth.ROLES.get(u["role"], u["role"])
    u["can_manage"] = auth.can_manage(u)
    u["can_admin"] = auth.can_admin(u)
    u["can_enter_marks_any"] = auth.can_enter_marks_any(u)
    u["own_classes"] = sorted(auth.own_class_ids(db(), u))
    u["library_on"] = bool((db().get_setting("schoollibrary", {}) or {}).get("enabled") or (db().get_setting("library_state", {}) or {}).get("received"))
    u["staff_ids"] = sorted(auth.staff_ids(db(), u) or [])
    years = db().q("SELECT * FROM years ORDER BY start_date DESC")
    cy = current_year()
    dicts = dict(DICTS)
    refs_pending = refs_notice = None
    support_url = RF.LINK_DEFAULTS["support"]
    try:
        dicts.update(refs_dicts())
        support_url = refs().link("support")
        if u["can_admin"]:
            refs().auto_check()
            refs_pending = refs().pending_for_user()
            refs_notice = refs().notice_for_user()
    except Exception:  # noqa — справочник не должен мешать входу
        pass
    u["tour_done"] = str(u["id"]) in (db().get_setting("tour_done", {}) or {})
    ot, cn = org_type(), (db().get_setting("country", "") or "BY")
    if plans.is_professional(ot):
        dicts["year_result"] = YEAR_RESULT_PRO
    elif cn == "RU":
        dicts["year_result"] = YEAR_RESULT_RU
    u["role_name"] = TM.role_names(ot, auth.ROLES).get(u["role"], u["role_name"])
    return {"user": u, "ui_lang": db().get_setting("ui_lang", "ru") or "ru", "country": db().get_setting("country", "") or "", "refs_pending": refs_pending, "refs_notice": refs_notice, "support_url": support_url, "years": years, "current_year": cy, "rules": R.rules(db()),
            "roles": TM.role_names(ot, auth.ROLES), "dicts": dicts, "school_fields": school_fields(),
            "mode": TM.mode_of(ot), "terms": TM.pairs(ot, cn, db().get_setting("student_word", "auto") or "auto"),
            "student_word": db().get_setting("student_word", "auto") or "auto", "student_words": TM.STUDENT_WORD_NAMES,
            "unit_names": TM.unit_names(ot),
            "school": db().get_setting("school", {}) or {}, "features": features(),
            "feature_list": [{"key": k, "name": n, "group": g} for k, n, g in FEATURE_LIST],
            "org_type": org_type(), "org_types": [{"code": k, "name": n} for k, n, _ in plans.ORG_TYPES],
            "department_mode": is_department_mode(),
            "hidden_fields": hidden_fields(), "hideable": HIDEABLE,
            "categories": G.CATEGORIES,
            "marks": {"current": [str(i) for i in range(1, G.MAX + 1)] + G.SPECIAL_CURRENT,
                      "final": [str(i) for i in range(1, G.MAX + 1)] + G.SPECIAL_FINAL,
                      "behavior": G.BEHAVIOR, "attend": G.ATTEND_VALUES},
            "levels": [{"code": c, "name": n, "range": r} for c, n, r in G.LEVELS],
            "scale": G.MAX, "sou_weights": dict((str(k), v) for k, v in G.SOU_WEIGHTS.items()),
            "about": api_about(req)}


@router.route("POST", "/api/me/password")
def api_password(req):
    d = req.json()
    u = db().one("SELECT * FROM users WHERE id=?", (req.user["id"],))
    need(auth.check_password(d.get("old", ""), u["pw_hash"], u["pw_salt"]), "Текущий пароль указан неверно", 400)
    p = auth.password_problem(d.get("new", ""))
    need(not p, p, 400)
    need(d.get("new") != d.get("old"), "Новый пароль должен отличаться от текущего", 400)
    h, s = auth.hash_password(d["new"])
    db().ex("UPDATE users SET pw_hash=?, pw_salt=?, must_change=0 WHERE id=?", (h, s, u["id"]))
    db().ex("DELETE FROM sessions WHERE user_id=? AND token<>?", (u["id"], req.token))
    db().audit(req.user, req.ip, "password_changed")
    return {"ok": True}


# ================================================================ школа, правила
@router.route("GET", "/api/school")
def api_school(req):
    return {"school": db().get_setting("school", {}) or {}, "fields": SCHOOL_FIELDS}


@router.route("PUT", "/api/school")
def api_school_put(req):
    need_manage(req)
    d = req.json()
    db().set_setting("school", {k: (str(v).strip() if v is not None else "") for k, v in d.items()})
    db().audit(req.user, req.ip, "school_updated")
    return {"ok": True}


@router.route("PUT", "/api/rules")
def api_rules_put(req):
    need_admin(req)
    d = req.json()
    r = R.rules(db())
    old_scale = r["grade_scale"]
    if "grade_scale" in d:
        need(int(d["grade_scale"]) in (5, 10), "Шкала оценивания: 5 или 10 баллов", 400)
        r["grade_scale"] = int(d["grade_scale"])
        G.configure(r)
        if r["grade_scale"] != old_scale and "kz_min_point" not in d:
            r["kz_min_point"] = G.default_kz()          # порог качества знаний — по умолчанию для новой шкалы
    for k in ("min_marks_quarter", "min_marks_quarter_1h", "kz_min_point"):
        if k in d:
            v = int(d[k])
            need(0 <= v <= G.MAX, "Недопустимое значение " + k, 400)
            r[k] = v
    if "unexcused_na_as_zero" in d:
        r["unexcused_na_as_zero"] = bool(d["unexcused_na_as_zero"])
    if "show_left_students" in d:
        r["show_left_students"] = bool(d["show_left_students"])
    if "pc_numbers" in d:
        r["pc_numbers"] = bool(d["pc_numbers"])
    db().set_setting("rules", r)
    db().audit(req.user, req.ip, "rules_updated", r)
    return r


@router.route("PUT", "/api/features")
def api_features_put(req):
    need_admin(req)
    d = req.json()
    f = features()
    for k in DEFAULT_FEATURES:
        if k in d:
            f[k] = bool(d[k])
    db().set_setting("features", f)
    db().set_setting("features_set", True)
    db().audit(req.user, req.ip, "features_updated", f)
    return f


@router.route("PUT", "/api/org_type")
def api_org_type_put(req):
    need_manage(req)
    d = req.json()
    t = d.get("org_type")
    need(t in plans.ORG_NAMES, "Неверный тип организации", 400)
    prev = org_type()
    db().set_setting("org_type", t)
    c = (d.get("country") or "").upper()
    if c in ("BY", "RU"):
        db().set_setting("country", c)
        scale_for_country(c)
    elif not db().get_setting("country", ""):
        db().set_setting("country", "BY")
    # записать «Тип» и «Вид» в паспорт
    school = db().get_setting("school", {}) or {}
    if plans.is_department(t):
        school["Тип"] = "Отдел (управление) образования"
    else:
        school["Тип"] = plans.ORG_NAMES[t]
    nm = (d.get("name") or "").strip()
    if nm:
        school["Наименование"] = nm[:300]
    db().set_setting("school", school)
    # при первой установке типа — завести предметы типового плана
    if not prev and not plans.is_department(t) and not plans.is_professional(t) and db().val("SELECT COUNT(*) FROM subjects") == 0:
        _seed_subjects_for_org(t)
    db().audit(req.user, req.ip, "org_type_set", t)
    return {"ok": True, "org_type": t}


def _seed_subjects_for_org(t):
    lo, hi = plans.org_range(t)
    names = []
    for g in range(lo, hi + 1):
        for nm in plans.subjects_for_grade(g):
            if nm not in names:
                names.append(nm)
    from .db import SUBJECT_SHORT
    for i, nm in enumerate(names):
        db().ex("INSERT INTO subjects(name,short,sort,eval_type,category,ref_code) VALUES(?,?,?,?,'subject',?)",
                (nm, SUBJECT_SHORT.get(nm, ""), (i + 1) * 10, plans.eval_for(nm), _subject_ref_code(nm)))


@router.route("PUT", "/api/hidden_fields")
def api_hidden_fields_put(req):
    need_admin(req)
    d = req.json()
    cur = hidden_fields()
    for table in ("students", "staff"):
        if table in d:
            cur[table] = [f for f in d[table] if f in HIDEABLE[table]]
    db().set_setting("hidden_fields", cur)
    db().audit(req.user, req.ip, "hidden_fields_set", cur)
    return cur


# ================================================================ учебные годы
@router.route("GET", "/api/years")
def api_years(req):
    ys = db().q("SELECT * FROM years ORDER BY start_date DESC")
    for y in ys:
        y["periods"] = db().q("SELECT * FROM periods WHERE year_id=? ORDER BY id", (y["id"],))
    return ys


def _default_periods(start_year, scheme):
    y = int(start_year)
    if scheme == "halves":
        return [("h1", "1 полугодие", "%d-09-01" % y, "%d-12-31" % y),
                ("h2", "2 полугодие", "%d-01-09" % (y + 1), "%d-05-31" % (y + 1))]
    return [("q1", "1 четверть", "%d-09-01" % y, "%d-10-26" % y),
            ("q2", "2 четверть", "%d-11-04" % y, "%d-12-24" % y),
            ("q3", "3 четверть", "%d-01-09" % (y + 1), "%d-03-21" % (y + 1)),
            ("q4", "4 четверть", "%d-03-31" % (y + 1), "%d-05-31" % (y + 1))]


@router.route("POST", "/api/years")
def api_year_create(req):
    need_manage(req)
    d = req.json()
    start = int(d.get("start_year") or time.strftime("%Y"))
    # колледж и ВУЗ: учебный год из двух семестров (периоды h1/h2, в интерфейсе «семестр»)
    scheme = d.get("scheme") if d.get("scheme") in ("quarters", "halves") else ("halves" if plans.is_professional(org_type()) else "quarters")
    name = "{}/{}".format(start, start + 1)
    need(not db().one("SELECT 1 FROM years WHERE name=?", (name,)), "Учебный год уже существует", 400)
    with db().tx():
        yid = db().ex("INSERT INTO years(name,start_date,end_date,is_current,scheme) VALUES(?,?,?,0,?)",
                      (name, "%d-09-01" % start, "%d-08-31" % (start + 1), scheme))
        for kind, nm, a, b in _default_periods(start, scheme):
            db().ex("INSERT INTO periods(year_id,kind,name,start_date,end_date) VALUES(?,?,?,?,?)", (yid, kind, nm, a, b))
        for kind, nm in G.FINAL_KINDS:
            db().ex("INSERT INTO periods(year_id,kind,name,start_date,end_date) VALUES(?,?,?,?,?)",
                    (yid, kind, nm, "", ""))
        if not db().val("SELECT COUNT(*) FROM years WHERE is_current=1"):
            db().ex("UPDATE years SET is_current=1 WHERE id=?", (yid,))
    db().audit(req.user, req.ip, "year_created", name)
    return {"id": yid}


@router.route("POST", "/api/years/:yid/current")
def api_year_current(req, yid):
    need_manage(req)
    with db().tx():
        db().ex("UPDATE years SET is_current=0")
        db().ex("UPDATE years SET is_current=1 WHERE id=?", (int(yid),))
    return {"ok": True}


@router.route("PUT", "/api/periods/:pid")
def api_period_put(req, pid):
    need_manage(req)
    d = req.json()
    data = pick(d, ["start_date", "end_date", "name"])
    if "locked" in d:
        need(auth.can_admin(req.user) or req.user["role"] == "director")
        data["locked"] = 1 if d["locked"] else 0
    update("periods", int(pid), data)
    db().audit(req.user, req.ip, "period_updated", dict(data, id=pid))
    return {"ok": True}


@router.route("POST", "/api/years/:yid/promote")
def api_promote(req, yid):
    """Перевод: создать классы нового учебного года (параллель +1) и перенести учащихся
    (кроме оставленных на повторное обучение и выбывших). Нагрузка копируется."""
    need_manage(req)
    d = req.json()
    src = int(yid)
    dst = int(d.get("target_year_id") or 0)
    need(dst and dst != src, "Укажите учебный год, в который переводятся учащиеся", 400)
    max_grade = int(d.get("max_grade") or 11)
    created = moved = 0
    with db().tx():
        for c in db().q("SELECT * FROM classes WHERE year_id=? ORDER BY grade, letter", (src,)):
            studs = R.class_students(db(), c["id"])
            # оставленные на повторное обучение — в класс той же параллели
            stay = [s for s in studs if (s.get("year_result") or "").startswith("оставлен")]
            go = [s for s in studs if s not in stay and not (s.get("year_result") or "").startswith(("выбыл", "получил аттестат", "получил справку"))]
            plan = []
            if c["grade"] < max_grade and go:
                plan.append((c["grade"] + 1, go))
            if stay:
                plan.append((c["grade"], stay))
            for grade, group in plan:
                nc = db().one("SELECT id FROM classes WHERE year_id=? AND grade=? AND letter=?", (dst, grade, c["letter"]))
                if nc:
                    ncid = nc["id"]
                else:
                    ncid = db().ex("INSERT INTO classes(year_id,grade,letter,teacher_id,profile,class_type,study_level) VALUES(?,?,?,?,?,?,?)",
                                   (dst, grade, c["letter"], c["teacher_id"], c["profile"], c.get("class_type") or "", c.get("study_level") or ""))
                    created += 1
                    if grade == c["grade"] + 1:
                        for a in db().q("SELECT * FROM assignments WHERE class_id=?", (c["id"],)):
                            db().ex("INSERT OR IGNORE INTO assignments(class_id,subject_id,teacher_id,group_name,hours,eval_type) "
                                    "VALUES(?,?,?,?,?,?)", (ncid, a["subject_id"], a["teacher_id"], a["group_name"], a["hours"], a["eval_type"]))
                for s in group:
                    db().ex("INSERT OR IGNORE INTO class_students(class_id,student_id,date_in) VALUES(?,?,?)",
                            (ncid, s["id"], "%s-09-01" % db().val("SELECT substr(start_date,1,4) FROM years WHERE id=?", (dst,))))
                    moved += 1
    db().audit(req.user, req.ip, "promote", {"from": src, "to": dst, "classes": created, "students": moved})
    return {"classes": created, "students": moved}


# ================================================================ предметы
SUBJECT_FIELDS = ["name", "short", "sort", "eval_type", "category", "active"]
PENDING_DELETE = {}   # token -> {"sid":int, "code":str, "ts":float}


@router.route("GET", "/api/subjects")
def api_subjects(req):
    try:
        SR.bind_all(db(), refs())          # 2.1: предметы без кода привязываются к справочнику по названию
    except Exception:  # noqa — справочник не должен мешать списку предметов
        pass
    rows = db().q("SELECT * FROM subjects ORDER BY sort, name")
    for r in rows:
        r["in_refs"] = bool(r.get("ref_code"))
    return rows


@router.route("GET", "/api/subjects/unbound")
def api_subjects_unbound(req):
    """Предметы, которым не нашлось пункта справочника по названию (привязать вручную или оставить как есть)."""
    need_manage(req)
    SR.bind_all(db(), refs())
    return {"subjects": SR.unbound(db())}


@router.route("PUT", "/api/subjects/:sid/bind")
def api_subject_bind(req, sid):
    """Ручная привязка предмета к пункту справочника (code) или снятие привязки (пустой code). Название не меняется."""
    need_manage(req)
    b = req.json()
    code = str(b.get("code") or "")
    if not code and b.get("name"):
        code = SR.match(refs(), b["name"])
        need(code, "«%s» нет в справочнике" % b["name"], 400)
    if code:
        need(refs().find("subjects", code), "Такого пункта нет в справочнике", 400)
    db().ex("UPDATE subjects SET ref_code=? WHERE id=?", (code, int(sid)))
    return {"ok": True}


def _subject_ref_code(name):
    try:
        return SR.match(refs(), name)
    except Exception:  # noqa
        return ""


@router.route("POST", "/api/subjects")
def api_subject_create(req):
    need_manage(req)
    d = pick(req.json(), SUBJECT_FIELDS)
    need(d.get("name"), "Укажите название предмета", 400)
    if d.get("category") in G.ATTEND_CATEGORIES:
        d["eval_type"] = "attend"
    d["ref_code"] = _subject_ref_code(d["name"])
    return {"id": insert("subjects", d), "in_refs": bool(d["ref_code"])}


@router.route("PUT", "/api/subjects/:sid")
def api_subject_put(req, sid):
    need_manage(req)
    d = pick(req.json(), SUBJECT_FIELDS)
    if d.get("category") in G.ATTEND_CATEGORIES:
        d["eval_type"] = "attend"
    if d.get("name"):
        cur = db().one("SELECT name, ref_code FROM subjects WHERE id=?", (int(sid),)) or {}
        code = _subject_ref_code(d["name"])
        # привязанный вручную предмет не теряет код, если название не менялось
        d["ref_code"] = code if (code or cur.get("name") != d["name"]) else (cur.get("ref_code") or "")
    update("subjects", int(sid), d)
    return {"ok": True, "in_refs": bool(d.get("ref_code"))}


def _subject_has_marks(sid):
    n = db().val("SELECT COUNT(*) FROM final_marks f JOIN assignments a ON a.id=f.assignment_id WHERE a.subject_id=?", (sid,))
    n += db().val("SELECT COUNT(*) FROM marks m JOIN lessons l ON l.id=m.lesson_id JOIN assignments a ON a.id=l.assignment_id WHERE a.subject_id=?", (sid,))
    return n


@router.route("DELETE", "/api/subjects/:sid")
def api_subject_del(req, sid):
    need_manage(req)
    sid = int(sid)
    has_marks = _subject_has_marks(sid)
    if has_marks:
        import random
        code = req.arg("code")
        pend = PENDING_DELETE.get(req.token)
        if not code or not pend or pend.get("sid") != sid or pend.get("code") != code \
                or time.time() - pend.get("ts", 0) > 600:
            newcode = "".join(random.choice("0123456789") for _ in range(6))
            PENDING_DELETE[req.token] = {"sid": sid, "code": newcode, "ts": time.time()}
            raise ApiError(409, "confirm_code:" + newcode)
        PENDING_DELETE.pop(req.token, None)
    db().ex("DELETE FROM subjects WHERE id=?", (sid,))
    db().audit(req.user, req.ip, "subject_deleted", {"id": sid, "had_marks": has_marks})
    return {"ok": True}


# ================================================================ сотрудники
@router.route("GET", "/api/staff")
def api_staff(req):
    rows = db().q("SELECT * FROM staff ORDER BY active DESC, last_name COLLATE NOCASE, first_name")
    if not auth.can_manage(req.user):
        rows = [{k: r[k] for k in ("id", "last_name", "first_name", "middle_name", "position", "active")} for r in rows]
    else:
        rows = [out_entity("staff", r) for r in rows]
    for r in rows:
        r["short"] = R.staff_short(r)
    return rows


@router.route("POST", "/api/staff")
def api_staff_create(req):
    need_manage(req)
    d = strip_hidden("staff", pick(req.json(), STAFF_FIELDS))
    need(d.get("last_name"), "Укажите фамилию", 400)
    crypto.enc_row("staff", d)
    sid = insert("staff", d)
    db().audit(req.user, req.ip, "staff_created", sid)
    return {"id": sid}


@router.route("PUT", "/api/staff/:sid")
def api_staff_put(req, sid):
    need_manage(req)
    d = strip_hidden("staff", pick(req.json(), STAFF_FIELDS))
    crypto.enc_row("staff", d)
    update("staff", int(sid), d)
    db().audit(req.user, req.ip, "staff_updated", sid)
    return {"ok": True}


@router.route("DELETE", "/api/staff/:sid")
def api_staff_del(req, sid):
    need_manage(req)
    db().ex("DELETE FROM staff WHERE id=?", (int(sid),))
    db().audit(req.user, req.ip, "staff_deleted", sid)
    return {"ok": True}


# ================================================================ пользователи
def _user_staff_ids(uid):
    ids = [r["staff_id"] for r in db().q("SELECT staff_id FROM user_staff WHERE user_id=?", (uid,))]
    sid = db().val("SELECT staff_id FROM users WHERE id=?", (uid,))
    if sid and sid not in ids:
        ids.append(sid)
    return ids


def _set_user_staff(uid, staff_list):
    with db().tx():
        db().ex("DELETE FROM user_staff WHERE user_id=?", (uid,))
        primary = None
        for sid in staff_list or []:
            if not sid:
                continue
            db().ex("INSERT OR IGNORE INTO user_staff(user_id,staff_id) VALUES(?,?)", (uid, int(sid)))
            if primary is None:
                primary = int(sid)
        db().ex("UPDATE users SET staff_id=? WHERE id=?", (primary, uid))


@router.route("GET", "/api/users")
def api_users(req):
    need_admin(req)
    rows = db().q("SELECT id,login,full_name,role,staff_id,unit_id,must_change,active,created_at FROM users "
                  "ORDER BY login")
    for r in rows:
        r["staff_ids"] = _user_staff_ids(r["id"])
    return rows


@router.route("POST", "/api/users")
def api_user_create(req):
    need_admin(req)
    d = req.json()
    need(d.get("login") and d.get("password"), "Укажите логин и пароль", 400)
    need(d.get("role") in auth.ROLES, "Неверная роль", 400)
    p = auth.password_problem(d["password"])
    need(not p, p, 400)
    need(not db().one("SELECT 1 FROM users WHERE login=?", (d["login"].strip(),)), "Такой логин уже есть", 400)
    h, s = auth.hash_password(d["password"])
    staff_list = d.get("staff_ids") or ([d["staff_id"]] if d.get("staff_id") else [])
    uid = db().ex("INSERT INTO users(login,pw_hash,pw_salt,full_name,role,must_change,unit_id) VALUES(?,?,?,?,?,1,?)",
                  (d["login"].strip(), h, s, d.get("full_name", ""), d["role"], _unit_arg(d)))
    _set_user_staff(uid, staff_list)
    db().audit(req.user, req.ip, "user_created", d["login"])
    return {"id": uid}


def _unit_arg(d):
    """Подразделение декана (факультет) или заведующего (кафедра); у остальных ролей не хранится."""
    if d.get("role") not in ("dean", "chair") and "role" in d:
        return None
    try:
        v = int(d.get("unit_id") or 0)
    except (TypeError, ValueError):
        v = 0
    if not v:
        return None
    need(db().val("SELECT 1 FROM units WHERE id=?", (v,)), "Подразделение не найдено", 400)
    return v


def _not_dev(uid):
    """Пользователь существует (2.0: скрытой системной записи больше нет)."""
    need(db().val("SELECT 1 FROM users WHERE id=?", (int(uid),)), "Пользователь не найден", 404)


@router.route("PUT", "/api/users/:uid")
def api_user_put(req, uid):
    need_admin(req)
    _not_dev(uid)
    d = req.json()
    data = pick(d, ["full_name", "role", "active"])
    if "unit_id" in d:
        data["unit_id"] = _unit_arg(d)
    if "role" in data:
        need(data["role"] in auth.ROLES, "Неверная роль", 400)
    if int(uid) == req.user["id"]:
        need(data.get("role", "admin") == "admin" and data.get("active", 1), "Нельзя лишить себя прав администратора", 400)
    update("users", int(uid), data)
    if "staff_ids" in d or "staff_id" in d:
        _set_user_staff(int(uid), d.get("staff_ids") or ([d["staff_id"]] if d.get("staff_id") else []))
    if d.get("password"):
        p = auth.password_problem(d["password"])
        need(not p, p, 400)
        h, s = auth.hash_password(d["password"])
        db().ex("UPDATE users SET pw_hash=?, pw_salt=?, must_change=1 WHERE id=?", (h, s, int(uid)))
        db().ex("DELETE FROM sessions WHERE user_id=?", (int(uid),))
    db().audit(req.user, req.ip, "user_updated", uid)
    return {"ok": True}


@router.route("DELETE", "/api/users/:uid")
def api_user_del(req, uid):
    need_admin(req)
    _not_dev(uid)
    need(int(uid) != req.user["id"], "Нельзя удалить самого себя", 400)
    db().ex("DELETE FROM users WHERE id=?", (int(uid),))
    db().audit(req.user, req.ip, "user_deleted", uid)
    return {"ok": True}


# ================================================================ классы
@router.route("GET", "/api/classes")
def api_classes(req):
    yid = year_arg(req)
    rows = db().q("SELECT c.*, st.last_name, st.first_name, st.middle_name, "
                  "(SELECT COUNT(*) FROM class_students cs WHERE cs.class_id=c.id AND (cs.date_out='' OR cs.date_out IS NULL)) AS n "
                  "FROM classes c LEFT JOIN staff st ON st.id=c.teacher_id WHERE c.year_id=? ORDER BY c.grade, c.letter", (yid,))
    out = []
    for r in rows:
        r["name"] = R.class_name(r)
        r["teacher"] = R.staff_short(r)
        if auth.can_view_class(db(), req.user, r["id"]):
            out.append(r)
    return out


@router.route("POST", "/api/classes")
def api_class_create(req):
    need_manage(req)
    d = req.json()
    yid = int(d.get("year_id") or year_arg(req))
    grade = int(d.get("grade") or 0)
    need(1 <= grade <= 12, "Параллель должна быть от 1 до 12", 400)
    letter = (d.get("letter") or "").strip().upper()
    need(not db().one("SELECT 1 FROM classes WHERE year_id=? AND grade=? AND letter=?", (yid, grade, letter)), "Такой класс уже есть", 400)
    cid = insert("classes", {"year_id": yid, "grade": grade, "letter": letter, "teacher_id": d.get("teacher_id") or None,
                             "profile": d.get("profile", ""), "class_type": d.get("class_type", ""),
                             "study_level": d.get("study_level", ""), "edu_level": d.get("edu_level", ""), "shift": d.get("shift") or 1, "room": d.get("room", ""),
                             "faculty_id": int(d.get("faculty_id") or 0) or None})
    if d.get("add_subjects"):
        for sb in db().q("SELECT * FROM subjects WHERE active=1 ORDER BY sort"):
            pass  # нагрузку задают явно на вкладке «Нагрузка»
    db().audit(req.user, req.ip, "class_created", "{}{}".format(grade, letter))
    return {"id": cid}


@router.route("PUT", "/api/classes/:cid")
def api_class_put(req, cid):
    need_manage(req)
    d = req.json()
    data = pick(d, ["grade", "letter", "profile", "class_type", "study_level", "edu_level", "shift", "room"])
    if "teacher_id" in d:
        data["teacher_id"] = d["teacher_id"] or None
    if "faculty_id" in d:
        data["faculty_id"] = int(d.get("faculty_id") or 0) or None
    if "letter" in data:
        data["letter"] = data["letter"].upper()
    update("classes", int(cid), data)
    return {"ok": True}


@router.route("DELETE", "/api/classes/:cid")
def api_class_del(req, cid):
    need_admin(req)
    db().ex("DELETE FROM classes WHERE id=?", (int(cid),))
    db().audit(req.user, req.ip, "class_deleted", cid)
    return {"ok": True}


# ================================================================ учащиеся
def _student_out(s, full):
    if full:
        return out_entity("students", s)
    return {k: s.get(k) for k in ("id", "last_name", "first_name", "middle_name", "gender", "status",
                                  "date_in", "date_out", "year_result", "pe_group", "class_id", "class_name")}


@router.route("GET", "/api/classes/:cid/students")
def api_class_students(req, cid):
    cid = int(cid)
    need(auth.can_view_class(db(), req.user, cid))
    full = auth.can_edit_class(db(), req.user, cid)
    rows = R.class_students(db(), cid, include_left=bool(req.arg("all")))
    return [_student_out(s, full) for s in rows]


@router.route("GET", "/api/students")
def api_students(req):
    need(auth.can_view_all(req.user) or auth.own_class_ids(db(), req.user))
    q = (req.arg("q") or "").strip()
    yid = year_arg(req)
    sql = ("SELECT s.*, c.id AS class_id, c.grade, c.letter FROM students s "
           "LEFT JOIN class_students cs ON cs.student_id=s.id AND (cs.date_out='' OR cs.date_out IS NULL) "
           "AND cs.class_id IN (SELECT id FROM classes WHERE year_id=?) "
           "LEFT JOIN classes c ON c.id=cs.class_id WHERE 1=1 ")
    args = [yid]
    if q:
        sql += "AND (s.last_name LIKE ? OR s.first_name LIKE ?) "
        args += ["%" + q + "%", "%" + q[:1].upper() + q[1:] + "%"]
    if req.arg("unassigned"):
        sql += "AND c.id IS NULL AND s.status='active' "
    sql += "ORDER BY s.last_name COLLATE NOCASE, s.first_name LIMIT 500"
    rows = db().q(sql, args)
    full = auth.can_manage(req.user)
    own = auth.own_class_ids(db(), req.user)
    out = []
    for r in rows:
        r["class_name"] = R.class_name(r) if r.get("class_id") else ""
        if full or r.get("class_id") in own:
            out.append(r)
        elif auth.can_view_all(req.user):
            out.append(_student_out(r, False))
    return out


@router.route("GET", "/api/students/:sid")
def api_student(req, sid):
    s = db().one("SELECT * FROM students WHERE id=?", (int(sid),))
    need(s, "Учащийся не найден", 404)
    hist = db().q("SELECT cs.*, c.grade, c.letter, y.name AS year FROM class_students cs JOIN classes c ON c.id=cs.class_id "
                  "JOIN years y ON y.id=c.year_id WHERE cs.student_id=? ORDER BY y.start_date", (int(sid),))
    allowed = auth.can_manage(req.user) or any(auth.can_edit_class(db(), req.user, h["class_id"]) for h in hist)
    need(allowed or auth.can_view_all(req.user))
    for h in hist:
        h["class_name"] = R.class_name(h)
    s = out_entity("students", s) if allowed else _student_out(s, False)
    db().audit(req.user, req.ip, "student_viewed", sid)
    return {"student": s, "history": hist, "can_edit": allowed}


def _check_student_edit(req, sid):
    if auth.can_manage(req.user):
        return
    cls = [r["class_id"] for r in db().q("SELECT class_id FROM class_students WHERE student_id=?", (sid,))]
    need(any(auth.can_edit_class(db(), req.user, c) for c in cls))


@router.route("POST", "/api/students")
def api_student_create(req):
    d = req.json()
    cid = d.get("class_id")
    need(auth.can_manage(req.user) or (cid and auth.can_edit_class(db(), req.user, int(cid))))
    data = strip_hidden("students", pick(d, STUDENT_FIELDS))
    need(data.get("last_name"), "Укажите фамилию", 400)
    crypto.enc_row("students", data)
    with db().tx():
        sid = insert("students", data)
        if cid:
            db().ex("INSERT INTO class_students(class_id,student_id,date_in) VALUES(?,?,?)",
                    (int(cid), sid, d.get("date_in") or time.strftime("%Y-%m-%d")))
    db().audit(req.user, req.ip, "student_created", sid)
    return {"id": sid}


@router.route("PUT", "/api/students/:sid")
def api_student_put(req, sid):
    sid = int(sid)
    _check_student_edit(req, sid)
    data = strip_hidden("students", pick(req.json(), STUDENT_FIELDS))
    crypto.enc_row("students", data)
    update("students", sid, data)
    db().audit(req.user, req.ip, "student_updated", sid)
    return {"ok": True}


@router.route("DELETE", "/api/students/:sid")
def api_student_del(req, sid):
    need_admin(req)
    db().ex("DELETE FROM students WHERE id=?", (int(sid),))
    db().audit(req.user, req.ip, "student_deleted", sid)
    return {"ok": True}


@router.route("POST", "/api/classes/:cid/enroll")
def api_enroll(req, cid):
    cid = int(cid)
    need(auth.can_edit_class(db(), req.user, cid))
    d = req.json()
    for sid in d.get("student_ids") or []:
        db().ex("INSERT INTO class_students(class_id,student_id,date_in) VALUES(?,?,?) "
                "ON CONFLICT(class_id,student_id) DO UPDATE SET date_out=''",
                (cid, int(sid), d.get("date_in") or time.strftime("%Y-%m-%d")))
    db().audit(req.user, req.ip, "enrolled", d)
    return {"ok": True}


@router.route("POST", "/api/classes/:cid/leave")
def api_leave(req, cid):
    """Выбытие учащегося из класса (с датой и причиной) или перевод в другой класс."""
    cid = int(cid)
    need(auth.can_edit_class(db(), req.user, cid))
    d = req.json()
    sid = int(d["student_id"])
    date = d.get("date") or time.strftime("%Y-%m-%d")
    with db().tx():
        db().ex("UPDATE class_students SET date_out=?, note=? WHERE class_id=? AND student_id=?",
                (date, d.get("reason", ""), cid, sid))
        if d.get("to_class_id"):
            db().ex("INSERT OR IGNORE INTO class_students(class_id,student_id,date_in) VALUES(?,?,?)",
                    (int(d["to_class_id"]), sid, date))
        elif d.get("left_school"):
            db().ex("UPDATE students SET status='left', left_date=?, left_reason=? WHERE id=?", (date, d.get("reason", ""), sid))
    db().audit(req.user, req.ip, "student_left", d)
    return {"ok": True}


@router.route("POST", "/api/classes/:cid/result")
def api_year_result(req, cid):
    cid = int(cid)
    need(auth.can_edit_class(db(), req.user, cid))
    d = req.json()
    db().ex("UPDATE class_students SET year_result=? WHERE class_id=? AND student_id=?",
            (d.get("value", ""), cid, int(d["student_id"])))
    return {"ok": True}


@router.route("POST", "/api/classes/:cid/import")
def api_import_students(req, cid):
    """Импорт списка учащихся из .xlsx или .csv: Фамилия; Имя; Отчество; Дата рождения; Пол; ..."""
    cid = int(cid)
    need(auth.can_edit_class(db(), req.user, cid))
    d = req.json()
    raw = base64.b64decode(d.get("data", ""))
    name = (d.get("filename") or "").lower()
    if name.endswith(".xlsx"):
        rows = xlsx.read_first_sheet(raw)
    else:
        txt = None
        for enc in ("utf-8-sig", "cp1251"):
            try:
                txt = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        need(txt is not None, "Не удалось прочитать файл", 400)
        dialect = csv.Sniffer().sniff(txt[:2000], delimiters=";,\t") if txt.strip() else csv.excel
        rows = list(csv.reader(io.StringIO(txt), dialect))
    colmap = {"фамилия": "last_name", "имя": "first_name", "отчество": "middle_name", "дата рождения": "birth_date",
              "пол": "gender", "адрес": "address", "личный номер": "personal_no", "законные представители": "parents",
              "родители": "parents", "телефон": "parents_phone", "группа здоровья": "health_group",
              "физкультурная группа": "pe_group", "группа по физкультуре": "pe_group"}
    order = ["last_name", "first_name", "middle_name", "birth_date", "gender"]
    if rows and any((c or "").strip().lower() in colmap for c in rows[0]):
        order = [colmap.get((c or "").strip().lower()) for c in rows[0]]
        rows = rows[1:]
    added = 0
    with db().tx():
        for r in rows:
            rec = {}
            for i, f in enumerate(order):
                if f and i < len(r) and (r[i] or "").strip():
                    rec[f] = r[i].strip()
            if not rec.get("last_name"):
                continue
            if " " in rec["last_name"] and not rec.get("first_name"):
                parts = rec["last_name"].split()
                rec["last_name"], rec["first_name"] = parts[0], parts[1] if len(parts) > 1 else ""
                if len(parts) > 2:
                    rec["middle_name"] = " ".join(parts[2:])
            bd = rec.get("birth_date", "")
            if bd and "." in bd:
                p = bd.split(".")
                if len(p) == 3:
                    rec["birth_date"] = "{}-{:0>2}-{:0>2}".format(p[2], p[1], p[0])
            sid = insert("students", rec)
            db().ex("INSERT INTO class_students(class_id,student_id,date_in) VALUES(?,?,?)",
                    (cid, sid, time.strftime("%Y-%m-%d")))
            added += 1
    db().audit(req.user, req.ip, "students_imported", {"class": cid, "n": added})
    return {"added": added}


# ================================================================ нагрузка
@router.route("GET", "/api/assignments")
def api_assignments(req):
    if req.arg("class_id"):
        cid = req.arg("class_id", cast=int)
        need(auth.can_view_class(db(), req.user, cid))
        rows = R.class_assignments(db(), cid)
    else:
        yid = year_arg(req)
        sql = ("SELECT a.*, sb.name AS subject, sb.sort, sb.short, sb.category, c.grade, c.letter, st.last_name AS t_last, "
               "st.first_name AS t_first, st.middle_name AS t_middle FROM assignments a JOIN subjects sb ON sb.id=a.subject_id "
               "JOIN classes c ON c.id=a.class_id LEFT JOIN staff st ON st.id=a.teacher_id WHERE c.year_id=? ")
        args = [yid]
        staff_id = req.arg("staff_id", cast=int)
        if staff_id:
            sql += "AND a.teacher_id=? "
            args.append(staff_id)
        elif req.arg("mine") or not auth.can_view_all(req.user):
            sids = auth.staff_ids(db(), req.user) or {-1}
            sql += "AND a.teacher_id IN (%s) " % ",".join("?" * len(sids))
            args += list(sids)
        rows = db().q(sql + "ORDER BY c.grade, c.letter, sb.sort, sb.name", args)
    for r in rows:
        r["teacher"] = R.teacher_of(r)
        if "grade" in r:
            r["class_name"] = R.class_name(r)
        ids = [x["student_id"] for x in db().q("SELECT student_id FROM assignment_students WHERE assignment_id=?", (r["id"],))]
        r["n_sub"] = len(ids)
        r["student_ids"] = ids          # 1.5.1: состав подгруппы (для отметки галочек при повторном редактировании)
        if ids and r.get("category") in G.ATTEND_CATEGORIES:   # 1.6.1: кружок из учащихся разных классов
            labels = sorted(set(x.get("class_label", "") for x in R.assignment_students(db(), r)), key=lambda t: (len(t), t))
            if len(labels) > 1:
                r["class_name"] = "сборная: " + ", ".join(labels[:4]) + ("…" if len(labels) > 4 else "")
                r["multi_class"] = True
    return rows


def _scheme_arg(d, cid):
    """Вид аттестации предмета из запроса: quarters/halves или None (как у года). Недостающие периоды создаются."""
    sc = d.get("scheme")
    if sc not in ("quarters", "halves"):
        return None
    c = db().one("SELECT year_id FROM classes WHERE id=?", (cid,))
    y = db().one("SELECT scheme FROM years WHERE id=?", (c["year_id"],)) if c else None
    if not y or y["scheme"] == sc:
        return None
    ensure_periods(c["year_id"], sc)
    return sc


@router.route("POST", "/api/assignments")
def api_assignment_create(req):
    need_manage(req)
    d = req.json()
    cid = int(d["class_id"])
    ids = d.get("subject_ids") or [d.get("subject_id")]
    n = 0
    for sbid in ids:
        if not sbid:
            continue
        sb = db().one("SELECT * FROM subjects WHERE id=?", (int(sbid),))
        ev = d.get("eval_type") or (sb and sb["eval_type"]) or "points"
        if sb and sb["category"] in G.ATTEND_CATEGORIES:
            ev = "attend"
        try:
            insert("assignments", {"class_id": cid, "subject_id": int(sbid), "teacher_id": d.get("teacher_id") or None,
                                   "group_name": (d.get("group_name") or "").strip(), "hours": d.get("hours") or 1,
                                   "eval_type": ev, "scheme": _scheme_arg(d, cid)})
            n += 1
        except Exception:
            pass
    return {"added": n}


@router.route("POST", "/api/classes/:cid/autoload")
def api_class_autoload(req, cid):
    """Добавить в класс предметы типового учебного плана по его параллели."""
    need_manage(req)
    cid = int(cid)
    c = db().one("SELECT * FROM classes WHERE id=?", (cid,))
    need(c, "Класс не найден", 404)
    from .db import SUBJECT_SHORT
    names = plans.subjects_for_grade(c["grade"])
    added = 0
    for nm in names:
        sb = SR.find_existing(db(), refs(), nm)     # 2.1: предмет со схожим названием (регистр, е/ё) повторно не создаётся
        if not sb:
            sid = db().ex("INSERT INTO subjects(name,short,sort,eval_type,category,ref_code) VALUES(?,?,?,?,'subject',?)",
                          (nm, SUBJECT_SHORT.get(nm, ""), 100, plans.eval_for(nm), _subject_ref_code(nm)))
            sb = {"id": sid, "eval_type": plans.eval_for(nm)}
        if db().one("SELECT 1 FROM assignments WHERE class_id=? AND subject_id=? AND group_name=''", (cid, sb["id"])):
            continue
        db().ex("INSERT INTO assignments(class_id,subject_id,teacher_id,group_name,hours,eval_type) VALUES(?,?,?,?,?,?)",
                (cid, sb["id"], c["teacher_id"], "", 1, sb["eval_type"]))
        added += 1
    db().audit(req.user, req.ip, "class_autoload", {"class": cid, "added": added})
    return {"added": added}


@router.route("PUT", "/api/assignments/:aid")
def api_assignment_put(req, aid):
    need_manage(req)
    d = req.json()
    data = pick(d, ["group_name", "hours", "eval_type"])
    if "teacher_id" in d:
        data["teacher_id"] = d["teacher_id"] or None
    if "scheme" in d:
        cur = db().one("SELECT class_id FROM assignments WHERE id=?", (int(aid),))
        need(cur, "Предмет не найден", 404)
        data["scheme"] = _scheme_arg(d, cur["class_id"])
    update("assignments", int(aid), data)
    if "student_ids" in d:
        with db().tx():
            db().ex("DELETE FROM assignment_students WHERE assignment_id=?", (int(aid),))
            for sid in d["student_ids"] or []:
                db().ex("INSERT INTO assignment_students(assignment_id,student_id) VALUES(?,?)", (int(aid), int(sid)))
    return {"ok": True}


@router.route("POST", "/api/assignments/:aid/split")
def api_assignment_split(req, aid):
    """1.5.1: разделить предмет класса на подгруппы за одно действие.
    Первая подгруппа сохраняет существующую нагрузку (и уроки журнала), остальные создаются заново."""
    need_manage(req)
    a = db().one("SELECT * FROM assignments WHERE id=?", (int(aid),))
    need(a, "Не найдено", 404)
    groups = (req.json().get("groups") or [])
    need(2 <= len(groups) <= 6, "Подгрупп должно быть от 2 до 6", 400)
    class_ids = set(s["id"] for s in R.class_students(db(), a["class_id"]))
    seen = set()
    for g in groups:
        need((g.get("name") or "").strip(), "Укажите название каждой подгруппы", 400)
        ids = set(int(x) for x in g.get("student_ids") or [])
        need(ids, "В подгруппе «%s» нет учащихся" % g["name"], 400)
        need(ids <= class_ids, "В составе есть учащиеся не из этого класса", 400)
        need(not (ids & seen), "Один учащийся указан в двух подгруппах", 400)
        seen |= ids
    need(seen == class_ids, "Распределены не все учащиеся: не хватает %d" % len(class_ids - seen), 400)
    need(len(set(g["name"].strip().lower() for g in groups)) == len(groups), "Названия подгрупп должны различаться", 400)
    out = []
    with db().tx():
        for i, g in enumerate(groups):
            tid = g.get("teacher_id") or None
            if i == 0:
                update("assignments", a["id"], {"group_name": g["name"].strip()[:60], "teacher_id": tid})
                cur = a["id"]
            else:
                cur = insert("assignments", {"class_id": a["class_id"], "subject_id": a["subject_id"], "teacher_id": tid,
                                             "group_name": g["name"].strip()[:60], "hours": a["hours"], "eval_type": a["eval_type"]})
            db().ex("DELETE FROM assignment_students WHERE assignment_id=?", (cur,))
            for sid in g["student_ids"]:
                db().ex("INSERT INTO assignment_students(assignment_id,student_id) VALUES(?,?)", (cur, int(sid)))
            out.append(cur)
    db().audit(req.user, req.ip, "assignment_split", {"assignment": a["id"], "groups": len(groups)})
    return {"ids": out, "lessons_in_first": db().val("SELECT COUNT(*) FROM lessons WHERE assignment_id=?", (a["id"],))}


@router.route("DELETE", "/api/assignments/:aid")
def api_assignment_del(req, aid):
    need_manage(req)
    n = db().val("SELECT COUNT(*) FROM lessons WHERE assignment_id=?", (int(aid),))
    need(n == 0 or req.arg("force"), "По предмету уже есть записи в журнале. Удаление сотрёт все отметки.", 409)
    db().ex("DELETE FROM assignments WHERE id=?", (int(aid),))
    db().audit(req.user, req.ip, "assignment_deleted", aid)
    return {"ok": True}


# ================================================================ журнал
def _extract_list(a, period, student_ids):
    """Выписки учащихся по этому предмету, попавшие в период журнала (для списка под таблицей)."""
    if not period:
        return []
    kinds = [k for k, _ in G.period_kinds(eff_scheme(a))]
    out = {}
    for r in db().q("SELECT e.id, e.student_id, e.institution, e.date_from, e.date_to, m.value FROM extract_marks m "
                    "JOIN extracts e ON e.id=m.extract_id WHERE m.assignment_id=? ORDER BY e.date_to, e.id, m.id", (a["id"],)):
        if r["student_id"] not in student_ids:
            continue
        p = period_for_extract(a["year_id"], kinds, r["date_to"], r["date_from"])
        if p and p["id"] == period["id"]:
            e = out.setdefault(r["id"], {"id": r["id"], "student_id": r["student_id"], "institution": r["institution"],
                                         "date_from": r["date_from"], "date_to": r["date_to"], "values": []})
            e["values"].append(r["value"])
    return list(out.values())


@router.route("GET", "/api/journal/:aid")
def api_journal(req, aid):
    aid = int(aid)
    a = get_assignment(aid)
    subs = sub_dates(req.user, aid)
    need(auth.can_view_class(db(), req.user, a["class_id"]) or subs)
    month = req.arg("month")
    args = [aid]
    sql = "SELECT * FROM lessons WHERE assignment_id=? "
    if month:       # журнал ФЗ и ОпИ — по месяцам, включая каникулы
        need(re.match(r"^\d{4}-\d{2}$", month), "Неверный месяц", 400)
        p = None
        sql += "AND substr(date,1,7)=? "
        args.append(month)
    else:
        sch = eff_scheme(a)
        kind = req.arg("period") or ("h1" if sch == "halves" else "q1")
        if kind not in [k for k, _ in G.period_kinds(sch)]:
            kind = G.period_kinds(sch)[0][0]
        p = db().one("SELECT * FROM periods WHERE year_id=? AND kind=?", (a["year_id"], kind))
        if p and p["start_date"] and p["end_date"]:
            sql += "AND date>=? AND date<=? "
            args += [p["start_date"], p["end_date"]]
    lessons = db().q(sql + "ORDER BY date, num, id", args)
    if lessons:
        subs_info = dict((r["id"], r) for r in db().q(
            "SELECT s.id, st.last_name, st.first_name, st.middle_name FROM substitutions s LEFT JOIN staff st ON st.id=s.substitute_id "
            "WHERE s.assignment_id=?", (aid,)))
        for l in lessons:
            si = subs_info.get(l.get("sub_id"))
            l["sub_teacher"] = R.staff_short(si) if si else ""
    rl = R.rules(db())
    studs = R.assignment_students(db(), a, include_left=bool(rl.get("show_left_students")))
    lids = [l["id"] for l in lessons]
    marks = {}
    if lids:
        dates = dict((l["id"], l["date"]) for l in lessons)
        day_reason = dict(((r["student_id"], r["date"]), r["reason"]) for r in db().q(
            "SELECT student_id, date, reason FROM absence_days WHERE date>=? AND date<=?",
            (min(dates.values()), max(dates.values()))))
        for m in db().q("SELECT lesson_id, student_id, value, reason FROM marks WHERE lesson_id IN (%s)" % ",".join("?" * len(lids)), lids):
            v = m["value"]
            if v == G.ABSENT:
                rs = day_reason.get((m["student_id"], dates[m["lesson_id"]])) or m["reason"] or ""
                v += rs if rs in REASONS else ""
            marks["%d_%d" % (m["lesson_id"], m["student_id"])] = v
    finals = {}
    for f in db().q("SELECT student_id, kind, value, excused FROM final_marks WHERE assignment_id=?", (aid,)):
        finals["%d_%s" % (f["student_id"], f["kind"])] = {"value": f["value"], "excused": f["excused"]}
    sugg = {}
    ext = extract_values(a, set(s["id"] for s in studs), p) if p else {}
    for s in studs:
        vals = [marks.get("%d_%d" % (l["id"], s["id"])) for l in lessons]
        vals = [v for v in vals if v] + ext.get(s["id"], [])
        sugg[s["id"]] = G.suggest_period_mark(vals, a["hours"], rl)
    can_edit = auth.can_edit_assignment(db(), req.user, aid)
    skinds = [k for k, _ in G.period_kinds(eff_scheme(a))]
    periods = [x for x in db().q("SELECT * FROM periods WHERE year_id=? ORDER BY id", (a["year_id"],)) if x["kind"] in skinds]
    periods.sort(key=lambda x: skinds.index(x["kind"]))
    labels = sorted(set(s.get("class_label") for s in studs if s.get("class_label")))
    if a.get("is_attend") and len(labels) > 1:
        a["class_name"] = "сборная: " + ", ".join(labels[:4]) + ("…" if len(labels) > 4 else "")
    return {"assignment": a, "period": p, "periods": periods, "lessons": lessons, "month": month,
            "sub_dates": sorted(subs) if not can_edit else [], "reasons": REASONS,
            "students": [{"id": s["id"], "name": R.fio(s), "pe_group": s.get("pe_group", ""), "left": s.get("left", False),
                          "date_out": s.get("date_out") or "", "class": s.get("class_label", "")} for s in studs],
            "multi_class": len(set(s.get("class_label") for s in studs)) > 1,
            "custom_order": bool(db().val("SELECT 1 FROM journal_order WHERE assignment_id=? LIMIT 1", (aid,))),
            "can_order": can_edit and not bool(p and p["locked"] and not auth.can_admin(req.user)) or auth.can_admin(req.user),
            "marks": marks, "finals": finals, "suggest": sugg, "can_edit": can_edit,
            "pcs": v174.journal_info(a, lessons), "can_dual": v174.can_toggle_dual(req.user, a),
            "scheme": eff_scheme(a), "extracts": ext, "extract_list": _extract_list(a, p, set(s["id"] for s in studs)),
            "locked": bool(p and p["locked"]) and not auth.can_admin(req.user),
            **v20.journal_extras(req.user, a, lessons, studs)}


@router.route("PUT", "/api/assignments/:aid/order")
def api_order_put(req, aid):
    """Ручной порядок учащихся в журнале этой нагрузки (кружка): {student_ids: [...]} — полный список в нужном порядке."""
    aid = int(aid)
    a = get_assignment(aid)
    need(auth.can_edit_assignment(db(), req.user, aid) or auth.can_admin(req.user), "Нет прав на изменение порядка")
    ids = [int(x) for x in (req.json().get("student_ids") or [])]
    allowed = set(s["id"] for s in R.assignment_students(db(), a, include_left=True))
    need(ids and set(ids) <= allowed, "В списке есть учащиеся не из этого журнала", 400)
    rest = [s["id"] for s in R.assignment_students(db(), a, include_left=True) if s["id"] not in set(ids)]
    with db().tx():
        db().ex("DELETE FROM journal_order WHERE assignment_id=?", (aid,))
        for i, sid in enumerate(ids + rest):
            db().ex("INSERT INTO journal_order(assignment_id,student_id,pos) VALUES(?,?,?)", (aid, sid, i))
    db().audit(req.user, req.ip, "journal_order", {"assignment": aid})
    return {"ok": True}


@router.route("DELETE", "/api/assignments/:aid/order")
def api_order_reset(req, aid):
    """«По алфавиту»: сбросить ручной порядок — автоматическая сортировка по ФИО."""
    aid = int(aid)
    get_assignment(aid)
    need(auth.can_edit_assignment(db(), req.user, aid) or auth.can_admin(req.user), "Нет прав на изменение порядка")
    db().ex("DELETE FROM journal_order WHERE assignment_id=?", (aid,))
    return {"ok": True}


# ---- кружки и факультативы с учащимися из разных классов (1.6.1)
@router.route("GET", "/api/clubs/roster")
def api_clubs_roster(req):
    """Все классы года со списками учащихся — для выбора состава кружка/факультатива."""
    need_manage(req)
    y = year_arg(req)
    out = []
    for c in db().q("SELECT * FROM classes WHERE year_id=? ORDER BY grade, letter", (y,)):
        out.append({"id": c["id"], "name": R.class_name(c),
                    "students": [{"id": s["id"], "name": R.fio(s)} for s in R.class_students(db(), c["id"])]})
    return {"classes": out}


@router.route("POST", "/api/clubs")
def api_club_create(req):
    """Новый кружок/факультатив: предмет категории ФЗ или ОпИ, руководитель и состав из учащихся любых классов года."""
    need_manage(req)
    d = req.json()
    sb = db().one("SELECT * FROM subjects WHERE id=?", (int(d.get("subject_id") or 0),))
    need(sb and sb["category"] in G.ATTEND_CATEGORIES, "Выберите предмет категории «ФЗ» или «ОпИ»", 400)
    ids = [int(x) for x in (d.get("student_ids") or [])]
    need(ids, "Выберите учащихся", 400)
    y = year_arg(req)
    rows = db().q("SELECT cs.student_id, cs.class_id FROM class_students cs JOIN classes c ON c.id=cs.class_id WHERE c.year_id=? "
                  "AND cs.student_id IN (%s) ORDER BY cs.class_id" % ",".join("?" * len(ids)), [y] + ids)
    found = {}
    for r in rows:
        found.setdefault(r["student_id"], r["class_id"])
    need(set(found) == set(ids), "Некоторые учащиеся не числятся в классах этого учебного года", 400)
    home = int(d["class_id"]) if d.get("class_id") else found[ids[0]]
    need(db().val("SELECT 1 FROM classes WHERE id=? AND year_id=?", (home, y)), "Класс не найден", 404)
    aid = insert("assignments", {"class_id": home, "subject_id": sb["id"], "teacher_id": d.get("teacher_id") or None,
                                 "group_name": (d.get("group_name") or "").strip(), "hours": d.get("hours") or 1, "eval_type": "attend"})
    with db().tx():
        for sid in ids:
            db().ex("INSERT OR IGNORE INTO assignment_students(assignment_id,student_id) VALUES(?,?)", (aid, sid))
    db().audit(req.user, req.ip, "club_created", {"id": aid, "students": len(ids)})
    return {"id": aid}


@router.route("POST", "/api/journal/:aid/lessons")
def api_lesson_create(req, aid):
    aid = int(aid)
    a = get_assignment(aid)
    need_journal_for(a)
    d = req.json()
    date = d.get("date") or time.strftime("%Y-%m-%d")
    need(can_edit_on(req.user, aid, date), "Нет доступа к журналу на эту дату")
    need(not locked_date(a["class_id"], date) or auth.can_admin(req.user), "Период закрыт для редактирования", 400)
    num = db().val("SELECT COUNT(*) FROM lessons WHERE assignment_id=? AND date=?", (aid, date)) + 1
    topic = d.get("topic", "")
    if "ktp_id" in d:
        kid = _ktp_item_id(aid, d.get("ktp_id"))
    else:   # вызов без выбора темы: взять следующую тему из КТП
        nxt = _ktp_next(aid) if not topic else None
        kid = nxt["id"] if nxt else None
    homework = d.get("homework")
    if kid:
        k = db().one("SELECT topic, homework FROM ktp WHERE id=?", (kid,))
        topic = topic or k["topic"] or ""
        if homework is None:          # не задано в запросе — из КТП
            homework = k["homework"] or ""
    sub = db().one("SELECT id FROM substitutions WHERE assignment_id=? AND date=? ORDER BY lesson_no LIMIT 1", (aid, date))
    lid = insert("lessons", {"assignment_id": aid, "date": date, "num": num, "topic": topic,
                             "homework": homework or "", "work_type": d.get("work_type", ""), "ktp_id": kid,
                             "sub_id": sub["id"] if sub and not auth.can_edit_assignment(db(), req.user, aid) else
                             (int(d["sub_id"]) if str(d.get("sub_id") or "").isdigit() else None)})
    return {"id": lid}


@router.route("PUT", "/api/lessons/:lid")
def api_lesson_put(req, lid):
    l = db().one("SELECT * FROM lessons WHERE id=?", (int(lid),))
    need(l, "Урок не найден", 404)
    a = get_assignment(l["assignment_id"])
    raw = req.json()
    need(can_edit_on(req.user, a["id"], l["date"]) and can_edit_on(req.user, a["id"], raw.get("date") or l["date"]))
    d = pick(raw, ["date", "topic", "homework", "work_type"])
    if "ktp_id" in raw:
        d["ktp_id"] = _ktp_item_id(a["id"], raw.get("ktp_id"))
    for dt in [l["date"], d.get("date") or l["date"]]:
        need(not locked_date(a["class_id"], dt) or auth.can_admin(req.user), "Период закрыт для редактирования", 400)
    update("lessons", int(lid), d)
    return {"ok": True}


@router.route("DELETE", "/api/lessons/:lid")
def api_lesson_del(req, lid):
    l = db().one("SELECT * FROM lessons WHERE id=?", (int(lid),))
    need(l, "Урок не найден", 404)
    a = get_assignment(l["assignment_id"])
    need(can_edit_on(req.user, a["id"], l["date"]))
    need(not locked_date(a["class_id"], l["date"]) or auth.can_admin(req.user), "Период закрыт для редактирования", 400)
    db().ex("DELETE FROM lessons WHERE id=?", (int(lid),))
    db().audit(req.user, req.ip, "lesson_deleted", l)
    return {"ok": True}


def _student_left(student_id, a):
    """Выбыл ли учащийся (дата выбытия в классе этого учебного года)."""
    r = db().val("SELECT cs.date_out FROM class_students cs JOIN classes c ON c.id=cs.class_id WHERE cs.student_id=? AND c.year_id=? "
                 "ORDER BY (cs.class_id=?) DESC LIMIT 1", (student_id, a["year_id"], a["class_id"]))
    return bool(r)


@router.route("POST", "/api/marks")
def api_marks(req):
    """Сохранить текущие отметки: {items:[{lesson_id, student_id, value}]}"""
    items = req.json().get("items") or []
    cache = {}
    saved = []
    with db().tx():
        for it in items:
            lid = int(it["lesson_id"])
            if lid not in cache:
                l = db().one("SELECT * FROM lessons WHERE id=?", (lid,))
                need(l, "Урок не найден", 404)
                a = get_assignment(l["assignment_id"])
                need_journal_for(a)
                need(can_edit_on(req.user, a["id"], l["date"]))
                need(not locked_date(a["class_id"], l["date"]) or auth.can_admin(req.user), "Период закрыт для редактирования", 400)
                cache[lid] = a
            a = cache[lid]
            need(not _student_left(int(it["student_id"]), a) or auth.can_admin(req.user),
                 "Учащийся выбыл из школы: отметки ему не выставляются", 400)
            raw, reason = split_absent(it.get("value"))
            if a.get("is_attend"):
                v = G.normalize(raw, "attend")
            else:
                v = G.normalize(raw, "current", dual=bool(a.get("dual")))
            if v != G.ABSENT:
                reason = ""
            if v and a["eval_type"] == "pass" and G.has_points(v):
                raise ApiError(400, "По предмету «{}» ведётся зачётная система (зач./незач.)".format(a["subject"]))
            if v and a["eval_type"] == "none" and v != G.ABSENT:
                raise ApiError(400, "По предмету «{}» отметки не выставляются (только пропуски «н»)".format(a["subject"]))
            if v:
                db().ex("INSERT INTO marks(lesson_id,student_id,value,reason,updated_by,updated_at) VALUES(?,?,?,?,?,?) "
                        "ON CONFLICT(lesson_id,student_id) DO UPDATE SET value=excluded.value, reason=excluded.reason, "
                        "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                        (lid, int(it["student_id"]), v, reason or "", req.user["id"], now()))
            else:
                db().ex("DELETE FROM marks WHERE lesson_id=? AND student_id=?", (lid, int(it["student_id"])))
            shown = v
            if v == G.ABSENT:
                ld = db().val("SELECT date FROM lessons WHERE id=?", (lid,))
                dr = db().val("SELECT reason FROM absence_days WHERE student_id=? AND date=?", (int(it["student_id"]), ld))
                shown = v + ((dr or reason or "") if (dr or reason or "") in REASONS else "")
            saved.append({"lesson_id": lid, "student_id": int(it["student_id"]), "value": shown})
    if items:
        db().audit(req.user, req.ip, "marks_saved", saved[:50])
    return {"saved": saved}


# ================================================================ итоговые отметки
@router.route("GET", "/api/finals/:aid")
def api_finals(req, aid):
    aid = int(aid)
    a = get_assignment(aid)
    need(auth.can_view_class(db(), req.user, a["class_id"]))
    y = db().one("SELECT * FROM years WHERE id=?", (a["year_id"],))
    sch = eff_scheme(a, y)
    kinds = G.all_kinds(sch)
    pkinds = [k for k, _ in G.period_kinds(sch)]
    studs = R.assignment_students(db(), a)
    fm = {}
    for f in db().q("SELECT * FROM final_marks WHERE assignment_id=?", (aid,)):
        fm.setdefault(f["student_id"], {})[f["kind"]] = {"value": f["value"], "excused": f["excused"]}
    rl = R.rules(db())
    periods = {p["kind"]: p for p in db().q("SELECT * FROM periods WHERE year_id=?", (a["year_id"],))}
    rows = []
    for s in studs:
        sf = fm.get(s["id"], {})
        sugg = {}
        for k in pkinds:
            p = periods.get(k)
            if p and p["start_date"]:
                vals = [r["value"] for r in db().q(
                    "SELECT m.value FROM marks m JOIN lessons l ON l.id=m.lesson_id WHERE l.assignment_id=? AND m.student_id=? "
                    "AND l.date>=? AND l.date<=? ORDER BY l.date", (aid, s["id"], p["start_date"], p["end_date"]))]
                vals += extract_values(a, {s["id"]}, p).get(s["id"], [])
                sugg[k] = G.suggest_period_mark(vals, a["hours"], rl)
        sugg["year"] = G.suggest_year_mark([sf.get(k, {}) for k in pkinds], rl)
        fin = G.suggest_final_mark(sf.get("year", {}).get("value"), sf.get("exam", {}).get("value"))
        if fin:
            sugg["final"] = fin
        rows.append({"id": s["id"], "name": R.fio(s), "finals": sf, "suggest": sugg})
    return {"assignment": a, "kinds": [{"kind": k, "name": n, "locked": bool(periods.get(k, {}).get("locked"))} for k, n in kinds],
            "rows": rows, "can_edit": auth.can_edit_finals(db(), req.user, aid, a["class_id"]), "is_admin": auth.can_admin(req.user),
            "can_dual": v174.can_toggle_dual(req.user, a)}


@router.route("POST", "/api/finals")
def api_finals_save(req):
    """{items:[{assignment_id, student_id, kind, value, excused}]}"""
    items = req.json().get("items") or []
    valid = set(k for k, _ in G.all_kinds("quarters") + G.period_kinds("halves"))
    saved = []
    with db().tx():
        for it in items:
            a = get_assignment(int(it["assignment_id"]))
            need(auth.can_edit_finals(db(), req.user, a["id"], a["class_id"]),
                 "Отметки по предмету «{}» может выставлять учитель предмета или классный руководитель".format(a["subject"]))
            kind = it.get("kind")
            need(kind in valid, "Неверный вид отметки", 400)
            need(kind in [k for k, _ in G.all_kinds(eff_scheme(a))], "По предмету «{}» аттестация ведётся по {}".format(
                a["subject"], "четвертям" if eff_scheme(a) == "quarters" else "полугодиям"), 400)
            need(not locked_kind(a["class_id"], kind) or auth.can_admin(req.user), "Период «{}» закрыт".format(G.kind_name(kind)), 400)
            v = G.normalize(it.get("value"), "final", dual=bool(a.get("dual")))
            if v and a["eval_type"] == "pass" and G.has_points(v):
                raise ApiError(400, "По предмету «{}» ведётся зачётная система".format(a["subject"]))
            if v:
                db().ex("INSERT INTO final_marks(assignment_id,student_id,kind,value,excused,updated_by,updated_at) VALUES(?,?,?,?,?,?,?) "
                        "ON CONFLICT(assignment_id,student_id,kind) DO UPDATE SET value=excluded.value, excused=excluded.excused, "
                        "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                        (a["id"], int(it["student_id"]), kind, v, 1 if it.get("excused") else 0, req.user["id"], now()))
            else:
                db().ex("DELETE FROM final_marks WHERE assignment_id=? AND student_id=? AND kind=?", (a["id"], int(it["student_id"]), kind))
            saved.append({"assignment_id": a["id"], "student_id": int(it["student_id"]), "kind": kind, "value": v})
    db().audit(req.user, req.ip, "finals_saved", items[:50])
    return {"ok": True, "saved": saved}


# ================================================================ выписки оценок (санаторий, больница)
def _extract_json(e):
    marks = db().q("SELECT m.id, m.assignment_id, m.value, sb.name AS subject FROM extract_marks m JOIN assignments a ON a.id=m.assignment_id "
                   "JOIN subjects sb ON sb.id=a.subject_id WHERE m.extract_id=? ORDER BY sb.sort, sb.name, m.id", (e["id"],))
    subj = {}
    for m in marks:
        subj.setdefault(m["assignment_id"], {"assignment_id": m["assignment_id"], "subject": m["subject"], "values": []})["values"].append(m["value"])
    return {"id": e["id"], "student_id": e["student_id"], "institution": e["institution"], "date_from": e["date_from"],
            "date_to": e["date_to"], "note": e["note"] or "", "subjects": list(subj.values())}


@router.route("GET", "/api/students/:sid/extracts")
def api_extracts(req, sid):
    sid = int(sid)
    cl = db().one("SELECT class_id FROM class_students WHERE student_id=? ORDER BY (date_out='' OR date_out IS NULL) DESC, class_id DESC LIMIT 1", (sid,))
    need(cl and auth.can_view_class(db(), req.user, cl["class_id"]))
    out = []
    for e in db().q("SELECT * FROM extracts WHERE student_id=? ORDER BY date_from, id", (sid,)):
        out.append(_extract_json(e))
    return {"items": out}


def _extract_marks_in(d, student_id, user):
    """Проверить и разобрать оценки выписки: [{assignment_id, values: "6 6 5" | [..]}] -> [(assignment, [values])]."""
    rl = R.rules(db())
    res = []
    for it in d.get("marks") or []:
        a = get_assignment(int(it["assignment_id"]))
        need(auth.can_edit_finals(db(), user, a["id"], a["class_id"]),
             "Отметки по предмету «{}» может вносить учитель предмета или классный руководитель".format(a["subject"]), 403)
        need(a["eval_type"] == "points", "По предмету «{}» отметки баллами не ставятся".format(a["subject"]), 400)
        grp = set(r["student_id"] for r in db().q("SELECT student_id FROM assignment_students WHERE assignment_id=?", (a["id"],)))
        need(not grp or student_id in grp, "Учащийся не входит в группу по предмету «{}»".format(a["subject"]), 400)
        vals = it.get("values") or []
        if isinstance(vals, str):
            vals = re.split(r"[\s,;]+", vals.strip())
        vals = [str(v).strip() for v in vals if str(v).strip()]
        for k, v in enumerate(vals):
            if a.get("dual") and G.DUAL_RE.match(v.replace(",", ".")):
                vals[k] = v = "%d/%d" % (G.parse_dual(v) or (0, 0))
            need(G.has_points(v), "Отметка «{}» по предмету «{}»: допустимы баллы 1–{}{}".format(
                v, a["subject"], G.MAX, " или двойная отметка 9/8" if a.get("dual") else ""), 400)
        if vals:
            res.append((a, vals))
    return res


def _extract_check(d):
    inst = (d.get("institution") or "").strip()
    df, dt = (d.get("date_from") or "").strip(), (d.get("date_to") or "").strip()
    need(inst, "Укажите учреждение (санаторий, больница…)", 400)
    need(re.match(r"^\d{4}-\d{2}-\d{2}$", df) and re.match(r"^\d{4}-\d{2}-\d{2}$", dt), "Укажите период выписки (даты «с» и «по»)", 400)
    need(df <= dt, "Дата «с» позже даты «по»", 400)
    return inst, df, dt


def _extract_period_locked(a, dt, df, user):
    sch = [k for k, _ in G.period_kinds(eff_scheme(a))]
    p = period_for_extract(a["year_id"], sch, dt, df)
    need(not (p and p["locked"]) or auth.can_admin(user), "Период «{}» закрыт".format(p["name"] if p else ""), 400)


@router.route("POST", "/api/extracts")
def api_extract_create(req):
    """Выписка оценок: {student_id, institution, date_from, date_to, note, marks:[{assignment_id, values:"6 6 5"}]}.
    Не привязана к дате урока; учитывается при выставлении отметки за тот период, в который попадает дата «по»."""
    d = req.json()
    sid = int(d["student_id"])
    need(db().one("SELECT 1 AS x FROM students WHERE id=?", (sid,)), "Учащийся не найден", 404)
    inst, df, dt = _extract_check(d)
    marks = _extract_marks_in(d, sid, req.user)
    need(marks, "Внесите хотя бы одну отметку", 400)
    with db().tx():
        for a, _v in marks:
            _extract_period_locked(a, dt, df, req.user)
        eid = insert("extracts", {"student_id": sid, "institution": inst, "date_from": df, "date_to": dt,
                                  "note": (d.get("note") or "").strip(), "created_by": req.user["id"], "created_at": now()})
        for a, vals in marks:
            for v in vals:
                db().ex("INSERT INTO extract_marks(extract_id,assignment_id,value) VALUES(?,?,?)", (eid, a["id"], v))
    db().audit(req.user, req.ip, "extract_added", {"student": sid, "id": eid, "from": df, "to": dt})
    return _extract_json(db().one("SELECT * FROM extracts WHERE id=?", (eid,)))


def _extract_owned(req, eid):
    e = db().one("SELECT * FROM extracts WHERE id=?", (int(eid),))
    need(e, "Выписка не найдена", 404)
    rows = db().q("SELECT DISTINCT a.id, a.class_id FROM extract_marks m JOIN assignments a ON a.id=m.assignment_id WHERE m.extract_id=?", (e["id"],))
    ok = auth.can_admin(req.user) or e["created_by"] == req.user["id"] or \
        (rows and all(auth.can_edit_finals(db(), req.user, r["id"], r["class_id"]) for r in rows))
    need(ok, "Нет прав на изменение выписки", 403)
    return e


@router.route("PUT", "/api/extracts/:eid")
def api_extract_put(req, eid):
    e = _extract_owned(req, eid)
    d = req.json()
    inst, df, dt = _extract_check(d)
    marks = _extract_marks_in(d, e["student_id"], req.user)
    need(marks, "Внесите хотя бы одну отметку", 400)
    with db().tx():
        for a, _v in marks:
            _extract_period_locked(a, dt, df, req.user)
        update("extracts", e["id"], {"institution": inst, "date_from": df, "date_to": dt, "note": (d.get("note") or "").strip()})
        db().ex("DELETE FROM extract_marks WHERE extract_id=?", (e["id"],))
        for a, vals in marks:
            for v in vals:
                db().ex("INSERT INTO extract_marks(extract_id,assignment_id,value) VALUES(?,?,?)", (e["id"], a["id"], v))
    db().audit(req.user, req.ip, "extract_changed", {"id": e["id"]})
    return _extract_json(db().one("SELECT * FROM extracts WHERE id=?", (e["id"],)))


@router.route("DELETE", "/api/extracts/:eid")
def api_extract_delete(req, eid):
    e = _extract_owned(req, eid)
    db().ex("DELETE FROM extracts WHERE id=?", (e["id"],))
    db().audit(req.user, req.ip, "extract_deleted", {"id": e["id"], "student": e["student_id"]})
    return {"ok": True}


# ================================================================ ведомость класса (ввод)
@router.route("GET", "/api/sheet/:cid")
def api_sheet(req, cid):
    """Ведомость для ввода отметок за период: учащиеся × предметы + поведение."""
    cid = int(cid)
    need(auth.can_view_class(db(), req.user, cid))
    kind = req.arg("kind") or "q1"
    c = R.get_class(db(), cid)
    y = R.year_of_class(db(), cid)
    studs = R.class_students(db(), cid)
    asg = R.class_assignments(db(), cid, graded_only=True)
    groups = {}
    for a in asg:
        groups[a["id"]] = set(r["student_id"] for r in db().q("SELECT student_id FROM assignment_students WHERE assignment_id=?", (a["id"],)))
    subjects, order = {}, []
    for a in asg:
        if a["subject_id"] not in subjects:
            subjects[a["subject_id"]] = {"subject_id": a["subject_id"], "name": a["subject"], "short": a["short"] or a["subject"],
                                         "eval_type": a["eval_type"], "teachers": [], "editable": False,
                                         "kinds": [k for k, _ in G.all_kinds(eff_scheme(a, y))]}
            order.append(a["subject_id"])
        sb = subjects[a["subject_id"]]
        t = R.teacher_of(a)
        if t and t not in sb["teachers"]:
            sb["teachers"].append(t)
    cellaid = {}
    for s in studs:
        for a in asg:
            key = "%d_%d" % (s["id"], a["subject_id"])
            g = groups[a["id"]]
            if g and s["id"] in g:
                cellaid[key] = a["id"]
            elif not g and key not in cellaid:
                cellaid[key] = a["id"]
    editable = [a["id"] for a in asg if auth.can_edit_finals(db(), req.user, a["id"], cid)]
    for a in asg:
        if a["id"] in editable:
            subjects[a["subject_id"]]["editable"] = True
    cells = {}
    for f in db().q("SELECT f.student_id, a.subject_id, f.value, f.excused FROM final_marks f JOIN assignments a ON a.id=f.assignment_id "
                    "WHERE a.class_id=? AND f.kind=?", (cid, kind)):
        cells["%d_%d" % (f["student_id"], f["subject_id"])] = {"value": f["value"], "excused": f["excused"]}
    beh = {}
    has_beh = kind not in ("exam", "final")
    if has_beh:
        beh = {str(r["student_id"]): r["value"] for r in db().q("SELECT student_id,value FROM behavior WHERE class_id=? AND kind=?", (cid, kind))}
    p = db().one("SELECT * FROM periods WHERE year_id=? AND kind=?", (y["id"], kind)) if y else None
    return {"class": c, "kind": kind, "kind_name": G.kind_name(kind), "kinds": [{"kind": k, "name": n} for k, n in R.year_kinds(db(), y)],
            "students": [{"id": s["id"], "name": R.fio(s)} for s in studs],
            "subjects": [subjects[i] for i in order], "cellaid": cellaid, "editable": editable, "cells": cells,
            "behavior": beh, "has_behavior": has_beh, "can_behavior": has_beh and auth.can_edit_behavior(db(), req.user, cid),
            "locked": bool(p and p["locked"]) and not auth.can_admin(req.user),
            "school": R.school_name(db()), "year": y["name"] if y else ""}


def _split_fio_lines(text):
    import re
    out = []
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*\d+[.)]?\s+", "", line.replace("\t", " ")).strip()
        line = re.sub(r"\s+", " ", line)
        if not line:
            continue
        parts = line.split(" ")
        rec = {"last_name": parts[0], "first_name": parts[1] if len(parts) > 1 else "",
               "middle_name": " ".join(parts[2:]) if len(parts) > 2 else ""}
        out.append(rec)
    return out


@router.route("POST", "/api/classes/:cid/import_text")
def api_import_text(req, cid):
    """Добавить учащихся из текста: по одному в строке «Фамилия Имя Отчество»."""
    cid = int(cid)
    need(auth.can_edit_class(db(), req.user, cid))
    d = req.json()
    recs = _split_fio_lines(d.get("text"))
    need(recs, "Список пуст", 400)
    if d.get("preview"):
        return {"items": recs}
    existing = set((s["last_name"].lower(), (s["first_name"] or "").lower(), (s["middle_name"] or "").lower())
                   for s in R.class_students(db(), cid))
    added, skipped = 0, []
    with db().tx():
        for r in recs:
            key = (r["last_name"].lower(), r["first_name"].lower(), r["middle_name"].lower())
            if key in existing:
                skipped.append(" ".join(x for x in [r["last_name"], r["first_name"], r["middle_name"]] if x))
                continue
            existing.add(key)
            sid = insert("students", r)
            db().ex("INSERT INTO class_students(class_id,student_id,date_in) VALUES(?,?,?)",
                    (cid, sid, d.get("date_in") or time.strftime("%Y-%m-%d")))
            added += 1
    db().audit(req.user, req.ip, "students_pasted", {"class": cid, "n": added})
    return {"added": added, "skipped": skipped}


# ================================================================ поведение
@router.route("GET", "/api/behavior/:cid")
def api_behavior(req, cid):
    cid = int(cid)
    need(auth.can_view_class(db(), req.user, cid))
    y = R.year_of_class(db(), cid)
    kinds = G.period_kinds(y["scheme"]) + [("year", "Годовая")]
    studs = R.class_students(db(), cid)
    beh = {}
    for b in db().q("SELECT * FROM behavior WHERE class_id=?", (cid,)):
        beh["%d_%s" % (b["student_id"], b["kind"])] = b["value"]
    return {"kinds": [{"kind": k, "name": n} for k, n in kinds], "students": [{"id": s["id"], "name": R.fio(s), "year_result": s.get("year_result", "")} for s in studs],
            "values": beh, "can_edit": auth.can_edit_behavior(db(), req.user, cid),
            "can_result": auth.can_edit_class(db(), req.user, cid), "class": R.get_class(db(), cid)}


@router.route("POST", "/api/behavior")
def api_behavior_save(req):
    d = req.json()
    cid = int(d["class_id"])
    need(auth.can_edit_behavior(db(), req.user, cid), "Отметку по поведению выставляет классный руководитель или учительская")
    need(not locked_kind(cid, d["kind"]) or auth.can_admin(req.user), "Период закрыт", 400)
    v = G.normalize(d.get("value"), "behavior")
    if v:
        db().ex("INSERT INTO behavior(class_id,student_id,kind,value,updated_by,updated_at) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(class_id,student_id,kind) DO UPDATE SET value=excluded.value, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                (cid, int(d["student_id"]), d["kind"], v, req.user["id"], now()))
    else:
        db().ex("DELETE FROM behavior WHERE class_id=? AND student_id=? AND kind=?", (cid, int(d["student_id"]), d["kind"]))
    db().audit(req.user, req.ip, "behavior_saved", d)
    return {"value": v}


# ================================================================ отчёты
def _kind(req):
    k = req.arg("kind") or "q1"
    return k


@router.route("GET", "/api/reports/class_sheet")
def rep_class_sheet(req):
    cid = req.arg("class_id", cast=int)
    need(cid and auth.can_view_class(db(), req.user, cid))
    return table_response(req, R.class_sheet(db(), cid, _kind(req)))


@router.route("GET", "/api/reports/class_subjects")
def rep_class_subjects(req):
    cid = req.arg("class_id", cast=int)
    need(cid and auth.can_view_class(db(), req.user, cid))
    return table_response(req, R.class_subjects(db(), cid, _kind(req)))


@router.route("GET", "/api/reports/class_students")
def rep_class_students(req):
    cid = req.arg("class_id", cast=int)
    need(cid and auth.can_view_class(db(), req.user, cid))
    return table_response(req, R.class_students_report(db(), cid, _kind(req)))


@router.route("GET", "/api/reports/students_list")
def rep_students_list(req):
    cid = req.arg("class_id", cast=int)
    need(cid and auth.can_edit_class(db(), req.user, cid))
    db().audit(req.user, req.ip, "personal_data_export", {"class": cid})
    return table_response(req, R.students_list(db(), cid))


@router.route("GET", "/api/reports/attendance")
def rep_attendance(req):
    cid = req.arg("class_id", cast=int)
    need(cid and auth.can_view_class(db(), req.user, cid))
    return table_response(req, R.attendance(db(), cid, req.arg("from"), req.arg("to")))


@router.route("GET", "/api/reports/school")
def rep_school(req):
    need(auth.can_view_all(req.user))
    return table_response(req, R.school_summary(db(), year_arg(req), _kind(req)))


@router.route("GET", "/api/reports/parallel")
def rep_parallel(req):
    need(auth.can_view_all(req.user))
    return table_response(req, R.parallel_subjects(db(), year_arg(req), req.arg("grade", cast=int) or 1, _kind(req)))


@router.route("GET", "/api/reports/lists")
def rep_lists(req):
    need(auth.can_view_all(req.user))
    return table_response(req, R.lists_report(db(), year_arg(req), _kind(req)))


@router.route("GET", "/api/reports/school_subjects")
def rep_school_subjects(req):
    need(auth.can_view_all(req.user))
    return table_response(req, R.school_subjects(db(), year_arg(req), _kind(req)))


@router.route("GET", "/api/reports/levels_parallel")
def rep_levels_parallel(req):
    need(auth.can_view_all(req.user))
    return table_response(req, R.levels_by_parallel(db(), year_arg(req), _kind(req)))


@router.route("GET", "/api/reports/class_summary")
def rep_class_summary(req):
    """1.6.2: отметки по всем предметам за период, количественная характеристика, выделяющиеся отметки."""
    cid = req.arg("class_id", cast=int)
    need(cid, "Выберите класс", 400)
    need(auth.can_view_class(db(), req.user, cid))
    kind = req.arg("kind") or "q1"
    need(kind in [k for k, _ in G.period_kinds("quarters") + G.period_kinds("halves") + G.FINAL_KINDS], "Неверный период", 400)
    try:
        dev = float(req.arg("deviation") or 2)
    except ValueError:
        dev = 2
    dev = max(0.0, min(dev, G.MAX))
    if dev == int(dev):
        dev = int(dev)
    return table_response(req, R.class_summary(db(), cid, kind, dev, (req.arg("calc") or "1") != "0",
                                               "low" if req.arg("dir") == "low" else "both"))


@router.route("GET", "/api/reports/builder")
def rep_builder(req):
    """1.6.1: конструктор отчётов — тип, период, классы/параллели, предметы."""
    y = year_arg(req)
    rtype = req.arg("type") or "avg_class"
    need(rtype in dict(R.BUILDER_TYPES), "Неизвестный тип отчёта", 400)
    classes = db().q("SELECT id, grade FROM classes WHERE year_id=?", (y,))
    cids = [int(x) for x in (req.arg("classes") or "").split(",") if x.strip().isdigit()]
    grades = [int(x) for x in (req.arg("grades") or "").split(",") if x.strip().isdigit()]
    if grades:
        cids += [c["id"] for c in classes if c["grade"] in grades]
    cids = sorted(set(cids))
    cids = [c for c in cids if auth.can_view_class(db(), req.user, c)]
    need(cids or not (req.arg("classes") or req.arg("grades")), "Нет доступа к выбранным классам", 403)
    sids = [int(x) for x in (req.arg("subjects") or "").split(",") if x.strip().isdigit()]
    kind, df, dt, tp = req.arg("kind") or "", req.arg("date_from") or "", req.arg("date_to") or "", ""
    if kind and kind != "custom":
        p = db().one("SELECT * FROM periods WHERE year_id=? AND kind=?", (y, kind))
        if p:
            df, dt, tp = p["start_date"] or "", p["end_date"] or "", G.kind_name(kind)
    return table_response(req, R.builder_report(db(), y, rtype, cids, sids, df, dt, tp))


@router.route("GET", "/api/reports/clubs")
def rep_clubs(req):
    need(auth.can_view_all(req.user))
    cat = req.arg("category")
    need(cat in G.ATTEND_CATEGORIES, "Неверная категория", 400)
    return table_response(req, R.clubs_attendance(db(), year_arg(req), cat))


@router.route("GET", "/api/reports/teacher")
def rep_teacher(req):
    sid = req.arg("staff_id", cast=int) or req.user.get("staff_id")
    need(sid, "Пользователь не связан с сотрудником", 400)
    need(auth.can_view_all(req.user) or sid == req.user.get("staff_id"))
    return table_response(req, R.teacher_report(db(), sid, year_arg(req), _kind(req)))


@router.route("GET", "/api/reports/student")
def rep_student(req):
    sid = req.arg("student_id", cast=int)
    need(sid and db().one("SELECT 1 FROM students WHERE id=?", (sid,)), "Выберите учащегося", 400)
    yid = year_arg(req)
    cls = [r["class_id"] for r in db().q("SELECT cs.class_id FROM class_students cs JOIN classes c ON c.id=cs.class_id "
                                          "WHERE cs.student_id=? AND c.year_id=?", (sid, yid))]
    need(auth.can_view_all(req.user) or any(auth.can_view_class(db(), req.user, c) for c in cls))
    return table_response(req, R.student_card(db(), sid, yid))


# ------------------------------------------------ пакет для отдела образования
def _passport_sheet():
    school = db().get_setting("school", {}) or {}
    rows = []
    for group, fields in SCHOOL_FIELDS:
        for f in fields:
            rows.append([group, f, school.get(f, "")])
    return {"name": "Паспорт", "title": "Паспорт учреждения образования", "headers": ["Раздел", "Показатель", "Значение"],
            "rows": rows, "widths": [24, 52, 40]}


def _staff_sheet():
    rows = []
    for s in db().q("SELECT * FROM staff WHERE active=1 ORDER BY last_name"):
        rows.append([R.fio(s, True), s["position"], s["education"], s["category"], s["degree"], s["subjects_text"]])
    return {"name": "Педагоги", "title": "Педагогические работники",
            "headers": ["ФИО", "Должность", "Образование", "Категория", "Учёная степень", "Предметы"], "rows": rows,
            "widths": [34, 30, 20, 16, 14, 30]}


@router.route("GET", "/api/export/department")
def api_export_department(req):
    """Файл для передачи данных в отдел образования (без персональных данных учащихся)."""
    need(auth.can_view_all(req.user))
    yid = year_arg(req)
    y = db().one("SELECT * FROM years WHERE id=?", (yid,))
    kinds = [k for k, _ in G.all_kinds(y["scheme"])]
    fmt_ = req.arg("format") or "xlsx"
    if fmt_ == "json":
        pkg = {"format": "SchoolGrade-department", "version": 1, "app_version": APP_VERSION, "created": now(),
               "year": y["name"], "school": db().get_setting("school", {}) or {}, "kinds": {}}
        for k in kinds:
            pkg["kinds"][k] = {"school": R.school_summary(db(), yid, k),
                               "parallels": {str(g["grade"]): R.parallel_subjects(db(), yid, g["grade"], k)
                                             for g in db().q("SELECT DISTINCT grade FROM classes WHERE year_id=? ORDER BY grade", (yid,))},
                               "raw": _raw_counts(yid, k)}
        db().audit(req.user, req.ip, "department_export", "json")
        data = json.dumps(pkg, ensure_ascii=False, indent=1).encode("utf-8")
        name = (pkg["school"].get("Наименование") or "school").replace(" ", "_")
        return FileResponse(data, "{}_{}.sgdep.json".format(name, y["name"].replace("/", "-")), "application/json")
    sheets = [_passport_sheet(), _staff_sheet()]
    for k in kinds:
        rep = R.school_summary(db(), yid, k)
        rep["name"] = "Классы " + G.kind_name(k)
        sheets.append(rep)
    for k in kinds:
        for g in db().q("SELECT DISTINCT grade FROM classes WHERE year_id=? ORDER BY grade", (yid,)):
            rep = R.parallel_subjects(db(), yid, g["grade"], k)
            rep["name"] = "{} кл {}".format(g["grade"], G.kind_name(k))
            sheets.append(rep)
    db().audit(req.user, req.ip, "department_export", "xlsx")
    return FileResponse(xlsx.build(sheets), "Отдел_образования_{}.xlsx".format(y["name"].replace("/", "-")), XLSX_CT)


def _raw_counts(yid, kind):
    """Агрегаты для свода по району: по параллелям и предметам — количество отметок каждого балла."""
    out = {}
    for c in db().q("SELECT * FROM classes WHERE year_id=?", (yid,)):
        studs = set(s["id"] for s in R.class_students(db(), c["id"]))
        g = out.setdefault(str(c["grade"]), {"students": 0, "subjects": {}})
        g["students"] += len(studs)
        subs = {sb["subject_id"]: sb["subject"] for sb in R.subjects_of_class(db(), c["id"])}
        for (sid, subj), v in R.finals_map(db(), c["id"], kind).items():
            if sid in studs:
                d = g["subjects"].setdefault(subs.get(subj, "?"), {})
                d[v] = d.get(v, 0) + 1
    return out


def _parse_pkg(raw_bytes, fname=""):
    pkg = json.loads(raw_bytes.decode("utf-8"))
    if pkg.get("format") != "SchoolGrade-department":
        raise ApiError(400, "Файл {} не является пакетом SchoolGrade".format(fname))
    return pkg


def _build_merge(pkgs, kind):
    """Свод по списку пакетов школ: по учреждениям и по предметам."""
    rl = R.rules(db())
    schools, agg, parallels = [], {}, {}
    for pkg in pkgs:
        raw = (pkg.get("kinds", {}).get(kind) or {}).get("raw") or {}
        all_vals = []
        for grade, g in raw.items():
            pv = parallels.setdefault(grade, [])
            for subj, cnt in g["subjects"].items():
                vals = []
                for v, n in cnt.items():
                    vals += [v] * n
                all_vals += vals; pv += vals
                agg.setdefault(subj, []).extend(vals)
        st = G.stats(all_vals, rl)
        schools.append([pkg.get("school", {}).get("Наименование") or "—", pkg.get("year"),
                        sum(g["students"] for g in raw.values()), st["count"]] + R._level_cells(st)
                       + [st["other"][G.NOT_ATT], R.fmt(st["avg"], 2), R.fmt(st["kz"]), R.fmt(st["sou"])])
    rep1 = {"name": "Свод по УО", "title": "Свод по учреждениям образования: " + G.kind_name(kind).lower(),
            "headers": ["Учреждение", "Уч. год", "Уч-ся", "Отметок"] + R._level_headers() + ["н/а", "Ср. балл", "КЗ %", "СОУ %"],
            "rows": schools, "widths": [36, 10, 7, 8] + [5, 6] * 5 + [5, 8, 7, 7]}
    subj_rows = []
    for subj in sorted(agg):
        st = G.stats(agg[subj], rl)
        subj_rows.append([subj, st["count"]] + R._level_cells(st) + [st["other"][G.NOT_ATT], R.fmt(st["avg"], 2), R.fmt(st["kz"]), R.fmt(st["sou"])])
    rep2 = {"name": "Свод по предметам", "title": "Свод по предметам: " + G.kind_name(kind).lower(),
            "headers": ["Предмет", "Отметок"] + R._level_headers() + ["н/а", "Ср. балл", "КЗ %", "СОУ %"],
            "rows": subj_rows, "widths": [36, 8] + [5, 6] * 5 + [5, 8, 7, 7]}
    par_rows = []
    for grade in sorted(parallels, key=lambda x: int(x) if str(x).isdigit() else 99):
        st = G.stats(parallels[grade], rl)
        par_rows.append([str(grade) + " классы", st["count"]] + R._level_cells(st)
                        + [st["other"][G.NOT_ATT], R.fmt(st["avg"], 2), R.fmt(st["kz"]), R.fmt(st["sou"])])
    rep3 = {"name": "Свод по параллелям", "title": "Свод по параллелям: " + G.kind_name(kind).lower(),
            "headers": ["Параллель", "Отметок"] + R._level_headers() + ["н/а", "Ср. балл", "КЗ %", "СОУ %"],
            "rows": par_rows, "widths": [16, 8] + [5, 6] * 5 + [5, 8, 7, 7]}
    return [rep1, rep3, rep2]


@router.route("POST", "/api/department/merge")
def api_department_merge(req):
    """Свод из пакетов, переданных прямо в запросе (разовый расчёт)."""
    need(auth.can_view_all(req.user))
    files = req.json().get("files") or []
    kind = req.json().get("kind") or "year"
    pkgs = [_parse_pkg(base64.b64decode(f["data"]), f.get("filename")) for f in files]
    reps = _build_merge(pkgs, kind)
    if req.arg("format") == "xlsx":
        return FileResponse(xlsx.build(reps), "Свод_отдел_образования.xlsx", XLSX_CT)
    return {"reports": reps}


# ----- хранимые пакеты школ (режим «Отдел образования») -----
@router.route("GET", "/api/department/packages")
def api_dep_packages(req):
    need(auth.can_view_all(req.user))
    return db().q("SELECT id, school, year, filename, uploaded_at FROM dep_packages ORDER BY school, year")


@router.route("POST", "/api/department/packages")
def api_dep_pkg_add(req):
    need_manage(req)
    items = req.json().get("files") or []
    added = 0
    for f in items:
        raw = base64.b64decode(f["data"])
        pkg = _parse_pkg(raw, f.get("filename"))
        school = (pkg.get("school") or {}).get("Наименование") or f.get("filename")
        # заменить прежний пакет этой школы за тот же год
        db().ex("DELETE FROM dep_packages WHERE school=? AND year=?", (school, pkg.get("year") or ""))
        db().ex("INSERT INTO dep_packages(school,year,filename,data) VALUES(?,?,?,?)",
                (school, pkg.get("year") or "", f.get("filename") or "", raw.decode("utf-8")))
        added += 1
    db().audit(req.user, req.ip, "dep_pkg_added", added)
    return {"added": added}


@router.route("DELETE", "/api/department/packages/:pid")
def api_dep_pkg_del(req, pid):
    need_manage(req)
    db().ex("DELETE FROM dep_packages WHERE id=?", (int(pid),))
    return {"ok": True}


@router.route("GET", "/api/department/package/:pid")
def api_dep_pkg_one(req, pid):
    need(auth.can_view_all(req.user))
    row = db().one("SELECT * FROM dep_packages WHERE id=?", (int(pid),))
    need(row, "Пакет не найден", 404)
    pkg = json.loads(row["data"])
    return {"school": pkg.get("school") or {}, "year": pkg.get("year"), "fields": SCHOOL_FIELDS,
            "kinds": [{"kind": k, "name": n} for k, n in G.all_kinds("quarters")]}


@router.route("GET", "/api/department/summary")
def api_dep_summary(req):
    need(auth.can_view_all(req.user))
    kind = req.arg("kind") or "year"
    rows = db().q("SELECT data FROM dep_packages")
    need(rows, "Пакеты школ не загружены", 400)
    pkgs = [json.loads(r["data"]) for r in rows]
    reps = _build_merge(pkgs, kind)
    if req.arg("format") == "xlsx":
        return FileResponse(xlsx.build(reps), "Свод_по_району.xlsx", XLSX_CT)
    return {"reports": reps}


# ================================================================ администрирование
@router.route("GET", "/api/audit")
def api_audit(req):
    need_admin(req)
    lim = min(req.arg("limit", cast=int) or 300, 5000)
    rows = db().q("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (lim,))
    if req.arg("format") == "xlsx":
        rep = {"name": "Журнал действий", "title": "Журнал действий пользователей",
               "headers": ["Дата и время", "Пользователь", "IP", "Действие", "Подробности"],
               "rows": [[r["ts"], r["login"], r["ip"], r["action"], r["details"]] for r in rows], "widths": [20, 14, 14, 22, 80]}
        return FileResponse(xlsx.build([rep]), "audit.xlsx", XLSX_CT)
    return rows


@router.route("GET", "/api/backups")
def api_backups(req):
    need_admin(req)
    d = APP["app"].backup_dir
    if not os.path.isdir(d):
        return []
    out = []
    for f in sorted(os.listdir(d), reverse=True):
        if f.endswith(".db"):
            st = os.stat(os.path.join(d, f))
            out.append({"name": f, "size": st.st_size, "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))})
    return out


@router.route("POST", "/api/backups")
def api_backup_make(req):
    need_admin(req)
    p = db().backup(APP["app"].backup_dir, "manual")
    db().audit(req.user, req.ip, "backup", os.path.basename(p))
    return {"name": os.path.basename(p)}


@router.route("GET", "/api/backups/download")
def api_backup_download(req):
    need_admin(req)
    name = os.path.basename(req.arg("name") or "")
    path = os.path.join(APP["app"].backup_dir, name)
    need(name.endswith(".db") and os.path.isfile(path), "Файл не найден", 404)
    with open(path, "rb") as f:
        data = f.read()
    return FileResponse(data, name, "application/octet-stream")


@router.route("POST", "/api/backups/restore")
def api_backup_restore(req):
    need_admin(req)
    d = req.json()
    bdir = APP["app"].backup_dir
    if d.get("data"):
        tmp = os.path.join(bdir, "upload_{}.db".format(int(time.time())))
        if not os.path.isdir(bdir):
            os.makedirs(bdir)
        with open(tmp, "wb") as f:
            f.write(base64.b64decode(d["data"]))
        src = tmp
    else:
        src = os.path.join(bdir, os.path.basename(d.get("name") or ""))
        need(os.path.isfile(src), "Файл не найден", 404)
    db().backup(bdir, "before_restore")
    db().restore(src)
    db().audit(req.user, req.ip, "restore", os.path.basename(src))
    return {"ok": True}


@router.route("GET", "/api/export/full")
def api_export_full(req):
    """Экспорт всех настроек и оценок для переноса на другой сервер.
    Это снимок базы: пароли — необратимый хэш, персональные данные обфусцированы
    тем же ключом, что и в программе, поэтому другой сервер SchoolGrade прочитает их."""
    need_admin(req)
    import tempfile
    import sqlite3 as _sq
    fd, tmp = tempfile.mkstemp(suffix=".db", dir=APP["app"].backup_dir)
    os.close(fd)
    try:
        with db().lock:
            tgt = _sq.connect(tmp)
            try:
                db().conn.backup(tgt)
            finally:
                tgt.close()
        with open(tmp, "rb") as f:
            data = f.read()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    db().audit(req.user, req.ip, "export_full")
    school = (db().get_setting("school", {}) or {}).get("Наименование", "SchoolGrade")
    fname = "SchoolGrade_{}_{}.sgdb".format((school or "data").replace(" ", "_")[:40], time.strftime("%Y-%m-%d"))
    return FileResponse(data, fname, "application/octet-stream")


@router.route("POST", "/api/demo")
def api_demo(req):
    need_admin(req)
    need(db().val("SELECT COUNT(*) FROM students") == 0, "Демо-данные можно загрузить только в пустую базу", 400)
    from . import demo
    demo.fill(db())
    db().audit(req.user, req.ip, "demo_loaded")
    return {"ok": True}


# ------------------------------------------------------------------ импорт из «Старт ШКОЛА»
from . import startschool as SS   # noqa: E402

START_IMPORTS = {}   # user_id -> {имя файла: разобранная книга}


def _start_files(req):
    return START_IMPORTS.setdefault(req.user["id"], {})


def _start_opts(d):
    return {"kinds": [k for k in (d.get("kinds") or []) if k in SS.KIND_NAMES] or None,
            "overwrite": bool(d.get("overwrite")), "passport": d.get("passport", True) is not False,
            "staff": d.get("staff", True) is not False, "create_teachers": d.get("create_teachers", True) is not False}


@router.route("GET", "/api/import/startschool")
def api_start_list(req):
    need_admin(req)
    need_school(req)
    return {"files": [SS.file_summary(p) for p in _start_files(req).values()],
            "kinds": [{"kind": k, "name": n} for k, _s, n in SS.KINDS]}


@router.route("POST", "/api/import/startschool/file")
def api_start_file(req):
    need_admin(req)
    need_school(req)
    d = req.json()
    name = os.path.basename(d.get("filename") or "file.xls")
    try:
        data = base64.b64decode(d.get("data") or "")
    except Exception:
        raise ApiError(400, "Файл повреждён при загрузке")
    try:
        parsed = SS.parse_file(name, data)
    except SS.ImportError_ as e:
        raise ApiError(400, str(e))
    _start_files(req)[name] = parsed
    return api_start_list(req)


@router.route("DELETE", "/api/import/startschool")
def api_start_clear(req):
    need_admin(req)
    START_IMPORTS.pop(req.user["id"], None)
    return {"ok": True}


def _start_run(req, dry):
    files = list(_start_files(req).values())
    need(files, "Сначала добавьте файлы «Старт ШКОЛА»", 400)
    try:
        return SS.apply(db(), files, _start_opts(req.json()), req.user, dry_run=dry)
    except SS.ImportError_ as e:
        raise ApiError(400, str(e))


@router.route("POST", "/api/import/startschool/preview")
def api_start_preview(req):
    need_admin(req)
    need_school(req)
    return _start_run(req, True)


@router.route("POST", "/api/import/startschool/commit")
def api_start_commit(req):
    need_admin(req)
    need_school(req)
    need(_start_files(req), "Сначала добавьте файлы «Старт ШКОЛА»", 400)
    backup = db().backup(APP["app"].backup_dir, "before_import")
    rep = _start_run(req, False)
    rep["backup"] = os.path.basename(backup)
    db().audit(req.user, req.ip, "import_startschool",
               {"files": list(_start_files(req)), "summary": rep["summary"], "marks": rep["marks"]})
    START_IMPORTS.pop(req.user["id"], None)
    return rep


# ------------------------------------------------------------------ контроль накопляемости
def _scoped_assignments(req, year_id, class_id=None):
    """Нагрузки, которые пользователь вправе контролировать: администрация —
    все; учитель — свои предметы и все предметы своего класса."""
    u = req.user
    sql = ("SELECT a.*, sb.name AS subject, sb.sort, sb.category, c.grade, c.letter, st.last_name AS t_last, "
           "st.first_name AS t_first, st.middle_name AS t_middle FROM assignments a "
           "JOIN subjects sb ON sb.id=a.subject_id JOIN classes c ON c.id=a.class_id "
           "LEFT JOIN staff st ON st.id=a.teacher_id WHERE c.year_id=? AND sb.category='subject'")
    args = [year_id]
    if class_id:
        sql += " AND c.id=?"
        args.append(int(class_id))
    rows = db().q(sql, args)
    if auth.can_view_all(u):
        return rows
    mine = auth.teacher_assignment_ids(db(), u)
    own = auth.own_class_ids(db(), u)
    return [a for a in rows if a["id"] in mine or a["class_id"] in own]


@router.route("GET", "/api/reports/accumulation")
def rep_accumulation(req):
    need_school(req)
    y = year_arg(req)
    kind = req.arg("kind") or R.current_kind(db(), y)
    need(kind in ("q1", "q2", "q3", "q4", "h1", "h2"), "Контроль накопляемости выполняется для четвертей (полугодий)", 400)
    asg = _scoped_assignments(req, y, req.arg("class_id", cast=int))
    rep = R.accumulation(db(), y, kind, asg, bool(features().get("journal", True)))
    rep["kind"] = kind
    return table_response(req, rep)


@router.route("GET", "/api/classes/:cid/report_cards")
def api_report_cards(req, cid):
    need_school(req)
    need(auth.can_view_class(db(), req.user, cid))
    kinds = [k for k in (req.arg("kinds") or "").split(",") if k] or None
    ids = [x for x in (req.arg("students") or "").split(",") if x.strip().isdigit()] or None
    return R.report_cards(db(), int(cid), kinds, ids)


# ------------------------------------------------------------------ календарно-тематическое планирование
from . import ktp as KTP   # noqa: E402

KTP_FIELDS = ["num", "topic", "hours", "planned_date", "section", "note", "homework"]


def _ktp_item_id(aid, kid):
    """Проверить, что пункт КТП принадлежит этой нагрузке."""
    if not kid:
        return None
    return db().val("SELECT id FROM ktp WHERE id=? AND assignment_id=?", (int(kid), int(aid)))


def _ktp_items(aid):
    items = db().q("SELECT * FROM ktp WHERE assignment_id=? ORDER BY num, id", (int(aid),))
    done = {}
    for l in db().q("SELECT id, date, ktp_id FROM lessons WHERE assignment_id=? AND ktp_id IS NOT NULL ORDER BY date", (int(aid),)):
        done.setdefault(l["ktp_id"], []).append(l["date"])
    for it in items:
        it["done"] = done.get(it["id"], [])
    return items


def _ktp_next(aid):
    for it in _ktp_items(aid):
        if len(it["done"]) < max(1, int(round(float(it["hours"] or 1)))):
            return it
    return None


def _need_ktp_view(req, aid):
    a = get_assignment(int(aid))
    need(auth.can_view_class(db(), req.user, a["class_id"]))
    return a


def _can_edit_ktp(req, a):
    return auth.can_edit_assignment(db(), req.user, a["id"]) or auth.can_enter_marks_any(req.user)


@router.route("GET", "/api/assignments/:aid/ktp")
def api_ktp_get(req, aid):
    need_school(req)
    a = _need_ktp_view(req, aid)
    items = _ktp_items(aid)
    lessons_total = db().val("SELECT COUNT(*) FROM lessons WHERE assignment_id=?", (a["id"],)) or 0
    nxt = _ktp_next(aid)
    return {"assignment": a, "items": items, "can_edit": _can_edit_ktp(req, a),
            "next_id": nxt["id"] if nxt else None,
            "stats": {"items": len(items), "hours": sum(float(i["hours"] or 0) for i in items),
                      "done_items": sum(1 for i in items if i["done"]), "lessons_total": lessons_total,
                      "lessons_linked": sum(len(i["done"]) for i in items)}}


@router.route("PUT", "/api/assignments/:aid/ktp")
def api_ktp_put(req, aid):
    need_school(req)
    a = _need_ktp_view(req, aid)
    need(_can_edit_ktp(req, a))
    items = req.json().get("items") or []
    need(len(items) <= 1000, "Слишком много строк", 400)
    existing = set(r["id"] for r in db().q("SELECT id FROM ktp WHERE assignment_id=?", (a["id"],)))
    keep = set()
    with db().tx():
        for i, it in enumerate(items):
            row = pick(it, KTP_FIELDS)
            row["topic"] = (row.get("topic") or "").strip()[:500]
            if not row["topic"]:
                continue
            try:
                row["hours"] = float(str(row.get("hours") or 1).replace(",", ".")) or 1.0
            except ValueError:
                row["hours"] = 1.0
            row["num"] = i + 1
            row["planned_date"] = (row.get("planned_date") or "")[:10]
            row["homework"] = (row.get("homework") or "").strip()[:500]
            iid = it.get("id")
            if iid and int(iid) in existing:
                update("ktp", int(iid), row)
                keep.add(int(iid))
            else:
                row["assignment_id"] = a["id"]
                keep.add(insert("ktp", row))
        for gone in existing - keep:
            db().ex("DELETE FROM ktp WHERE id=?", (gone,))
    db().audit(req.user, req.ip, "ktp_saved", {"assignment": a["id"], "items": len(keep)})
    return api_ktp_get(req, aid)


@router.route("POST", "/api/ktp/parse")
def api_ktp_parse(req):
    need_school(req)
    d = req.json()
    y = current_year()
    start = int((y or {}).get("name", "2026")[:4]) if y else 2026
    try:
        if d.get("text") is not None:
            items, notes = KTP.parse(text=d["text"], start_year=start)
        else:
            items, notes = KTP.parse(d.get("filename") or "", base64.b64decode(d.get("data") or ""), start_year=start)
    except KTP.KtpError as e:
        raise ApiError(400, str(e))
    return {"items": items, "notes": notes}


@router.route("GET", "/api/assignments/:aid/ktp/sources")
def api_ktp_sources(req, aid):
    need_school(req)
    a = _need_ktp_view(req, aid)
    rows = db().q("SELECT a.id, a.group_name, c.grade, c.letter, c.year_id, y.name AS year, st.last_name t_last, st.first_name t_first, "
                  "st.middle_name t_middle, (SELECT COUNT(*) FROM ktp k WHERE k.assignment_id=a.id) AS n "
                  "FROM assignments a JOIN classes c ON c.id=a.class_id JOIN years y ON y.id=c.year_id "
                  "LEFT JOIN staff st ON st.id=a.teacher_id WHERE a.subject_id=? AND a.id<>? "
                  "AND (SELECT COUNT(*) FROM ktp k WHERE k.assignment_id=a.id)>0 ORDER BY y.name DESC, c.grade, c.letter",
                  (a["subject_id"], a["id"]))
    my_grade = db().val("SELECT grade FROM classes WHERE id=?", (a["class_id"],))
    rows.sort(key=lambda r: (r["grade"] != my_grade, -int(r["year"][:4] or 0), r["grade"], r["letter"]))
    return [{"id": r["id"], "n": r["n"], "title": "%s, %s класс%s — %s, %s строк" % (
        r["year"], R.class_name(r), (" (" + r["group_name"] + ")") if r["group_name"] else "",
        R.teacher_of(r) or "учитель не указан", r["n"])} for r in rows]


@router.route("GET", "/api/assignments/:aid/ktp/xlsx")
def api_ktp_xlsx(req, aid):
    need_school(req)
    a = _need_ktp_view(req, aid)
    items = _ktp_items(aid)
    rep = {"name": "КТП", "title": "Календарно-тематическое планирование: {}, {} класс".format(a["subject"], a.get("class_name", "")),
           "subtitle": R.school_name(db()),
           "headers": ["№", "Раздел", "Тема урока", "Часов", "Дата по плану", "Домашнее задание", "Проведено", "Примечание"],
           "widths": [5, 26, 60, 7, 12, 30, 16, 20],
           "rows": [[i["num"], i["section"], i["topic"], R.fmt(float(i["hours"]), 1).replace(",0", ""),
                     R._ru_date(i["planned_date"]), i.get("homework") or "", ", ".join(R._ru_date(x) for x in i["done"]), i["note"]]
                    for i in items]}
    data = xlsx.build([rep])
    return FileResponse(data, "KTP_{}_{}.xlsx".format(a["subject"], a.get("class_name", "")).replace(" ", "_"), XLSX_CT)


# ------------------------------------------------------------------ расписание по КТП: даты и уроки в журнале
STUDY_KINDS = ("q1", "q2", "q3", "q4", "h1", "h2")


def _study_ranges(year_id):
    return [(p["start_date"], p["end_date"]) for p in db().q(
        "SELECT start_date, end_date FROM periods WHERE year_id=? AND kind IN ('q1','q2','q3','q4','h1','h2') "
        "AND start_date IS NOT NULL AND start_date<>'' AND end_date IS NOT NULL AND end_date<>''", (year_id,))]


def _parse_day_list(text, start_year):
    """«01.01, 07.01, 08.03» → множество дат ISO (выходные и праздники)."""
    out = set()
    for part in re.split(r"[,;\s]+", text or ""):
        iso = KTP._date_iso(part, start_year)
        if iso:
            out.add(iso)
    return out


ktp_schedule_slots_hook = {"fn": None}   # задаётся модулем расписания (v14)


def ktp_schedule(a, d):
    """Слоты уроков по дням недели и пункты КТП по часам → [{date, num, ktp_id, topic, homework}]."""
    import datetime as DT
    y = R.year_of_class(db(), a["class_id"])
    need(y, "Не найден учебный год класса", 400)
    start_year = int(str(y.get("name") or "2026")[:4])
    days = dict((int(k), max(0, min(20, int(v or 0)))) for k, v in (d.get("days") or {}).items() if str(k).isdigit())
    by_sched = bool(d.get("use_schedule")) and ktp_schedule_slots_hook["fn"]
    need(by_sched or any(days.values()), "Укажите, в какие дни недели проходят уроки", 400)
    ranges = _study_ranges(y["id"]) if d.get("skip_holidays", True) else []
    try:
        start = DT.date.fromisoformat(d.get("start") or DT.date.today().isoformat())
        end = DT.date.fromisoformat(d["end"]) if d.get("end") else (
            DT.date.fromisoformat(max(r[1] for r in ranges)) if ranges else DT.date(start_year + 1, 5, 31))
    except ValueError:
        raise ApiError(400, "Неверная дата")
    need(start <= end, "Дата начала позже даты окончания", 400)
    need((end - start).days <= 400, "Слишком длинный период", 400)
    off = _parse_day_list(d.get("holidays"), start_year)
    mode = d.get("mode") or "lessons"
    items = _ktp_items(a["id"])
    need(items, "КТП пустое", 400)
    # единицы: каждый час темы — отдельный урок
    units = []
    first = 0
    if mode == "lessons" and d.get("from") != "first":
        for i, it in enumerate(items):
            if len(it["done"]) < max(1, int(round(float(it["hours"] or 1)))):
                first = i
                break
        else:
            first = len(items)
    for i, it in enumerate(items[first:], first):
        n = max(1, int(round(float(it["hours"] or 1))))
        left = n - len(it["done"]) if (mode == "lessons" and d.get("from") != "first") else n
        for k in range(max(0, left)):
            units.append(it)
    existing = {}
    if mode == "lessons":
        for r in db().q("SELECT date, COUNT(*) n FROM lessons WHERE assignment_id=? GROUP BY date", (a["id"],)):
            existing[r["date"]] = r["n"]
    out, skipped_locked = [], 0
    day = start
    ui = 0
    while day <= end and ui < len(units):
        iso = day.isoformat()
        n = len(ktp_schedule_slots_hook["fn"](a, iso)) if by_sched else days.get(day.isoweekday(), 0)
        ok = n and iso not in off and (not ranges or any(r[0] <= iso <= r[1] for r in ranges))
        if ok and mode == "lessons" and locked_date(a["class_id"], iso):
            skipped_locked += 1
            ok = False
        if ok:
            have = existing.get(iso, 0)
            for slot in range(have, n):
                if ui >= len(units):
                    break
                it = units[ui]
                ui += 1
                out.append({"date": iso, "num": slot + 1, "ktp_id": it["id"], "topic": it["topic"],
                            "homework": it.get("homework") or "", "item_num": it["num"]})
        day += DT.timedelta(days=1)
    hint = ""
    if not out and units:
        if by_sched:
            first_sched = db().val("SELECT MIN(s.start_date) FROM schedule_items si JOIN schedules s ON s.id=si.schedule_id "
                                   "WHERE si.assignment_id=?", (a["id"],))
            if not first_sched:
                hint = ("В расписании нет ни одного урока по этой нагрузке. Поставьте её в сетку класса (Расписание → «Сетка класса») "
                        "или уберите галочку «По расписанию уроков» и укажите дни недели вручную.")
            elif first_sched > end.isoformat():
                hint = "Расписание по этой нагрузке действует с %s — раньше уроков нет. Измените дату начала версии расписания (Расписание → «Версии» → «Изменить») или период." % first_sched
            else:
                hint = "В выбранном периоде по расписанию нет подходящих дней."
        if ranges and not hint and not any(r[0] <= end.isoformat() and r[1] >= start.isoformat() for r in ranges):
            hint = "Выбранный период не попадает в учебные четверти. Проверьте даты четвертей (Учебный год)."
        if skipped_locked and not hint:
            hint = "Все дни периода относятся к закрытым периодам — откройте период в «Учебном годе»."
    return {"slots": out, "left": len(units) - ui, "units": len(units), "skipped_locked": skipped_locked,
            "end": end.isoformat(), "hint": hint}


@router.route("POST", "/api/assignments/:aid/ktp/schedule")
def api_ktp_schedule(req, aid):
    """Расставить плановые даты в КТП или создать уроки в журнале по расписанию (dry_run — только предпросмотр)."""
    need_school(req)
    a = _need_ktp_view(req, aid)
    d = req.json()
    mode = d.get("mode") or "lessons"
    if mode == "lessons":
        need_journal_for(a)
        need(auth.can_edit_assignment(db(), req.user, a["id"]))
    else:
        need(_can_edit_ktp(req, a))
    res = ktp_schedule(a, d)
    if d.get("dry_run"):
        return res
    with db().tx():
        if mode == "dates":
            seen = set()
            for sl in res["slots"]:
                if sl["ktp_id"] not in seen:
                    seen.add(sl["ktp_id"])
                    db().ex("UPDATE ktp SET planned_date=? WHERE id=?", (sl["date"], sl["ktp_id"]))
        else:
            for sl in res["slots"]:
                insert("lessons", {"assignment_id": a["id"], "date": sl["date"], "num": sl["num"], "topic": sl["topic"],
                                   "homework": sl["homework"] if d.get("with_homework", True) else "",
                                   "work_type": "", "ktp_id": sl["ktp_id"]})
    db().audit(req.user, req.ip, "ktp_schedule_" + mode, {"assignment": a["id"], "count": len(res["slots"])})
    res["created"] = len(res["slots"])
    return res


@router.route("GET", "/api/reports/ktp_progress")
def rep_ktp_progress(req):
    need_school(req)
    y = year_arg(req)
    asg = _scoped_assignments(req, y, req.arg("class_id", cast=int))
    return table_response(req, R.ktp_progress(db(), y, asg))


# ================================================================ связь с SchoolTest
from . import stlink  # noqa: E402,F401
from . import v14  # noqa: E402,F401
from . import v15  # noqa: E402,F401
from . import v174  # noqa: E402,F401
from . import pulse  # noqa: E402,F401
from . import staffimport  # noqa: E402,F401
from . import college  # noqa: E402,F401
from . import v20  # noqa: E402,F401
from . import library  # noqa: E402,F401
from . import rios  # noqa: E402,F401


# ================================================================ 2.0: страна и справочники (SchoolRefs)
from . import refs as RF  # noqa: E402
from . import subjref as SR  # noqa: E402

# где в данных программы хранятся значения из списков справочника (для «Заменить на…» и подсчёта использования)
REFS_USAGE = {
    "study_forms": [("students", "study_form")],
    "foreign_languages": [("students", "foreign1"), ("students", "foreign2")],
    "instruction_languages": [("students", "language1"), ("setting:school", "Язык обучения и воспитания")],
    "institution_types": [("setting:school", "Тип")],
    "institution_kinds": [("setting:school", "Вид")],
    "subjects": [("subjects", "name")],
}


def refs():
    app = APP["app"]
    r = getattr(app, "refs", None)
    if r is None or r.db is not app.db:
        from . import APP_VERSION
        r = RF.Refs(app.db, app.data_dir, app.static_dir, "SchoolGrade", APP_VERSION, REFS_USAGE)
        app.refs = r
    return r


def country():
    return refs().country()


def refs_dicts():
    """Списки для подсказок в карточках (по стране учреждения)."""
    R_ = refs()
    out = {}
    for key, name in (("study_form", "study_forms"), ("foreign", "foreign_languages"), ("ilang", "instruction_languages"),
                      ("countries", "countries"), ("inst_type", "institution_types"), ("inst_kind", "institution_kinds"),
                      ("subjects", "subjects"), ("medals", "medals"), ("family_traits", "family_traits"),
                      ("development_disorders", "development_disorders"), ("disability_groups", "disability_groups"),
                      ("class_types", "class_types"), ("class_profiles", "class_profiles"), ("study_levels", "study_levels"),
                      ("education_levels", "education_levels"), ("equipment", "equipment")):
        out[name if key == name else key] = R_.names(name)
    if not out["study_form"]:
        out["study_form"] = DICTS["study_form"]
    return out


def _refs_err(e):
    raise ApiError(400, str(e))


def scale_for_country(c):
    """2.0: шкала по умолчанию при выборе страны (10 — Беларусь, 5 — Россия), пока в журнале нет отметок."""
    if db().val("SELECT 1 FROM marks LIMIT 1"):
        return
    r = dict(db().get_setting("rules", {}) or {})
    sc = 5 if c == "RU" else 10
    if int(r.get("grade_scale") or 10) != sc:
        r["grade_scale"] = sc
        r.pop("kz_min_point", None)
        db().set_setting("rules", r)


@router.route("PUT", "/api/country")
def api_country_put(req):
    need_admin(req)
    c = (req.json().get("country") or "").upper()
    need(c in ("BY", "RU"), "Неверная страна", 400)
    db().set_setting("country", c)
    scale_for_country(c)
    db().audit(req.user, req.ip, "country_set", c)
    return {"ok": True, "country": c}


@router.route("GET", "/api/refs")
def api_refs(req):
    need_admin(req)
    R_ = refs()
    st = R_.status()
    lists = []
    for m in R_.lists_meta():
        its = R_.items(m["key"], hidden=True)
        m["count"] = len([x for x in its if not x["custom"]])
        m["custom"] = len([x for x in its if x["custom"]])
        m["hidden"] = len([x for x in its if x["hidden"]])
        lists.append(m)
    st["lists"] = lists
    return st


@router.route("GET", "/api/refs/list/:key")
def api_refs_list(req, key):
    need_admin(req)
    R_ = refs()
    need(key in R_.data()["lists"], "Нет такого списка", 404)
    its = R_.items(key, hidden=True)
    for it in its:
        if it["custom"]:
            it["used"] = R_.usage_count(key, it["name"])
    meta = [m for m in R_.lists_meta() if m["key"] == key][0]
    meta["items"] = its
    meta["tracked"] = key in REFS_USAGE
    return meta


@router.route("POST", "/api/refs/custom")
def api_refs_custom_add(req):
    need_admin(req)
    d = req.json()
    try:
        code = refs().add_custom(d.get("list"), d.get("name"), user=req.user["login"])
    except RF.RefsError as e:
        _refs_err(e)
    db().audit(req.user, req.ip, "refs_custom_add", {"list": d.get("list"), "name": d.get("name")})
    return {"ok": True, "code": code}


@router.route("PUT", "/api/refs/custom/:code")
def api_refs_custom_put(req, code):
    need_admin(req)
    try:
        n = refs().rename_custom(code, req.json().get("name"))
    except RF.RefsError as e:
        _refs_err(e)
    db().audit(req.user, req.ip, "refs_custom_rename", {"code": code, "name": req.json().get("name")})
    return {"ok": True, "changed": n}


@router.route("DELETE", "/api/refs/custom/:code")
def api_refs_custom_del(req, code):
    need_admin(req)
    try:
        refs().delete_custom(code)
    except RF.RefsError as e:
        _refs_err(e)
    db().audit(req.user, req.ip, "refs_custom_delete", code)
    return {"ok": True}


@router.route("POST", "/api/refs/custom/:code/replace")
def api_refs_custom_replace(req, code):
    need_admin(req)
    try:
        r = refs().replace_custom(code, req.json().get("target"))
    except RF.RefsError as e:
        _refs_err(e)
    db().audit(req.user, req.ip, "refs_custom_replace", {"code": code, "target": req.json().get("target"), "moved": r["moved"]})
    return r


@router.route("PUT", "/api/refs/hidden")
def api_refs_hidden(req):
    need_admin(req)
    d = req.json()
    try:
        refs().set_hidden(d.get("list"), d.get("code"), bool(d.get("hidden")))
    except RF.RefsError as e:
        _refs_err(e)
    db().audit(req.user, req.ip, "refs_hidden", d)
    return {"ok": True}


@router.route("POST", "/api/refs/check")
def api_refs_check(req):
    need_admin(req)
    try:
        r = refs().check_remote(force=True)
    except RF.RefsError as e:
        _refs_err(e)
    db().set_setting("refs_last_check_ts", time.time())
    return r


@router.route("POST", "/api/refs/accept")
def api_refs_accept(req):
    need_admin(req)
    try:
        r = refs().accept_pending()
    except RF.RefsError as e:
        _refs_err(e)
    db().audit(req.user, req.ip, "refs_update_accepted", r["version"])
    return r


@router.route("POST", "/api/refs/decline")
def api_refs_decline(req):
    need_admin(req)
    p = refs().pending()
    refs().decline_pending()
    db().audit(req.user, req.ip, "refs_update_declined", p and p["version"])
    return {"ok": True}


@router.route("POST", "/api/refs/upload")
def api_refs_upload(req):
    need_admin(req)
    try:
        r = refs().upload(req.json().get("data"))
    except RF.RefsError as e:
        _refs_err(e)
    db().audit(req.user, req.ip, "refs_uploaded", r["version"])
    return r


@router.route("PUT", "/api/refs/settings")
def api_refs_settings(req):
    need_admin(req)
    b = req.json()
    if "auto_check" in b:
        db().set_setting("refs_auto_check", bool(b.get("auto_check")))
    if "auto_install" in b:
        on = bool(b.get("auto_install"))
        db().set_setting("refs_auto_install", on)
        db().audit(req.user, req.ip, "refs_auto_install_on" if on else "refs_auto_install_off")
    return {"ok": True}


@router.route("GET", "/api/refs/merge")
def api_refs_merge(req):
    """Свои пункты учреждения, совпадающие по названию с общими: программа сама их не объединяет."""
    need_admin(req)
    return {"merge": refs().merge_candidates()}


@router.route("POST", "/api/refs/notice/dismiss")
def api_refs_notice_dismiss(req):
    need_admin(req)
    refs().dismiss_notice()
    return {"ok": True}


# ================================================================ 2.0: остановка сервера из значка в области уведомлений
@router.route("POST", "/api/server/shutdown")
def api_server_shutdown(req):
    need_admin(req)
    need(req.ip in ("127.0.0.1", "::1", "localhost"), "Остановить сервер можно только на компьютере, где он работает", 403)
    fn = getattr(APP["app"], "on_shutdown", None)
    need(fn is not None, "Сервер запущен с окном — закройте его кнопкой «Остановить»", 400)
    db().audit(req.user, req.ip, "server_shutdown_tray")
    import threading as _th
    _th.Timer(0.5, fn).start()
    return {"ok": True}
