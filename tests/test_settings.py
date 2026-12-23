from researchos.ingest.settings import identify


def test_the_smallest_set_of_settings_is_chosen() -> None:
    rows = [{"gpu": "a100", "model": m, "data": d, "acc": 0.5} for m in ("vit", "cnn") for d in ("x", "y")]
    assert identify(rows)[2] == (("model", "cnn"), ("data", "x"))


def test_repetitions_share_an_answer() -> None:
    rows = [{"model": m, "acc": a} for m, a in (("vit", 0.1), ("vit", 0.2), ("cnn", 0.3))]
    assert identify(rows) == [(("model", "vit"),), (("model", "vit"),), (("model", "cnn"),)]


def test_seeds_are_kept_as_a_setting() -> None:
    rows = [{"model": m, "seed": s} for m in ("vit", "cnn") for s in (0, 1, 2)]
    assert identify(rows)[4] == (("model", "cnn"), ("seed", "1"))


def test_a_rising_number_identifies_a_sweep() -> None:
    rows = [{"lr": x, "loss": y} for x, y in ((0.1, 3.2), (0.2, 1.1), (0.3, 2.7))]
    assert identify(rows)[1] == (("lr", "0.2"),)


def test_nothing_is_invented_when_nothing_identifies() -> None:
    assert identify([{"loss": 3.2}, {"loss": 1.1}, {"loss": 2.7}]) == [(), (), ()]
