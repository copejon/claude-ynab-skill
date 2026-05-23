from datetime import date
import pytest
from ynab_api.matcher import date_score, amount_score, payee_score, match_score, find_match


class TestDateScore:
    def test_same_day(self):
        assert date_score(date(2026, 4, 1), date(2026, 4, 1)) == 1.0

    def test_two_days_apart(self):
        assert date_score(date(2026, 4, 1), date(2026, 4, 3)) == pytest.approx(0.6)

    def test_at_window_boundary_scores_zero(self):
        # 5-day window: exactly 5 days out scores 0
        assert date_score(date(2026, 4, 1), date(2026, 4, 6)) == 0.0

    def test_beyond_window_scores_zero(self):
        assert date_score(date(2026, 4, 1), date(2026, 4, 15)) == 0.0

    def test_symmetric(self):
        d1, d2 = date(2026, 4, 5), date(2026, 4, 2)
        assert date_score(d1, d2) == date_score(d2, d1)


class TestAmountScore:
    def test_exact_match(self):
        assert amount_score(-50000, -50000) == 1.0

    def test_within_tolerance_partial_score(self):
        # 7.4% difference on a 15% tolerance → score ≈ 0.51
        score = amount_score(-100000, -108000)
        assert 0 < score < 1.0

    def test_at_tolerance_boundary_scores_zero(self):
        # Exactly 15% difference → 0
        assert amount_score(-100000, -85000) == 0.0

    def test_beyond_tolerance_scores_zero(self):
        assert amount_score(-15000, -21000) == 0.0

    def test_opposite_signs_scores_zero(self):
        # A charge vs a refund must not match
        assert amount_score(-50000, 50000) == 0.0

    def test_both_zero(self):
        assert amount_score(0, 0) == 1.0

    def test_one_zero(self):
        assert amount_score(0, -50000) == 0.0


class TestPayeeScore:
    def test_identical(self):
        assert payee_score("Netflix", "Netflix") == 1.0

    def test_case_insensitive(self):
        assert payee_score("NETFLIX", "netflix") == 1.0

    def test_partial_match_scores_high(self):
        # Bank may import "Amazon Prime" while user entered "Amazon"
        # SequenceMatcher gives 2*6/18 = 0.667 for exact substring
        assert payee_score("Amazon", "Amazon Prime") > 0.6

    def test_empty_string_scores_zero(self):
        assert payee_score("", "Netflix") == 0.0

    def test_unrelated_names_score_low(self):
        assert payee_score("Netflix", "County Water District") < 0.4


class TestMatchScore:
    def _txn(self, payee, amount, d):
        return {"payee_name": payee, "amount": amount, "date": d}

    def test_perfect_match_scores_high(self):
        t = self._txn("Netflix", -15000, date(2026, 4, 10))
        assert match_score(t, t) >= 0.9

    def test_poor_payee_vetoes_match(self):
        # Unrelated payee should produce 0 regardless of amount/date
        t1 = self._txn("Netflix", -15000, date(2026, 4, 10))
        t2 = self._txn("County Water District", -15000, date(2026, 4, 10))
        assert match_score(t1, t2) == 0.0

    def test_zero_amount_score_vetoes_match(self):
        # Amount too far off — should not score as a match just on payee + date
        t1 = self._txn("Netflix", -15000, date(2026, 4, 10))
        t2 = self._txn("Netflix", 15000, date(2026, 4, 10))  # opposite sign
        assert match_score(t1, t2) == 0.0


class TestFindMatch:
    def _txn(self, payee, amount, d):
        return {"payee_name": payee, "amount": amount, "date": d}

    def test_returns_exact_match(self):
        uncleared = self._txn("Netflix", -15000, date(2026, 4, 10))
        imported = self._txn("Netflix", -15000, date(2026, 4, 10))
        assert find_match(uncleared, [imported]) == imported

    def test_matches_despite_date_drift(self):
        uncleared = self._txn("Netflix", -15000, date(2026, 4, 10))
        imported = self._txn("Netflix", -15000, date(2026, 4, 13))  # 3 days off
        assert find_match(uncleared, [imported]) == imported

    def test_matches_despite_amount_variation(self):
        # Variable bill: 8% higher than expected
        uncleared = self._txn("Electric Co", -100000, date(2026, 4, 10))
        imported = self._txn("Electric Co", -108000, date(2026, 4, 11))
        assert find_match(uncleared, [imported]) == imported

    def test_no_match_when_payee_unrelated(self):
        uncleared = self._txn("Netflix", -15000, date(2026, 4, 10))
        candidate = self._txn("County Water District", -15000, date(2026, 4, 11))
        assert find_match(uncleared, [candidate]) is None

    def test_no_match_when_amount_too_different(self):
        # 40% off — well beyond tolerance, even with matching payee and date
        uncleared = self._txn("Netflix", -15000, date(2026, 4, 10))
        candidate = self._txn("Netflix", -21000, date(2026, 4, 10))
        assert find_match(uncleared, [candidate]) is None

    def test_picks_closer_date_among_candidates(self):
        uncleared = self._txn("Netflix", -15000, date(2026, 4, 10))
        close = self._txn("Netflix", -15000, date(2026, 4, 11))   # 1 day off
        distant = self._txn("Netflix", -15000, date(2026, 4, 13)) # 3 days off
        assert find_match(uncleared, [distant, close]) == close

    def test_no_match_when_candidates_empty(self):
        uncleared = self._txn("Netflix", -15000, date(2026, 4, 10))
        assert find_match(uncleared, []) is None
