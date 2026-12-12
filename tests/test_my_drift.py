"""Check PSI against known distributions and zero-mass category changes."""

import math

import pytest

from lab.drift import drift_level, psi


def test_identical_distributions_have_zero_psi_even_with_zero_buckets():
    expected = {"giao_tre": 0.75, "hang_hong": 0.25, "khac": 0}
    assert psi(expected, expected) == 0
    assert psi({}, {}) == 0


def test_known_shift_matches_hand_calculation_and_is_symmetric():
    expected = {"giao_tre": 0.5, "hang_hong": 0.5}
    actual = {"giao_tre": 0.75, "hang_hong": 0.25}
    assert psi(expected, actual) == pytest.approx(0.25 * math.log(3))
    assert psi(expected, actual) == pytest.approx(psi(actual, expected))
    assert drift_level(psi(expected, actual)) == "drift"


def test_new_and_disappearing_categories_are_smoothed_without_losing_keys():
    eps = 1e-4
    expected = {"old-category": 1.0}
    actual = {"new-category": 1.0}
    expected_psi = 2 * (1 - eps) * math.log(1 / eps)
    assert psi(expected, actual, eps=eps) == pytest.approx(expected_psi)
    assert math.isfinite(psi(expected, actual))


@pytest.mark.parametrize("eps", [0, -1, math.inf, math.nan])
def test_invalid_smoothing_cannot_produce_division_or_log_errors(eps):
    with pytest.raises(ValueError):
        psi({"category": 1}, {"category": 1}, eps=eps)


@pytest.mark.parametrize("value, level", [(0, "stable"), (0.1, "watch"), (0.2, "watch"), (0.2001, "drift")])
def test_interpretation_boundaries(value, level):
    assert drift_level(value) == level
