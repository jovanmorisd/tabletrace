"""Tables come out of LaTeX as grids that remember where every cell sits in the source."""

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from researchos.ingest.latex import read_paper, read_tables
from researchos.ingest.tex import plain_text
from researchos.model import Cell

SIMPLE = r"""
\begin{table}
\caption{Accuracy (\%) on two \emph{datasets}.}
\label{tab:main}
\begin{tabular}{lcc}
\toprule
Method & CIFAR-10 & CIFAR-100 \\
\midrule
Baseline~\citep{he2016} & 93.1 & 81.9 \\
\textbf{Ours} & \textbf{94.8} & 84.3 $\pm$ 0.2 \\
\bottomrule
\end{tabular}
\end{table}
"""


def table(body: str, spec: str = "lcc", preamble: str = "") -> str:
    return f"{preamble}\n\\begin{{table}}\\begin{{tabular}}{{{spec}}}\n{body}\n\\end{{tabular}}\\end{{table}}"


def test_reads_labels_values_and_headers() -> None:
    [found] = read_tables(SIMPLE)
    assert found.name == "tab:main"
    assert found.caption == "Accuracy (%) on two datasets."
    assert (found.header_rows, found.header_cols) == (1, 1)
    assert found.col_label(1) == ("CIFAR-10",)
    assert found.row_label(1) == ("Baseline",)
    assert found.row_label(2) == ("Ours",)
    assert [c.numbers[0].value for c in found.body()] == [93.1, 81.9, 94.8, 84.3]
    last = found.cell(2, 2)
    assert last and last.numbers[0].spread and last.numbers[0].spread.value == 0.2


def test_every_cell_points_back_to_its_source() -> None:
    [found] = read_tables(SIMPLE)
    cell = found.cell(2, 1)
    assert cell and cell.bold
    assert SIMPLE[cell.span.start : cell.span.end] == r"\textbf{94.8}"


def test_two_level_headers_and_row_groups() -> None:
    source = table(
        r"""\toprule
        & & \multicolumn{2}{c}{CIFAR-10} & \multicolumn{2}{c}{SVHN} \\
        \cmidrule(lr){3-4} \cmidrule(lr){5-6}
        Backbone & Method & Acc & F1 & Acc & F1 \\
        \midrule
        \multirow{2}{*}{ResNet} & Base & 1.1 & 1.2 & 1.3 & 1.4 \\
         & Ours & 2.1 & 2.2 & 2.3 & 2.4 \\
        \multirow{2}{*}{ViT} & Base & 3.1 & 3.2 & 3.3 & 3.4 \\
         & Ours & 4.1 & 4.2 & 4.3 & 4.4 \\ \bottomrule""",
        spec="llcccc",
    )
    [found] = read_tables(source)
    assert (found.header_rows, found.header_cols) == (2, 2)
    assert found.col_label(3) == ("CIFAR-10", "F1")
    assert found.col_label(4) == ("SVHN", "Acc")
    assert found.row_label(3) == ("ResNet", "Ours")
    assert found.row_label(4) == ("ViT", "Base")


def test_full_width_rows_are_section_headings() -> None:
    source = table(
        r"""Method & A & B \\ \hline
        \multicolumn{3}{l}{\textit{Supervised}} \\
        Base & 1.1 & 1.2 \\
        \multicolumn{3}{l}{\textit{Self-supervised}} \\
        Base & 2.1 & 2.2 \\ \hline"""
    )
    [found] = read_tables(source)
    labels = [found.row_label(c.row) for c in found.body() if c.col == 1]
    assert labels == [("Supervised", "Base"), ("Self-supervised", "Base")]


def test_rows_of_dashes_and_failures_are_data_not_headers() -> None:
    source = table(
        r"""After & & A & B & C & D \\ \midrule
        T1 & Base & 22.08 & 4.96 & -- & -- \\
        T1 & Ours & 23.02 & -- & -- & -- \\
        T2 & Base & 24.18 & 82.06 & 66.10 & OOM \\""",
        spec="llcccc",
    )
    [found] = read_tables(source)
    assert (found.header_rows, found.header_cols) == (1, 2)


def test_a_header_of_plain_counts_stays_a_header() -> None:
    source = table(r"Labels & 100 & 500 \\ \midrule Base & 71.2 & 80.3 \\ Ours & 75.0 & 82.9 \\")
    [found] = read_tables(source)
    assert found.header_rows == 1
    assert found.col_label(2) == ("500",)


def test_commented_rows_are_ignored_and_escaped_percent_is_kept() -> None:
    source = table(
        "Method & A (\\%) & B \\\\ \\hline\n% Old & 9.9 & 9.9 \\\\\nBase & 1.1 & 1.2 % was 1.3\n\\\\ \\hline"
    )
    [found] = read_tables(source)
    assert found.col_label(1) == ("A (%)",)
    assert [c.numbers[0].value for c in found.body()] == [1.1, 1.2]


def test_line_breaks_inside_a_cell_do_not_end_the_row() -> None:
    source = table(
        r"""\makecell[l]{Method \\ name} & \shortstack{Top-1 \\ acc} &
        \begin{tabular}{@{}c@{}}Top-5 \\ acc\end{tabular} \\ \hline
        Base & 1.1 & 1.2 \\"""
    )
    [found] = read_tables(source)
    assert (found.height, found.width) == (2, 3)
    assert found.col_label(1) == ("Top-1 acc",)
    assert found.col_label(2) == ("Top-5 acc",)


def test_expands_the_papers_own_macros() -> None:
    preamble = r"""\newcommand{\ours}{\textsc{FooNet}\xspace} \def\ds{SVHN}
    \newcommand{\res}[2]{#1{\scriptsize $\pm$ #2}} \newcommand{\best}[1]{\textbf{\textcolor{blue}{#1}}}"""
    source = table(
        r"Method & \ds & Other \\ \hline \ours & \res{84.3}{0.2} & \best{91.0} \\", preamble=preamble
    )
    [found] = read_tables(source)
    assert found.row_label(1) == ("FooNet",)
    assert found.col_label(1) == ("SVHN",)
    first, second = found.body()
    assert first.numbers[0].value == 84.3
    assert first.numbers[0].spread
    assert first.numbers[0].spread.value == 0.2
    assert second.bold
    assert second.numbers[0].value == 91.0


@pytest.mark.parametrize(
    ("latex", "expected"),
    [
        (r"\cellcolor{green!20}84.3", 84.3),
        (r"\cellcolor[HTML]{E0FFE0} 84.3", 84.3),
        (r"{\color{red}84.3}", 84.3),
        (r"\textcolor[rgb]{0,0.5,0}{84.3}", 84.3),
        (r"\underline{84.3}$^{\dagger}$", 84.3),
        (r"\phantom{0}4.3", 4.3),
        (r"$\mathbf{84.3}_{\pm 0.2}$", 84.3),
        (r"\num{84.3}", 84.3),
        (r"\SI{84.3}{\percent}", 84.3),
        (r"84.3\%", 84.3),
        (r"\textbf{84.3} {\tiny(+1.2)}", 84.3),
        (r"$-$1.2", -1.2),
        (r"1{,}234", 1234.0),
        (r"84.3\rlap{$^*$}", 84.3),
    ],
)
def test_reads_values_through_formatting(latex: str, expected: float) -> None:
    [found] = read_tables(table(rf"Method & A & B \\ \hline Base & {latex} & 1.0 \\"))
    cell = found.cell(1, 1)
    assert cell
    assert cell.numbers[0].value == expected


@pytest.mark.parametrize(
    "begin_end",
    [
        (r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lcc}", r"\end{tabular*}"),
        (r"\begin{tabularx}{\textwidth}{l*{2}{>{\centering\arraybackslash}X}}", r"\end{tabularx}"),
        (r"\begin{longtable}[c]{lcc}", r"\end{longtable}"),
        (r"\begin{tabular}[t]{l S[table-format=2.1] c}", r"\end{tabular}"),
    ],
)
def test_supports_the_common_table_environments(begin_end: tuple[str, str]) -> None:
    begin, end = begin_end
    [found] = read_tables(f"{begin} Method & A & B \\\\ \\hline Base & 1.1 & 1.2 \\\\ {end}")
    assert [c.numbers[0].value for c in found.body()] == [1.1, 1.2]


def test_follows_input_files_and_reports_the_right_file(tmp_path: Path) -> None:
    (tmp_path / "tables").mkdir()
    (tmp_path / "main.tex").write_text(
        r"\begin{document}\begin{table}\caption{C}\label{tab:x}\input{tables/x}\end{table}\end{document}",
        "utf-8",
    )
    inner = "\\begin{tabular}{lc}\nM & A \\\\ \\hline\nBase & 1.1 \\\\\n\\end{tabular}"
    (tmp_path / "tables" / "x.tex").write_text(inner, "utf-8")
    [found] = read_paper(tmp_path / "main.tex")
    assert (found.name, found.caption) == ("tab:x", "C")
    cell = found.cell(1, 1)
    assert cell
    assert cell.span.file == "tables/x.tex"
    assert inner[cell.span.start : cell.span.end] == "1.1"


def test_never_reads_files_outside_the_paper_folder(tmp_path: Path) -> None:
    paper = tmp_path / "paper"
    paper.mkdir()
    (tmp_path / "secret.tex").write_text(table(r"M & A & B \\ \hline Secret & 1.1 & 1.2 \\"), "utf-8")
    outside = (tmp_path / "secret.tex").as_posix()
    (paper / "main.tex").write_text(
        rf"\input{{../secret}} \input{{{outside}}} \include{{../secret.tex}}", "utf-8"
    )
    assert read_paper(paper / "main.tex") == []


@pytest.mark.parametrize(
    "broken",
    [
        r"\begin{tabular}{lc} a & 1.0 \\",  # never closed
        r"\begin{tabular}{lc a & 1.0 \\ \end{tabular}",  # column list never closed
        r"\begin{tabular}{lc} a & {1.0 \\ \end{tabular}",  # brace never closed
        r"\begin{tabular}{lc}\end{tabular}",
        r"\newcommand{\a}{\a\a}\begin{tabular}{lc} \a & 1.0 \\ \end{tabular}",  # macro that never ends
        r"\begin{tabular}{lc} \multicolumn{999999999}{c}{x} & 1 \\ \end{tabular}",
        r"\multicolumn{999999999}{c}{x}",
    ],
)
def test_broken_or_hostile_input_is_survived(broken: str) -> None:
    for found in read_tables(broken):
        assert found.width < 1000


def test_an_input_loop_ends(tmp_path: Path) -> None:
    (tmp_path / "main.tex").write_text(r"\input{main} \input{b}", "utf-8")
    (tmp_path / "b.tex").write_text(r"\input{main} \input{b}", "utf-8")
    assert read_paper(tmp_path / "main.tex") == []


@given(
    st.lists(st.lists(st.integers(0, 99999), min_size=3, max_size=3), min_size=1, max_size=8),
    st.integers(0, 3),
)
def test_any_grid_of_numbers_survives_the_round_trip(rows: list[list[int]], decimals: int) -> None:
    printed = [[f"{v / 10**decimals:.{decimals}f}" for v in row] for row in rows]
    body = " \\\\\n".join(f"row {i} & " + " & ".join(row) for i, row in enumerate(printed))
    [found] = read_tables(table(rf"Name & a & b & c \\ \midrule {body} \\", spec="lccc"))
    read = [[found.cell(r, c) for c in range(1, 4)] for r in range(1, len(rows) + 1)]
    assert [[c.text if c else None for c in row] for row in read] == printed


@pytest.mark.parametrize(
    ("latex", "expected"),
    [
        (r"\texttt{docket\_norm}", "docket_norm"),
        (r"\textsf{CoT}", "CoT"),
        (r"\mbox{Top-1}", "Top-1"),
        (r"\verb|bge_bare|", "bge_bare"),
        (r"\checkmark", "✓"),
        (r"\cmark", "✓"),
        (r"\ding{55}", "✗"),
        (r"\hspace{2mm}Ours", "Ours"),
        (r"{\color{red}84.3}", "84.3"),
        (r"\cellcolor[HTML]{FFCCC9}84.3", "84.3"),
        (r"$1.2\times10^{-3}$", "1.2×10^-3"),
    ],
)
def test_formatting_never_hides_a_label_or_a_value(latex: str, expected: str) -> None:
    assert plain_text(latex) == expected


def test_stacked_panels_with_their_own_headers_become_separate_tables() -> None:
    source = r"""\begin{table}\caption{Attacks.}\label{tab:adv}\begin{tabular}{lrrr} \toprule
        \multicolumn{4}{l}{(a) Sybil} \\
        Identities & $k=2$ & $k=3$ & $k=4$ \\ \midrule
        1 & 0 & 5 & 7 \\
        2 & 30 & 9 & 8 \\ \midrule
        \multicolumn{4}{l}{(b) Echo} \\
        Scheme & False & Rate & Gas \\ \midrule
        Plain & 120 & 100 & 22 \\
        Reveal & 0 & 3 & 44 \\ \bottomrule \end{tabular}\end{table}"""
    first, second = read_tables(source)
    assert [first.name, second.name] == ["tab:adv#1", "tab:adv#2"]
    assert first.col_label(2) == ("(a) Sybil", "k=3")
    assert second.col_label(2) == ("(b) Echo", "Rate")
    assert [c.text for c in second.body()] == ["120", "100", "22", "0", "3", "44"]
    assert source[slice(*_range(second.cell(3, 3)))] == "44"


def _range(cell: Cell | None) -> tuple[int, int]:
    assert cell is not None
    return cell.span.start, cell.span.end


def test_a_header_repeated_between_two_lines_starts_a_new_table() -> None:
    source = table(
        r"""Model & Top-1 & Top-5 \\ \midrule A & 71.2 & 90.1 \\ B & 73.5 & 91.0 \\ \midrule
        Model & mAP & AR \\ \midrule A & 33.1 & 40.2 \\ B & 35.8 & 42.9 \\""",
        spec="lcc",
    )
    first, second = read_tables(source)
    assert first.col_label(1) == ("Top-1",)
    assert second.col_label(1) == ("mAP",)


def test_section_rows_without_their_own_header_stay_in_one_table() -> None:
    source = table(
        r"""Model & Top-1 & Top-5 \\ \midrule
        \multicolumn{3}{c}{\textit{Small}} \\ A & 71.2 & 90.1 \\ \midrule
        \multicolumn{3}{c}{\textit{Large}} \\ A & 75.2 & 92.1 \\ B & -- & -- \\""",
        spec="lcc",
    )
    [found] = read_tables(source)
    assert found.row_label(4) == ("Large", "A")
