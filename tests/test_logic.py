"""Definitions the dashboard must not drift away from."""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from views.constants import DEFAULT_SF_REDIRECT_URI
from views.logic import (
    budget_through,
    business_days_between,
    classify_stage,
    easter_sunday,
    gap_same_period,
    np_figures,
    is_dial,
    is_msi,
    is_pipeline_excluded,
    opportunity_bucket,
    pct_change,
    person_matches,
    scaled_targets,
    sek,
    visits_per_week,
    split_sales,
)


def plain(text: str) -> str:
    return text.replace("\u00a0", " ")


class FormatTests(unittest.TestCase):
    def test_named_and_company_amounts_use_two_decimals(self):
        self.assertEqual(plain(sek(39_526_678.93)), "39,53 mkr")
        self.assertEqual(plain(sek(41_381_088.08)), "41,38 mkr")
        self.assertEqual(plain(sek(41_347_506)), "41,35 mkr")

    def test_missing_is_a_dash_not_zero(self):
        self.assertEqual(sek(None), "–")
        self.assertIsNone(pct_change(10, 0))
        self.assertIsNone(pct_change(10, None))


class SalesSplitTests(unittest.TestCase):
    def test_company_total_is_named_plus_new(self):
        rows = [{"m": [1_000_000, None]}]
        nya = [{"m": [500_000]}]
        parts = split_sales(rows, nya)
        self.assertEqual(parts["named"], 1_000_000)
        self.assertEqual(parts["new"], 500_000)
        self.assertEqual(parts["company"], 1_500_000)


class StageTests(unittest.TestCase):
    def test_buckets(self):
        self.assertEqual(classify_stage("FAS 2")[0], "open")
        self.assertEqual(classify_stage("FAS 4")[0], "won")
        self.assertEqual(opportunity_bucket("Inactive", False, False), "inactive")
        self.assertEqual(opportunity_bucket("Closed Lost", True, False), "lost")
        self.assertEqual(opportunity_bucket("FAS 4", True, True), "won")
        self.assertEqual(opportunity_bucket("FAS 0", False, False), "open")


class ActivityTests(unittest.TestCase):
    def test_strety_calls_are_unified(self):
        start, end = dt.date(2026, 12, 7), dt.date(2026, 12, 8)
        self.assertEqual(business_days_between(start, end), 2)
        targets = scaled_targets(start, end)
        self.assertEqual(targets["calls"], 16)
        self.assertEqual(targets["dials"], 40)
        self.assertEqual(targets["activities"], 80)
        self.assertAlmostEqual(targets["visits"], 2.4)
        self.assertTrue(is_msi("Samtal kund", "Call"))
        self.assertFalse(is_msi("Möte", "Call"))
        self.assertTrue(is_dial("Call"))
        self.assertFalse(is_dial("Task"))

    def test_thomas_keeps_eight_visits_from_config(self):
        weekly = {"Darius Johansson": 6, "Deon Johansson": 6, "Thomas Johansson": 8}
        self.assertEqual(visits_per_week("Thomas", weekly), 8)
        self.assertEqual(visits_per_week("Thomas Johansson", weekly), 8)
        self.assertEqual(visits_per_week("Darius", weekly), 6)
        self.assertEqual(visits_per_week("Joanna", weekly), 6)
        thomas = scaled_targets(dt.date(2026, 12, 7), dt.date(2026, 12, 8), visits_per_week_value=8)
        self.assertAlmostEqual(thomas["visits"], 3.2)

    def test_person_match_uses_first_name(self):
        self.assertTrue(person_matches("Darius Johansson", "Darius"))
        self.assertFalse(person_matches("Thomas Johansson", "Darius"))
        self.assertTrue(person_matches("Joanna Johansson", "Alla"))

    def test_pipeline_exclusion_matches_first_or_full_name(self):
        excluded = [
            "Joanna",
            "Joanna Johansson",
            "Prospect",
            "Prospect Prospect",
            "Bonnie",
            "Bonnie Whiteman",
            "Fokus",
            "Fokus A & B",
            "Nicco",
            "Nicco Johansson",
            "joanna johansson",
        ]
        kept = ["Darius", "Darius Johansson", "Thomas Johansson", "Deon Johansson", ""]
        for name in excluded:
            self.assertTrue(is_pipeline_excluded(name), name)
        for name in kept:
            self.assertFalse(is_pipeline_excluded(name), name)
        deals = [
            {"OwnerName": "Thomas Johansson", "Amount": 100.0},
            {"OwnerName": "Joanna Johansson", "Amount": 40.0},
            {"OwnerName": "Prospect Prospect", "Amount": 10.0},
        ]
        kept_amount = sum(d["Amount"] for d in deals if not is_pipeline_excluded(d["OwnerName"]))
        self.assertEqual(kept_amount, 100.0)


class BudgetTests(unittest.TestCase):
    def test_december_2026_is_prorated_on_business_days(self):
        monthly = {12: {"sales": 2_814_000, "days": 20}}
        # Other months contribute nothing when absent.
        ytd, total = budget_through(monthly, dt.date(2026, 12, 8))
        self.assertEqual(total, 2_814_000)
        self.assertEqual(business_days_between(dt.date(2026, 12, 1), dt.date(2026, 12, 8)), 6)
        self.assertAlmostEqual(ytd, 2_814_000 * 6 / 20)

    def test_easter_2026(self):
        self.assertEqual(easter_sunday(2026), dt.date(2026, 4, 5))


class RedirectTests(unittest.TestCase):
    def test_default_host_is_the_2026_app(self):
        self.assertTrue(DEFAULT_SF_REDIRECT_URI.startswith("https://optinord-kundprognos-2026.streamlit.app/salesforce"))
        self.assertFalse(DEFAULT_SF_REDIRECT_URI.startswith("https://optinord-kundprognos.streamlit.app/"))


class GapTests(unittest.TestCase):
    def test_same_period_can_filter_a_salesperson(self):
        ds = {
            "years": [2025, 2026],
            "today": "2026-12-08",
            "customers": [["1", "A"], ["2", "B"]],
            "cells": [
                [0, 0, 1, 100, 80],
                [1, 0, 1, 50, 40],
                [0, 0, 0, 90, 70],
            ],
        }
        self.assertEqual(gap_same_period(ds, 2026), 120)
        self.assertEqual(gap_same_period(ds, 2026, {"1": "Darius", "2": "Thomas"}, "Darius"), 80)
        self.assertIsNone(gap_same_period(None, 2026))


class NpTests(unittest.TestCase):
    def test_ytd_sums_np_and_recomputes_percent(self):
        doc = {"y2026": {"months": [
            {"np": 10, "revenue": 100},
            {"np": -4, "revenue": 50},
            {"np": None, "revenue": 10},
        ]}}
        self.assertIsNone(np_figures(doc, 2026, 3))
        figures = np_figures(doc, 2026, 2)
        self.assertEqual(figures["ytd_np"], 6)
        self.assertAlmostEqual(figures["ytd_pct"], 4)
        self.assertEqual(figures["month_np"], -4)
        self.assertAlmostEqual(figures["month_pct"], -8)
        self.assertEqual(figures["notes"], [])
        noted = {"y2026": {"months": [{"np": 1, "revenue": 10, "month": "2026-11", "note": "Engångspost"}]}}
        self.assertEqual(np_figures(noted, 2026, 1)["notes"], ["2026-11: Engångspost"])
        self.assertIsNone(np_figures(None, 2026, 1))
        self.assertIsNone(np_figures(doc, 2025, 1))


if __name__ == "__main__":
    unittest.main()
