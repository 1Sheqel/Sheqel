"""Команда: правка и удаление старых записей. «Готово» — у закрытого заказа «⋯» (Изменить / Удалить, без «Сдать
несколько»); правка заказа без исполнителя («старые данные») меняет только то, что изменили; «История» оплат —
нажатие на оплату открывает «Изменить оплату»: сумма, сервис, комментарий; плательщик не подставляется сам;
«Отменить» возвращает как было. Настоящий team_server на 127.0.0.1 (временная база), внешняя сеть закрыта."""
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

SCR = os.path.join(__import__("tempfile").gettempdir(), "sheqel_tests", "team_edit_gui")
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


import sqlite3  # noqa: E402

menus = []
app.tk.Menu.tk_popup = lambda self, *a, **k: menus.append(self)


def menu_labels(m):
    return [m.entrycget(i, "label") for i in range(m.index("end") + 1) if m.type(i) == "command"]


def db(sql, *args):
    c = sqlite3.connect(srv.db)
    c.execute(sql, args)
    c.commit()
    c.close()


def idle():
    return (w._to is None or not w._to["loading"]) and (w._tp is None or not w._tp["loading"])


def flow():
    # перенесённый заказ: закрыт, исполнителя нет («старые данные»)
    client = admin.add_client("US96")
    order = admin.create_order(client["id"], 2, admin_user["id"])
    admin.deliver(order["id"], 2)
    db("UPDATE orders SET assignee_id = NULL, assignee_name = 'старые данные' WHERE id = ?", order["id"])
    svc = admin.add_service("Sync.so")
    svc2 = admin.add_service("Higgsfield AI")
    pay = admin.create_payment(service_id=svc["id"], amount=10, member_id=admin_user["id"], date="2026-12-05")
    db("UPDATE payments SET member_id = NULL, member_name = '', note = 'Оплата была в евро' WHERE id = ?", pay["id"])
    db("UPDATE data_rev SET rev = rev + 1")

    yield 1.0
    w.show_team_orders_panel()
    yield idle
    yield 0.5
    t = texts()
    check("1. «Готово»: закрытый заказ US96 и у него «⋯»", any(x.startswith("US96 · 2 видео") for x in t)
          and button("⋯") is not None, str(t[-8:]))
    button("⋯").invoke()
    yield 0.2
    check("2. меню закрытого заказа: «Изменить», «Удалить», без «Сдать несколько…»",
          menus and menu_labels(menus[-1]) == ["Изменить", "Удалить"], str(menu_labels(menus[-1]) if menus else None))
    menus[-1].invoke(0)
    yield 0.4
    check("3. «Изменить» открыло форму заказа", w._to["mode"] == "edit")
    w._to["note_entry"].insert(0, "старый заказ")
    btn = next(x for x in walk(w._to["pin"]["bottom"]) if isinstance(x, ctk.CTkButton) and "Сохранить" in x.cget("text"))
    btn.invoke()
    yield lambda: w._to["mode"] == "list" and idle()
    o = next(x for x in admin.tracker()["orders"] if x["id"] == order["id"])
    check("4. без исполнителя сохраняется: меняется только комментарий, исполнитель «старые данные» остаётся",
          o["note"] == "старый заказ" and o["assignee_id"] is None and o["assignee_name"] == "старые данные"
          and o["status"] == "done", str({k: o[k] for k in ("note", "assignee_id", "assignee_name", "status")}))
    yield 0.4
    button("⋯").invoke()
    yield 0.2
    menus[-1].invoke(1)
    yield lambda: not any(x["id"] == order["id"] for x in admin.tracker()["orders"])
    check("5. «Удалить» убрало закрытый заказ", True)
    yield idle
    yield 0.4
    b = button("Отменить", w._to["pin"]["bottom"])
    b.invoke()
    yield lambda: any(x["id"] == order["id"] for x in admin.tracker()["orders"])
    check("6. «Отменить» вернуло заказ", True)

    # — оплаты —
    w.show_team_payments_panel()
    yield idle
    w._tp["month"] = "2026-12"
    w._tp_set_pref(tab="history")
    yield 0.5
    P2 = w._panels["team_payments"]
    lbl = next(x for x in walk(P2) if isinstance(x, ctk.CTkLabel) and x.cget("text") == "Оплата — Sync.so")
    lbl._label.event_generate("<Button-1>")
    yield 0.4
    f = w._tp["form"]
    check("7. нажатие на оплату в «Истории» → «Изменить оплату» с суммой, сервисом и комментарием",
          f and f["type"] == "edit" and "Изменить оплату" in texts(P2) and f["amount"] == "10"
          and f["service_id"] == svc["id"] and "Сохранить изменения" in texts(w._tp["pin"]["bottom"]))
    amt = w._tp["amount_entry"]
    amt.delete(0, "end")
    amt.insert(0, "12.50")
    button("Higgsfield AI", P2).invoke()
    yield 0.3
    button("Сохранить изменения", w._tp["pin"]["bottom"]).invoke()
    yield lambda: w._tp["form"] is None and idle()
    p = next(x for x in admin.payments()["payments"] if x["id"] == pay["id"])
    check("8. сохранено: $12.50, сервис Higgsfield AI; плательщик пустой (не подставился Lead), заметка цела",
          p["amount"] == 12.5 and p["service_name"] == "Higgsfield AI" and p["member_id"] is None
          and p["note"] == "Оплата была в евро", str({k: p[k] for k in ("amount", "service_name", "member_id", "note")}))
    yield 0.3
    check("9. плашка «Оплата изменена»", "Оплата изменена" in texts(w._tp["pin"]["bottom"]))
    button("Отменить", w._tp["pin"]["bottom"]).invoke()
    yield lambda: next(x for x in admin.payments()["payments"] if x["id"] == pay["id"])["amount"] == 10
    p = next(x for x in admin.payments()["payments"] if x["id"] == pay["id"])
    check("10. «Отменить» вернуло $10 и Sync.so", p["service_name"] == "Sync.so" and p["member_id"] is None)
    yield idle
    yield 0.4
    lbl = next(x for x in walk(P2) if isinstance(x, ctk.CTkLabel) and x.cget("text") == "Оплата — Sync.so")
    lbl._label.event_generate("<Button-1>")
    yield 0.3
    button("Сохранить изменения", w._tp["pin"]["bottom"]).invoke()
    yield 0.4
    check("11. без правок — «Без изменений», запрос не уходит", w._tp["form"] is None
          and "Без изменений" in texts(w._tp["pin"]["bottom"]))
    check("12. исключений в окне нет", not errors, (errors[:1] or [""])[0][-600:])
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
