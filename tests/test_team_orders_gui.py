"""Команда → «Заказы» в окне: «К сдаче», «Новый заказ» (заказчик инлайн, количество, исполнитель, срок, комментарий),
«+1 сдал» и «Отменить», «Мои / Все» (запоминается), закрытие в «Готово», удаление и правка, вид участника.
Настоящий team_server на 127.0.0.1 (временная база), внешняя сеть закрыта. SHOTS=папка — снимки экрана."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import customtkinter as ctk  # noqa: E402
from tkinter import messagebox  # noqa: E402

import _team_server  # noqa: E402

SCR = os.path.join(__import__("tempfile").gettempdir(), "sheqel_tests", "team_orders_gui")
SHOTS = os.environ.get("SHOTS", "")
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
app.TEAM_UNDO_SEC = 30          # плашка «Отменить» не исчезает посреди проверки
threading.excepthook = app._thread_excepthook
for name in ("showinfo", "showwarning", "showerror"):
    setattr(messagebox, name, lambda *a, **k: None)
messagebox.askyesno = lambda *a, **k: True

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""), flush=True)


srv = _team_server.LocalTeamServer().__enter__()
_real_request, _real_get = app.requests.request, app.requests.get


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

# Сессии: Lead (админ) и Anna (участник, свой пароль уже задан)
admin = app.TeamClient(srv.url)
admin_user = admin.login(_team_server.ADMIN_LOGIN, _team_server.ADMIN_PW)
temp = admin.create_user("Anna", "Anna")["temp_password"]
anna = app.TeamClient(srv.url)
anna.login("Anna", temp)
anna_user = anna.change_password(temp, "-".join(("anna", "own", "pass", "7")))
app.save_team_state({"server_url": srv.url, "token": admin.token, "user": admin_user})

w = app.LipsyncTwoModeApp()
w.geometry("1150x860")
errors = []
w.report_callback_exception = lambda *exc: errors.append("".join(traceback.format_exception(*exc)))


def walk(x):
    yield x
    for ch in x.winfo_children():
        yield from walk(ch)


def P():
    return w._panels["team_orders"]


def texts(root=None):
    return [x.cget("text") for x in walk(root or P()) if isinstance(x, (ctk.CTkLabel, ctk.CTkButton))]


def button(text, root=None):
    return next((x for x in walk(root or P()) if isinstance(x, ctk.CTkButton) and x.cget("text") == text), None)


def entries(root=None):
    return [x for x in walk(root or P()) if isinstance(x, ctk.CTkEntry)]


def server_order():
    return next((o for o in admin.tracker()["orders"] if o["client_name"] == "Дима"), None)


def shot(name):
    if not SHOTS:
        return
    w.update()
    x, y, ww, hh = w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()
    subprocess.run(["screencapture", "-x", "-R", f"{x},{y},{ww},{hh}", os.path.join(SHOTS, name)], check=False)


def idle_load():
    return w._to is not None and not w._to["loading"]


def flow():
    yield 1.0
    check("1. в меню «Заказы» и «Аккаунт»", "team_orders" in w._nav_buttons and "team_account" in w._nav_buttons)
    w.show_team_orders_panel()
    yield idle_load
    yield 0.5
    t = texts()
    check("2. «К сдаче», дата, три плитки, «Мои / Все», пусто",
          "К сдаче" in t and "Осталось сдать" in t and "Горит" in t and "Сдано сегодня" in t
          and "Мои · 0" in t and "Все · 0" in t and "Открытых заказов нет." in t, str(t[:12]))
    check("3. админ видит «+» (новый заказ)", button("+") is not None)

    # — Новый заказ —
    button("+").invoke()
    yield 0.4
    check("4. форма «Новый заказ», по умолчанию: 1 видео, «Я», «Без срока»", "Новый заказ" in texts()
          and "1" in texts() and any("1 видео · делаешь ты · без срока" in x for x in texts()))
    button("Создать заказ").invoke()
    yield 0.3
    check("5. без заказчика — ошибка под полем, без окна", "Выбери, кто заказал." in texts())
    button("+ заказчик").invoke()
    yield 0.3
    e = next(x for x in entries() if x.cget("placeholder_text") == "Имя заказчика")
    e.insert(0, "Дима")
    button("Добавить").invoke()
    yield lambda: w._to["form"]["client_id"]
    yield 0.4
    for _ in range(2):
        button("+", w._to["pin"]["scroll"]).invoke()
        yield 0.15
    button("Anna").invoke()
    yield 0.2
    button("Сегодня").invoke()
    yield 0.3
    note = next(x for x in entries() if x.cget("placeholder_text") == "Необязательно")
    note.insert(0, "Рилсы 9:16")
    note._entry.event_generate("<KeyRelease>")
    yield 0.3
    summary = [x for x in texts() if x.startswith("Дима · ")]
    check("6. строка-итог: «Дима · 3 видео · делает Anna · до …»", summary and summary[0].startswith(
        "Дима · 3 видео · делает Anna · до "), str(summary))
    shot("2_new_order.png")
    button("Создать заказ").invoke()
    yield lambda: w._to["mode"] == "list" and idle_load() and server_order()
    yield 0.6
    t = texts()
    o = server_order()
    check("7. заказ создан на сервере и показан карточкой", o and o["count"] == 3 and o["assignee_name"] == "Anna"
          and o["note"] == "Рилсы 9:16" and "Дима" in t and "3 видео · делает Anna" in t and "сегодня" in t, str(t[:20]))
    check("8. плитки: осталось 3, горит 3; «Все · 1»", t[t.index("Осталось сдать") + 1] == "3"
          and t[t.index("Горит") + 1] == "3" and "Все · 1" in t)
    check("9. плашка «Заказ Дима создан» с «Отменить»", "Заказ Дима создан" in texts(w._to["pin"]["bottom"])
          and button("Отменить", w._to["pin"]["bottom"]) is not None)

    # — +1 и отмена —
    button("+1 сдал").invoke()
    yield lambda: any(x.startswith("+1 для Дима") for x in texts(w._to["pin"]["bottom"]))
    yield idle_load
    yield 0.4
    t = texts()
    check("10. «+1 сдал» → «сдано 1 из 3», «Сдано сегодня» 1, плашка «+1 для Дима · 1 из 3»",
          "сдано 1 из 3" in t and t[t.index("Сдано сегодня") + 1] == "1"
          and "+1 для Дима · 1 из 3" in texts(w._to["pin"]["bottom"]) and server_order()["delivered"] == 1)
    shot("1_orders_list.png")
    button("Отменить", w._to["pin"]["bottom"]).invoke()
    yield lambda: server_order()["delivered"] == 0
    yield idle_load
    yield 0.4
    check("11. «Отменить» → на сервере 0, на экране «сдано 0 из 3»", "сдано 0 из 3" in texts())

    # — Мои / Все —
    button("Мои · 0").invoke()
    yield 0.4
    check("12. «Мои» у админа пусто: «На тебе сейчас ничего не висит.»",
          "На тебе сейчас ничего не висит." in texts() and w._panel_state_get("team_orders", "mine") is True)
    button("Все · 1").invoke()
    yield 0.4

    # — закрыть полностью —
    for i in range(3):
        button("+1 сдал").invoke()
        yield lambda: server_order()["delivered"] == i + 1
        yield idle_load
        yield 0.3
    yield 0.4
    t = texts()
    check("13. последняя сдача → «Заказ Дима сдан полностью», карточка ушла в «Готово · 1»",
          "Заказ Дима сдан полностью" in texts(w._to["pin"]["bottom"]) and "Готово · 1" in t
          and any(x.startswith("Дима · 3 видео · Anna · сдано сегодня") for x in t) and "+1 сдал" not in t)
    button("Отменить", w._to["pin"]["bottom"]).invoke()
    yield lambda: server_order()["status"] == "open"
    yield idle_load
    yield 0.4
    check("14. «Отменить» → заказ снова открыт, «сдано 2 из 3»", "сдано 2 из 3" in texts())

    # — изменить и удалить (то, что в меню «⋯») —
    w._to_open_form(server_order())
    yield 0.4
    check("15. «Изменить заказ»: форма заполнена", "Изменить заказ" in texts()
          and any(x.startswith("Дима · 3 видео · делает Anna") for x in texts()))
    button("Без срока").invoke()
    yield 0.2
    button("+", w._to["pin"]["scroll"]).invoke()
    yield 0.2
    button("Сохранить").invoke()
    yield lambda: w._to["mode"] == "list" and server_order()["count"] == 4
    yield idle_load
    yield 0.4
    check("16. правка сохранена: 4 видео, без срока", server_order()["due_date"] is None and "без срока" in texts()
          and "сдано 2 из 4" in texts())
    w._to_delete(server_order())
    yield lambda: server_order() is None
    yield idle_load
    yield 0.4
    check("17. удаление → карточки нет, плашка «Заказ Дима удалён»", "+1 сдал" not in texts()
          and "Заказ Дима удалён" in texts(w._to["pin"]["bottom"]))
    button("Отменить", w._to["pin"]["bottom"]).invoke()
    yield lambda: server_order() is not None
    yield idle_load
    yield 0.4
    check("18. «Отменить» удаление → заказ вернулся как был", "сдано 2 из 4" in texts())

    # — вид участника —
    w._team = {"server_url": srv.url, "token": anna.token, "user": anna_user}
    w._team_snap = None
    w._team_orders_load()
    yield idle_load
    yield 0.5
    t = texts()
    check("19. Anna: заказ «делаешь ты», «Мои · 1», нет «+» (заказы создаёт Lead)",
          "4 видео · делаешь ты" in t and "Мои · 1" in t and button("+") is None, str(t[:14]))
    button("+1 сдал").invoke()
    yield lambda: server_order()["delivered"] == 3
    check("20. Anna сдаёт видео", True)
    yield idle_load
    yield 0.3
    check("21. исключений в окне нет", not errors, (errors[:1] or [""])[0][-500:])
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
                w.after(60, poll)
        w.after(60, poll)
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
