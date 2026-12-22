"""Командная строка системы оценки качества данных."""

from __future__ import annotations

import argparse
from pathlib import Path

from insurance_dq.assess import assess_folder
from insurance_dq.report import render_text, write_outputs
from insurance_dq.synthetic import write_dataset


def main() -> None:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", default="data", help="каталог CSV-витрин")
    common.add_argument("--out", default="output", help="каталог отчёта")
    parser = argparse.ArgumentParser(
        description="Оценка качества данных хранилища страховой компании"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("generate", parents=[common], help="создать контрольный набор")
    sub.add_parser("assess", parents=[common], help="оценить уже выгруженные витрины")
    sub.add_parser("all", parents=[common], help="создать набор и сразу оценить его")
    args = parser.parse_args()
    data = Path(args.data)
    out = Path(args.out)
    if args.command in ("generate", "all"):
        write_dataset(data)
        print(f"Витрины записаны в {data}")
    if args.command in ("assess", "all"):
        report = assess_folder(data)
        write_outputs(report, out)
        print(render_text(report))
        print(f"Файлы отчёта: {out}")


if __name__ == "__main__":
    main()
