"""The learning chapters may only point to code that exists."""

import re
from pathlib import Path

import pytest

CHAPTERS = sorted((Path(__file__).parents[1] / "docs").rglob("*.md"))


@pytest.mark.parametrize("chapter", CHAPTERS, ids=lambda path: path.name)
def test_links_lead_to_files_and_names_that_exist(chapter: Path) -> None:
    for label, target in re.findall(r"\[([^\]]+)\]\(([^)#]+)\)", chapter.read_text(encoding="utf-8")):
        if "://" in target:
            continue
        path = chapter.parent / target
        assert path.exists(), f"{target} does not exist"
        if path.suffix == ".py" and (name := label.strip("`")).isidentifier():
            code = path.read_text(encoding="utf-8")
            assert re.search(rf"^(def|class) {name}\b|^{name} = ", code, re.M), f"no {name} in {target}"
