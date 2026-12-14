"""Команда: расчёты вкладки «Оплаты» без окна — деньги в долларах, месяц (оплаченные, ожидаемые, просроченные
из прошлых месяцев), «Потрачено», «Ещё к оплате ≈», «без суммы», докупки, строки сервисов, история. Без сети."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402

app.ERROR_REPORT_URL = ""
results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""), flush=True)


M = app.team_money
check("1. деньги: $22, $19.99, $1 234.50, $0", [M(22), M(19.99), M(1234.5), M(None)]
      == ["$22", "$19.99", "$1 234.50", "$0"])
check("2. месяцы: заголовок и сдвиг через год", app.team_month_title("2026-12", "2026-12") == "Декабрь"
      and app.team_month_title("2025-11", "2026-12") == "Ноябрь 2025" and app.team_shift_month("2026-12", 1) == "2027-01"
      and app.team_shift_month("2026-01", -1) == "2025-12")

T = "2026-12-10"


def p(i, svc, amount, date, status="paid", kind="new", member="Anna", created=0):
    return {"id": i, "service_id": "s-" + svc, "service_name": svc, "amount": amount, "date": date, "status": status,
            "kind": kind, "member_name": member, "note": "", "created_at": created, "currency": "USD"}


snap = {"today": T, "services": [{"id": "s-" + n, "name": n, "archived": False} for n in ("ElevenLabs", "Sync", "Groq", "Canva")]
        + [{"id": "s-Old", "name": "Old", "archived": True}],
        "payments": [
            p("1", "ElevenLabs", 22, "2026-12-03", member="Anna", created=1),
            p("2", "ElevenLabs", 5, "2026-12-05", kind="topup", member="Lead", created=2),
            p("3", "Sync", None, "2026-12-20", status="pending", member=""),
            p("4", "Groq", 10, "2026-12-15", status="pending", member=""),
            p("5", "Canva", 13, "2026-11-28", status="pending"),           # просрочена с прошлого месяца
            p("6", "Old", 7.5, "2026-11-02", member="Boris"),
            p("7", "Sync", 40, "2026-12-08", member="Boris", created=3),
        ]}
md = app.team_payments_month(snap, "2026-12", T)
check("3. потрачено за декабрь $67 (22+5+40), 1 докупка", md["spent"] == 67 and md["topups"] == 1)
check("4. ещё к оплате ≈ $23 (10 + просроченная 13), 1 без суммы", md["approx"] == 23 and md["unknown"] == 1
      and {x["id"] for x in md["pend"]} == {"3", "4", "5"})
nov = app.team_payments_month(snap, "2026-11", T)
check("5. ноябрь: потрачено $7.50; просроченная из ноября видна только в текущем месяце как долг, в ноябре — как ожидаемая",
      nov["spent"] == 7.5 and {x["id"] for x in nov["pend"]} == {"5"})
names = [r["name"] for r in md["rows"]]
check("6. порядок как в виджете: только ожидаемые (по сроку) → с оплатами (без долга раньше) → без оплат",
      names == ["Canva", "Groq", "ElevenLabs", "Sync"], str(names))
rows = {r["name"]: r for r in md["rows"]}
L = lambda n: app.team_service_line(rows[n], T, "декабрь")
check("7. ElevenLabs: «2 оплаты · Anna, Lead», $27, «+$5 докупка»",
      L("ElevenLabs") == ("2 оплаты · Anna, Lead", False, "$27", False, "+$5 докупка", False), str(L("ElevenLabs")))
check("8. Sync: оплачено $40 и ещё ожидается без суммы → «ещё ?»", L("Sync")[2] == "$40" and L("Sync")[4:] == ("ещё ?", True))
check("9. Groq: «до 15 дек · через 5 дней», «≈ $10 примерно»",
      L("Groq") == ("до 15 дек · через 5 дней", True, "≈ $10", True, "примерно", False), str(L("Groq")))
check("10. Canva: «просрочено · 28 ноя»", L("Canva")[0] == "просрочено · 28 ноя")
check("11. архивный сервис без оплат в месяце не показывается", "Old" not in names)
empty = app.team_payments_month({"today": T, "services": [{"id": "s1", "name": "Canva"}], "payments": []}, "2026-12", T)
check("12. сервис без оплат: «нет оплат за декабрь», «—»",
      app.team_service_line(empty["rows"][0], T, "декабрь") == ("нет оплат за декабрь", False, "—", True, "", False))
check("13. история по дням, новые сверху", [d for d, _ in md["days"]] == ["2026-12-20", "2026-12-15", "2026-12-08",
                                                                        "2026-12-05", "2026-12-03"])
check("14. «Скоро срок» — ближайшая ожидаемая (просроченная Canva)", md["next"]["id"] == "5")
check("15. сегодня / через N дней", app.team_pending_label(T, T) == "до 10 дек · сегодня"
      and app.team_pending_label("2026-12-11", T) == "до 11 дек · через 1 день"
      and app.team_pending_label("2026-12-30", T) == "до 30 дек")
P = app.LipsyncTwoModeApp._tp_parse_amount
check("16. ввод суммы: «19,99», «$1 200», пусто, «0», «abc»",
      [P("19,99"), P("$1 200"), P(""), P("0"), P("abc")] == [19.99, 1200.0, None, "bad", "bad"])
check("17. битые записи не роняют расчёт", app.team_payments_month({"payments": [None, {"id": "x"}]}, "2026-12", T)["spent"] == 0)

# ── Евро ─────────────────────────────────────────────────────────────────────
check("18. евро: «€15», «€1 234.50»; старые записи без валюты — доллары",
      app.team_money(15, "EUR") == "€15" and app.team_money(1234.5, "EUR") == "€" + app.team_money(1234.5)[1:]
      and app.team_cur({}) == "USD" and app.team_cur({"currency": "eur"}) == "EUR")
def e(pay, usd=None, rate=None, manual=False, final=True):
    return dict(pay, currency="EUR", amount_usd=usd, rate=rate, rate_manual=manual, rate_final=final)


eur = dict(snap, eur_rate={"rate": 1.1, "date": "2026-12-11"}, payments=snap["payments"] + [
    e(p("8", "Canva", 20, "2026-12-09", member="Anna", created=4), usd=21.65, rate=1.0827),
    e(p("9", "Groq", 10, "2026-12-18", status="pending", member="")),
    e(p("10", "ElevenLabs", 3, "2026-12-06", kind="topup", member="Anna", created=5), usd=3.3, rate=1.1, manual=True)])
me = app.team_payments_month(eur, "2026-12", T)
check("19. итог одной суммой в $: потрачено 67 + 21.65 + 3.30 = $91.95; ожидается 23 + €10×1.1 = $34",
      me["spent"] == 91.95 and me["approx"] == 34 and not me["no_rate"], f'{me["spent"]} {me["approx"]}')
re_ = {r["name"]: r for r in me["rows"]}
LE = lambda n: app.team_service_line(re_[n], T, "декабрь")
check("20. строки в $: ElevenLabs «$30.30», докупка «+$8.30»; Groq «≈ $21»",
      LE("ElevenLabs")[2] == "$30.30" and LE("ElevenLabs")[4] == "+$8.30 докупка" and LE("Groq")[2] == "≈ $21",
      f'{LE("ElevenLabs")} {LE("Groq")}')
R = app.team_rate_line
check("21. подписи курса: ЕЦБ / вручную / временный / нет курса / ожидаемая",
      R(eur["payments"][-3]) == "= $21.65 · курс ЕЦБ 1.0827"
      and R(eur["payments"][-1]) == "= $3.30 · курс вручную 1.1"
      and R(e(p("x", "A", 5, T), usd=5.4, rate=1.08, final=False)) == "= $5.40 · курс ЕЦБ временный 1.08"
      and R(e(p("y", "A", 5, T))) == "курс ЕЦБ ещё не получен"
      and R(eur["payments"][-2], 1.1) == "≈ $11 по курсу ЕЦБ сейчас" and R(p("z", "A", 5, T)) == "")
nr = app.team_payments_month(dict(eur, payments=[e(p("y", "A", 5, T))]), "2026-12", T)
check("22. оплата в € без своего курса: в итоге примерно по последнему курсу, итог помечен «≈»",
      nr["spent"] == 5.5 and nr["no_rate"] == 1 and R(e(p("y", "A", 5, T)), 1.1) == "≈ $5.50 · курс ЕЦБ ещё не получен")
check("23. ввод суммы с «€»", P("€19,99") == 19.99)
nr2 = app.team_payments_month(dict(snap, payments=[e(p("q", "A", 5, "2026-12-20", status="pending"))]), "2026-12", T)
check("24. ожидаемая в € без известного курса — «без суммы», а не $0", nr2["unknown"] == 1 and nr2["approx"] == 0)

print(f"\nИтог: {sum(results)}/{len(results)}")
sys.exit(0 if all(results) else 1)
