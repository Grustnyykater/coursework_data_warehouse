"""Пороги и дата среза, общие для генератора и модуля оценки."""

from datetime import date

AS_OF = date(2026, 10, 31)

# Веса измерений в интегральном индексе. Сумма равна 1.
DIMENSIONS = (
    ("completeness", "Полнота", 0.18),
    ("validity", "Достоверность", 0.18),
    ("uniqueness", "Уникальность", 0.14),
    ("consistency", "Согласованность", 0.22),
    ("accuracy", "Точность", 0.16),
    ("timeliness", "Своевременность", 0.12),
)

# Контрольные коридоры премии, руб. Это пороги регламента проверки,
# а не тарифы, установленные законом.
PREMIUM_CORRIDORS = {
    "OSAGO": (1500.0, 60000.0),
    "KASKO": (10000.0, 500000.0),
    "PROPERTY": (500.0, 100000.0),
    "LIFE": (1000.0, 200000.0),
    "DMS": (3000.0, 300000.0),
}

PRODUCTS = ("OSAGO", "KASKO", "PROPERTY", "LIFE", "DMS")
POLICY_STATUSES = ("DRAFT", "ACTIVE", "EXPIRED", "CANCELLED")
CLAIM_STATUSES = ("OPEN", "APPROVED", "REJECTED", "PAID")
PAYMENT_STATUSES = ("SUCCESS", "FAILED", "PENDING")
PAYMENT_PURPOSES = ("PREMIUM", "REFUND")

# Договор считается загруженным вовремя, если витрина получила его
# не раньше даты выпуска и не позднее двух суток после неё.
POLICY_LOAD_LAG_DAYS = 2
CLAIM_LOAD_LAG_DAYS = 3
CLAIM_NOTICE_DAYS = 30
CLIENT_FRESHNESS_DAYS = 365

# Шлюз допуска витрины к закрытию отчётного периода.
DQI_TARGET = 0.90
CRITICAL_WEIGHT = 2.0
CRITICAL_SCORE = 0.95

# Продукты, для которых страховая сумма должна заметно превышать премию.
SUM_MULTIPLIER = {
    "KASKO": 5.0,
    "PROPERTY": 5.0,
    "LIFE": 5.0,
    "OSAGO": 1.0,
    "DMS": 1.0,
}
