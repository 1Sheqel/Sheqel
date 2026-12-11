"""Команда: клиент сервера заказов в app.py — адрес, файл сессии, ошибки и повторы (подставной requests),
затем вход/смена пароля/аккаунты против настоящего сервера team_server на 127.0.0.1 (временная база).
Внешней сети нет; пароли тестовые."""
import os
import stat
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402
import requests  # noqa: E402

import _team_server  # noqa: E402

app.ERROR_REPORT_URL = ""
SCR = os.path.join(tempfile.gettempdir(), "sheqel_tests", "team_client")
app.CONFIG_PATH = os.path.join(SCR, "config.json")
app.STATE_PATH = os.path.join(SCR, "data", "state.json")
app.LOG_FILE_PATH = os.path.join(SCR, "app.log")
app.APP_DATA_DIR = os.path.join(SCR, "appdata")
app.TEAM_RETRY_PAUSE_SEC = 0.01
REAL_REQUEST = requests.request

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""), flush=True)


def raises(fn, code=None):
    try:
        fn()
    except app.TeamError as e:
        return code is None or e.code == code, e
    except Exception as e:
        return False, e
    return False, None


# ── 1. Адрес сервера ─────────────────────────────────────────────────────────
N = app.normalize_team_url
check("1. без схемы → https, «/» в конце убирается", N(" team.example.com/ ") == "https://team.example.com")
check("2. http:// чужого хоста — отказ (пароль по сети открытым текстом)",
      raises(lambda: N("http://team.example.com"))[1].__class__ is ValueError)
check("3. http://127.0.0.1 разрешён для проверки на своём компьютере", N("http://127.0.0.1:8080") == "http://127.0.0.1:8080")
check("4. пусто → пусто; мусор → ошибка",
      N("") == "" and isinstance(raises(lambda: N("https://a.b/?x=1"))[1], ValueError)
      and isinstance(raises(lambda: N("ftp://a.b"))[1], ValueError))

# ── 2. Файл сессии ───────────────────────────────────────────────────────────
app.save_team_state({"server_url": "https://t.example.com", "token": "-".join(("fake", "tok"))})
mode = stat.S_IMODE(os.stat(app.team_state_path()).st_mode)
check("5. team.json создаётся с правами 0600", os.name != "posix" or mode == 0o600, oct(mode))
check("6. load_team_state читает обратно", app.load_team_state().get("server_url") == "https://t.example.com")
open(app.team_state_path(), "w").write("{битый")
check("7. битый team.json → пустое состояние, без падения", app.load_team_state() == {})


# ── 3. Ошибки и повторы (подставной requests.request) ───────────────────────
class Resp:
    def __init__(self, status, body=None, text=""):
        self.status_code, self._body, self.text = status, body, text

    def json(self):
        if self._body is None:
            raise ValueError("not json")
        return self._body


calls = []


def fake(script):
    def request(method, url, **kw):
        calls.append((method, url, kw))
        item = script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
    return request


c = app.TeamClient("https://t.example.com", "-".join(("fake", "tok")))
calls.clear()
app.requests.request = fake([Resp(502), Resp(503), Resp(200, {"user": {"id": "1"}})])
check("8. GET: 5xx повторяется, потом успех", c.me() == {"id": "1"} and len(calls) == 3)
calls.clear()
app.requests.request = fake([requests.exceptions.ConnectionError("x")] * 3)
ok, e = raises(c.me, "network")
check("9. GET: обрыв сети 3 раза → понятная ошибка «Нет связи»", ok and "Нет связи" in str(e) and len(calls) == 3)
calls.clear()
app.requests.request = fake([Resp(502), Resp(200, {})])
ok, e = raises(lambda: c.create_user("A", "a"), "server")
check("10. POST (запись) не повторяется — нет двойного создания", ok and len(calls) == 1)
app.requests.request = fake([Resp(200, None, "<html>captive portal</html>")])
ok, e = raises(c.me, "unexpected")
check("11. HTML вместо JSON → понятная ошибка", ok, str(e))
app.requests.request = fake([Resp(401, {"error": "bad_credentials", "message": "Неверный логин или пароль."})])
ok, e = raises(lambda: app.TeamClient("https://t.example.com").login("x", "y" * 12), "bad_credentials")
check("12. сообщение сервера доходит до человека", ok and str(e) == "Неверный логин или пароль.")
app.requests.request = fake([requests.exceptions.SSLError("cert")])
check("13. ошибка сертификата → код tls", raises(c.me, "tls")[0])
app.requests.request = fake([Resp(301, None)])
check("14. перенаправление (http→https) не выполняется молча", raises(c.me, "redirect")[0])
calls.clear()
app.requests.request = fake([Resp(200, {"user": {}})])
c.me()
kw = calls[0][2]
check("15. токен — в заголовке Authorization, таймаут задан, редиректы выключены",
      kw["headers"].get("Authorization", "").startswith("Bearer ") and kw["timeout"] == app.TEAM_TIMEOUT
      and kw["allow_redirects"] is False)
check("16. без входа запрос не уходит", raises(lambda: app.TeamClient("https://t.example.com").me(), "auth")[0])
check("17. проверка пароля до отправки",
      app.team_password_problem("short", "x") and app.team_password_problem("Lead-Lead1", "lead-lead1")
      and app.team_password_problem("-".join(("good", "pass", "word")), "lead") is None)
app.requests.request = REAL_REQUEST

# ── 4. Против настоящего сервера ─────────────────────────────────────────────
if not _team_server.available():
    check("18. team_server/.venv есть (нужен для проверки с сервером)", False, "создай team_server/.venv")
else:
    with _team_server.LocalTeamServer() as srv:
        admin = app.TeamClient(srv.url)
        user = admin.login(_team_server.ADMIN_LOGIN.lower(), _team_server.ADMIN_PW)
        check("18. вход админа через программу", user.get("role") == "admin" and admin.token)
        res = admin.create_user("Anna", "Anna")
        temp = res.get("temp_password")
        check("19. создание участника → временный пароль", bool(temp) and res["user"]["must_change_password"])
        anna = app.TeamClient(srv.url)
        u = anna.login("anna", temp)
        check("20. вход с временным → нужна смена", u.get("must_change_password") is True)
        ok, e = raises(anna.users, "must_change_password")
        check("21. до смены данные закрыты", ok)
        new_pw = "-".join(("anna", "own", "pass", "9"))
        u = anna.change_password(temp, new_pw)
        check("22. смена пароля", u and u.get("must_change_password") is False and len(anna.users()) == 2)
        ok, e = raises(lambda: app.TeamClient(srv.url).login("anna", temp), "bad_credentials")
        check("23. временный больше не подходит", ok)
        users = admin.users()
        anna_id = next(x["id"] for x in users if x["name"] == "Anna")
        temp2 = admin.reset_password(anna_id)
        check("24. сброс: старая сессия закрыта", raises(anna.me, "auth")[0] and temp2 and temp2 != temp)
        admin.set_archived(anna_id, True)
        check("25. отключённый не входит", raises(lambda: app.TeamClient(srv.url).login("anna", temp2))[0])
        # — шаг «б»: заказы и оплаты через программу —
        und = admin.create_user("Boris", "Boris")
        und_id = und["user"]["id"]
        cl = admin.add_client("Дима")
        order = admin.create_order(cl["id"], 2, und_id, "2026-12-12", "Рилсы")
        r1 = admin.deliver(order["id"])
        r2 = admin.deliver(order["id"])
        check("26a. заказ → «+1» дважды → закрыт", r2.get("closed") and r2["order"]["status"] == "done")
        admin.undo_delivery(r2["delivery_id"])
        snap = admin.tracker()
        check("26b. «Отменить» → снова открыт, в сводке видно",
              any(o["id"] == order["id"] and o["status"] == "open" and o["delivered"] == 1 for o in snap["orders"]))
        rev1 = admin.rev()
        o = admin.update_order(order["id"], due_date=None)
        check("26c. правка «без срока» и рост версии данных", o["due_date"] is None and admin.rev() > rev1)
        p = admin.create_payment(service_name="ElevenLabs", status="pending", date="2026-12-20")
        p = admin.update_payment(p["id"], status="paid", amount=22)
        check("26d. оплата: ожидаемая → оплачена", p["status"] == "paid" and p["amount"] == 22
              and len(admin.payments()["payments"]) == 1)
        admin.logout()
        check("26. «Выйти» — токен больше не действует", raises(admin.me, "auth")[0])
        log = srv.server_log()
        check("27. в журнале сервера нет паролей и токенов",
              _team_server.ADMIN_PW not in log and new_pw not in log and temp not in log
              and (admin.token or "x") not in log)

print(f"\nИтог: {sum(results)}/{len(results)}")
sys.exit(0 if all(results) else 1)
