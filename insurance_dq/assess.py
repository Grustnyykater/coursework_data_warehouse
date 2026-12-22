"""Правила и расчёт индекса качества данных страхового хранилища."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd

from insurance_dq.checksums import inn_is_valid, snils_is_valid
from insurance_dq.settings import (
    AS_OF,
    CLAIM_LOAD_LAG_DAYS,
    CLAIM_NOTICE_DAYS,
    CLAIM_STATUSES,
    CLIENT_FRESHNESS_DAYS,
    CRITICAL_SCORE,
    CRITICAL_WEIGHT,
    DIMENSIONS,
    DQI_TARGET,
    PAYMENT_PURPOSES,
    PAYMENT_STATUSES,
    POLICY_LOAD_LAG_DAYS,
    POLICY_STATUSES,
    PREMIUM_CORRIDORS,
    PRODUCTS,
    SUM_MULTIPLIER,
)

PHONE_RE = re.compile(r"^\+7\d{10}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PASSPORT_RE = re.compile(r"^\d{4}\s\d{6}$")

DIMENSION_TITLES = {code: title for code, title, _weight in DIMENSIONS}
DIMENSION_WEIGHTS = {code: weight for code, _title, weight in DIMENSIONS}


@dataclass
class RuleOutcome:
    """Результат одного правила на одной витрине."""

    rule_id: str
    title: str
    dimension: str
    table: str
    weight: float
    checked: int
    failed: int
    failed_keys: list[str] = field(default_factory=list)
    failed_rows: list[int] = field(default_factory=list)
    examples: list[dict] = field(default_factory=list)

    @property
    def score(self) -> float:
        if self.checked <= 0:
            return 1.0
        return 1.0 - self.failed / self.checked


def is_blank(value) -> bool:
    return value is None or str(value).strip() == ""


def flag_mask(series, predicate) -> pd.Series:
    """Логическая маска. Пустой столбец остаётся булевым, а не строковым."""
    return pd.Series(
        (bool(predicate(value)) for value in series),
        index=series.index,
        dtype=bool,
    )


_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_date(value) -> date | None:
    """Только целая дата ГГГГ-ММ-ДД. Хвост после дня дату не спасает."""
    if is_blank(value):
        return None
    text = str(value).strip()
    if _ISO_DATE.fullmatch(text) is None:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def parse_number(value) -> float | None:
    """Конечное число. NaN и бесконечность отклоняются."""
    if is_blank(value):
        return None
    try:
        number = float(str(value).replace(" ", "").replace(",", "."))
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    return number


def csv_line(index) -> int:
    """Номер строки файла: первая строка — заголовок, первая запись — строка 2."""
    return int(index) + 2


def record_key(frame, index, key: str) -> str:
    value = str(frame.at[index, key]).strip()
    if value == "":
        return f"строка {csv_line(index)}"
    return value


def filled(value) -> bool:
    """Поле заполнено. Пустую ячейку проверяет правило полноты, а не смысловое правило."""
    return not is_blank(value)


def positive_or_unparsed(value) -> bool:
    """Величина входит в правило, которое сравнивает уже годное положительное число.

    Пустое значение и ноль остаются своему правилу. Текст вместо числа входит
    в проверку и будет засчитан как несоответствие.
    """
    if not filled(value):
        return False
    parsed = parse_number(value)
    if parsed is None:
        return True
    return parsed > 0


REQUIRED_COLUMNS = {
    "clients": (
        "client_id", "full_name", "birth_date", "gender", "phone", "email",
        "passport", "inn", "snils", "address", "updated_at",
    ),
    "policies": (
        "policy_id", "policy_number", "client_id", "product", "status", "object_id",
        "start_date", "end_date", "issue_date", "premium", "sum_insured", "loaded_at",
    ),
    "claims": (
        "claim_id", "policy_id", "incident_date", "reported_date", "claim_amount",
        "payout_amount", "status", "loaded_at",
    ),
    "payments": (
        "payment_id", "policy_id", "payment_date", "amount", "status", "purpose", "loaded_at",
    ),
}


def load_tables(folder: Path) -> dict[str, pd.DataFrame]:
    """Прочитать четыре витрины. Пустая ячейка остаётся пустой строкой."""
    tables = {}
    for name in ("clients", "policies", "claims", "payments"):
        path = folder / f"{name}.csv"
        frame = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")
        missing = [column for column in REQUIRED_COLUMNS[name] if column not in frame.columns]
        if missing:
            joined = ", ".join(missing)
            raise ValueError(f"В файле {name}.csv нет обязательных столбцов: {joined}")
        tables[name] = frame
    return tables


def assess_folder(folder: Path) -> dict:
    """Оценить выгрузку и вернуть словарь, пригодный для отчёта и JSON."""
    tables = load_tables(folder)
    outcomes = assess_tables(tables)
    return build_report(tables, outcomes)


def assess_tables(tables: dict[str, pd.DataFrame]) -> list[RuleOutcome]:
    clients = tables["clients"]
    policies = tables["policies"]
    claims = tables["claims"]
    payments = tables["payments"]
    rules: list[RuleOutcome] = []

    rules.extend(_client_rules(clients))
    rules.extend(_policy_rules(policies, clients))
    rules.extend(_claim_rules(claims, policies))
    rules.extend(_payment_rules(payments, policies))
    return rules


def build_report(tables: dict[str, pd.DataFrame], outcomes: list[RuleOutcome]) -> dict:
    empty_tables = [name for name, frame in tables.items() if len(frame) == 0]
    data_sufficient = not empty_tables
    dimensions = []
    for code, title, weight in DIMENSIONS:
        group = [item for item in outcomes if item.dimension == code and item.checked > 0]
        weight_sum = sum(item.weight for item in group) or 1.0
        checked = sum(item.checked for item in group)
        failed = sum(item.failed for item in group)
        if group:
            weighted = sum(item.weight * item.score for item in group) / weight_sum
            volume = 1.0 - failed / checked if checked else 1.0
        elif data_sufficient:
            weighted = 1.0
            volume = 1.0
        else:
            weighted = None
            volume = None
        dimensions.append(
            {
                "code": code,
                "title": title,
                "weight": weight,
                "score": weighted,
                "score_volume": volume,
                "checked": checked,
                "failed": failed,
                "rules": len(group),
            }
        )

    if data_sufficient:
        dqi = sum(item["weight"] * item["score"] for item in dimensions)
        dqi_volume = sum(item["weight"] * item["score_volume"] for item in dimensions)
    else:
        dqi = None
        dqi_volume = None

    table_scores = []
    for name in ("clients", "policies", "claims", "payments"):
        group = [item for item in outcomes if item.table == name and item.checked > 0]
        weight_sum = sum(item.weight for item in group) or 1.0
        if len(tables[name]) == 0:
            score = None
        elif group:
            score = sum(item.weight * item.score for item in group) / weight_sum
        else:
            score = 1.0
        table_scores.append(
            {
                "table": name,
                "title": _table_title(name),
                "rows": int(len(tables[name])),
                "score": score,
                "failed": sum(item.failed for item in group),
            }
        )

    serialized = [_serialize_rule(item) for item in outcomes]
    blocking = [
        item for item in serialized
        if item["weight"] >= CRITICAL_WEIGHT and item["score"] < CRITICAL_SCORE and item["failed"] > 0
    ]
    blocking.sort(key=lambda item: (item["score"], -item["failed"]))
    if data_sufficient:
        grade = _grade(dqi)
        release_allowed = dqi >= DQI_TARGET and not blocking
    else:
        grade = "недостаточно данных"
        release_allowed = False

    worst = sorted(serialized, key=lambda item: (-item["failed"], item["score"]))
    worst = [item for item in worst if item["failed"] > 0][:12]

    return {
        "as_of": AS_OF.isoformat(),
        "volumes": {name: int(len(frame)) for name, frame in tables.items()},
        "dqi": dqi,
        "dqi_volume": dqi_volume,
        "data_sufficient": data_sufficient,
        "empty_tables": empty_tables,
        "grade": grade,
        "dqi_target": DQI_TARGET,
        "critical_score": CRITICAL_SCORE,
        "critical_weight": CRITICAL_WEIGHT,
        "release_allowed": release_allowed,
        "dimensions": dimensions,
        "tables": table_scores,
        "rules": serialized,
        "blocking_rules": blocking,
        "worst_rules": worst,
        "recommendations": _recommendations(worst, blocking),
        "profile": _profile(tables),
    }


def _client_rules(clients: pd.DataFrame) -> list[RuleOutcome]:
    rules = []
    mandatory = (
        ("client_id", "идентификатор клиента", 2.0),
        ("full_name", "ФИО", 1.0),
        ("birth_date", "дата рождения", 2.0),
        ("gender", "пол", 1.0),
        ("phone", "телефон", 1.0),
        ("email", "электронная почта", 0.5),
        ("passport", "паспорт", 2.0),
        ("inn", "ИНН", 2.0),
        ("snils", "СНИЛС", 1.0),
        ("address", "адрес", 1.0),
        ("updated_at", "дата обновления записи", 1.0),
    )
    for column, title, weight in mandatory:
        rules.append(
            _completeness(
                clients, column, "client_id",
                f"C-clients-{column}",
                f"Заполненность поля «{title}» клиента",
                "clients", weight,
            )
        )

    rules.append(_uniqueness(clients, "client_id", "client_id", "U-clients-client_id",
                             "Уникальность идентификатора клиента", "clients", 2.0))
    rules.append(_pattern(clients, "phone", PHONE_RE, "client_id", "V-clients-phone",
                          "Формат телефона клиента (+7 и 10 цифр)", "clients"))
    rules.append(_pattern(clients, "email", EMAIL_RE, "client_id", "V-clients-email",
                          "Формат адреса электронной почты", "clients", 0.5))
    rules.append(_pattern(clients, "passport", PASSPORT_RE, "client_id", "V-clients-passport",
                          "Формат паспорта (серия и номер)", "clients", 2.0))
    rules.append(_predicate(
        clients, "client_id",
        lambda row: inn_is_valid(row["inn"]),
        lambda row: not is_blank(row["inn"]),
        "V-clients-inn", "Контрольное число ИНН", "validity", "clients", 2.0,
    ))
    rules.append(_predicate(
        clients, "client_id",
        lambda row: snils_is_valid(row["snils"]),
        lambda row: not is_blank(row["snils"]),
        "V-clients-snils", "Контрольное число СНИЛС", "validity", "clients", 1.0,
    ))
    rules.append(_predicate(
        clients, "client_id",
        lambda row: _adult_age(parse_date(row["birth_date"]), AS_OF),
        lambda row: filled(row["birth_date"]),
        "V-clients-birth", "Возраст клиента от 18 до 100 лет на дату среза",
        "validity", "clients", 1.0,
    ))
    rules.append(_domain(clients, "gender", ("М", "Ж"), "client_id", "V-clients-gender",
                         "Пол клиента входит в справочник", "clients"))
    rules.append(_predicate(
        clients, "client_id",
        lambda row: _fresh(parse_date(row["updated_at"]), CLIENT_FRESHNESS_DAYS),
        lambda row: filled(row["updated_at"]),
        "T-clients-freshness", "Карточка клиента обновлялась не ранее 365 суток до среза",
        "timeliness", "clients", 1.0,
    ))
    return rules


def _policy_rules(policies: pd.DataFrame, clients: pd.DataFrame) -> list[RuleOutcome]:
    rules = []
    mandatory = (
        "policy_id", "policy_number", "client_id", "product", "status",
        "start_date", "end_date", "issue_date", "premium", "sum_insured", "loaded_at",
    )
    titles = {
        "policy_id": "идентификатор договора",
        "policy_number": "номер договора",
        "client_id": "ссылка на клиента",
        "product": "продукт",
        "status": "статус",
        "start_date": "дата начала",
        "end_date": "дата окончания",
        "issue_date": "дата выпуска",
        "premium": "премия",
        "sum_insured": "страховая сумма",
        "loaded_at": "дата загрузки",
    }
    for column in mandatory:
        weight = 2.0 if column in ("policy_id", "policy_number", "client_id", "premium") else 1.0
        rules.append(_completeness(
            policies, column, "policy_id", f"C-policies-{column}",
            f"Заполненность поля «{titles[column]}» договора", "policies", weight,
        ))

    rules.append(_uniqueness(policies, "policy_id", "policy_id", "U-policies-policy_id",
                             "Уникальность идентификатора договора", "policies", 2.0))
    rules.append(_uniqueness(policies, "policy_number", "policy_id", "U-policies-policy_number",
                             "Уникальность номера договора", "policies", 2.0))
    rules.append(_domain(policies, "product", PRODUCTS, "policy_id", "V-policies-product",
                         "Код продукта входит в справочник", "policies", 1.0))
    rules.append(_domain(policies, "status", POLICY_STATUSES, "policy_id", "V-policies-status",
                         "Статус договора входит в справочник", "policies", 1.0))
    rules.append(_predicate(
        policies, "policy_id",
        lambda row: (parse_number(row["premium"]) or -1) > 0,
        lambda row: filled(row["premium"]),
        "V-policies-premium", "Премия больше нуля", "validity", "policies", 1.5,
    ))
    rules.append(_predicate(
        policies, "policy_id",
        lambda row: (parse_number(row["sum_insured"]) or -1) > 0,
        lambda row: filled(row["sum_insured"]),
        "V-policies-sum", "Страховая сумма больше нуля", "validity", "policies", 1.0,
    ))
    rules.append(_predicate(
        policies, "policy_id",
        lambda row: _in_corridor(row["product"], parse_number(row["premium"])),
        lambda row: row["product"] in PREMIUM_CORRIDORS and positive_or_unparsed(row["premium"]),
        "A-policies-premium-band", "Премия находится в контрольном коридоре продукта",
        "accuracy", "policies", 1.0,
    ))
    rules.append(_predicate(
        policies, "policy_id",
        lambda row: _sum_matches(row),
        lambda row: row["product"] in SUM_MULTIPLIER
        and positive_or_unparsed(row["premium"])
        and positive_or_unparsed(row["sum_insured"]),
        "A-policies-sum", "Страховая сумма согласована с премией продукта",
        "accuracy", "policies", 1.0,
    ))
    rules.append(_predicate(
        policies, "policy_id",
        lambda row: _period_ok(row),
        lambda row: filled(row["start_date"]) and filled(row["end_date"]),
        "K-policies-period", "Дата окончания позже даты начала", "consistency", "policies", 1.5,
    ))
    rules.append(_predicate(
        policies, "policy_id",
        lambda row: _issue_ok(row),
        lambda row: filled(row["issue_date"]) and filled(row["start_date"]),
        "K-policies-issue", "Дата выпуска не позже даты начала ответственности",
        "consistency", "policies", 1.0,
    ))

    known_clients = set(clients["client_id"].map(lambda value: str(value).strip()))
    rules.append(_predicate(
        policies, "policy_id",
        lambda row: str(row["client_id"]).strip() in known_clients,
        lambda row: not is_blank(row["client_id"]),
        "K-policies-client", "Договор ссылается на существующего клиента",
        "consistency", "policies", 2.0,
    ))
    rules.append(_predicate(
        policies, "policy_id",
        lambda row: _status_matches_period(row),
        lambda row: row["status"] in ("ACTIVE", "EXPIRED")
        and filled(row["start_date"])
        and filled(row["end_date"]),
        "K-policies-status-period", "Статус договора согласован со сроком на дату среза",
        "consistency", "policies", 1.5,
    ))
    rules.append(_predicate(
        policies, "policy_id",
        lambda row: parse_date(row["start_date"]) is not None and parse_date(row["start_date"]) > AS_OF,
        lambda row: row["status"] == "DRAFT" and filled(row["start_date"]),
        "K-policies-draft-open", "Черновик не имеет уже наступившей даты начала",
        "consistency", "policies", 1.0,
    ))
    rules.append(_predicate(
        policies, "policy_id",
        lambda row: not is_blank(row["object_id"]),
        lambda row: row["product"] in ("OSAGO", "KASKO"),
        "C-policies-object", "Для ОСАГО и каско заполнен объект страхования",
        "completeness", "policies", 1.0,
    ))
    rules.append(_age_rule(policies, clients))
    rules.append(_predicate(
        policies, "policy_id",
        lambda row: _load_lag(row["issue_date"], row["loaded_at"], POLICY_LOAD_LAG_DAYS),
        lambda row: filled(row["issue_date"]) and filled(row["loaded_at"]),
        "T-policies-load", "Договор загружен в хранилище в пределах двух суток после выпуска",
        "timeliness", "policies", 1.0,
    ))
    return rules


def _claim_rules(claims: pd.DataFrame, policies: pd.DataFrame) -> list[RuleOutcome]:
    rules = []
    mandatory = (
        ("claim_id", "идентификатор убытка"),
        ("policy_id", "ссылка на договор"),
        ("incident_date", "дата события"),
        ("reported_date", "дата заявления"),
        ("claim_amount", "заявленная сумма"),
        ("status", "статус убытка"),
        ("loaded_at", "дата загрузки"),
    )
    for column, title in mandatory:
        weight = 2.0 if column in ("claim_id", "policy_id", "claim_amount") else 1.0
        rules.append(_completeness(
            claims, column, "claim_id", f"C-claims-{column}",
            f"Заполненность поля «{title}»", "claims", weight,
        ))
    rules.append(_uniqueness(claims, "claim_id", "claim_id", "U-claims-claim_id",
                             "Уникальность идентификатора убытка", "claims", 2.0))
    rules.append(_domain(claims, "status", CLAIM_STATUSES, "claim_id", "V-claims-status",
                         "Статус убытка входит в справочник", "claims"))
    rules.append(_predicate(
        claims, "claim_id",
        lambda row: (parse_number(row["claim_amount"]) or -1) > 0,
        lambda row: filled(row["claim_amount"]),
        "V-claims-amount", "Заявленная сумма убытка больше нуля", "validity", "claims", 1.0,
    ))
    rules.append(_predicate(
        claims, "claim_id",
        lambda row: _not_after_cutoff(row),
        lambda row: filled(row["incident_date"]) and filled(row["reported_date"]),
        "V-claims-actuality", "Даты убытка не позже даты среза", "validity", "claims", 1.0,
    ))

    known = set(policies["policy_id"])
    rules.append(_predicate(
        claims, "claim_id",
        lambda row: str(row["policy_id"]).strip() in known,
        lambda row: not is_blank(row["policy_id"]),
        "K-claims-policy", "Убыток ссылается на существующий договор",
        "consistency", "claims", 2.0,
    ))
    rules.append(_claim_against_policy(
        claims, policies,
        ok=_covered,
        applicable=lambda claim, policy: policy is not None
        and filled(claim["incident_date"])
        and filled(policy["start_date"])
        and filled(policy["end_date"]),
        rule_id="K-claims-coverage",
        title="Дата события входит в срок действия договора",
        dimension="consistency", weight=2.0,
    ))
    rules.append(_claim_against_policy(
        claims, policies,
        ok=lambda claim, policy: policy["status"] != "DRAFT",
        applicable=lambda claim, policy: policy is not None and not is_blank(policy["status"]),
        rule_id="K-claims-draft",
        title="Убыток не заявлен по договору-черновику",
        dimension="consistency", weight=1.5,
    ))
    rules.append(_predicate(
        claims, "claim_id",
        lambda row: _payout_not_above(row),
        lambda row: filled(row["payout_amount"]) and filled(row["claim_amount"]),
        "K-claims-payout-cap", "Выплата не превышает заявленную сумму",
        "consistency", "claims", 2.0,
    ))
    rules.append(_predicate(
        claims, "claim_id",
        lambda row: _payout_matches_status(row),
        lambda row: row["status"] in CLAIM_STATUSES,
        "K-claims-paid-flag", "Выплата согласована со статусом убытка",
        "consistency", "claims", 1.5,
    ))
    rules.append(_predicate(
        claims, "claim_id",
        lambda row: _notice_order(row),
        lambda row: filled(row["incident_date"]) and filled(row["reported_date"]),
        "K-claims-order", "Дата заявления не раньше даты события",
        "consistency", "claims", 1.5,
    ))
    rules.append(_claim_against_policy(
        claims, policies,
        ok=_amount_within_sum,
        applicable=lambda claim, policy: policy is not None
        and positive_or_unparsed(claim["claim_amount"])
        and positive_or_unparsed(policy["sum_insured"]),
        rule_id="A-claims-sum",
        title="Заявленная сумма не превышает страховую сумму договора",
        dimension="accuracy", weight=1.5,
    ))
    rules.append(_predicate(
        claims, "claim_id",
        lambda row: _load_lag(row["reported_date"], row["loaded_at"], CLAIM_LOAD_LAG_DAYS),
        lambda row: filled(row["reported_date"]) and filled(row["loaded_at"]),
        "T-claims-load", "Убыток загружен в хранилище в пределах трёх суток после заявления",
        "timeliness", "claims", 1.0,
    ))
    rules.append(_predicate(
        claims, "claim_id",
        lambda row: _notice_delay(row),
        lambda row: _dates_in_order(row),
        "T-claims-notice", "Заявление подано не позднее 30 суток после события",
        "timeliness", "claims", 1.0,
    ))
    return rules


def _payment_rules(payments: pd.DataFrame, policies: pd.DataFrame) -> list[RuleOutcome]:
    rules = []
    mandatory = (
        ("payment_id", "идентификатор платежа"),
        ("policy_id", "ссылка на договор"),
        ("payment_date", "дата платежа"),
        ("amount", "сумма"),
        ("status", "статус платежа"),
        ("purpose", "назначение"),
        ("loaded_at", "дата загрузки"),
    )
    for column, title in mandatory:
        weight = 2.0 if column in ("payment_id", "policy_id", "amount") else 1.0
        rules.append(_completeness(
            payments, column, "payment_id", f"C-payments-{column}",
            f"Заполненность поля «{title}»", "payments", weight,
        ))
    rules.append(_uniqueness(payments, "payment_id", "payment_id", "U-payments-payment_id",
                             "Уникальность идентификатора платежа", "payments", 2.0))
    rules.append(_domain(payments, "status", PAYMENT_STATUSES, "payment_id", "V-payments-status",
                         "Статус платежа входит в справочник", "payments"))
    rules.append(_domain(payments, "purpose", PAYMENT_PURPOSES, "payment_id", "V-payments-purpose",
                         "Назначение платежа входит в справочник", "payments"))
    rules.append(_predicate(
        payments, "payment_id",
        lambda row: (parse_number(row["amount"]) or -1) > 0,
        lambda row: filled(row["amount"]),
        "V-payments-amount", "Сумма платежа больше нуля", "validity", "payments", 1.0,
    ))
    known = set(policies["policy_id"])
    rules.append(_predicate(
        payments, "payment_id",
        lambda row: str(row["policy_id"]).strip() in known,
        lambda row: not is_blank(row["policy_id"]),
        "K-payments-policy", "Платёж ссылается на существующий договор",
        "consistency", "payments", 2.0,
    ))
    rules.append(_payment_date_rule(payments, policies))
    rules.append(_premium_reconciliation(payments, policies))
    rules.append(_predicate(
        payments, "payment_id",
        lambda row: _load_lag(row["payment_date"], row["loaded_at"], POLICY_LOAD_LAG_DAYS),
        lambda row: filled(row["payment_date"]) and filled(row["loaded_at"]),
        "T-payments-load", "Платёж загружен в хранилище в пределах двух суток",
        "timeliness", "payments", 1.0,
    ))
    return rules


def _completeness(frame, column, key, rule_id, title, table, weight=1.0) -> RuleOutcome:
    failed_mask = flag_mask(frame[column], is_blank)
    checked = pd.Series(True, index=frame.index)
    return _masked(frame, key, checked, failed_mask, rule_id, title, "completeness", table, weight)


def _pattern(frame, column, pattern, key, rule_id, title, table, weight=1.0) -> RuleOutcome:
    present = flag_mask(frame[column], lambda value: not is_blank(value))
    matched = flag_mask(
        frame[column],
        lambda value: pattern.fullmatch(str(value).strip()) is not None,
    )
    failed = present & ~matched
    return _masked(frame, key, present, failed, rule_id, title, "validity", table, weight)


def _domain(frame, column, allowed, key, rule_id, title, table, weight=1.0) -> RuleOutcome:
    present = flag_mask(frame[column], lambda value: not is_blank(value))
    known = flag_mask(frame[column], lambda value: value in allowed)
    failed = present & ~known
    return _masked(frame, key, present, failed, rule_id, title, "validity", table, weight)


def _predicate(frame, key, ok, applicable, rule_id, title, dimension, table, weight) -> RuleOutcome:
    records = frame.to_dict("records")
    checked_flags = []
    failed_flags = []
    for row in records:
        use = bool(applicable(row))
        checked_flags.append(use)
        failed_flags.append(use and not bool(ok(row)))
    checked = pd.Series(checked_flags, index=frame.index)
    failed = pd.Series(failed_flags, index=frame.index)
    return _masked(frame, key, checked, failed, rule_id, title, dimension, table, weight)


def _uniqueness(frame, column, key, rule_id, title, table, weight) -> RuleOutcome:
    """Лишняя копия заполненного ключа. Пустой ключ остаётся правилу полноты."""
    values = frame[column].map(lambda value: "" if is_blank(value) else str(value).strip())
    blank_mask = values.eq("")
    surplus_mask = values.ne("") & values.duplicated(keep="first")
    keys, rows, examples = [], [], []
    for index in frame.index[surplus_mask]:
        row_id = record_key(frame, index, key)
        line = csv_line(index)
        keys.append(row_id)
        rows.append(line)
        if len(examples) < 5:
            examples.append({
                "key": row_id,
                "row": line,
                "detail": f"повтор значения {values.at[index]}",
            })
    return RuleOutcome(
        rule_id=rule_id, title=title, dimension="uniqueness", table=table, weight=weight,
        checked=int((~blank_mask).sum()), failed=int(surplus_mask.sum()),
        failed_keys=keys, failed_rows=rows, examples=examples,
    )


def _masked(frame, key, checked, failed, rule_id, title, dimension, table, weight) -> RuleOutcome:
    failed_index = frame.index[failed.fillna(False)]
    keys = [record_key(frame, index, key) for index in failed_index]
    rows = [csv_line(index) for index in failed_index]
    examples = []
    for index, line in list(zip(failed_index, rows))[:5]:
        examples.append({"key": record_key(frame, index, key), "row": line, "detail": title})
    return RuleOutcome(
        rule_id=rule_id, title=title, dimension=dimension, table=table, weight=weight,
        checked=int(checked.fillna(False).astype(bool).sum()),
        failed=int(failed.fillna(False).astype(bool).sum()),
        failed_keys=keys, failed_rows=rows, examples=examples,
    )


def _age_rule(policies: pd.DataFrame, clients: pd.DataFrame) -> RuleOutcome:
    births = {
        str(row.client_id).strip(): row.birth_date
        for row in clients.itertuples(index=False)
    }
    checked, failed, keys, rows, examples = [], [], [], [], []
    for index, row in policies.iterrows():
        client_id = str(row.client_id).strip()
        if client_id not in births or not filled(births[client_id]) or not filled(row.start_date):
            continue
        checked.append(row.policy_id)
        birth = parse_date(births[client_id])
        start = parse_date(row.start_date)
        if not _adult_age(birth, start):
            line = csv_line(index)
            label = record_key(policies, index, "policy_id")
            failed.append(row.policy_id)
            keys.append(label)
            rows.append(line)
            if len(examples) < 5:
                detail = (
                    "дата рождения или начала договора не разобрана"
                    if birth is None or start is None
                    else "возраст страхователя на дату начала вне диапазона 18–100 лет"
                )
                examples.append({"key": label, "row": line, "detail": detail})
    return RuleOutcome(
        "A-policies-age", "На дату начала договора страхователю от 18 до 100 лет",
        "accuracy", "policies", 1.5, len(checked), len(failed), keys, rows, examples,
    )


def _claim_against_policy(claims, policies, ok, applicable, rule_id, title, dimension, weight) -> RuleOutcome:
    by_policy = {
        str(record["policy_id"]).strip(): record
        for record in policies.to_dict("records")
    }
    checked = failed = 0
    keys, rows, examples = [], [], []
    for index, claim in claims.iterrows():
        policy = by_policy.get(str(claim["policy_id"]).strip())
        if not applicable(claim, policy):
            continue
        checked += 1
        if not ok(claim, policy):
            failed += 1
            line = csv_line(index)
            label = record_key(claims, index, "claim_id")
            keys.append(label)
            rows.append(line)
            if len(examples) < 5:
                examples.append({"key": label, "row": line, "detail": title})
    return RuleOutcome(
        rule_id, title, dimension, "claims", weight, checked, failed, keys, rows, examples,
    )


def _payment_date_rule(payments, policies) -> RuleOutcome:
    issued = {
        str(row["policy_id"]).strip(): row["issue_date"]
        for row in policies.to_dict("records")
    }
    checked, failed = 0, 0
    keys, rows, examples = [], [], []
    for index, row in payments.iterrows():
        policy_id = str(row["policy_id"]).strip()
        if policy_id not in issued or not filled(row["payment_date"]) or not filled(issued[policy_id]):
            continue
        checked += 1
        paid_on = parse_date(row["payment_date"])
        issue = parse_date(issued[policy_id])
        if paid_on is None or issue is None or paid_on < issue:
            failed += 1
            line = csv_line(index)
            label = record_key(payments, index, "payment_id")
            keys.append(label)
            rows.append(line)
            if len(examples) < 5:
                detail = (
                    "дата платежа или выпуска не разобрана"
                    if paid_on is None or issue is None
                    else "платёж раньше выпуска договора"
                )
                examples.append({"key": label, "row": line, "detail": detail})
    return RuleOutcome(
        "K-payments-date", "Дата платежа не раньше даты выпуска договора",
        "consistency", "payments", 1.0, checked, failed, keys, rows, examples,
    )


def _premium_reconciliation(payments, policies) -> RuleOutcome:
    paid = {}
    broken = set()
    blank_amount = set()
    for row in payments.to_dict("records"):
        if row["status"] != "SUCCESS" or row["purpose"] not in ("PREMIUM", "REFUND"):
            continue
        key = str(row["policy_id"]).strip()
        if not filled(row["amount"]):
            blank_amount.add(key)
            broken.add(key)
            continue
        amount = parse_number(row["amount"])
        if amount is None:
            broken.add(key)
            continue
        sign = 1.0 if row["purpose"] == "PREMIUM" else -1.0
        paid[key] = paid.get(key, 0.0) + sign * amount
    checked, failed = 0, 0
    keys, rows, examples = [], [], []
    for index, row in policies.iterrows():
        if row["status"] != "ACTIVE" or not filled(row["premium"]):
            continue
        premium = parse_number(row["premium"])
        if premium is not None and premium <= 0:
            continue
        policy_id = str(row["policy_id"]).strip()
        checked += 1
        incoming = paid.get(policy_id, 0.0)
        if premium is None or policy_id in broken or abs(incoming - premium) > 0.01:
            failed += 1
            line = csv_line(index)
            label = record_key(policies, index, "policy_id")
            keys.append(label)
            rows.append(line)
            if len(examples) < 5:
                if policy_id in blank_amount:
                    detail = "у успешного платежа нет суммы"
                elif premium is None or policy_id in broken:
                    detail = "сумма премии или платежа не разобрана"
                else:
                    detail = f"оплачено {incoming:.2f} при премии {premium:.2f}"
                examples.append({"key": label, "row": line, "detail": detail})
    return RuleOutcome(
        "K-payments-premium", "По действующему договору премия оплачена полностью",
        "consistency", "policies", 2.0, checked, failed, keys, rows, examples,
    )


def _adult_age(birth: date | None, on_date: date | None) -> bool:
    if birth is None or on_date is None or birth > on_date:
        return False
    age = on_date.year - birth.year - ((on_date.month, on_date.day) < (birth.month, birth.day))
    return 18 <= age <= 100


def _fresh(updated: date | None, limit_days: int) -> bool:
    if updated is None or updated > AS_OF:
        return False
    return (AS_OF - updated).days <= limit_days


def _in_corridor(product, premium) -> bool:
    if premium is None or product not in PREMIUM_CORRIDORS:
        return False
    low, high = PREMIUM_CORRIDORS[product]
    return low <= premium <= high


def _sum_matches(row) -> bool:
    premium = parse_number(row["premium"])
    insured = parse_number(row["sum_insured"])
    factor = SUM_MULTIPLIER.get(row["product"])
    if premium is None or insured is None or factor is None:
        return False
    return insured + 0.01 >= premium * factor


def _period_ok(row) -> bool:
    start, end = parse_date(row["start_date"]), parse_date(row["end_date"])
    return start is not None and end is not None and end > start


def _issue_ok(row) -> bool:
    issue, start = parse_date(row["issue_date"]), parse_date(row["start_date"])
    return issue is not None and start is not None and issue <= start


def _status_matches_period(row) -> bool:
    start, end = parse_date(row["start_date"]), parse_date(row["end_date"])
    if start is None or end is None:
        return False
    if row["status"] == "ACTIVE":
        return start <= AS_OF <= end
    if row["status"] == "EXPIRED":
        return end < AS_OF
    return True


def _load_lag(left, right, limit) -> bool:
    start, loaded = parse_date(left), parse_date(right)
    if start is None or loaded is None:
        return False
    lag = (loaded - start).days
    return 0 <= lag <= limit


def _covered(claim, policy) -> bool:
    incident = parse_date(claim["incident_date"])
    start, end = parse_date(policy["start_date"]), parse_date(policy["end_date"])
    return incident is not None and start is not None and end is not None and start <= incident <= end


def _amount_within_sum(claim, policy) -> bool:
    amount = parse_number(claim["claim_amount"])
    insured = parse_number(policy["sum_insured"])
    return amount is not None and insured is not None and amount <= insured + 0.01


def _payout_not_above(row) -> bool:
    payout = parse_number(row["payout_amount"])
    amount = parse_number(row["claim_amount"])
    return payout is not None and amount is not None and payout <= amount + 0.01


def _payout_matches_status(row) -> bool:
    payout = parse_number(row["payout_amount"])
    status = row["status"]
    if status == "PAID":
        return payout is not None and payout > 0
    if status == "REJECTED":
        return payout is not None and payout <= 0.01
    if status in ("OPEN", "APPROVED"):
        return payout is None or payout <= 0.01
    return False


def _notice_order(row) -> bool:
    incident, reported = parse_date(row["incident_date"]), parse_date(row["reported_date"])
    return incident is not None and reported is not None and reported >= incident


def _dates_in_order(row) -> bool:
    incident, reported = parse_date(row["incident_date"]), parse_date(row["reported_date"])
    return incident is not None and reported is not None and reported >= incident


def _notice_delay(row) -> bool:
    incident, reported = parse_date(row["incident_date"]), parse_date(row["reported_date"])
    if incident is None or reported is None:
        return False
    return (reported - incident).days <= CLAIM_NOTICE_DAYS


def _not_after_cutoff(row) -> bool:
    incident, reported = parse_date(row["incident_date"]), parse_date(row["reported_date"])
    return incident is not None and reported is not None and incident <= AS_OF and reported <= AS_OF


def _serialize_rule(item: RuleOutcome) -> dict:
    return {
        "rule_id": item.rule_id,
        "title": item.title,
        "dimension": item.dimension,
        "dimension_title": DIMENSION_TITLES[item.dimension],
        "table": item.table,
        "weight": item.weight,
        "checked": item.checked,
        "failed": item.failed,
        "score": item.score,
        "failed_keys": item.failed_keys,
        "failed_rows": item.failed_rows,
        "examples": item.examples,
    }


def _grade(dqi: float) -> str:
    if dqi >= 0.95:
        return "высокий"
    if dqi >= 0.85:
        return "допустимый"
    if dqi >= 0.70:
        return "требующий внимания"
    return "критический"


def _table_title(name: str) -> str:
    return {
        "clients": "Клиенты",
        "policies": "Договоры",
        "claims": "Убытки",
        "payments": "Платежи",
    }[name]


def _profile(tables: dict[str, pd.DataFrame]) -> dict:
    profile = {}
    for name, frame in tables.items():
        columns = []
        for column in frame.columns:
            blank = int(flag_mask(frame[column], is_blank).sum())
            columns.append({
                "column": column,
                "blank": blank,
                "filled_share": None if len(frame) == 0 else 1.0 - blank / len(frame),
            })
        profile[name] = columns
    return profile


def _recommendations(worst: list[dict], blocking: list[dict]) -> list[dict]:
    advice = {
        "K-payments-premium": (
            "Перед закрытием периода сверять сумму успешных платежей по назначению "
            "«премия» с начисленной премией действующего договора и возвращать расхождение "
            "владельцу биллинговой системы."
        ),
        "K-claims-coverage": (
            "Не включать в витрину убытков события вне срока договора. Такие записи "
            "искажают убыточность и резерв заявленных убытков."
        ),
        "K-claims-policy": (
            "Загрузку убытка без договора останавливать на входе в хранилище: "
            "строка не присоединяется ни к продукту, ни к клиенту."
        ),
        "K-policies-client": (
            "Договор без клиента исключать из витрины регуляторной отчётности "
            "до восстановления ссылки или заведения карточки страхователя."
        ),
        "K-claims-payout-cap": (
            "Выплату больше заявленной суммы передавать на разбор урегулирования: "
            "возможны ошибка знака, повторная выплата или неверная валюта."
        ),
        "V-clients-inn": (
            "ИНН с неверной контрольной цифрой не передавать во внешние сверки. "
            "Обязательность поля задана моделью витрины: по статье 7 115-ФЗ ИНН "
            "физического лица указывается при наличии."
        ),
        "A-policies-sum": (
            "Договор, у которого страховая сумма несоразмерна премии, помечать "
            "для проверки тарифа и лимита, а не использовать в расчёте портфеля."
        ),
        "K-policies-period": (
            "Договор с пустым или обратным сроком не должен попадать в отбор "
            "действующего портфеля: срок является осью страхового покрытия."
        ),
        "T-policies-load": (
            "Опоздание загрузки договора относительно выпуска ставит под угрозу "
            "полноту отчётности на дату среза. Для таких пакетов нужен повторный прогон."
        ),
        "T-claims-notice": (
            "Заявление, поданное позже контрольного срока компании, выделять "
            "отдельным признаком: оно может быть допустимо по договору, но не должно "
            "смешиваться с обычным потоком урегулирования."
        ),
        "C-clients-phone": (
            "Пустой телефон не отвергает договор, но мешает урегулированию и "
            "идентификации. Поле следует требовать в операционной системе, а не "
            "восстанавливать в хранилище."
        ),
    }
    seen = []
    source = blocking + [item for item in worst if item["rule_id"] not in {row["rule_id"] for row in blocking}]
    for item in source[:8]:
        text = advice.get(
            item["rule_id"],
            "Передать перечень ключей владельцу витрины и не использовать эти строки "
            "в показателях, для которых правило является условием.",
        )
        seen.append({"rule_id": item["rule_id"], "title": item["title"], "text": text})
    return seen
