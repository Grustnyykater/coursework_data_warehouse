"""Учебные параметры системы. Удельные показатели задаёт администратор."""

from datetime import date

AUTHOR = "Воронина Е. Д."
GROUP = "ИД23-1"
UNIVERSITY = "Финансовый университет при Правительстве Российской Федерации"
DEPARTMENT = "Кафедра анализа данных и машинного обучения"
CONTACT = "группа ИД23-1, кафедра анализа данных и машинного обучения"
WORK_STARTED = date(2026, 9, 1)
WORK_FINISHED = date(2026, 11, 19)

# Демонстрационные учётные записи. Пароль хранится только как хеш с солью.
DEMO_USERS = (
    ("voronina", "owner", "owner", "Воронина Е. Д."),
    ("steward", "steward", "steward", "Дата-стюард"),
    ("admin", "admin", "admin", "Администратор хранилища"),
    ("auditor", "auditor", "auditor", "Аудитор"),
)

# Сценарий по умолчанию. Это не тариф конкретного ЦОД: администратор меняет числа в интерфейсе.
DEFAULT_RUB_PER_GB_YEAR = 12.0
DEFAULT_KWH_PER_GB_YEAR = 0.02
DEFAULT_DARK_DAYS = 365

WEIGHTS = {
    "quality": 0.40,
    "redundancy": 0.25,
    "freshness": 0.20,
    "volume": 0.15,
}

ROLES = {
    "owner": "Владелец данных",
    "steward": "Дата-стюард",
    "admin": "Администратор хранилища",
    "auditor": "Аудитор",
}
