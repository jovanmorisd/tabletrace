from bench.rerun import Stored, confirm, recheck
from tabletrace.extract.numbers import read_number
from tabletrace.ingest.results import Leaf


def leaf(pointer: str, value: float) -> Leaf:
    return Leaf(value, "r.json", pointer, (), ())


def test_links_are_confirmed_by_their_neighbours_and_noticed_after_a_rerun() -> None:
    texts = ["81.9", "93.1", "70.0", "12.0", "55.5"]
    printed = {("t", 1, c, ""): n for c, x in enumerate(texts) if (n := read_number(x))}
    leaves = [leaf("/a", 0.8192), leaf("/b", 0.9313), leaf("/c", 0.7004), leaf("/d", 0.2101)]
    proposed = {("t", 1, c, ""): f"r.json#/{key}" for c, key in enumerate("abcdx")}

    stored, wrong, refused = confirm(printed, leaves, proposed)
    assert stored["t", 1, 0, ""] == Stored("r.json", "/a", 100.0)
    assert wrong == [("t", 1, 3, "")]  # 12.0 where 21.0 is stored, beside three that agree
    assert refused == [("t", 1, 4, "")]  # there is no /x

    del stored["t", 1, 3, ""]
    assert recheck(printed, leaves, stored) == set()
    rerun = [leaf("/a", 0.8194), leaf("/b", 0.9213), leaf("/c", 0.7004)]
    assert recheck(printed, rerun, stored) == {("t", 1, 1)}  # 81.94 still prints as 81.9


def test_a_lone_mismatch_is_no_accusation() -> None:
    number = read_number("12.0")
    assert number
    printed = {("t", 1, 0, ""): number}
    stored, wrong, refused = confirm(printed, [leaf("/d", 0.2101)], {("t", 1, 0, ""): "r.json#/d"})
    assert (stored, wrong, refused) == ({}, [], [("t", 1, 0, "")])


def test_a_zero_does_not_pass_as_a_number_in_a_tiny_unit() -> None:
    printed = {("t", r, 7, ""): n for r, x in enumerate(["1731", "0", "1788"]) if (n := read_number(x))}
    leaves = [leaf("/a", 1731.2), leaf("/b", 1861.4), leaf("/c", 1788.0)]
    proposed = {("t", r, 7, ""): f"r.json#/{key}" for r, key in enumerate("abc")}
    stored, wrong, _ = confirm(printed, leaves, proposed)
    assert wrong == [("t", 1, 7, "")]
    assert stored["t", 1, 7, ""].scale == 1.0
