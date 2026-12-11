"""Команда в окне программы: адрес сервера в Настройках → раздел «Команда» в меню → вход → смена временного
пароля → админ создаёт аккаунт и видит временный пароль. Настоящий team_server на 127.0.0.1 (временная база).
Пароли в лог программы и team.json не попадают. Запуск: HOME/TMPDIR временные; внешняя сеть не нужна."""
import json
import os
import shutil
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import customtkinter as ctk  # noqa: E402
from tkinter import messagebox  # noqa: E402

import _team_server  # noqa: E402

SCR = os.path.join(__import__("tempfile").gettempdir(), "sheqel_tests", "team_gui")
shutil.rmtree(SCR, ignore_errors=True)
os.makedirs(os.path.join(SCR, "desktop"))
json.dump({"spellcheck_online": False, "error_reports_notice_shown": True, "error_reports_enabled": False},
          open(os.path.join(SCR, "config.json"), "w"))
app.CONFIG_PATH = os.path.join(SCR, "config.json")
app.STATE_PATH = os.path.join(SCR, "data", "state.json")
app.VOICE_DATA_DIR = os.path.join(SCR, "data", "voices")
app.LOG_FILE_PATH = os.path.join(SCR, "app.log")
app.FACE_POINTS_PATH = os.path.join(SCR, "faces.json")
app.APP_DATA_DIR = os.path.join(SCR, "appdata")
app.ERROR_REPORT_URL = ""
app.desktop_dir = lambda: os.path.join(SCR, "desktop")
app.fetch_elevenlabs_balance = lambda key: None
threading.excepthook = app._thread_excepthook
for name in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, name, lambda *a, **k: None)
messagebox.askyesno = lambda *a, **k: True

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""), flush=True)


if not _team_server.available():
    check("team_server/.venv есть", False)
    sys.exit(1)
srv = _team_server.LocalTeamServer().__enter__()
# Блокируем внешнюю сеть (обновления, PyPI): разрешён только наш сервер на 127.0.0.1.
_real_request = app.requests.request
_real_get = app.requests.get


def _local_only(fn):
    def wrapped(method_or_url, *a, **k):
        url = a[0] if a and str(method_or_url).isupper() else method_or_url
        if not str(url).startswith("http://127.0.0.1"):
            raise RuntimeError("сеть в тесте запрещена")
        return fn(method_or_url, *a, **k)
    return wrapped


app.requests.request = _local_only(_real_request)
app.requests.get = _local_only(_real_get)
app.requests.post = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("сеть в тесте запрещена"))
app.LipsyncTwoModeApp._check_ytdlp_update = lambda self: None

w = app.LipsyncTwoModeApp()
errors = []
w.report_callback_exception = lambda *exc: errors.append("".join(traceback.format_exception(*exc)))


def walk(x):
    yield x
    for ch in x.winfo_children():
        yield from walk(ch)


def texts(root):
    return [x.cget("text") for x in walk(root) if isinstance(x, (ctk.CTkLabel, ctk.CTkButton))]


def button(root, text):
    return next((x for x in walk(root) if isinstance(x, ctk.CTkButton) and x.cget("text") == text), None)


def entries(root):
    return [x for x in walk(root) if isinstance(x, ctk.CTkEntry)]


NEW_PW = "-".join(("anna", "own", "pass", "77"))
state = {}


def flow():
    yield 1.0
    check("1. без адреса сервера раздела «Команда» в меню нет", "team_account" not in w._nav_buttons)
    w.show_settings_panel()
    yield 0.4
    panel = w._panels["settings"]
    url_entry = next(e for e in entries(panel) if e.cget("placeholder_text") == "team.example.com")
    url_entry.insert(0, "http://example.com")
    button(panel, "Сохранить").invoke()
    yield 0.2
    check("2. http:// чужого сервера не сохраняется", not w._team.get("server_url")
          and any("https" in t for t in texts(panel)))
    url_entry.delete(0, "end")
    url_entry.insert(0, srv.url)
    button(panel, "Сохранить").invoke()
    yield 0.3
    check("3. адрес сохранён → в меню появился «Аккаунт» (Команда)", "team_account" in w._nav_buttons
          and app.load_team_state().get("server_url") == srv.url)
    check("3a. «Настройки» внизу меню на месте", "settings" in w._nav_buttons
          and w._nav_buttons["settings"].winfo_exists())

    # — админ входит —
    w.show_team_panel()
    yield 0.4
    p = w._panels["team_account"]
    check("4. открывается форма входа", "Вход" in texts(p) and button(p, "Войти") is not None)
    lg, pw = entries(p)[:2]
    check("5. поле пароля скрывает ввод", pw.cget("show") == "•")
    lg.insert(0, "lead")
    pw.insert(0, "wrong-password-0")
    button(p, "Войти").invoke()
    yield lambda: not w._team_busy and "Неверный логин или пароль." in texts(w._panels["team_account"])
    check("6. неверный пароль → «Неверный логин или пароль.»", "Неверный логин или пароль." in texts(p))
    lg, pw = entries(p)[:2]
    lg.delete(0, "end")
    lg.insert(0, "lead")
    pw.insert(0, _team_server.ADMIN_PW)
    button(p, "Войти").invoke()
    yield lambda: not w._team_busy and w._team.get("token") and w._team_users is not None
    yield 0.3
    t = texts(p)
    check("7. админ вошёл: аккаунт и список «Аккаунты команды»", "Lead" in t and "Аккаунты команды" in t, str(t[:6]))

    # — создаёт Anna —
    name_e, login_e = entries(p)[-2:]
    name_e.insert(0, "Anna")
    login_e.insert(0, "Anna")
    button(p, "Создать аккаунт").invoke()
    yield lambda: w._team_temp_shown and not w._team_busy
    yield 0.4
    temp = w._team_temp_shown[1]
    t = texts(p)
    check("8. временный пароль показан админу один раз", temp in t and any("Временный пароль для Anna" in x for x in t))
    check("9. в списке Anna «ещё не сменил временный пароль»",
          any("ещё не сменил временный пароль" in x for x in t))
    button(p, "Скрыть").invoke()
    yield 0.3
    check("10. «Скрыть» убирает пароль с экрана и из памяти", temp not in texts(p) and w._team_temp_shown is None)
    state["temp"] = temp

    # — выход и вход как Anna —
    button(p, "Выйти").invoke()
    yield lambda: not w._team.get("token") and not w._team_busy
    yield 0.3
    check("11. «Выйти» → снова форма входа", button(p, "Войти") is not None and "token" not in app.load_team_state())
    lg, pw = entries(p)[:2]
    lg.insert(0, "Anna")
    pw.insert(0, temp)
    button(p, "Войти").invoke()
    yield lambda: not w._team_busy and w._team.get("token")
    yield 0.4
    check("12. временный пароль → экран «Смени временный пароль»", "Смени временный пароль" in texts(p))
    new_e, rep_e = entries(p)[:2]
    check("13. временный пароль второй раз не спрашивается", len(entries(p)) == 2)
    new_e.insert(0, "Anna")
    rep_e.insert(0, "Anna")
    button(p, "Сохранить пароль").invoke()
    yield 0.3
    check("14. пароль = логин/короткий → подсказка до отправки",
          any("не короче" in x for x in texts(p)) and (w._team_user() or {}).get("must_change_password"))
    new_e, rep_e = entries(p)[:2]
    new_e.insert(0, NEW_PW)
    rep_e.insert(0, NEW_PW)
    button(p, "Сохранить пароль").invoke()
    yield lambda: not w._team_busy and not (w._team_user() or {}).get("must_change_password")
    yield 0.4
    t = texts(p)
    check("15. пароль сменён → экран аккаунта Anna без админки",
          "Anna" in t and "Аккаунты команды" not in t and any("Пароль изменён" in x for x in t), str(t[:8]))

    # — следы паролей —
    yield 0.3
    blob = open(app.team_state_path(), encoding="utf-8").read()
    log = open(app.LOG_FILE_PATH, encoding="utf-8").read() if os.path.exists(app.LOG_FILE_PATH) else ""
    secrets_ = [_team_server.ADMIN_PW, temp, NEW_PW]
    check("16. в team.json нет паролей (только адрес, токен, имя)", not any(s in blob for s in secrets_))
    check("17. в логе программы нет паролей и токена",
          not any(s in log for s in secrets_ + [w._team.get("token", "x")]) and "вход выполнен" in log)
    check("18. временный пароль не остался в памяти окна",
          w._team_pending_pw is None and w._team_temp_shown is None)

    # — убрать адрес → раздел пропадает —
    w.show_settings_panel()
    yield 0.3
    panel = w._panels["settings"]
    url_entry = next(e for e in entries(panel) if e.cget("placeholder_text") == "team.example.com")
    url_entry.delete(0, "end")
    button(panel, "Сохранить").invoke()
    yield 0.3
    check("19. адрес убран → раздела «Команда» нет, сессия забыта",
          "team_account" not in w._nav_buttons and not app.load_team_state().get("token"))
    check("20. исключений в окне нет", not errors, (errors[:1] or [""])[0][-400:])
    w._on_close()


gen = flow()


def tick():
    try:
        r = next(gen)
    except StopIteration:
        return
    except Exception:
        traceback.print_exc()
        results.append(False)
        try:
            w.destroy()
        except Exception:
            pass
        return
    if callable(r):
        start = time.time()

        def poll():
            ok = False
            try:
                ok = r()
            except Exception:
                pass
            if ok or time.time() - start > 20:
                tick()
            else:
                w.after(50, poll)
        w.after(50, poll)
    else:
        w.after(int(r * 1000), tick)


w.after(300, tick)
try:
    w.mainloop()
except Exception:
    traceback.print_exc()
srv.__exit__()
print(f"\nИтог: {sum(results)}/{len(results)}", flush=True)
os._exit(0 if results and all(results) else 1)
