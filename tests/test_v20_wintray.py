# -*- coding: utf-8 -*-
"""2.0: окно сервера (exe без автозапуска) при сворачивании уходит в значок — логика без Windows."""
from schoolgrade import tray


class FakeRoot(object):
    def __init__(self):
        self.st, self.calls, self.binds, self.afters = "normal", [], {}, []

    def state(self, v=None):
        if v is None:
            return self.st
        self.st = v

    def withdraw(self):
        self.st = "withdrawn"; self.calls.append("withdraw")

    def deiconify(self):
        self.st = "normal"; self.calls.append("deiconify")

    def lift(self): pass

    def focus_force(self): pass

    def bind(self, ev, fn, add=None):
        self.binds[ev] = fn

    def after(self, ms, fn):
        self.afters.append(fn)


class Ev(object):
    def __init__(self, w): self.widget = w


def test_minimize_hides_to_tray_and_back(monkeypatch):
    shown = []
    monkeypatch.setattr(tray, "IS_WIN", True)
    monkeypatch.setattr(tray.WindowTray, "start", lambda self: True)
    monkeypatch.setattr(tray.WindowTray, "show", lambda self: shown.append("icon+"))
    monkeypatch.setattr(tray.WindowTray, "hide", lambda self: shown.append("icon-"))
    r = FakeRoot(); allow = {"v": True}; quit_calls = []
    wt = tray.attach_window(r, "SchoolGrade", None, lambda: allow["v"],
                            {"open": lambda: None, "support": None, "quit": lambda: quit_calls.append(1)})
    assert wt and "<Unmap>" in r.binds
    r.st = "iconic"; r.binds["<Unmap>"](Ev(r))
    assert r.calls == ["withdraw"] and shown == ["icon+"]
    wt.queue.put(tray.WindowTray.SHOW); r.afters[0]()
    assert r.st == "normal" and shown == ["icon+", "icon-"]
    # при автозапуске окно сворачивается как обычно
    allow["v"] = False; r.calls = []; r.st = "iconic"; r.binds["<Unmap>"](Ev(r))
    assert r.calls == []
    # «Закрыть программу…» из меню значка: окно показывается, затем обычное подтверждение
    allow["v"] = True; r.binds["<Unmap>"](Ev(r)); n = len(r.afters)
    wt.queue.put(tray.WindowTray.QUIT); r.afters[-1]()
    assert r.st == "normal"
    r.afters[n]()  # отложенный quit
    assert quit_calls == [1]


def test_not_windows_returns_none(monkeypatch):
    monkeypatch.setattr(tray, "IS_WIN", False)
    assert tray.attach_window(FakeRoot(), "X", None, lambda: True, {}) is None
