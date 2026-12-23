"""File names and keys often pack several settings into one string."""

import pytest

from researchos.ingest.names import split_names, strip_ids


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("llama2-7b_20251028_134148", "llama2-7b"),
        ("run-20230101_120000-a1b2c3d4", "run"),
        ("eval_2025-10-28T15-34-05", "eval"),
        ("vit_1761660000", "vit"),
        ("resnet50_cifar10", "resnet50_cifar10"),
        ("imagenet_2012", "imagenet_2012"),
        ("20251028_134148", ""),
    ],
)
def test_timestamps_and_hashes_are_not_part_of_a_name(name: str, expected: str) -> None:
    assert strip_ids(name) == expected


def test_names_that_form_a_grid_are_split() -> None:
    parts = split_names(["R0|3s", "R0|30s", "R1|3s", "R1|30s"])
    assert parts[1] == (("0", "R0"), ("1", "30s"))


def test_the_part_that_contains_the_separator_stays_whole() -> None:
    names = [f"{m}_{d}" for m in ("resnet50", "vit_b16") for d in ("cifar10", "svhn", "stl10")]
    assert split_names(names)[3] == (("0", "vit_b16"), ("1", "cifar10"))


def test_names_that_do_not_form_a_grid_stay_whole() -> None:
    names = ["llama2-7b", "mistral-7b", "solar-10.7b", "vicuna-13b"]
    assert split_names(names)[2] == (("0", "solar-10.7b"),)


def test_seeds_are_recognised_even_without_a_grid() -> None:
    assert split_names(["vit_seed1", "vit_seed2"])[1] == (("0", "vit"), ("seed", "2"))
    assert split_names(["fold-3_cnn", "fold-4_cnn"])[0] == (("0", "cnn"), ("fold", "3"))


def test_a_name_that_is_only_a_timestamp_still_gets_a_part() -> None:
    assert split_names(["20251028_134148", "20251029_090000"]) == [(("0", ""),), (("0", ""),)]
