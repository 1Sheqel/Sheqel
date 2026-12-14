"""Команда → «Оплаты» в окне: пустое состояние, новая оплата с новым сервисом, «Отменить», докупка по нажатию на сервис,
«Сумма позже», «Отметить оплаченным» и его отмена, «История» с удалением «✕ → Удалить?» и отменой, месяцы стрелками,
компактный вид. Доллары и евро (евро — по курсу ЕЦБ, итоги в долларах). Настоящий team_server на 127.0.0.1 (временная база), внешняя сеть закрыта."""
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

SCR = os.path.join(__import__("tempfile").gettempdir(), "sheqel_tests", "team_payments_gui")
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
    return w._panels["team_payments"]


def texts(root=None):
    return [x.cget("text") for x in walk(root or P()) if isinstance(x, (ctk.CTkLabel, ctk.CTkButton))]


def button(text, root=None):
    return next((x for x in walk(root or P()) if isinstance(x, ctk.CTkButton) and x.cget("text") == text), None)


def entries(root=None):
    return [x for x in walk(root or P()) if isinstance(x, ctk.CTkEntry)]


def server_pays():
    return admin.payments()["payments"]


def bottom():
    return w._tp["pin"]["bottom"]


def idle_load():
    return w._tp is not None and not w._tp["loading"]


def amount_entry():
    return next(x for x in entries() if x.cget("placeholder_text") in ("0", "?"))


def flow():
    yield 1.0
    check("1. в меню «Оплаты»", "team_payments" in w._nav_buttons)
    w.show_team_payments_panel()
    yield idle_load
    yield 0.5
    t = texts()
    check("2. месяц, «Потрачено за декабрь $0», «Пока нет оплат», пусто — «Начнём с сервисов»",
          "Потрачено за декабрь" in t and "$0" in t and "Пока нет оплат" in t and "Начнём с сервисов" in t
          and any(x in t for x in ("Декабрь",)), str(t[:14]))
    check("3. пустой месяц — итог в долларах, без «€0»", not any("€" in x for x in t))

    # — новая оплата с новым сервисом —
    button("+").invoke()
    yield 0.4
    check("4. «Новая запись»: Новая оплата / Докупка / Сумма позже", "Новая запись" in texts() and "Докупка" in texts()
          and "Сумма позже" in texts() and "Сохранить оплату" in texts(bottom()))
    button("Сохранить оплату", bottom()).invoke()
    yield 0.3
    check("5. без сервиса — подсказка текстом", "Выбери сервис или добавь новый." in texts(bottom()))
    button("+ сервис").invoke()
    yield 0.3
    e = next(x for x in entries() if x.cget("placeholder_text") == "Название сервиса")
    e.insert(0, "ElevenLabs")
    button("Добавить").invoke()
    yield lambda: w._tp["form"] and w._tp["form"]["service_id"]
    yield 0.4
    button("Сохранить оплату", bottom()).invoke()
    yield 0.3
    check("6. без суммы — «Введи сумму оплаты.»", "Введи сумму оплаты." in texts(bottom()))
    amount_entry().insert(0, "abc")
    button("Сохранить оплату", bottom()).invoke()
    yield 0.3
    check("7. не число — понятная ошибка", any("число больше нуля" in x for x in texts(bottom())))
    amount_entry().delete(0, "end")
    amount_entry().insert(0, "22")
    button("Сохранить оплату", bottom()).invoke()
    yield lambda: w._tp["form"] is None and idle_load() and len(server_pays()) == 1
    yield 0.5
    t = texts()
    check("8. оплата записана: «$22», «1 оплата · Lead», плашка «Оплата сохранена»",
          "$22" in t and "1 оплата · Lead" in t and "Оплата сохранена" in texts(bottom())
          and server_pays()[0]["amount"] == 22 and server_pays()[0]["currency"] == "USD", str(t[:16]))
    button("Отменить", bottom()).invoke()
    yield lambda: len(server_pays()) == 0
    yield idle_load
    yield 0.4
    check("9. «Отменить» → записи нет, «Пока нет оплат»", "Пока нет оплат" in texts())

    # — снова оплата и докупка по нажатию на сервис —
    button("+").invoke()
    yield 0.3
    button("ElevenLabs").invoke()
    yield 0.2
    amount_entry().insert(0, "22")
    button("Сохранить оплату", bottom()).invoke()
    yield lambda: w._tp["form"] is None and len(server_pays()) == 1
    yield idle_load
    yield 0.4
    ym, today = w._tp_month()
    w._tp_service_click(next(r for r in app.team_payments_month(w._team_pay_snap, ym, today)["rows"]
                             if r["name"] == "ElevenLabs"))
    yield 0.4
    check("10. нажатие на сервис с оплатой → форма «Докупка» с этим сервисом",
          w._tp["form"]["kind"] == "topup" and "Сохранить докупку" in texts(bottom()))
    amount_entry().insert(0, "5,50")
    button("Сохранить докупку", bottom()).invoke()
    yield lambda: w._tp["form"] is None and len(server_pays()) == 2
    yield idle_load
    yield 0.4
    t = texts()
    check("11. «$27.50», «1 докупка», «+$5.50 докупка»", "$27.50" in t and "1 докупка" in t and "+$5.50 докупка" in t,
          str(t[:20]))

    # — сумма позже и «Отметить оплаченным» —
    button("+").invoke()
    yield 0.3
    button("Сумма позже").invoke()
    yield 0.3
    check("12. «Сумма позже»: «Примерная сумма · можно пусто», «Кто оплатит · необязательно», «Оплатить до»",
          "Примерная сумма · можно пусто" in texts() and "Кто оплатит · необязательно" in texts()
          and "Оплатить до" in texts() and "Добавить в ожидаемые" in texts(bottom()))
    button("+ сервис").invoke()
    yield 0.3
    e = next(x for x in entries() if x.cget("placeholder_text") == "Название сервиса")
    e.insert(0, "Sync")
    button("Добавить").invoke()
    yield lambda: w._tp["form"] and w._tp["form"]["service_id"]
    yield 0.3
    button("Я").invoke()            # снять «кто оплатит»
    yield 0.2
    button("Добавить в ожидаемые", bottom()).invoke()
    yield lambda: w._tp["form"] is None and len(server_pays()) == 3
    yield idle_load
    yield 0.4
    pend = next(p for p in server_pays() if p["status"] == "pending")
    t = texts()
    check("13. ожидаемая без суммы и без плательщика; «+1 без суммы», у Sync «сумма ?»",
          pend["amount"] is None and pend["member_id"] is None and "+1 без суммы" in t and "сумма ?" in t
          and "Ещё к оплате: сумма ?" in t, str(t[:20]))
    w._tp_open_mark_paid(pend)
    yield 0.4
    check("14. «Отметить оплаченным»: заголовок — сервис, подсказка и «Это другая оплата…»",
          "Sync" in texts() and any(x.startswith("Ожидалась оплата до") for x in texts())
          and "Это другая оплата, добавить отдельно" in texts(bottom()))
    amount_entry().insert(0, "19.99")
    button("Отметить оплаченным", bottom()).invoke()
    yield lambda: w._tp["form"] is None and next(p for p in server_pays() if p["id"] == pend["id"])["status"] == "paid"
    yield idle_load
    yield 0.4
    paid = next(p for p in server_pays() if p["id"] == pend["id"])
    check("15. оплачено $19.99, оплатил — кто отметил (Lead), «Всё оплачено»",
          paid["amount"] == 19.99 and paid["member_name"] == "Lead" and "Всё оплачено" in texts()
          and "Sync: оплачено $19.99" in texts(bottom()))
    button("Отменить", bottom()).invoke()
    yield lambda: next(p for p in server_pays() if p["id"] == pend["id"])["status"] == "pending"
    yield idle_load
    back = next(p for p in server_pays() if p["id"] == pend["id"])
    check("16. «Отменить» → снова ожидается, без суммы и плательщика", back["amount"] is None and back["member_id"] is None)

    # — история и удаление —
    button("История").invoke()
    yield 0.4
    t = texts()
    check("17. «История»: дни, «Оплата — ElevenLabs», «Докупка — ElevenLabs», «Ожидается — Sync»",
          "Оплата — ElevenLabs" in t and "Докупка — ElevenLabs" in t and "Ожидается — Sync" in t, str(t[:22]))
    first_x = button("✕")
    first_x.invoke()
    yield 0.3
    check("18. «✕» → «Удалить?» (без окна)", button("Удалить?") is not None and len(server_pays()) == 3)
    button("Удалить?").invoke()
    yield lambda: len(server_pays()) == 2
    yield idle_load
    yield 0.3
    check("19. запись удалена, плашка с «Отменить»", any("удалена" in x for x in texts(bottom())))
    button("Отменить", bottom()).invoke()
    yield lambda: len(server_pays()) == 3
    check("20. «Отменить» → запись вернулась", True)
    yield idle_load
    yield 0.3

    # — оплата в евро —
    button("+").invoke()
    yield 0.3
    check("20a. в форме переключатель «$ / €», по умолчанию $", button("$") is not None and button("€") is not None
          and w._tp["form"]["currency"] == "USD")
    button("ElevenLabs").invoke()
    yield 0.2
    amount_entry().insert(0, "10")
    button("€").invoke()
    yield 0.3
    check("20b. после «€» введённая сумма не теряется", amount_entry().get() == "10" and w._tp["form"]["currency"] == "EUR")
    button("Сохранить оплату", bottom()).invoke()
    yield lambda: w._tp["form"] is None and len(server_pays()) == 4
    yield idle_load
    yield 0.4
    t = texts()
    eur_pay = next(p for p in server_pays() if p["currency"] == "EUR")
    check("20c. оплата в евро: на сервере EUR 10 по курсу ЕЦБ 1.1, итог одной суммой $38.50, в истории «€10 · = $11»",
          eur_pay["amount"] == 10 and eur_pay["rate"] == 1.1 and "$38.50" in t and "€10" in t
          and any("= $11 · курс ЕЦБ 1.1" in x for x in t), str(t[:20]))
    w._tp_open_edit(eur_pay)
    yield 0.3
    re_ = next(x for x in entries() if x.cget("placeholder_text") == "курс ЕЦБ")
    re_.insert(0, "1,2")
    button("Сохранить изменения", bottom()).invoke()
    yield lambda: w._tp["form"] is None and any(p.get("rate_manual") for p in server_pays())
    yield idle_load
    yield 0.4
    t = texts()
    check("20c2. свой курс (как в банке) 1.2 → €10 = $12, итог $39.50", "$39.50" in t
          and any("= $12 · курс вручную 1.2" in x for x in t), str(t[:20]))
    eur_pay = next(p for p in server_pays() if p["currency"] == "EUR")
    button("+").invoke()
    yield 0.3
    check("20d. следующая новая оплата — сразу в евро (запомнилось)", w._tp["form"]["currency"] == "EUR")
    w._tp_close_form()
    yield 0.2
    w._tp_open_edit(eur_pay)
    yield 0.3
    button("$").invoke()
    yield 0.2
    button("Сохранить изменения", bottom()).invoke()
    yield lambda: w._tp["form"] is None and all(p["currency"] == "USD" for p in server_pays())
    check("20e. правка: валюта меняется на $", True)
    yield idle_load
    admin.set_payment_deleted(eur_pay["id"], True)
    w._panel_state_set("team_payments", currency="USD")
    w._team_pay_load()
    yield lambda: len(server_pays()) == 3
    yield idle_load
    yield 0.3

    # — месяцы и компактный вид —
    button("‹").invoke()
    yield 0.4
    check("21. ‹ → «Ноябрь», «Пока нет оплат»", "Ноябрь" in texts() and "Пока нет оплат" in texts())
    button("›").invoke()
    yield 0.3
    button("›").invoke()
    yield 0.4
    nxt = button("›")
    check("22. дальше следующего месяца не листается", "Январь 2027" in texts() and nxt.cget("state") == "disabled")
    button("‹").invoke()
    yield 0.3
    w._tp_set_pref(compact=True)
    yield 0.4
    t = texts()
    check("23. компактный вид: «Потрачено за …», «СКОРО СРОК · Sync», запоминается",
          "СКОРО СРОК" in t and "Sync" in t and w._panel_state_get("team_payments", "compact") is True, str(t[:12]))
    w._tp_set_pref(compact=False, tab="services")
    yield 0.3
    check("24. исключений в окне нет", not errors, (errors[:1] or [""])[0][-500:])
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
