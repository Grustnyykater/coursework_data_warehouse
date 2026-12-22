"""Диаграммы для отчёта. Оформление чёрно-белое: работу печатают."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch


def build_figures(report: dict, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    _use_serif()
    _dimension_scores(report, folder / "dimensions.png")
    _table_scores(report, folder / "tables.png")
    _worst_rules(report, folder / "rules.png")
    _architecture(folder / "architecture.png")


def _use_serif() -> None:
    plt.rcParams.update({
        "font.family": "serif",
        "font.size": 11,
        "axes.edgecolor": "black",
        "axes.labelcolor": "black",
        "xtick.color": "black",
        "ytick.color": "black",
        "text.color": "black",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "axes.grid": False,
    })


def _dimension_scores(report: dict, path: Path) -> None:
    items = report["dimensions"]
    labels = [item["title"] for item in items]
    values = [item["score"] * 100 for item in items]
    figure, axis = plt.subplots(figsize=(7.2, 3.8))
    positions = range(len(labels))
    axis.barh(list(positions), values, color="#d9d9d9", edgecolor="black", height=0.62)
    axis.axvline(report["critical_score"] * 100, color="black", linestyle="--", linewidth=0.8)
    axis.set_yticks(list(positions), labels)
    axis.set_xlabel("Оценка, %")
    axis.set_xlim(0, 100)
    axis.invert_yaxis()
    for position, value in zip(positions, values):
        axis.text(min(value + 1.2, 86), position, f"{value:.1f}".replace(".", ","), va="center", fontsize=9)
    figure.tight_layout()
    figure.savefig(path, dpi=200)
    plt.close(figure)


def _table_scores(report: dict, path: Path) -> None:
    items = report["tables"]
    labels = [item["title"] for item in items]
    values = [item["score"] * 100 for item in items]
    figure, axis = plt.subplots(figsize=(7.2, 3.6))
    bars = axis.bar(labels, values, color="#d9d9d9", edgecolor="black", width=0.62)
    axis.axhline(report["dqi_target"] * 100, color="black", linestyle="--", linewidth=0.8)
    axis.set_ylabel("Оценка, %")
    axis.set_ylim(0, 100)
    for bar, value in zip(bars, values):
        axis.text(
            bar.get_x() + bar.get_width() / 2,
            value + 1.5,
            f"{value:.1f}".replace(".", ","),
            ha="center", fontsize=9,
        )
    figure.tight_layout()
    figure.savefig(path, dpi=200)
    plt.close(figure)


def _worst_rules(report: dict, path: Path) -> None:
    items = report["worst_rules"][:8]
    labels = [item["rule_id"] for item in items]
    values = [item["failed"] for item in items]
    figure, axis = plt.subplots(figsize=(7.2, 4.2))
    positions = range(len(labels))
    axis.barh(list(positions), values, color="#bfbfbf", edgecolor="black", height=0.62)
    axis.set_yticks(list(positions), labels)
    axis.set_xlabel("Число нарушений")
    axis.invert_yaxis()
    for position, value in zip(positions, values):
        axis.text(value + 0.3, position, str(value), va="center", fontsize=9)
    figure.tight_layout()
    figure.savefig(path, dpi=200)
    plt.close(figure)


def _architecture(path: Path) -> None:
    figure, axis = plt.subplots(figsize=(7.4, 6.2))
    axis.set_xlim(0, 10)
    axis.set_ylim(0, 12)
    axis.axis("off")
    layers = [
        (10.6, "Витрины хранилища: клиент, договор, убыток, платёж"),
        (8.7, "Загрузка CSV и профилирование"),
        (6.8, "Каталог правил предметной области"),
        (4.9, "Расчёт оценок, индекса и шлюза допуска"),
        (3.0, "Отчёт: текст, JSON и диаграммы"),
    ]
    for y, text in layers:
        patch = FancyBboxPatch(
            (0.7, y - 0.7), 8.6, 1.25,
            boxstyle="round,pad=0.04,rounding_size=0.08",
            facecolor="#f2f2f2", edgecolor="black", linewidth=0.9,
        )
        axis.add_patch(patch)
        axis.text(5, y - 0.05, text, ha="center", va="center", fontsize=10)
    for y in (9.9, 8.0, 6.1, 4.2):
        axis.annotate("", xy=(5, y - 0.85), xytext=(5, y),
                      arrowprops={"arrowstyle": "->", "color": "black", "lw": 0.9})
    figure.tight_layout()
    figure.savefig(path, dpi=200)
    plt.close(figure)
