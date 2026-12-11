"""Команда: синхронизация между участниками (шаг «д»). Окно Lead открыто; «Anna» с другого компьютера (отдельный
клиент) сдаёт видео и пишет оплату — окно само показывает изменения. В покое скачивается только номер версии;
без входа запросов нет; при возврате в окно — проверка сразу; без связи — предупреждение. Настоящий team_server
на 127.0.0.1 (временная база), внешняя сеть закрыта. Опрос ускорен до 1 с."""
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

SCR = os.path.join(__import__("tempfile").gettempdir(), "sheqel_tests", "team_sync_gui")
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
app.TEAM_UNDO_SEC = 30
app.TEAM_POLL_SEC = float(os.environ.get("POLL", "1"))   # в программе 15 с; в тесте ускорено (POLL=15 — замер)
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


calls = []


def _counting(fn):
    def wrapped(method, url, *a, **k):
        calls.append((method, str(url).split("127.0.0.1")[-1].split("/", 1)[-1]))
        return fn(method, url, *a, **k)
    return wrapped


app.requests.request = _counting(_local_only(_real_request))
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
app.save_team_state({"server_url": srv.url})

calls.clear()                  # запросы подготовки теста не считаем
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


def idle():
    return (w._to is None or not w._to["loading"]) and (w._tp is None or not w._tp["loading"])


def flow():
    yield 3.5
    check("1. без входа программа сервер не опрашивает", not calls, str(calls[:3]))
    w._team = {"server_url": srv.url, "token": admin.token, "user": admin_user}
    w.show_team_orders_panel()
    yield idle
    yield 0.5
    client = admin.add_client("Дима")
    order = admin.create_order(client["id"], 5, admin_user["id"])
    t0 = time.time()
    yield lambda: "Дима" in texts(w._panels["team_orders"])
    dt = time.time() - t0
    check("2. заказ, созданный «другим компьютером», появился сам", "5 видео · делаешь ты" in texts(w._panels["team_orders"]),
          f"{dt:.1f} с при опросе {app.TEAM_POLL_SEC} с")
    anna.deliver(order["id"])
    anna.deliver(order["id"])
    yield lambda: "сдано 2 из 5" in texts(w._panels["team_orders"])
    t = texts(w._panels["team_orders"])
    check("3. «+1 сдал» Anna виден у Lead: «сдано 2 из 5», «Сдано сегодня» 2",
          "сдано 2 из 5" in t and t[t.index("Сдано сегодня") + 1] == "2")

    # покой: только номер версии, сводка не перекачивается
    yield 1.5
    calls.clear()
    yield 4.0
    kinds = {c[1] for c in calls}
    check("4. в покое ходит только /api/rev (≈1 раз за интервал), данные не скачиваются заново",
          kinds == {"api/rev"} and 2 <= len(calls) <= 6, f"{len(calls)} запросов: {sorted(kinds)}")

    # оплаты
    w.show_team_payments_panel()
    yield idle
    yield 0.4
    anna.create_payment(service_name="ElevenLabs", amount=22)
    yield lambda: "$22" in texts(w._panels["team_payments"])
    check("5. оплата Anna появилась во вкладке «Оплаты» у Lead", "1 оплата · Anna" in texts(w._panels["team_payments"]))

    # возврат в окно — проверка сразу
    app.TEAM_POLL_SEC = 60
    yield 1.2                        # текущий тик дождался — дальше опрос раз в минуту
    anna.create_payment(service_name="Sync", amount=10)
    calls.clear()
    w._team_last_poll = 0
    w._team_on_focus()
    yield lambda: "$32" in texts(w._panels["team_payments"])
    check("6. при возврате в окно — проверка сразу, не ждём минуту", "$32" in texts(w._panels["team_payments"])
          and ("GET", "api/rev") in calls)
    calls.clear()
    w._team_on_focus()
    w._team_on_focus()
    yield 0.5
    check("7. частые фокусы не засыпают сервер запросами", len(calls) == 0, str(calls))

    # нет связи
    srv.proc.terminate()
    srv.proc.wait(5)
    app.TEAM_POLL_SEC = 1
    w._team_last_poll = 0
    w._team_on_focus()
    yield lambda: any("Нет связи с сервером" in x for x in texts(w._panels["team_payments"]))
    check("8. сервер недоступен → «Нет связи с сервером · данные на ЧЧ:ММ», данные на экране остаются",
          any("Нет связи с сервером" in x for x in texts(w._panels["team_payments"]))
          and "$32" in texts(w._panels["team_payments"]))
    check("9. исключений в окне нет", not errors, (errors[:1] or [""])[0][-500:])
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
            if ok or time.time() - start > 25:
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
