"""Текстовый отчёт и сохранение результата оценки."""

from __future__ import annotations

import json
from pathlib import Path

from insurance_dq.figures import build_figures


def write_outputs(report: dict, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (folder / "report.txt").write_text(render_text(report), encoding="utf-8")
    if report.get("data_sufficient", True):
        build_figures(report, folder / "figures")


def render_text(report: dict) -> str:
    lines = [
        "ОТЧЁТ ОБ ОЦЕНКЕ КАЧЕСТВА ДАННЫХ",
        f"Дата среза: {report['as_of']}",
        "",
        "Объём витрин:",
    ]
    titles = {"clients": "клиенты", "policies": "договоры", "claims": "убытки", "payments": "платежи"}
    for name, count in report["volumes"].items():
        lines.append(f"  {titles[name]}: {count}")
    if not report.get("data_sufficient", True):
        empty = ", ".join(titles[name] for name in report.get("empty_tables", []))
        lines.extend(
            [
                "",
                "Интегральный индекс DQI: не рассчитан",
                f"Причина: нет строк в витринах ({empty}). "
                "Отсутствие данных не считается качеством 100 %.",
                "Уровень: недостаточно данных",
                "Допуск витрины к закрытию периода: не разрешён",
                "",
            ]
        )
        return "\n".join(lines)
    lines.extend(
        [
            "",
            f"Интегральный индекс DQI: {_pct(report['dqi'])}",
            f"Индекс при объёмном агрегировании правил: {_pct(report['dqi_volume'])}",
            f"Уровень: {report['grade']}",
            f"Целевое значение допуска: {_pct(report['dqi_target'])}",
            "Допуск витрины к закрытию периода: "
            + ("разрешён" if report["release_allowed"] else "не разрешён"),
            "",
            "Оценки измерений:",
        ]
    )
    for item in report["dimensions"]:
        lines.append(
            f"  {item['title']}: {_pct(item['score'])} "
            f"(вес {item['weight']:.2f}, нарушений {item['failed']})"
        )
    lines.extend(["", "Оценки витрин:"])
    for item in report["tables"]:
        lines.append(f"  {item['title']}: {_pct(item['score'])}, нарушений {item['failed']}")
    if report["blocking_rules"]:
        lines.extend(["", "Правила, блокирующие допуск:"])
        for item in report["blocking_rules"]:
            lines.append(
                f"  {item['rule_id']} — {item['title']}: {_pct(item['score'])}, "
                f"нарушений {item['failed']} из {item['checked']}"
            )
    lines.extend(["", "Рекомендации:"])
    for item in report["recommendations"]:
        lines.append(f"  {item['rule_id']}. {item['text']}")
    lines.extend(["", "Примеры нарушений:"])
    for item in report["worst_rules"][:8]:
        lines.append(f"  {item['rule_id']} — {item['title']}")
        for example in item["examples"][:3]:
            row = example.get("row")
            place = f"строка {row}, " if row else ""
            lines.append(f"    {place}{example['key']}: {example['detail']}")
    lines.append("")
    return "\n".join(lines)


def _pct(value: float) -> str:
    return f"{value * 100:.2f}".replace(".", ",") + " %"
