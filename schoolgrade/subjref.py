# -*- coding: utf-8 -*-
"""2.1: связь предметов учреждения со справочником предметов (subjects.ref_code).

Название предмета можно вводить свободно (подсказка из справочника), но если название совпало с пунктом справочника
(общим или «своим» пунктом учреждения), у предмета запоминается код этого пункта. Уже созданные предметы привязываются
по названию без учёта регистра, лишних пробелов и различий «е/ё»; ничего не удаляется и не переименовывается.
"""
from . import refs as RF


def norm_name(s):
    """Название для сравнения: регистр, пробелы, ё/е, латинская i/I вместо кириллической і/І."""
    s = RF.norm(s).replace("i", "і")
    return s.replace("\u2013", "-").replace("\u2014", "-")


def index(refs):
    """norm(название) -> (код, название) по справочнику предметов страны (с устаревшими и скрытыми пунктами)."""
    out = {}
    for it in refs.items("subjects", hidden=True, obsolete=True):
        out.setdefault(norm_name(it["name"]), (it["code"], it["name"]))
    return out


def match(refs, name, idx=None):
    """Код справочника для названия или пустая строка."""
    idx = idx if idx is not None else index(refs)
    hit = idx.get(norm_name(name))
    return hit[0] if hit else ""


def find_existing(db, refs, name):
    """Предмет учреждения для названия из плана: по точному названию, затем по коду справочника, затем по нормализованному."""
    sb = db.one("SELECT * FROM subjects WHERE name=?", (name,))
    if sb:
        return sb
    code = match(refs, name)
    if code:
        sb = db.one("SELECT * FROM subjects WHERE ref_code=? ORDER BY id", (code,))
        if sb:
            return sb
    n = norm_name(name)
    for sb in db.q("SELECT * FROM subjects ORDER BY id"):
        if norm_name(sb["name"]) == n:
            return sb
    return None


def bind_all(db, refs):
    """Привязывает предметы без кода к справочнику по названию. Возвращает число привязанных."""
    rows = db.q("SELECT id, name FROM subjects WHERE COALESCE(ref_code,'')=''")
    if not rows:
        return 0
    idx = index(refs)
    n = 0
    for r in rows:
        code = match(refs, r["name"], idx)
        if code:
            db.ex("UPDATE subjects SET ref_code=? WHERE id=?", (code, r["id"]))
            n += 1
    return n


def unbound(db):
    return db.q("SELECT id, name FROM subjects WHERE COALESCE(ref_code,'')='' ORDER BY sort, name")
