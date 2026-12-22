"""Контрольные суммы идентификаторов, применяемых в учёте страхователя.

Алгоритмы ИНН и СНИЛС являются открытыми и используются как формальный
признак достоверности значения, а не как подтверждение, что документ
действительно выдан.
"""

from __future__ import annotations

import re

# Формат проверяется целиком. Лишние символы не вычищаются перед контрольным числом.
_SNILS_FORMATS = (
    re.compile(r"^\d{3}-\d{3}-\d{3} \d{2}$"),
    re.compile(r"^\d{11}$"),
)


def inn_is_valid(value: str) -> bool:
    """Проверить ИНН физического лица (12 цифр) или организации (10 цифр)."""
    if value is None:
        return False
    digits = "".join(ch for ch in str(value) if ch.isdigit())
    if len(digits) != len(str(value).strip()) or len(digits) not in (10, 12):
        return False
    numbers = [int(ch) for ch in digits]
    if len(numbers) == 10:
        weights = (2, 4, 10, 3, 5, 9, 4, 6, 8)
        control = sum(n * w for n, w in zip(numbers, weights)) % 11 % 10
        return numbers[9] == control
    first = (7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
    second = (3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
    c1 = sum(n * w for n, w in zip(numbers, first)) % 11 % 10
    c2 = sum(n * w for n, w in zip(numbers, second)) % 11 % 10
    return numbers[10] == c1 and numbers[11] == c2


def snils_is_valid(value: str) -> bool:
    """Проверить страховой номер индивидуального лицевого счёта.

    Допустимы записи вида «123-456-789 00» и сплошные 11 цифр.
    """
    if value is None:
        return False
    raw = str(value).strip()
    if not any(pattern.fullmatch(raw) for pattern in _SNILS_FORMATS):
        return False
    digits = "".join(ch for ch in raw if ch.isdigit())
    # Номер из нулей не выдаётся.
    if digits[:9] == "000000000":
        return False
    total = sum(int(ch) * (9 - index) for index, ch in enumerate(digits[:9]))
    if total < 100:
        expected = total
    elif total in (100, 101):
        expected = 0
    else:
        expected = total % 101
        if expected == 100:
            expected = 0
    return int(digits[9:]) == expected


def make_inn12(body: list[int]) -> str:
    """Достроить 12-значный ИНН по первым десяти цифрам."""
    if len(body) != 10:
        raise ValueError("Для ИНН физического лица нужны 10 базовых цифр")
    numbers = list(body)
    first = (7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
    second = (3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8)
    numbers.append(sum(n * w for n, w in zip(numbers, first)) % 11 % 10)
    numbers.append(sum(n * w for n, w in zip(numbers, second)) % 11 % 10)
    return "".join(str(n) for n in numbers)


def make_snils(nine: str) -> str:
    """Собрать СНИЛС с верными контрольными цифрами, формат XXX-XXX-XXX YY."""
    if len(nine) != 9 or not nine.isdigit() or nine == "000000000":
        raise ValueError("Нужны девять цифр номера, отличных от нуля")
    total = sum(int(ch) * (9 - index) for index, ch in enumerate(nine))
    if total < 100:
        control = total
    elif total in (100, 101):
        control = 0
    else:
        control = total % 101
        if control == 100:
            control = 0
    return f"{nine[0:3]}-{nine[3:6]}-{nine[6:9]} {control:02d}"
