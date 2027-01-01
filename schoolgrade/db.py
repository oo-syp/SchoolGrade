# -*- coding: utf-8 -*-
"""Хранилище данных SchoolGrade (SQLite, один файл schoolgrade.db).

Один процесс-сервер владеет базой; клиенты в локальной сети работают
через браузер, поэтому блокировок файла по сети нет."""
import json
import os
import shutil
import sqlite3
import threading
import time

SCHEMA_VERSION = 11

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS staff (
    id INTEGER PRIMARY KEY,
    last_name TEXT NOT NULL, first_name TEXT NOT NULL DEFAULT '', middle_name TEXT DEFAULT '',
    position TEXT DEFAULT '', education TEXT DEFAULT '', category TEXT DEFAULT '',
    degree TEXT DEFAULT '', title TEXT DEFAULT '', gender TEXT DEFAULT '',
    birth_date TEXT DEFAULT '', hire_date TEXT DEFAULT '', phone TEXT DEFAULT '', email TEXT DEFAULT '',
    pc_skill TEXT DEFAULT '', subjects_text TEXT DEFAULT '', note TEXT DEFAULT '',
    extra TEXT DEFAULT '{}', active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    login TEXT NOT NULL UNIQUE COLLATE NOCASE,
    pw_hash TEXT NOT NULL, pw_salt TEXT NOT NULL,
    full_name TEXT DEFAULT '', role TEXT NOT NULL,
    staff_id INTEGER REFERENCES staff(id) ON DELETE SET NULL,
    must_change INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created REAL, last_seen REAL, ip TEXT
);

CREATE TABLE IF NOT EXISTS years (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
    start_date TEXT, end_date TEXT, is_current INTEGER NOT NULL DEFAULT 0,
    scheme TEXT NOT NULL DEFAULT 'quarters'
);

CREATE TABLE IF NOT EXISTS periods (
    id INTEGER PRIMARY KEY, year_id INTEGER NOT NULL REFERENCES years(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, name TEXT NOT NULL, start_date TEXT, end_date TEXT,
    locked INTEGER NOT NULL DEFAULT 0,
    UNIQUE(year_id, kind)
);

CREATE TABLE IF NOT EXISTS notify_state (
    user_id INTEGER NOT NULL, key TEXT NOT NULL, until REAL, dismissed_sig TEXT,
    PRIMARY KEY(user_id, key)
);
CREATE TABLE IF NOT EXISTS notify_msgs (
    id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, text TEXT NOT NULL, link TEXT DEFAULT '',
    from_name TEXT DEFAULT '', created_at TEXT, done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS student_notes (
    id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    author_id INTEGER, shared INTEGER NOT NULL DEFAULT 0, text TEXT NOT NULL,
    created_at TEXT, updated_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_notes_student ON student_notes(student_id);

-- 2.0: выданные учебники и долги из SchoolLibrary (полный снимок, заменяется целиком)
CREATE TABLE IF NOT EXISTS library_loans (
    student_id INTEGER PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
    textbooks TEXT NOT NULL DEFAULT '[]', overdue TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS units (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL DEFAULT 'faculty', name TEXT NOT NULL, short TEXT DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 100, head_staff_id INTEGER, active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS session_items (
    id INTEGER PRIMARY KEY, assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    half TEXT NOT NULL DEFAULT 'h1', form TEXT NOT NULL DEFAULT 'exam', date TEXT DEFAULT '', examiner TEXT DEFAULT '',
    closed INTEGER NOT NULL DEFAULT 0,
    UNIQUE(assignment_id, half, form)
);

CREATE TABLE IF NOT EXISTS session_marks (
    id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES session_items(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    attempt INTEGER NOT NULL DEFAULT 1, value TEXT NOT NULL DEFAULT '', date TEXT DEFAULT '', note TEXT DEFAULT '',
    updated_by INTEGER, updated_at TEXT DEFAULT (datetime('now','localtime')),
    UNIQUE(item_id, student_id, attempt)
);

CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, short TEXT DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 100, eval_type TEXT NOT NULL DEFAULT 'points',
    category TEXT NOT NULL DEFAULT 'subject',
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS user_staff (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    staff_id INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
    PRIMARY KEY(user_id, staff_id)
);

CREATE TABLE IF NOT EXISTS classes (
    id INTEGER PRIMARY KEY, year_id INTEGER NOT NULL REFERENCES years(id) ON DELETE CASCADE,
    grade INTEGER NOT NULL, letter TEXT NOT NULL DEFAULT '',
    teacher_id INTEGER REFERENCES staff(id) ON DELETE SET NULL,
    profile TEXT DEFAULT '', shift INTEGER DEFAULT 1, room TEXT DEFAULT '',
    UNIQUE(year_id, grade, letter)
);

CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY,
    last_name TEXT NOT NULL, first_name TEXT NOT NULL DEFAULT '', middle_name TEXT DEFAULT '',
    gender TEXT DEFAULT '', birth_date TEXT DEFAULT '', personal_no TEXT DEFAULT '',
    address TEXT DEFAULT '', phone TEXT DEFAULT '',
    arrived_from TEXT DEFAULT '', study_form TEXT DEFAULT 'в учреждении образования',
    health_group TEXT DEFAULT '', pe_group TEXT DEFAULT '',
    language1 TEXT DEFAULT '', foreign1 TEXT DEFAULT '', foreign2 TEXT DEFAULT '',
    family_type TEXT DEFAULT '', parents TEXT DEFAULT '', parents_phone TEXT DEFAULT '',
    social TEXT DEFAULT '', hobbies TEXT DEFAULT '', note TEXT DEFAULT '',
    extra TEXT DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'active', left_date TEXT DEFAULT '', left_reason TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS class_students (
    id INTEGER PRIMARY KEY,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    date_in TEXT DEFAULT '', date_out TEXT DEFAULT '', note TEXT DEFAULT '',
    year_result TEXT DEFAULT '',
    UNIQUE(class_id, student_id)
);

CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    teacher_id INTEGER REFERENCES staff(id) ON DELETE SET NULL,
    group_name TEXT NOT NULL DEFAULT '',
    hours REAL DEFAULT 1, eval_type TEXT NOT NULL DEFAULT 'points',
    scheme TEXT,
    dual INTEGER NOT NULL DEFAULT 0,          -- 1.7.4: двойные отметки 9/8
    pc_room_id INTEGER,                       -- 1.7.4: кабинет для рассадки по ПК
    UNIQUE(class_id, subject_id, group_name)
);

-- 1.7.4: номера ПК учащихся. Постоянная рассадка — по нагрузке (класс + предмет, у подгрупп своя),
-- на отдельный урок — lesson_pcs (заменяет постоянную на этом уроке). Номер — свободная подпись.
CREATE TABLE IF NOT EXISTS pc_seats (
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    pc TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(assignment_id, student_id)
);
CREATE TABLE IF NOT EXISTS lesson_pcs (
    lesson_id INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    pc TEXT NOT NULL DEFAULT '',
    updated_by INTEGER, updated_at TEXT,
    PRIMARY KEY(lesson_id, student_id)
);

-- 1.6.2: выписки оценок из санатория, больницы и т. п. (без привязки к дате урока, только период)
CREATE TABLE IF NOT EXISTS extracts (
    id INTEGER PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    institution TEXT NOT NULL DEFAULT '',
    date_from TEXT NOT NULL, date_to TEXT NOT NULL,
    note TEXT DEFAULT '',
    created_by INTEGER, created_at TEXT
);
CREATE TABLE IF NOT EXISTS extract_marks (
    id INTEGER PRIMARY KEY,
    extract_id INTEGER NOT NULL REFERENCES extracts(id) ON DELETE CASCADE,
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_extract_marks_a ON extract_marks(assignment_id);
CREATE INDEX IF NOT EXISTS ix_extracts_s ON extracts(student_id);

CREATE TABLE IF NOT EXISTS assignment_students (
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    PRIMARY KEY(assignment_id, student_id)
);

CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY,
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    date TEXT NOT NULL, num INTEGER DEFAULT 1,
    topic TEXT DEFAULT '', homework TEXT DEFAULT '', work_type TEXT DEFAULT '',
    ktp_id INTEGER REFERENCES ktp(id) ON DELETE SET NULL,
    sub_id INTEGER
);
CREATE INDEX IF NOT EXISTS ix_lessons_a ON lessons(assignment_id, date);

-- 1.4: причина пропуска за весь день (вводит классный руководитель)
CREATE TABLE IF NOT EXISTS absence_days (
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    date TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', note TEXT DEFAULT '',
    set_by INTEGER, set_at TEXT,
    PRIMARY KEY(student_id, date)
);

-- 1.4: расписание (версии с даты; одна или две чередующиеся недели)
CREATE TABLE IF NOT EXISTS schedules (
    id INTEGER PRIMARY KEY, year_id INTEGER NOT NULL REFERENCES years(id) ON DELETE CASCADE,
    name TEXT NOT NULL DEFAULT '', start_date TEXT NOT NULL, weeks INTEGER NOT NULL DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS schedule_items (
    id INTEGER PRIMARY KEY,
    schedule_id INTEGER NOT NULL REFERENCES schedules(id) ON DELETE CASCADE,
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    week INTEGER NOT NULL DEFAULT 1, weekday INTEGER NOT NULL, lesson_no INTEGER NOT NULL,
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    room TEXT DEFAULT '', room_id INTEGER
);
CREATE INDEX IF NOT EXISTS ix_sched_items ON schedule_items(schedule_id, class_id);

-- 1.4: замены учителей
CREATE TABLE IF NOT EXISTS substitutions (
    id INTEGER PRIMARY KEY, date TEXT NOT NULL, lesson_no INTEGER NOT NULL DEFAULT 0,
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    absent_id INTEGER REFERENCES staff(id) ON DELETE SET NULL,
    substitute_id INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
    hours REAL NOT NULL DEFAULT 1, reason TEXT DEFAULT '', note TEXT DEFAULT '',
    created_by INTEGER, created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS ix_subs_date ON substitutions(date);

-- 1.5: справочник кабинетов, дежурство классов, экстренные оповещения
CREATE TABLE IF NOT EXISTS classrooms (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, short TEXT NOT NULL DEFAULT '',
    capacity INTEGER NOT NULL DEFAULT 0, kind TEXT NOT NULL DEFAULT 'regular',
    sort INTEGER NOT NULL DEFAULT 100, active INTEGER NOT NULL DEFAULT 1,
    plan TEXT NOT NULL DEFAULT ''             -- 1.7.4: план кабинета (JSON: размеры, ПК, столы, доска, дверь)
);
CREATE TABLE IF NOT EXISTS duty (
    id INTEGER PRIMARY KEY, class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    start_date TEXT NOT NULL, end_date TEXT NOT NULL, place TEXT NOT NULL DEFAULT '',
    created_by INTEGER, created_at TEXT DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY, text TEXT NOT NULL, bg TEXT NOT NULL DEFAULT '#c62828', fg TEXT NOT NULL DEFAULT '#ffffff',
    started REAL NOT NULL, until REAL NOT NULL, cancelled INTEGER NOT NULL DEFAULT 0, created_by INTEGER
);

-- 1.4: кабинет классного руководителя
CREATE TABLE IF NOT EXISTS parents (
    id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    relation TEXT DEFAULT '', fio TEXT DEFAULT '', phone TEXT DEFAULT '', work TEXT DEFAULT '', note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS student_social (
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    year_id INTEGER NOT NULL REFERENCES years(id) ON DELETE CASCADE,
    categories TEXT DEFAULT '', note TEXT DEFAULT '',
    PRIMARY KEY(student_id, year_id)
);
CREATE TABLE IF NOT EXISTS characteristics (
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    year_id INTEGER NOT NULL REFERENCES years(id) ON DELETE CASCADE,
    text TEXT DEFAULT '', updated_by INTEGER, updated_at TEXT,
    PRIMARY KEY(student_id, year_id)
);
CREATE TABLE IF NOT EXISTS activities (
    id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    year_id INTEGER NOT NULL REFERENCES years(id) ON DELETE CASCADE,
    name TEXT NOT NULL DEFAULT '', place TEXT DEFAULT '', leader TEXT DEFAULT '', hours TEXT DEFAULT '', note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS ktp (
    id INTEGER PRIMARY KEY,
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    num INTEGER NOT NULL DEFAULT 0, topic TEXT NOT NULL DEFAULT '', hours REAL NOT NULL DEFAULT 1,
    planned_date TEXT DEFAULT '', section TEXT DEFAULT '', note TEXT DEFAULT '', homework TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_ktp_a ON ktp(assignment_id, num);

CREATE TABLE IF NOT EXISTS marks (
    lesson_id INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    value TEXT NOT NULL, comment TEXT DEFAULT '', reason TEXT DEFAULT '',
    updated_by INTEGER, updated_at TEXT,
    PRIMARY KEY(lesson_id, student_id)
);

CREATE TABLE IF NOT EXISTS final_marks (
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, value TEXT NOT NULL, excused INTEGER NOT NULL DEFAULT 0,
    updated_by INTEGER, updated_at TEXT,
    PRIMARY KEY(assignment_id, student_id, kind)
);

CREATE TABLE IF NOT EXISTS behavior (
    class_id INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, value TEXT NOT NULL,
    updated_by INTEGER, updated_at TEXT,
    PRIMARY KEY(class_id, student_id, kind)
);

-- 1.6: SchoolPulse («Активность»): события на уроке и вне урока
CREATE TABLE IF NOT EXISTS pulse_types (
    id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'positive',      -- presence | positive | negative | extra
    role TEXT NOT NULL DEFAULT '',                  -- exit | return | late | ''
    polarity TEXT NOT NULL DEFAULT 'none',          -- pos | neg | none (как событие влияет на поведение)
    color TEXT NOT NULL DEFAULT '#6e6e73', icon TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1, is_extracurricular INTEGER NOT NULL DEFAULT 0,
    affects_behavior_recommendation INTEGER NOT NULL DEFAULT 0, behavior_weight REAL NOT NULL DEFAULT 0,
    max_per_lesson INTEGER NOT NULL DEFAULT 0, sort_order INTEGER NOT NULL DEFAULT 100
);
CREATE TABLE IF NOT EXISTS pulse_events (
    id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL, class_id INTEGER NOT NULL,
    type_id INTEGER NOT NULL, lesson_id INTEGER, assignment_id INTEGER,
    date TEXT NOT NULL, event_time TEXT NOT NULL, created_by INTEGER, batch_id TEXT DEFAULT '', note TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_pe_class ON pulse_events(class_id, date);
CREATE INDEX IF NOT EXISTS ix_pe_lesson ON pulse_events(lesson_id, student_id);
CREATE INDEX IF NOT EXISTS ix_pe_student ON pulse_events(student_id, date);
CREATE TABLE IF NOT EXISTS pulse_events_archive (
    id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL, class_id INTEGER NOT NULL,
    type_id INTEGER NOT NULL, lesson_id INTEGER, assignment_id INTEGER,
    date TEXT NOT NULL, event_time TEXT NOT NULL, created_by INTEGER, batch_id TEXT DEFAULT '', note TEXT DEFAULT '',
    archived_at TEXT
);
CREATE TABLE IF NOT EXISTS pulse_lesson_end (
    lesson_id INTEGER PRIMARY KEY, ended_at TEXT NOT NULL, ended_by INTEGER
);

-- 1.6.1: ручной порядок учащихся в журнале (для каждой нагрузки/кружка свой); без записей — по алфавиту
CREATE TABLE IF NOT EXISTS journal_order (
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    pos INTEGER NOT NULL,
    PRIMARY KEY(assignment_id, student_id)
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, ts TEXT DEFAULT (datetime('now','localtime')),
    user_id INTEGER, login TEXT, ip TEXT, action TEXT, details TEXT
);
CREATE INDEX IF NOT EXISTS ix_audit_ts ON audit(ts);

CREATE TABLE IF NOT EXISTS dep_packages (
    id INTEGER PRIMARY KEY, school TEXT DEFAULT '', year TEXT DEFAULT '',
    filename TEXT DEFAULT '', data TEXT NOT NULL,
    uploaded_at TEXT DEFAULT (datetime('now','localtime'))
);
"""

DEFAULT_SUBJECTS = [
    "Белорусский язык", "Белорусская литература", "Русский язык", "Русская литература",
    "Иностранный язык", "Математика", "Алгебра", "Геометрия", "Информатика",
    "Человек и мир", "Всемирная история", "История Беларуси", "Обществоведение",
    "География", "Биология", "Физика", "Астрономия", "Химия",
    "Трудовое обучение", "Изобразительное искусство", "Музыка", "Искусство (отечественная и мировая художественная культура)",
    "Черчение", "Физическая культура и здоровье", "Допризывная и медицинская подготовка",
    "Основы безопасности жизнедеятельности",
]


SUBJECT_SHORT = {
    "Белорусский язык": "Бел. яз.", "Белорусская литература": "Бел. лит.", "Русский язык": "Рус. яз.",
    "Русская литература": "Рус. лит.", "Иностранный язык": "Ин. яз.", "Математика": "Матем.", "Алгебра": "Алгебра",
    "Геометрия": "Геометр.", "Информатика": "Информ.", "Человек и мир": "Чел. и мир", "Всемирная история": "Всем. ист.",
    "История Беларуси": "Ист. Бел.", "Обществоведение": "Общество.", "География": "Географ.", "Биология": "Биолог.",
    "Физика": "Физика", "Астрономия": "Астроном.", "Химия": "Химия", "Трудовое обучение": "Труд. обуч.",
    "Изобразительное искусство": "ИЗО", "Музыка": "Музыка", "Искусство (отечественная и мировая художественная культура)": "Искусство",
    "Черчение": "Черчение", "Физическая культура и здоровье": "ФКиЗ", "Допризывная и медицинская подготовка": "ДП/МП",
    "Основы безопасности жизнедеятельности": "ОБЖ",
}


class Database(object):
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        new = not os.path.exists(path)
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = NORMAL")
        with self.lock:
            meta_exists = self.conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone() is not None
            had_schema = meta_exists and self.conn.execute(
                "SELECT 1 FROM meta WHERE key='schema'").fetchone() is not None
            self.conn.executescript(SCHEMA)
            if not had_schema:
                self.conn.execute("INSERT OR IGNORE INTO meta(key,value) VALUES('schema',?)", (str(SCHEMA_VERSION),))
            self._migrate()
            self._ensure_cols()
        self.is_new = new

    def _migrate(self):
        """Автоматически привести базу прежней версии к текущей схеме,
        сохранив все данные. Запускается при каждом открытии базы."""
        cur = int(self.conn.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0])
        if cur >= SCHEMA_VERSION:
            return

        def has_col(table, col):
            return any(r[1] == col for r in self.conn.execute("PRAGMA table_info(%s)" % table))

        # --- версия 1 -> 2 ---
        if cur < 2:
            if not has_col("subjects", "category"):
                self.conn.execute("ALTER TABLE subjects ADD COLUMN category TEXT NOT NULL DEFAULT 'subject'")
            self.conn.execute("CREATE TABLE IF NOT EXISTS user_staff ("
                              "user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, "
                              "staff_id INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE, "
                              "PRIMARY KEY(user_id, staff_id))")
            # перенести привязку staff_id из users в user_staff
            for u in self.conn.execute("SELECT id, staff_id FROM users WHERE staff_id IS NOT NULL").fetchall():
                self.conn.execute("INSERT OR IGNORE INTO user_staff(user_id,staff_id) VALUES(?,?)", (u[0], u[1]))
            # обфускация существующих персональных данных
            try:
                from . import crypto
                for table in ("students", "staff"):
                    cols = crypto.SENSITIVE[table]
                    rows = self.conn.execute("SELECT id, %s FROM %s" % (",".join(cols), table)).fetchall()
                    for r in rows:
                        upd = {}
                        for i, c in enumerate(cols):
                            v = r[i + 1]
                            if v not in (None, "") and not crypto.is_encrypted(v):
                                upd[c] = crypto.encrypt(v)
                        if upd:
                            self.conn.execute("UPDATE %s SET %s WHERE id=?" % (table, ",".join(k + "=?" for k in upd)),
                                              list(upd.values()) + [r[0]])
            except Exception as e:  # noqa
                import sys
                sys.stderr.write("Обфускация при миграции пропущена: %s\n" % e)
            self.conn.execute("UPDATE meta SET value='2' WHERE key='schema'")

        # --- версия 2 -> 3: календарно-тематическое планирование ---
        if cur < 3:
            self.conn.execute("CREATE TABLE IF NOT EXISTS ktp ("
                              "id INTEGER PRIMARY KEY, "
                              "assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE, "
                              "num INTEGER NOT NULL DEFAULT 0, topic TEXT NOT NULL DEFAULT '', hours REAL NOT NULL DEFAULT 1, "
                              "planned_date TEXT DEFAULT '', section TEXT DEFAULT '', note TEXT DEFAULT '')")
            self.conn.execute("CREATE INDEX IF NOT EXISTS ix_ktp_a ON ktp(assignment_id, num)")
            if not has_col("lessons", "ktp_id"):
                self.conn.execute("ALTER TABLE lessons ADD COLUMN ktp_id INTEGER REFERENCES ktp(id) ON DELETE SET NULL")
            self.conn.execute("UPDATE meta SET value='3' WHERE key='schema'")

        # --- версия 3 -> 4: домашнее задание в КТП ---
        if cur < 4:
            if not has_col("ktp", "homework"):
                self.conn.execute("ALTER TABLE ktp ADD COLUMN homework TEXT DEFAULT ''")
            self.conn.execute("UPDATE meta SET value='4' WHERE key='schema'")

        # --- версия 4 -> 5 (1.4): причины пропусков, замены ---
        if cur < 5:
            if not has_col("marks", "reason"):
                self.conn.execute("ALTER TABLE marks ADD COLUMN reason TEXT DEFAULT ''")
            if not has_col("lessons", "sub_id"):
                self.conn.execute("ALTER TABLE lessons ADD COLUMN sub_id INTEGER")
            self.conn.execute("UPDATE meta SET value='5' WHERE key='schema'")
        if cur < 6:
            # 1.5: schedule_items.room_id + перенос текстовых кабинетов в справочник
            if not has_col("schedule_items", "room_id"):
                self.conn.execute("ALTER TABLE schedule_items ADD COLUMN room_id INTEGER")
            names = [r[0] for r in self.conn.execute(
                "SELECT DISTINCT TRIM(room) FROM schedule_items WHERE room IS NOT NULL AND TRIM(room)<>'' ORDER BY 1")]
            for i, nm in enumerate(names):
                row = self.conn.execute("SELECT id FROM classrooms WHERE name=?", (nm,)).fetchone()
                rid = row[0] if row else self.conn.execute(
                    "INSERT INTO classrooms(name,short,sort) VALUES(?,?,?)", (nm, nm, (i + 1) * 10)).lastrowid
                self.conn.execute("UPDATE schedule_items SET room_id=? WHERE TRIM(room)=?", (rid, nm))
            self.conn.execute("UPDATE meta SET value='6' WHERE key='schema'")
        if cur < 7:
            # 1.6: SchoolPulse — таблицы создаёт SCHEMA (CREATE IF NOT EXISTS); типы событий заполняет pulse.ensure_types()
            self.conn.execute("UPDATE meta SET value='7' WHERE key='schema'")
        if cur < 8:
            # 1.6.1: journal_order создаёт SCHEMA (CREATE IF NOT EXISTS)
            self.conn.execute("UPDATE meta SET value='8' WHERE key='schema'")
        if cur < 9:
            # 1.6.2: вид аттестации по предмету + выписки оценок (таблицы создаёт SCHEMA)
            if not has_col("assignments", "scheme"):
                self.conn.execute("ALTER TABLE assignments ADD COLUMN scheme TEXT")
            self.conn.execute("UPDATE meta SET value='9' WHERE key='schema'")
        if cur < 10:
            # 1.7.4: двойные отметки, номера ПК (таблицы pc_seats и lesson_pcs создаёт SCHEMA), план кабинета
            for t, c, ddl in (("assignments", "dual", "INTEGER NOT NULL DEFAULT 0"), ("assignments", "pc_room_id", "INTEGER"),
                              ("classrooms", "plan", "TEXT NOT NULL DEFAULT ''")):
                if not has_col(t, c):
                    self.conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (t, c, ddl))
            self.conn.execute("UPDATE meta SET value='10' WHERE key='schema'")
        if cur < 11:
            # 2.1: код справочника у предмета, поля учащихся и классов из справочников (колонки добавляет _ensure_cols)
            self.conn.execute("UPDATE meta SET value='11' WHERE key='schema'")

    # 2.0: колонки, которые добавляются и в новую, и в старую базу (проверяются при каждом открытии)
    EXTRA_COLS = (
        ("classes", "faculty_id", "INTEGER"),          # колледж/ВУЗ: факультет (отделение) группы
        ("staff", "chair_id", "INTEGER"),              # кафедра (цикловая комиссия) преподавателя
        ("users", "unit_id", "INTEGER"),               # подразделение декана / заведующего кафедрой
        ("subjects", "chair_id", "INTEGER"),           # кафедра дисциплины
        ("subjects", "ref_code", "TEXT NOT NULL DEFAULT ''"),           # 2.1: код пункта справочника предметов
        ("students", "dev_disorder", "TEXT DEFAULT ''"),               # 2.1: нарушение развития (справочник)
        ("students", "disability_group", "TEXT DEFAULT ''"),           # 2.1: группа инвалидности (справочник)
        ("classes", "class_type", "TEXT DEFAULT ''"),                  # 2.1: тип класса (справочник)
        ("classes", "study_level", "TEXT DEFAULT ''"),                 # 2.1: уровень изучения предметов (справочник)
        ("classes", "edu_level", "TEXT DEFAULT ''"),                   # 2.1: ступень образования (справочник)
    )

    def _ensure_cols(self):
        for t, c, ddl in self.EXTRA_COLS:
            cols = [r[1] for r in self.conn.execute("PRAGMA table_info(%s)" % t).fetchall()]
            if c not in cols:
                self.conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (t, c, ddl))

    # ------------------------------------------------------------ helpers
    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        with self.lock:
            r = self.conn.execute(sql, args).fetchone()
            return dict(r) if r else None

    def val(self, sql, args=()):
        with self.lock:
            r = self.conn.execute(sql, args).fetchone()
            return r[0] if r else None

    def ex(self, sql, args=()):
        with self.lock:
            cur = self.conn.execute(sql, args)
            return cur.lastrowid

    def tx(self):
        return _Tx(self)

    # ------------------------------------------------------------ settings
    def get_setting(self, key, default=None):
        v = self.val("SELECT value FROM settings WHERE key=?", (key,))
        if v is None:
            return default
        try:
            return json.loads(v)
        except ValueError:
            return v

    def set_setting(self, key, value):
        self.ex("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value, ensure_ascii=False)))

    def audit(self, user, ip, action, details=""):
        try:
            if not isinstance(details, str):
                details = json.dumps(details, ensure_ascii=False)
            self.ex("INSERT INTO audit(user_id,login,ip,action,details) VALUES(?,?,?,?,?)",
                    (user and user.get("id"), user and user.get("login"), ip, action, details[:4000]))
        except Exception:
            pass

    # ------------------------------------------------------------ backups
    def backup(self, dest_dir, label="manual"):
        if not os.path.isdir(dest_dir):
            os.makedirs(dest_dir)
        name = "schoolgrade_{}_{}.db".format(time.strftime("%Y-%m-%d_%H-%M-%S"), label)
        dest = os.path.join(dest_dir, name)
        with self.lock:
            target = sqlite3.connect(dest)
            try:
                self.conn.backup(target)
            finally:
                target.close()
        return dest

    def prune_backups(self, dest_dir, keep=30):
        try:
            files = sorted(f for f in os.listdir(dest_dir) if f.startswith("schoolgrade_") and f.endswith(".db"))
            for f in files[:-keep]:
                os.remove(os.path.join(dest_dir, f))
        except OSError:
            pass

    def restore(self, src):
        """Восстановить базу из файла резервной копии (заменяет текущие данные)."""
        with self.lock:
            check = sqlite3.connect(src)
            try:
                tables = [r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")]
                if "students" not in tables or "final_marks" not in tables:
                    raise ValueError("Файл не является базой SchoolGrade")
                check.backup(self.conn)
            finally:
                check.close()

    def close(self):
        with self.lock:
            self.conn.close()


class _Tx(object):
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.lock.acquire()
        self.db.conn.execute("BEGIN")
        return self.db

    def __exit__(self, et, ev, tb):
        try:
            if et is None:
                self.db.conn.execute("COMMIT")
            else:
                self.db.conn.execute("ROLLBACK")
        finally:
            self.db.lock.release()
        return False


def copy_file(src, dst):
    shutil.copyfile(src, dst)
