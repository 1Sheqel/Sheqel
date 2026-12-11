"""Команда: расчёты экрана «К сдаче» без окна — срочность и метки, сортировка, плитки с фильтром «Мои»,
«По заказчикам», «Готово», строка-итог «Новый заказ», мгновенный «+1». Без сети."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402

app.ERROR_REPORT_URL = ""
results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""), flush=True)


T = "2026-12-07"   # понедельник
U = app.team_urgency
check("1. уровни срочности: просрочено/сегодня/завтра/позже/без срока",
      [U("2026-12-05", T), U(T, T), U("2026-12-08", T), U("2026-12-14", T), U(None, T)] == [3, 2, 1, 0, -1])
L = app.team_due_label
check("2. метки срока как в макете",
      [L("2026-12-05", T), L(T, T), L("2026-12-08", T), L("2026-12-14", T), L(None, T)]
      == ["просрочено · 5 дек", "сегодня", "завтра", "до 14 дек", "без срока"])
check("3. переход через год: 31 дек → 1 янв = «завтра»", U("2027-01-01", "2026-12-31") == 1)
check("4. шапка «Понедельник, 7 декабря»", app.team_header_date(T) == "Понедельник, 7 декабря")
check("5. инициалы: «Дима» → Д, «Студия «Север»» → СС, «LEAD» → LE",
      [app.team_initials("Дима"), app.team_initials("Студия «Север»"), app.team_initials("LEAD")] == ["Д", "СС", "LE"])


def o(i, client, count, done, who, due, created, status="open", closed_at=None, closed_date=None):
    return {"id": i, "client_id": "c-" + client, "client_name": client, "count": count, "delivered": done,
            "assignee_id": who, "assignee_name": {"me": "Anna", "u2": "Boris", "u3": "Lead"}[who],
            "due_date": due, "created_at": created, "status": status, "closed_at": closed_at,
            "closed_date": closed_date, "note": ""}


snap = {"today": T, "delivered_today": 3, "done_total": 4, "orders": [
    o("1", "Марина", 3, 2, "u2", "2026-12-05", 10),
    o("2", "Север", 4, 1, "me", T, 20),
    o("3", "Дима", 6, 4, "u3", "2026-12-08", 30),
    o("4", "Игорь", 5, 0, "me", "2026-12-14", 40),
    o("5", "Дима", 2, 0, "me", None, 50),
    o("6", "Игорь", 1, 0, "me", "2026-12-14", 5),           # тот же срок, создан раньше → выше «4»
    o("d1", "Марина", 2, 2, "u2", None, 1, "done", 100, "2026-12-04"),
    o("d2", "Дима", 3, 3, "me", None, 2, "done", 300, T),
    o("d3", "Север", 1, 1, "u3", None, 3, "done", 200, "2026-12-06"),
    o("d4", "Игорь", 1, 1, "u3", None, 4, "done", 50, "2026-12-01"),
]}
v = app.team_tracker_view(snap, "me", mine=False)
check("6. «Все»: порядок — срочность, срок, дата создания", [r["id"] for r in v["rows"]] == ["1", "2", "3", "6", "4", "5"],
      str([r["id"] for r in v["rows"]]))
check("7. плитки «Все»: осталось 1+3+2+1+5+2=14, горит 1+3=4, сдано сегодня 3",
      (v["left"], v["hot"], v["today"]) == (14, 4, 3), str((v["left"], v["hot"], v["today"])))
check("8. счётчики переключателя: Мои · 4, Все · 6", (v["mine_count"], v["all_count"]) == (4, 6))
r2 = next(r for r in v["rows"] if r["id"] == "2")
r1 = next(r for r in v["rows"] if r["id"] == "1")
check("9. карточка: «4 видео · делаешь ты» / «3 видео · делает Boris»",
      r2["meta"] == "4 видео · делаешь ты" and r1["meta"] == "3 видео · делает Boris")
check("10. цвета просроченной карточки из спецификации", r1["style"] == {"bg": "#4A1F1A", "fg": "#FF9A8A",
                                                                       "border": "#6B2A22", "bar": "#FF7A5C"})
check("11. прогресс 2 из 3", r1["done"] == 2 and r1["count"] == 3 and abs(r1["progress"] - 2 / 3) < 1e-9)
m = app.team_tracker_view(snap, "me", mine=True)
check("12. «Мои»: только мои, плитки с учётом фильтра (осталось 3+5+2+1=11, горит 3), «сдано сегодня» — вся команда",
      [r["id"] for r in m["rows"]] == ["2", "6", "4", "5"] and (m["left"], m["hot"], m["today"]) == (11, 3, 3),
      str((m["left"], m["hot"])))
check("13. «По заказчикам»: по всем открытым, по убыванию «осталось»",
      [(c["name"], c["ordered"], c["done"], c["left"]) for c in v["clients"]]
      == [("Игорь", 6, 0, 6), ("Дима", 8, 4, 4), ("Север", 4, 1, 3), ("Марина", 3, 2, 1)], str(v["clients"]))
check("14. «Готово»: последние закрытые сверху, «Ты» и «сдано сегодня»",
      v["finished"][:3] == ["Дима · 3 видео · Ты · сдано сегодня", "Север · 1 видео · Lead · сдано 6 дек",
                            "Марина · 2 видео · Boris · сдано 4 дек"] and v["done_count"] == 4, str(v["finished"]))
empty = app.team_tracker_view({"today": T, "orders": [o("x", "Дима", 1, 0, "u2", None, 1)]}, "me", mine=True)
check("15. пусто на «Моих» → флаг пустого состояния", empty["empty"] and empty["left"] == 0)

s2 = app.team_apply_delivery(snap, "1")
v2 = app.team_tracker_view(s2, "me", mine=False)
check("16. мгновенный «+1»: последнее видео закрывает заказ, «сдано сегодня» +1, исходная сводка не тронута",
      all(r["id"] != "1" for r in v2["rows"]) and v2["today"] == 4 and v2["done_count"] == 5
      and v2["finished"][0].startswith("Марина · 3 видео") and snap["orders"][0]["delivered"] == 2)

S = app.team_order_summary
check("17. строка-итог «Новый заказ»",
      S("Дима", 6, {"id": "u2", "name": "Андрей"}, "me", "2026-12-12") == "Дима · 6 видео · делает Андрей · до 12 декабря"
      and S("Дима", 1, {"id": "me", "name": "Lead"}, "me", None) == "Дима · 1 видео · делаешь ты · без срока")
check("18. склонение", [app.team_plural(n, "оплата", "оплаты", "оплат") for n in (1, 2, 5, 11, 21, 22)]
      == ["оплата", "оплаты", "оплат", "оплат", "оплата", "оплаты"])
check("19. битые данные сервера не роняют расчёт",
      app.team_tracker_view({"orders": [None, {"id": "z", "status": "open"}]}, None, False)["rows"][0]["count"] == 0)

print(f"\nИтог: {sum(results)}/{len(results)}")
sys.exit(0 if all(results) else 1)
