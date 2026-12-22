"""Проверки контрольных сумм и совпадения найденных дефектов с внесёнными."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from datetime import date

from insurance_dq.assess import REQUIRED_COLUMNS, assess_folder, parse_date, parse_number
from insurance_dq.report import render_text
from insurance_dq.checksums import inn_is_valid, make_inn12, make_snils, snils_is_valid
from insurance_dq.settings import DIMENSIONS
from insurance_dq.synthetic import write_dataset


class ParserTests(unittest.TestCase):
    def test_date_is_not_read_from_a_prefix(self) -> None:
        self.assertEqual(parse_date("2026-01-01"), date(2026, 1, 1))
        self.assertEqual(parse_date(" 2026-01-01 "), date(2026, 1, 1))
        self.assertIsNone(parse_date("2026-01-01garbage"))
        self.assertIsNone(parse_date("1990-01-01garbage"))
        self.assertIsNone(parse_date("2026-02-31"))
        self.assertIsNone(parse_date(""))

    def test_number_rejects_non_finite_values(self) -> None:
        self.assertEqual(parse_number("1 234,50"), 1234.5)
        self.assertIsNone(parse_number("NaN"))
        self.assertIsNone(parse_number("nan"))
        self.assertIsNone(parse_number("inf"))
        self.assertIsNone(parse_number("+Infinity"))
        self.assertIsNone(parse_number("-inf"))
        self.assertIsNone(parse_number("нет"))


class ChecksumTests(unittest.TestCase):
    def test_known_snils(self) -> None:
        self.assertTrue(snils_is_valid("112-233-445 95"))
        self.assertTrue(snils_is_valid("11223344595"))
        self.assertFalse(snils_is_valid("112-233-445 00"))
        self.assertFalse(snils_is_valid("abc100-000-149 29xyz"))
        self.assertFalse(snils_is_valid("abc112-233-445 95xyz"))

    def test_inn_roundtrip(self) -> None:
        value = make_inn12([7, 7, 0, 1, 2, 3, 4, 5, 6, 0])
        self.assertTrue(inn_is_valid(value))
        broken = value[:-1] + str((int(value[-1]) + 1) % 10)
        self.assertFalse(inn_is_valid(broken))

    def test_snils_builder(self) -> None:
        self.assertTrue(snils_is_valid(make_snils("112233445")))


class AssessmentTests(unittest.TestCase):
    def test_injected_defects_are_found_and_nothing_else(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            expected = write_dataset(folder)
            report = assess_folder(folder)
            found = {item["rule_id"]: item["failed"] for item in report["rules"]}
            mismatch = {
                rule_id: {"expected": expected.get(rule_id, 0), "found": count}
                for rule_id, count in found.items()
                if count != expected.get(rule_id, 0)
            }
            for rule_id, count in expected.items():
                if rule_id not in found:
                    mismatch[rule_id] = {"expected": count, "found": None}
            self.assertEqual(mismatch, {})

    def test_index_matches_weights(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            write_dataset(folder)
            report = assess_folder(folder)
            weights = {code: weight for code, _title, weight in DIMENSIONS}
            manual = sum(weights[item["code"]] * item["score"] for item in report["dimensions"])
            self.assertAlmostEqual(manual, report["dqi"], places=9)
            self.assertGreater(report["dqi"], 0.5)
            self.assertLess(report["dqi"], 1.0)
            self.assertFalse(report["release_allowed"])
            self.assertTrue(report["blocking_rules"])

    def test_json_lists_every_failed_row_identifier(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            write_dataset(folder)
            report = assess_folder(folder)
            for item in report["rules"]:
                self.assertIn("failed_keys", item)
                self.assertEqual(len(item["failed_keys"]), item["failed"], item["rule_id"])
                self.assertEqual(len(item["failed_rows"]), item["failed"], item["rule_id"])
                self.assertEqual(len(set(item["failed_rows"])), item["failed"], item["rule_id"])
            numbers = _rule(report, "U-policies-policy_number")
            policies = _read(folder, "policies")
            repeated = policies.loc[policies["policy_id"] == "P000099", "policy_number"].iloc[0]
            self.assertEqual(len(numbers["failed_keys"]), 10)
            self.assertTrue(all(key.startswith("P") for key in numbers["failed_keys"]))
            self.assertNotIn(repeated, numbers["failed_keys"])
            self.assertNotIn("P000089", numbers["failed_keys"])
            self.assertIn("P000099", numbers["failed_keys"])
            surplus = policies.index[policies["policy_number"] == repeated].tolist()
            self.assertEqual(numbers["failed_rows"], [index + 2 for index in surplus[1:]])

    def test_unparsed_dates_stay_in_the_score(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            write_dataset(folder)
            _set_cell(folder, "clients", "client_id", "C000150", "birth_date", "31.99.2026")
            _set_cell(folder, "clients", "client_id", "C000151", "updated_at", "abc")
            _set_cell(folder, "claims", "claim_id", "L000071", "incident_date", "31.99.2026")
            report = assess_folder(folder)
            self.assertIn("C000150", _rule(report, "V-clients-birth")["failed_keys"])
            self.assertIn("C000151", _rule(report, "T-clients-freshness")["failed_keys"])
            self.assertIn("L000071", _rule(report, "K-claims-coverage")["failed_keys"])
            self.assertIn("L000071", _rule(report, "K-claims-order")["failed_keys"])
            self.assertIn("L000071", _rule(report, "V-claims-actuality")["failed_keys"])
            _set_cell(folder, "clients", "client_id", "C000152", "birth_date", "2026-01-01garbage")
            report = assess_folder(folder)
            self.assertIn("C000152", _rule(report, "V-clients-birth")["failed_keys"])

    def test_non_finite_amount_is_counted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            write_dataset(folder)
            _set_cell(folder, "policies", "policy_id", "P000182", "premium", "inf")
            _set_cell(folder, "policies", "policy_id", "P000183", "sum_insured", "NaN")
            report = assess_folder(folder)
            self.assertIn("P000182", _rule(report, "V-policies-premium")["failed_keys"])
            self.assertIn("P000182", _rule(report, "K-payments-premium")["failed_keys"])
            self.assertIn("P000183", _rule(report, "V-policies-sum")["failed_keys"])

    def test_text_instead_of_amount_is_counted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            write_dataset(folder)
            _set_cell(folder, "policies", "policy_id", "P000181", "premium", "нет")
            payments = _read(folder, "payments")
            payment_id = payments.loc[payments["policy_id"] == "P000181", "payment_id"].iloc[0]
            _set_cell(folder, "payments", "payment_id", payment_id, "amount", "сто")
            report = assess_folder(folder)
            self.assertIn("P000181", _rule(report, "V-policies-premium")["failed_keys"])
            self.assertIn("P000181", _rule(report, "A-policies-premium-band")["failed_keys"])
            self.assertIn("P000181", _rule(report, "K-payments-premium")["failed_keys"])
            self.assertIn(payment_id, _rule(report, "V-payments-amount")["failed_keys"])

    def test_blank_and_duplicate_identifiers_point_at_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            write_dataset(folder)
            clients = _read(folder, "clients")
            blank_index = 210
            clients.at[blank_index, "client_id"] = ""
            clients.to_csv(folder / "clients.csv", index=False)
            report = assess_folder(folder)
            unique = _rule(report, "U-clients-client_id")
            complete = _rule(report, "C-clients-client_id")
            self.assertNotIn(blank_index + 2, unique["failed_rows"])
            self.assertIn(f"строка {blank_index + 2}", complete["failed_keys"])
            self.assertIn(blank_index + 2, complete["failed_rows"])
            self.assertEqual(len(unique["failed_keys"]), unique["failed"])
            copied = [key for key in unique["failed_keys"] if key.startswith("C")]
            self.assertEqual(len(copied), len(set(copied)))

    def test_overpayment_and_refund_break_reconciliation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            write_dataset(folder)
            policies = _read(folder, "policies")
            payments = _read(folder, "payments")
            overpaid = "P000190"
            refunded = "P000191"
            restored = "P000192"
            premium = float(policies.loc[policies["policy_id"] == overpaid, "premium"].iloc[0])
            issue = policies.loc[policies["policy_id"] == overpaid, "issue_date"].iloc[0]
            payments.loc[payments["policy_id"] == overpaid, "amount"] = f"{premium * 2:.2f}"
            payments.loc[len(payments)] = {
                "payment_id": "Y800001",
                "policy_id": refunded,
                "payment_date": issue,
                "amount": "100.00",
                "status": "SUCCESS",
                "purpose": "REFUND",
                "loaded_at": issue,
            }
            payments.loc[len(payments)] = {
                "payment_id": "Y800002",
                "policy_id": restored,
                "payment_date": issue,
                "amount": "50.00",
                "status": "SUCCESS",
                "purpose": "PREMIUM",
                "loaded_at": issue,
            }
            payments.loc[len(payments)] = {
                "payment_id": "Y800003",
                "policy_id": restored,
                "payment_date": issue,
                "amount": "50.00",
                "status": "SUCCESS",
                "purpose": "REFUND",
                "loaded_at": issue,
            }
            payments.to_csv(folder / "payments.csv", index=False)
            report = assess_folder(folder)
            failed = set(_rule(report, "K-payments-premium")["failed_keys"])
            self.assertIn(overpaid, failed)
            self.assertIn(refunded, failed)
            self.assertNotIn(restored, failed)

    def test_blank_successful_amount_breaks_reconciliation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            write_dataset(folder)
            policies = _read(folder, "policies")
            payments = _read(folder, "payments")
            covered = "P000190"
            premium = float(policies.loc[policies["policy_id"] == covered, "premium"].iloc[0])
            issue = policies.loc[policies["policy_id"] == covered, "issue_date"].iloc[0]
            paid = payments.loc[
                (payments["policy_id"] == covered) & (payments["status"] == "SUCCESS"),
                "amount",
            ].astype(float).sum()
            self.assertAlmostEqual(paid, premium, places=2)
            payments.loc[len(payments)] = {
                "payment_id": "Y800010",
                "policy_id": covered,
                "payment_date": issue,
                "amount": "",
                "status": "SUCCESS",
                "purpose": "PREMIUM",
                "loaded_at": issue,
            }
            payments.to_csv(folder / "payments.csv", index=False)
            report = assess_folder(folder)
            self.assertIn(covered, _rule(report, "K-payments-premium")["failed_keys"])

    def test_header_only_marts_are_not_a_perfect_score(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            for name, columns in REQUIRED_COLUMNS.items():
                (folder / f"{name}.csv").write_text(",".join(columns) + "\n", encoding="utf-8")
            report = assess_folder(folder)
            text = render_text(report)
            self.assertFalse(report["data_sufficient"])
            self.assertIsNone(report["dqi"])
            self.assertFalse(report["release_allowed"])
            self.assertEqual(report["grade"], "недостаточно данных")
            self.assertEqual(report["blocking_rules"], [])
            self.assertIn("не рассчитан", text)
            self.assertNotIn("100,00 %", text)

    def test_missing_required_column_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            write_dataset(folder)
            policies = _read(folder, "policies")
            policies.drop(columns=["object_id"]).to_csv(folder / "policies.csv", index=False)
            with self.assertRaises(ValueError) as caught:
                assess_folder(folder)
            self.assertIn("object_id", str(caught.exception))
            self.assertIn("policies.csv", str(caught.exception))


def _rule(report: dict, rule_id: str) -> dict:
    return next(item for item in report["rules"] if item["rule_id"] == rule_id)


def _read(folder: Path, name: str) -> pd.DataFrame:
    return pd.read_csv(folder / f"{name}.csv", dtype=str, keep_default_na=False, encoding="utf-8")


def _set_cell(folder: Path, table: str, key: str, key_value: str, column: str, value: str) -> None:
    frame = _read(folder, table)
    frame.loc[frame[key] == key_value, column] = value
    frame.to_csv(folder / f"{table}.csv", index=False)
