"""A printed number stands for a range of true values. These tests pin down that range."""

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from researchos.extract.numbers import PrintedNumber, read_number, read_numbers


@pytest.mark.parametrize(
    ("text", "value", "decimals"),
    [
        ("84.3", 84.3, 1),
        ("84.30", 84.3, 2),
        (".843", 0.843, 3),
        ("-1.2", -1.2, 1),
        ("−1.2", -1.2, 1),  # the Unicode minus that LaTeX text conversion produces
        ("+0.5", 0.5, 1),
        ("1,234.5", 1234.5, 1),
        ("12", 12.0, 0),
        ("93.1%", 93.1, 1),
        ("93.1 %", 93.1, 1),
        ("3.2e-4", 3.2e-4, 5),
        ("3.2×10-4", 3.2e-4, 5),
        ("3.2 × 10^-4", 3.2e-4, 5),
        ("1.5M", 1.5e6, -5),
        ("12.3k", 12300.0, -2),
        ("2.31x", 2.31, 2),
        ("2.31×", 2.31, 2),
    ],
)
def test_reads_value_and_precision(text: str, value: float, decimals: int) -> None:
    number = read_number(text)
    assert number is not None
    assert number.value == pytest.approx(value)
    assert number.decimals == decimals


@pytest.mark.parametrize("text", ["", "-", "—", "n/a", "ResNet-50", "CIFAR-10", "v1.2", "3.1.4", "p", "1/2"])
def test_rejects_text_that_is_not_one_number(text: str) -> None:
    assert read_number(text) is None


@pytest.mark.parametrize(
    ("text", "spread"),
    [
        ("84.3 ± 0.2", 0.2),
        ("84.3±0.2", 0.2),
        ("84.3 (0.2)", 0.2),
        ("84.3 (±0.2)", 0.2),
        ("84.3 +/- 0.2", 0.2),
        ("84.3 0.2", None),  # two bare numbers: too ambiguous to call the second one a spread
    ],
)
def test_reads_a_spread_after_the_value(text: str, spread: float | None) -> None:
    numbers = read_numbers(text)
    assert numbers[0].value == pytest.approx(84.3)
    assert (numbers[0].spread.value if numbers[0].spread else None) == (
        pytest.approx(spread) if spread is not None else None
    )


def test_interval_text_is_a_range_not_a_spread() -> None:
    number = read_numbers("0.62 [0.58, 0.66]")[0]
    assert number.value == pytest.approx(0.62)
    assert number.spread is None
    assert number.interval is not None
    assert (number.interval[0].value, number.interval[1].value) == (0.58, 0.66)


def test_rounding_range_is_half_a_unit_either_side() -> None:
    number = read_number("84.3")
    assert number is not None
    assert number.half_unit == pytest.approx(0.05)
    assert number.accepts(84.25)
    assert number.accepts(84.349)
    assert number.accepts(84.35)  # ties round either way in practice, so both are accepted
    assert not number.accepts(84.36)
    assert not number.accepts(84.24)


def test_accepts_a_fraction_printed_as_a_percentage() -> None:
    number = read_number("84.3")
    assert number is not None
    assert number.accepts(0.843, scale=100)
    assert not number.accepts(0.843)


@given(st.floats(-1e4, 1e4, allow_nan=False), st.integers(0, 4))
def test_every_value_is_accepted_by_its_own_rounding(value: float, decimals: int) -> None:
    number = read_number(f"{value:.{decimals}f}")
    assert number is not None
    assert number.accepts(value)


@given(st.floats(-1e4, 1e4, allow_nan=False), st.integers(0, 4), st.floats(1.02, 50))
def test_values_outside_the_rounding_range_are_rejected(value: float, decimals: int, factor: float) -> None:
    number = PrintedNumber(value=round(value, decimals), decimals=decimals, text="")
    assert not number.accepts(number.value + factor * number.half_unit)
    assert math.isclose(number.half_unit, 0.5 * 10**-decimals)


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("933–1,096", [933, 1096]),
        ("8.76 million", [8.76e6]),
        ("GPT-4", []),
        ("2026-03-20", [2026]),
        ("10.23 / 12.74 / 21.65", [10.23, 12.74, 21.65]),
    ],
)
def test_ranges_and_written_out_units(text: str, values: list[float]) -> None:
    assert [n.value for n in read_numbers(text)] == values
