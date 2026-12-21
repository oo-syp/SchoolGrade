# -*- coding: utf-8 -*-
"""Правила оценивания и расчёт показателей успеваемости.

Нормативная основа (проверяйте актуальную редакцию на pravo.by):
  * Кодекс Республики Беларусь об образовании;
  * Правила проведения аттестации учащихся при освоении содержания
    образовательных программ общего среднего образования
    (постановление Министерства образования РБ от 11.07.2022 № 184,
    с изменениями и дополнениями);
  * Нормы оценки результатов учебной деятельности учащихся по учебным предметам.

Все числовые параметры (минимум отметок, порог «качества знаний» и т.п.)
вынесены в настройки программы, чтобы их можно было привести в соответствие
с новой редакцией документов без изменения кода.
"""
import re
from decimal import Decimal, ROUND_HALF_UP

# ---------------------------------------------------------------- отметки
# Шкала оценивания: 10 баллов (Республика Беларусь) или 5 баллов (школы РФ). Выбирается в правилах
# («grade_scale»); configure() переключает все функции модуля. Списки и словари меняются «на месте».
MAX = 10
POINTS = [str(i) for i in range(1, 11)]

PASS = "зач."         # зачтено
FAIL = "незач."       # не зачтено
EXEMPT = "осв."       # освобождён
NOT_ATT = "н/а"       # не аттестован
NOT_STUDIED = "н/и"   # не изучал
ABSENT = "н"          # отсутствовал на уроке (только в текущем журнале)
LEFT = "выб"          # выбыл (для факультативов и объединений по интересам)

SPECIAL_FINAL = [PASS, FAIL, EXEMPT, NOT_ATT, NOT_STUDIED]
SPECIAL_CURRENT = [ABSENT, PASS, FAIL, EXEMPT]
ATTEND_VALUES = [ABSENT, LEFT]   # факультативы/объединения: только посещение

# Категории предметов
CAT_SUBJECT = "subject"   # учебный предмет (идёт в отметки и отчёты)
CAT_FZ = "fz"             # факультативное занятие (ФЗ) — только посещение
CAT_OPI = "opi"           # объединение по интересам (кружок, секция, студия) — только посещение
CATEGORIES = {CAT_SUBJECT: "Учебный предмет", CAT_FZ: "Факультатив (ФЗ)",
              CAT_OPI: "Объединение по интересам (ОпИ)"}
ATTEND_CATEGORIES = (CAT_FZ, CAT_OPI)

BEHAVIOR = ["прим.", "уд.", "неуд."]
BEHAVIOR_FULL = {"прим.": "примерное", "уд.": "удовлетворительное",
                 "неуд.": "неудовлетворительное"}

# Синонимы, которые учитель может ввести с клавиатуры
ALIASES = {
    "зач": PASS, "зачт": PASS, "зачтено": PASS, "з": PASS,
    "незач": FAIL, "не зач": FAIL, "незачтено": FAIL, "нз": FAIL,
    "осв": EXEMPT, "освобожден": EXEMPT, "освобождён": EXEMPT, "о": EXEMPT,
    "н/а": NOT_ATT, "на": NOT_ATT, "н.а": NOT_ATT, "н/а.": NOT_ATT, "неаттестован": NOT_ATT,
    "н/и": NOT_STUDIED, "ни": NOT_STUDIED, "н.и": NOT_STUDIED, "не изучал": NOT_STUDIED,
    "н": ABSENT, "y": ABSENT, "n": ABSENT,
    "выб": LEFT, "выбыл": LEFT, "в": LEFT,
    "прим": "прим.", "примерное": "прим.", "п": "прим.",
    "уд": "уд.", "удовлетворительное": "уд.",
    "неуд": "неуд.", "неудовлетворительное": "неуд.",
}

# Пять уровней результатов учебной деятельности (10-балльная шкала)
LEVELS_10 = [
    ("low", "Низкий", (1, 2)),
    ("sat", "Удовлетворительный", (3, 4)),
    ("mid", "Средний", (5, 6)),
    ("suf", "Достаточный", (7, 8)),
    ("high", "Высокий", (9, 10)),
]
# Пятибалльная шкала: отметки «2» и ниже — низкий уровень
LEVELS_5 = [
    ("low", "Низкий", (1, 2)),
    ("sat", "Удовлетворительный", (3, 3)),
    ("suf", "Хороший", (4, 4)),
    ("high", "Отличный", (5, 5)),
]
LEVELS = list(LEVELS_10)

# Весовые коэффициенты для СОУ (степень обученности учащихся),
# как в программе «Старт ШКОЛА» (методика В.П. Симонова для 10-балльной шкалы)
SOU_WEIGHTS_10 = {10: 100, 9: 96, 8: 90, 7: 74, 6: 55, 5: 45, 4: 40, 3: 32, 2: 20, 1: 12}
# Для 5-балльной шкалы — классические веса СОУ: «5» — 100 %, «4» — 64 %, «3» — 36 %, «2» — 16 %
SOU_WEIGHTS_5 = {5: 100, 4: 64, 3: 36, 2: 16, 1: 7}
SOU_WEIGHTS = dict(SOU_WEIGHTS_10)

DEFAULT_RULES = {
    "min_marks_quarter": 3,          # минимум текущих отметок для четвертной
    "min_marks_quarter_1h": 1,       # ... если предмет 1 час в неделю
    "kz_min_point": 6,               # «качество знаний»: доля отметок не ниже этого балла
    "show_left_students": False,    # 1.6.1: показывать выбывших учащихся в журналах серыми неактивными строками
    "unexcused_na_as_zero": True,    # н/а без уважительной причины = 0 при расчёте годовой
    "period_scheme": "quarters",     # quarters | halves
    "grade_scale": 10,               # 1.6.2: 10 — десятибалльная (РБ), 5 — пятибалльная (РФ)
    "pc_numbers": True,              # 1.7.4: учёт номеров ПК учащихся (рассадка в кабинете)
}


def configure(rules=None):
    """Переключить шкалу оценивания по правилам школы. Вызывается при каждом чтении правил."""
    global MAX
    sc = 5 if int((rules or {}).get("grade_scale") or 10) == 5 else 10
    if sc == MAX:
        return sc
    MAX = sc
    POINTS[:] = [str(i) for i in range(1, sc + 1)]
    LEVELS[:] = LEVELS_5 if sc == 5 else LEVELS_10
    SOU_WEIGHTS.clear()
    SOU_WEIGHTS.update(SOU_WEIGHTS_5 if sc == 5 else SOU_WEIGHTS_10)
    return sc


def default_kz(scale=None):
    """Порог «качества знаний» по умолчанию: 6 баллов из 10 или «4» из 5."""
    return 4 if (scale or MAX) == 5 else 6


def kz_threshold(rules):
    """Порог качества знаний с учётом шкалы (значение из правил не может превышать максимум)."""
    v = int((rules or {}).get("kz_min_point") or default_kz())
    return min(max(v, 1), MAX)


# 1.7.4: двойная отметка «9/8» (две отметки в одной клетке). Вводится как 9/8, 9.8 или 9,8.
DUAL_RE = re.compile(r"^(\d{1,2})\s*[/.\\]\s*(\d{1,2})$")


def parse_dual(v):
    """'9/8' -> (9, 8); None, если это не двойная отметка в пределах шкалы."""
    m = DUAL_RE.match(str(v or "").strip().replace(",", "."))
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    if 1 <= a <= MAX and 1 <= b <= MAX:
        return a, b
    return None


def is_dual(v):
    return isinstance(v, str) and "/" in v and v.count("/") == 1 and parse_dual(v) is not None


def points(v):
    """Баллы, которые даёт значение: «7» -> [7], «9/8» -> [9, 8], прочее -> []."""
    if is_point(v):
        return [int(v)]
    if is_dual(v):
        return list(parse_dual(v))
    return []


def expand(values):
    """Все баллы набора значений; двойная отметка считается как две отметки."""
    out = []
    for v in values:
        out += points(v)
    return out


def has_points(v):
    return bool(points(v))


def normalize(value, kind="final", dual=False):
    """Привести введённое значение к каноническому виду.
    kind: current (текущая), final (итоговая), behavior (поведение).
    dual — по предмету разрешены двойные отметки (9/8, 9.8, 9,8 -> «9/8»).
    Возвращает строку или '' (очистить). Бросает ValueError при ошибке."""
    if value is None:
        return ""
    v = str(value).strip().lower().replace(",", ".")
    if v == "":
        return ""
    if kind == "behavior":
        v = ALIASES.get(v.rstrip("."), v)
        if v in BEHAVIOR:
            return v
        raise ValueError("Поведение: допустимо «прим.», «уд.», «неуд.»")
    if kind == "attend":
        canon = ALIASES.get(v, ALIASES.get(v.rstrip("."), v))
        if canon in ATTEND_VALUES:
            return canon
        raise ValueError("Факультатив/объединение: допустимо «н» (не был) или «выб» (выбыл)")
    if v.isdigit() and 1 <= int(v) <= MAX:
        return str(int(v))
    canon = ALIASES.get(v, ALIASES.get(v.rstrip("."), v))
    allowed = SPECIAL_CURRENT if kind == "current" else SPECIAL_FINAL
    if canon in allowed:
        return canon
    if DUAL_RE.match(v):
        d = parse_dual(v)
        if not dual:
            raise ValueError("Двойные отметки (например, 9/8) по этому предмету не включены")
        if not d:
            raise ValueError("Двойная отметка: каждая часть от 1 до {}".format(MAX))
        return "%d/%d" % d
    extra = ", двойная 9/8" if dual else ""
    if kind == "current":
        raise ValueError("Отметка: 1–{}{}, «н», «зач.», «незач.», «осв.»".format(MAX, extra))
    raise ValueError("Отметка: 1–{}{}, «зач.», «незач.», «осв.», «н/а», «н/и»".format(MAX, extra))


def is_point(v):
    return isinstance(v, str) and v.isdigit() and 1 <= int(v) <= MAX


def round_math(x):
    """Математическое округление (0,5 — вверх). round() в Python округляет
    «к чётному», поэтому используем Decimal."""
    return int(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def level_of(point):
    p = int(point)
    for code, name, (a, b) in LEVELS:
        if a <= p <= b:
            return code
    return None


def level_name(code):
    for c, name, _ in LEVELS:
        if c == code:
            return name
    return ""


def suggest_period_mark(current_values, hours_per_week=None, rules=None):
    """Предложить отметку за четверть (полугодие) по текущим отметкам.
    Возвращает dict: value, avg, count, reason."""
    rules = dict(DEFAULT_RULES, **(rules or {}))
    pts = expand(current_values)
    specials = [v for v in current_values if v in (PASS, FAIL, EXEMPT)]
    need = rules["min_marks_quarter_1h"] if (hours_per_week and float(hours_per_week) <= 1) \
        else rules["min_marks_quarter"]
    if not pts:
        if specials:
            last = specials[-1]
            return {"value": last, "avg": None, "count": 0, "reason": "по зачётной системе"}
        return {"value": NOT_ATT if current_values else "", "avg": None, "count": 0,
                "reason": "нет отметок" if current_values else ""}
    avg = sum(pts) / len(pts)
    if len(pts) < need:
        return {"value": NOT_ATT, "avg": round(avg, 2), "count": len(pts),
                "reason": "отметок меньше минимума ({})".format(need)}
    return {"value": str(round_math(avg)), "avg": round(avg, 2), "count": len(pts), "reason": ""}


def suggest_year_mark(period_marks, rules=None):
    """Годовая отметка по отметкам за четверти/полугодия.
    period_marks: список dict {value, excused}.
    н/а по уважительной причине — четверть не учитывается;
    н/а без уважительной причины — приравнивается к 0 (если включено правило)."""
    rules = dict(DEFAULT_RULES, **(rules or {}))
    nums = []
    vals = [m.get("value") or "" for m in period_marks]
    for m in period_marks:
        v = m.get("value") or ""
        if has_points(v):
            nums += points(v)
        elif v == NOT_ATT and not m.get("excused") and rules["unexcused_na_as_zero"]:
            nums.append(0)
    if nums:
        avg = sum(nums) / len(nums)
        r = round_math(avg)
        if r == 0:
            return {"value": NOT_ATT, "avg": round(avg, 2), "reason": "н/а без уважительной причины"}
        return {"value": str(r), "avg": round(avg, 2), "reason": ""}
    filled = [v for v in vals if v]
    if not filled:
        return {"value": "", "avg": None, "reason": ""}
    if all(v == EXEMPT for v in filled):
        return {"value": EXEMPT, "avg": None, "reason": ""}
    if all(v == NOT_STUDIED for v in filled):
        return {"value": NOT_STUDIED, "avg": None, "reason": ""}
    passes = [v for v in filled if v in (PASS, FAIL)]
    if passes:
        return {"value": FAIL if FAIL == passes[-1] else PASS, "avg": None, "reason": ""}
    return {"value": NOT_ATT, "avg": None, "reason": "нет отметок в баллах"}


def suggest_final_mark(year, exam):
    """1.7.4: итоговая отметка по годовой и экзаменационной — среднее арифметическое всех баллов
    (двойная отметка — две отметки) с математическим округлением. Пример: 8 и 8/9 -> (8+8+9)/3 = 8,33 -> 8."""
    pts = expand([year or "", exam or ""])
    if not points(year or "") or not points(exam or ""):
        return None
    avg = sum(pts) / float(len(pts))
    return {"value": str(round_math(avg)), "avg": round(avg, 2), "count": len(pts), "reason": ""}


def stats(values, rules=None):
    """Показатели по набору отметок: количество по баллам и уровням,
    средний балл, КЗ %, СОУ %, количество н/а, зач. и т.д."""
    rules = dict(DEFAULT_RULES, **(rules or {}))
    by_point = {i: 0 for i in range(1, MAX + 1)}
    other = {PASS: 0, FAIL: 0, EXEMPT: 0, NOT_ATT: 0, NOT_STUDIED: 0}
    for v in values:
        if has_points(v):
            for p in points(v):
                by_point[p] += 1
        elif v in other:
            other[v] += 1
    n = sum(by_point.values())
    levels = {code: sum(by_point[p] for p in range(a, b + 1)) for code, _, (a, b) in LEVELS}
    res = {
        "count": n,
        "by_point": by_point,
        "levels": levels,
        "levels_pct": {k: (round(c * 100.0 / n, 1) if n else None) for k, c in levels.items()},
        "other": other,
        "avg": None, "kz": None, "sou": None,
    }
    if n:
        res["avg"] = round(sum(p * c for p, c in by_point.items()) / n, 2)
        good = sum(c for p, c in by_point.items() if p >= kz_threshold(rules))
        res["kz"] = round(good * 100.0 / n, 1)
        res["sou"] = round(sum(SOU_WEIGHTS[p] * c for p, c in by_point.items()) / n, 1)
    return res


def student_level(values):
    """Уровень учащегося — по самой низкой отметке (как в «Старт ШКОЛА»)."""
    pts = expand(values)
    if not pts:
        return None
    return level_of(min(pts))


def period_kinds(scheme="quarters"):
    if scheme == "halves":
        return [("h1", "1 полугодие"), ("h2", "2 полугодие")]
    return [("q1", "1 четверть"), ("q2", "2 четверть"), ("q3", "3 четверть"), ("q4", "4 четверть")]


def schemes_kinds(schemes):
    """Виды периодов для набора схем аттестации (объединение, без повторов)."""
    out = []
    for sc in ("quarters", "halves"):
        if sc in schemes:
            out += period_kinds(sc)
    return out


FINAL_KINDS = [("year", "Годовая"), ("exam", "Экзамен"), ("final", "Итоговая")]


def all_kinds(scheme="quarters"):
    return period_kinds(scheme) + FINAL_KINDS


def kind_name(kind):
    for k, n in period_kinds("quarters") + period_kinds("halves") + FINAL_KINDS:
        if k == kind:
            return n
    return kind
