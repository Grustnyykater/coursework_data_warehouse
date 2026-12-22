"""Контрольный набор витрин хранилища с заранее известными дефектами.

Набор имитирует выгрузку предметных областей «клиент», «договор», «убыток»
и «платёж» на дату среза. Сначала строятся согласованные записи, затем
в них вносятся дефекты. Ожидаемые числа нарушений сохраняются отдельно
и не вычисляются модулем оценки: так проверяется, что правила действительно
находят внесённые ошибки.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from insurance_dq.checksums import make_inn12, make_snils
from insurance_dq.settings import AS_OF

PRODUCTS = ("OSAGO", "KASKO", "PROPERTY", "LIFE", "DMS")
CITIES = ("Москва", "Тула", "Казань", "Пермь", "Омск", "Тверь", "Курск")
STREETS = ("Лесная", "Садовая", "Центральная", "Речная", "Полевая", "Школьная")
SURNAMES = ("Иванов", "Петров", "Сидоров", "Кузнецов", "Смирнов", "Попов", "Соколов", "Морозов")
NAMES_M = ("Алексей", "Иван", "Сергей", "Дмитрий", "Павел", "Никита", "Андрей", "Олег")
NAMES_F = ("Мария", "Анна", "Елена", "Ольга", "Татьяна", "Ирина", "Наталья", "Светлана")
PATR_M = ("Алексеевич", "Иванович", "Сергеевич", "Дмитриевич", "Павлович", "Андреевич")
PATR_F = ("Алексеевна", "Ивановна", "Сергеевна", "Дмитриевна", "Павловна", "Андреевна")


def _iso(value: date) -> str:
    return value.isoformat()


def _client_count() -> int:
    return 250


def _policy_count() -> int:
    return 340


def build_dataset() -> dict[str, pd.DataFrame]:
    """Собрать четыре витрины и словарь ожидаемых чисел нарушений."""
    clients = _clients()
    policies = _policies(clients)
    claims = _claims(policies)
    payments = _payments(policies)
    expected: dict[str, int] = {}
    _inject(clients, policies, claims, payments, expected)
    _assert_disjoint_policy_mutations()
    frames = {
        "clients": clients,
        "policies": policies,
        "claims": claims,
        "payments": payments,
    }
    frames["expected"] = expected  # type: ignore[assignment]
    return frames


def write_dataset(folder: Path) -> dict[str, int]:
    """Записать CSV и файл ожидаемых нарушений. Вернуть словарь ожиданий."""
    folder.mkdir(parents=True, exist_ok=True)
    built = build_dataset()
    expected: dict[str, int] = built.pop("expected")  # type: ignore[assignment]
    for name, frame in built.items():
        frame.to_csv(folder / f"{name}.csv", index=False, encoding="utf-8")
    payload = {"as_of": _iso(AS_OF), "counts": expected}
    (folder / "expected.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return expected


def _clients() -> pd.DataFrame:
    rows = []
    for index in range(_client_count()):
        female = index % 2 == 1
        surname = SURNAMES[index % len(SURNAMES)]
        if female and surname.endswith("в"):
            surname += "а"
        elif female and surname.endswith("ов"):
            surname = surname[:-2] + "ова"
        name = NAMES_F[index % len(NAMES_F)] if female else NAMES_M[index % len(NAMES_M)]
        patronymic = PATR_F[index % len(PATR_F)] if female else PATR_M[index % len(PATR_M)]
        # Взрослые страхователи: годы рождения 1960–2000, дата фиксирована.
        birth = date(1960 + (index % 41), (index % 12) + 1, (index % 27) + 1)
        inn_body = [(index + position * 3) % 10 for position in range(10)]
        inn_body[0] = (index % 9) + 1
        snils_body = f"{100000000 + index:09d}"[-9:]
        if snils_body == "000000000":
            snils_body = "100000001"
        rows.append(
            {
                "client_id": f"C{index + 1:06d}",
                "full_name": f"{surname} {name} {patronymic}",
                "birth_date": _iso(birth),
                "gender": "Ж" if female else "М",
                "phone": f"+79{(100000000 + index):09d}",
                "email": f"client{index + 1}@example.com",
                "passport": f"{(1000 + index % 8000):04d} {(100000 + index):06d}",
                "inn": make_inn12(inn_body),
                "snils": make_snils(snils_body),
                "address": (
                    f"{CITIES[index % len(CITIES)]}, ул. {STREETS[index % len(STREETS)]}, "
                    f"д. {(index % 80) + 1}"
                ),
                "updated_at": _iso(date(2026, 9, 1)),
            }
        )
    # Телефон: +7 и 10 цифр. Выражение выше уже даёт +79 и 9 цифр = 12 символов.
    return pd.DataFrame(rows)


def _policies(clients: pd.DataFrame) -> pd.DataFrame:
    holder_ids = clients.loc[83:, "client_id"].tolist()
    rows = []
    for index in range(_policy_count()):
        if index < 30:
            status = "DRAFT"
            start = date(2026, 12, 1)
            end = date(2027, 11, 30)
        elif index < 130:
            status = "EXPIRED"
            end = date(2026, 5, 1) + timedelta(days=index % 25)
            start = end - timedelta(days=365)
        elif 200 <= index <= 229:
            status = "CANCELLED"
            start = date(2026, 2, 1)
            end = date(2027, 1, 31)
        else:
            status = "ACTIVE"
            start = date(2026, 1, 10) + timedelta(days=index % 20)
            end = start + timedelta(days=365)
        issue = start - timedelta(days=5)
        product = PRODUCTS[index % len(PRODUCTS)]
        premium = _premium(product, index)
        insured = _sum_insured(product, premium, index)
        rows.append(
            {
                "policy_id": f"P{index + 1:06d}",
                "policy_number": f"{product}-{start.year}-{index + 1:06d}",
                "client_id": holder_ids[index % len(holder_ids)],
                "product": product,
                "status": status,
                "object_id": f"OBJ{index + 1:06d}",
                "start_date": _iso(start),
                "end_date": _iso(end),
                "issue_date": _iso(issue),
                "premium": f"{premium:.2f}",
                "sum_insured": f"{insured:.2f}",
                "loaded_at": _iso(issue),
            }
        )
    return pd.DataFrame(rows)


def _claims(policies: pd.DataFrame) -> pd.DataFrame:
    claimable = policies.loc[
        list(range(130, 180)) + list(range(250, 340))
    ].reset_index(drop=True)
    # 130–179 — действующие (не черновики и не 200–229). Проверим статусы ниже.
    rows = []
    for index, policy in claimable.iterrows():
        if index >= 120:
            break
        incident = date(2026, 3, 1)
        reported = date(2026, 3, 6)
        amount = 20000 + (index % 10) * 1000
        kind = index % 5
        if kind == 0:
            status, payout = "PAID", f"{amount * 0.8:.2f}"
        elif kind == 1:
            status, payout = "REJECTED", "0.00"
        elif kind == 2:
            status, payout = "OPEN", ""
        elif kind == 3:
            status, payout = "APPROVED", ""
        else:
            status, payout = "PAID", f"{amount * 0.5:.2f}"
        rows.append(
            {
                "claim_id": f"L{index + 1:06d}",
                "policy_id": policy["policy_id"],
                "incident_date": _iso(incident),
                "reported_date": _iso(reported),
                "claim_amount": f"{amount:.2f}",
                "payout_amount": payout,
                "status": status,
                "loaded_at": _iso(reported + timedelta(days=1)),
            }
        )
    return pd.DataFrame(rows)


def _payments(policies: pd.DataFrame) -> pd.DataFrame:
    rows = []
    number = 1
    for _, policy in policies.iterrows():
        if policy["status"] == "DRAFT":
            continue
        rows.append(
            {
                "payment_id": f"Y{number:06d}",
                "policy_id": policy["policy_id"],
                "payment_date": policy["issue_date"],
                "amount": policy["premium"],
                "status": "SUCCESS",
                "purpose": "PREMIUM",
                "loaded_at": policy["issue_date"],
            }
        )
        number += 1
    return pd.DataFrame(rows)


def _inject(clients, policies, claims, payments, expected: dict[str, int]) -> None:
    """Внести дефекты. Каждый индекс договора используется не более одного раза."""
    # --- Клиенты, которым не назначены договоры: индексы 0–79. ---
    _blank(clients, range(0, 18), "full_name")
    expected["C-clients-full_name"] = 18
    _blank(clients, range(18, 42), "phone")
    expected["C-clients-phone"] = 24
    _blank(clients, range(42, 54), "email")
    expected["C-clients-email"] = 12

    for index in range(54, 66):
        clients.at[index, "phone"] = "12345"
    expected["V-clients-phone"] = 12
    for index in range(66, 76):
        clients.at[index, "email"] = "not-an-email"
    expected["V-clients-email"] = 10
    for index in range(76, 84):
        # 80–82 ниже становятся молодыми страхователями и тоже имеют паспорт.
        # Паспорт портим только у 76–79, чтобы не смешивать дефекты молодых.
        if index <= 79:
            clients.at[index, "passport"] = "AB 123456"
    expected["V-clients-passport"] = 4

    for index in range(54, 69):
        # Эти клиенты уже имеют битый телефон или битую почту.
        # Контрольная цифра ИНН независима, оба правила должны сработать.
        inn = list(clients.at[index, "inn"])
        inn[-1] = str((int(inn[-1]) + 1) % 10)
        clients.at[index, "inn"] = "".join(inn)
    expected["V-clients-inn"] = 15

    for index in range(42, 52):
        # Пустая почта не мешает проверке СНИЛС: поле СНИЛС заполнено.
        snils = clients.at[index, "snils"]
        clients.at[index, "snils"] = snils[:-2] + ("01" if snils.endswith("00") else "00")
    expected["V-clients-snils"] = 10

    for index in (80, 81, 82):
        clients.at[index, "birth_date"] = "2010-05-15"
    expected["V-clients-birth"] = 3

    for index in range(20, 36):
        # Часть этих строк уже без телефона. Свежесть — отдельное поле.
        clients.at[index, "updated_at"] = "2024-06-01"
    expected["T-clients-freshness"] = 16

    source_number = policies.at[98, "policy_number"]
    for index in range(88, 98):
        policies.at[index, "policy_number"] = source_number
    expected["U-policies-policy_number"] = 10

    for index in range(0, 5):
        policies.at[index, "start_date"] = "2026-02-01"
        policies.at[index, "end_date"] = "2027-02-01"
        policies.at[index, "issue_date"] = "2026-01-20"
        policies.at[index, "loaded_at"] = "2026-01-20"
    expected["K-policies-draft-open"] = 5

    for index in range(40, 52):
        policies.at[index, "end_date"] = policies.at[index, "start_date"]
    expected["K-policies-period"] = 12

    for index in range(52, 62):
        start = date.fromisoformat(policies.at[index, "start_date"])
        moved = start + timedelta(days=10)
        policies.at[index, "issue_date"] = _iso(moved)
        policies.at[index, "loaded_at"] = _iso(moved)
        policy_id = policies.at[index, "policy_id"]
        pay_rows = payments.index[payments["policy_id"] == policy_id]
        payments.loc[pay_rows, "payment_date"] = _iso(moved)
        payments.loc[pay_rows, "loaded_at"] = _iso(moved)
    expected["K-policies-issue"] = 10

    for index in range(62, 72):
        policies.at[index, "premium"] = "0.00"
    expected["V-policies-premium"] = 10

    for index in range(72, 80):
        policies.at[index, "product"] = "TRAVEL"
    expected["V-policies-product"] = 8

    for index in range(80, 88):
        policies.at[index, "status"] = "HOLD"
    expected["V-policies-status"] = 8

    for index in range(100, 108):
        policies.at[index, "status"] = "ACTIVE"
    expected["K-policies-status-period"] = 8

    for index in range(108, 128):
        policies.at[index, "client_id"] = "C-NONE"
    expected["K-policies-client"] = 20

    # Страховая сумма заведомо ниже пяти годовых премий КАСКО, но выше
    # суммы любого контрольного убытка, чтобы не смешать два правила.
    low_sum = (141, 146, 151, 156, 161, 166, 171, 176, 231, 236)
    for index in low_sum:
        policies.at[index, "sum_insured"] = "100000.00"
    expected["A-policies-sum"] = len(low_sum)

    for index in range(250, 265):
        issue = date.fromisoformat(policies.at[index, "issue_date"])
        policies.at[index, "loaded_at"] = _iso(issue + timedelta(days=12))
    expected["T-policies-load"] = 15

    underpaid = list(range(140, 176))
    # 141 и соседи из low_sum, кратные шагу КАСКО, остаются в сверке:
    # занижение страховой суммы не меняет факт оплаты. Диапазон 140–175
    # не пересекается с поздней загрузкой (250–264) и с порчей ссылки.
    payment_by_policy = {row.policy_id: position for position, row in payments.iterrows()}
    for index in underpaid:
        policy_id = policies.at[index, "policy_id"]
        pay_index = payment_by_policy[policy_id]
        premium = float(policies.at[index, "premium"])
        payments.at[pay_index, "amount"] = f"{premium * 0.5:.2f}"
    expected["K-payments-premium"] = len(underpaid)

    # Три договора молодых страхователей — только ошибка возраста.
    for offset, client_index in enumerate((80, 81, 82)):
        start = date(2026, 1, 15)
        issue = date(2026, 1, 10)
        policies.loc[len(policies)] = {
            "policy_id": f"P{900 + offset:06d}",
            "policy_number": f"OSAGO-2026-{900 + offset:06d}",
            "client_id": clients.at[client_index, "client_id"],
            "product": "OSAGO",
            "status": "ACTIVE",
            "object_id": f"OBJ{900 + offset:06d}",
            "start_date": _iso(start),
            "end_date": _iso(start + timedelta(days=365)),
            "issue_date": _iso(issue),
            "premium": "7500.00",
            "sum_insured": "400000.00",
            "loaded_at": _iso(issue),
        }
        payments.loc[len(payments)] = {
            "payment_id": f"Y{8000 + offset:06d}",
            "policy_id": f"P{900 + offset:06d}",
            "payment_date": _iso(issue),
            "amount": "7500.00",
            "status": "SUCCESS",
            "purpose": "PREMIUM",
            "loaded_at": _iso(issue),
        }
    expected["A-policies-age"] = 3

    # Дубликаты клиентов. Берём взрослых держателей полисов с исправными полями.
    for index in (100, 101, 102, 103, 104, 105):
        clients.loc[len(clients)] = clients.loc[index].copy()
    expected["U-clients-client_id"] = 6

    # --- Убытки. ---
    for index in range(0, 10):
        claims.at[index, "policy_id"] = "P-NONE"
    expected["K-claims-policy"] = 10

    for index in range(10, 26):
        policy_id = claims.at[index, "policy_id"]
        start = date.fromisoformat(
            policies.loc[policies["policy_id"] == policy_id, "start_date"].iloc[0]
        )
        incident = start - timedelta(days=20)
        claims.at[index, "incident_date"] = _iso(incident)
        claims.at[index, "reported_date"] = _iso(incident + timedelta(days=3))
        claims.at[index, "loaded_at"] = _iso(incident + timedelta(days=4))
    expected["K-claims-coverage"] = 16

    for index in range(26, 34):
        amount = float(claims.at[index, "claim_amount"])
        claims.at[index, "status"] = "PAID"
        claims.at[index, "payout_amount"] = f"{amount + 5000:.2f}"
    expected["K-claims-payout-cap"] = 8

    for index in range(34, 40):
        claims.at[index, "status"] = "PAID"
        claims.at[index, "payout_amount"] = "0.00"
    expected["K-claims-paid-flag"] = 6

    for index in range(40, 46):
        claims.at[index, "status"] = "OPEN"
        claims.at[index, "claim_amount"] = "0.00"
        claims.at[index, "payout_amount"] = ""
    expected["V-claims-amount"] = 6

    for index in range(46, 56):
        reported = date.fromisoformat(claims.at[index, "reported_date"])
        claims.at[index, "loaded_at"] = _iso(reported + timedelta(days=15))
    expected["T-claims-load"] = 10

    for index in range(56, 66):
        claims.at[index, "reported_date"] = "2026-04-10"
        claims.at[index, "loaded_at"] = "2026-04-11"
    expected["T-claims-notice"] = 10

    # Заявления по испорченным черновикам.
    for offset, policy_index in enumerate(range(0, 5)):
        claims.loc[len(claims)] = {
            "claim_id": f"L{700 + offset:06d}",
            "policy_id": policies.at[policy_index, "policy_id"],
            "incident_date": "2026-06-01",
            "reported_date": "2026-06-05",
            "claim_amount": "15000.00",
            "payout_amount": "",
            "status": "OPEN",
            "loaded_at": "2026-06-06",
        }
    expected["K-claims-draft"] = 5

    # --- Платежи, добавленные сверх основной оплаты. ---
    clean_policy = policies.at[300, "policy_id"]
    issue = policies.at[300, "issue_date"]
    for offset in range(10):
        payments.loc[len(payments)] = {
            "payment_id": f"Y{9000 + offset:06d}",
            "policy_id": "P-NONE",
            "payment_date": issue,
            "amount": "1000.00",
            "status": "SUCCESS",
            "purpose": "PREMIUM",
            "loaded_at": issue,
        }
    expected["K-payments-policy"] = 10

    for offset in range(8):
        payments.loc[len(payments)] = {
            "payment_id": f"Y{9100 + offset:06d}",
            "policy_id": clean_policy,
            "payment_date": issue,
            "amount": "0.00",
            "status": "FAILED",
            "purpose": "PREMIUM",
            "loaded_at": issue,
        }
    expected["V-payments-amount"] = 8

    early = _iso(date.fromisoformat(issue) - timedelta(days=30))
    for offset in range(8):
        payments.loc[len(payments)] = {
            "payment_id": f"Y{9200 + offset:06d}",
            "policy_id": clean_policy,
            "payment_date": early,
            "amount": "500.00",
            "status": "FAILED",
            "purpose": "PREMIUM",
            "loaded_at": early,
        }
    expected["K-payments-date"] = 8

    for source in range(6):
        payments.loc[len(payments)] = payments.loc[source].copy()
    expected["U-payments-payment_id"] = 6

    # Полнота остальных обязательных полей, домены без внесённых ошибок
    # и уникальность незатронутых ключей остаются нулевыми и в файл
    # ожиданий не записываются: тест требует для них ноль нарушений.


def _blank(frame: pd.DataFrame, indexes, column: str) -> None:
    for index in indexes:
        frame.at[index, column] = ""


def _premium(product: str, index: int) -> float:
    base = {
        "OSAGO": 4500.0,
        "KASKO": 40000.0,
        "PROPERTY": 6000.0,
        "LIFE": 12000.0,
        "DMS": 20000.0,
    }[product]
    step = {"OSAGO": 350.0, "KASKO": 2500.0, "PROPERTY": 400.0, "LIFE": 700.0, "DMS": 1500.0}[product]
    return base + (index % 12) * step


def _sum_insured(product: str, premium: float, index: int) -> float:
    if product == "OSAGO":
        return 400000.0
    if product == "DMS":
        return 300000.0 + (index % 5) * 50000.0
    return max(premium * 20, 500000.0) + (index % 4) * 50000.0


def _check_ranges() -> None:
    """Не дать диапазонам правок договора пересечься."""
    named = {
        "draft": range(0, 5),
        "period": range(40, 52),
        "issue": range(52, 62),
        "premium": range(62, 72),
        "product": range(72, 80),
        "status": range(80, 88),
        "dup": range(88, 99),  # 98 — источник номера, его номер не «лишний» сам по себе, но строка входит в группу дубля
        "status_period": range(100, 108),
        "orphan": range(108, 128),
        "underpaid": range(140, 176),
        "low_sum": (141, 146, 151, 156, 161, 166, 171, 176, 231, 236),
        "late": range(250, 265),
    }
    # Занижение суммы допустимо на недоплаченных и не должно попадать в остальные.
    low = set(named["low_sum"])
    forbidden = []
    for name, values in named.items():
        if name in ("low_sum", "underpaid"):
            continue
        forbidden.append(set(values))
    occupied: set[int] = set()
    for group in forbidden:
        overlap = occupied & group
        if overlap:
            raise RuntimeError(f"Пересеклись индексы договоров: {sorted(overlap)}")
        occupied |= group
    if low & occupied:
        raise RuntimeError(f"Занижение суммы попало в другую правку: {sorted(low & occupied)}")
    if set(named["underpaid"]) & occupied:
        raise RuntimeError("Недоплата попала в другую правку договора")
    underpaid = set(named["underpaid"])
    if 176 not in low or 176 in underpaid:
        raise RuntimeError("Индекс 176 должен занижать сумму и не входить в недоплату")


def _assert_disjoint_policy_mutations() -> None:
    _check_ranges()
