"""``nuverse.plane.layout``: the Layout rows' rules, the reconcile and the swap, in plain python and as hosts."""

from __future__ import annotations

import copy

import pytest

import nu
from nuverse.plane import LayoutReconcile, LayoutSwapped, reconcile, swapped


def cell(c: str) -> dict:
    return {"kind": "cell", "cell": c}


def strip(*columns: list[str], shares: list[float] | None = None) -> dict:
    """A strip of ``columns``, each a list of cells, at ``shares`` (even when left out)."""
    held = shares or [1 / len(columns)] * len(columns)
    return {
        "kind": "strip",
        "columns": [{"cells": list(c), "share": s} for c, s in zip(columns, held, strict=True)],
    }


def shown(rows: list[dict]) -> list:
    """Rows as ``cell`` per cell row and ``[[cells], ...]`` per strip: what the eye sees."""
    return [r["cell"] if r["kind"] == "cell" else [c["cells"] for c in r["columns"]] for r in rows]


def test_the_hosts_run_the_same_rules_in_a_term():
    rows = [strip(["c1"], ["gone"])]
    assert nu.run(LayoutReconcile(rows, ["c1", "c2"]))[0] == [cell("c1"), cell("c2")]
    assert nu.run(LayoutSwapped([cell("t1")], "t1", "c9"))[0] == [cell("c9")]


def test_an_empty_layout_is_every_cell_its_own_row():
    assert reconcile([], ["c1", "c2", "c3"]) == [cell("c1"), cell("c2"), cell("c3")]
    assert reconcile(None, ["c1"]) == [cell("c1")]
    assert reconcile([], []) == []


def test_a_layout_in_step_with_the_cells_reads_back_as_it_is():
    rows = [strip(["c1", "c3"], ["c2"], shares=[0.3, 0.7]), cell("c4")]
    assert reconcile(rows, ["c4", "c3", "c2", "c1"]) == rows


def test_cells_no_longer_on_the_plane_go_by_the_strip_rules():
    rows = [cell("c1"), strip(["c2", "c3"], ["c4"], shares=[0.6, 0.4]), strip(["c5"], ["c6"])]
    # c1 removed: its row goes.
    assert shown(reconcile(rows, ["c2", "c3", "c4", "c5", "c6"])) == [
        [["c2", "c3"], ["c4"]],
        [["c5"], ["c6"]],
    ]
    # c4 out: its column goes, the share left rescales to 1.
    got = reconcile(rows, ["c1", "c2", "c3", "c5", "c6"])
    assert got[1] == strip(["c2", "c3"], shares=[1.0])
    # c2 and c3 out: the strip left with c4 alone is a cell row.
    assert reconcile(rows, ["c1", "c4", "c5", "c6"])[1] == cell("c4")
    # Every cell of a strip out: the strip goes.
    assert shown(reconcile(rows, ["c1", "c5", "c6"])) == ["c1", [["c5"], ["c6"]]]
    # A three column strip losing one: the two left keep their ratio.
    three = [strip(["a"], ["b"], ["c"], shares=[0.2, 0.2, 0.6])]
    shares = [c["share"] for c in reconcile(three, ["a", "c"])[0]["columns"]]
    assert shares == pytest.approx([0.25, 0.75])


def test_a_cell_in_two_places_stays_with_its_first_holder():
    rows = [strip(["c1"], ["c2"]), cell("c1"), strip(["c2", "c3"], ["c4"])]
    assert shown(reconcile(rows, ["c1", "c2", "c3", "c4"])) == [
        [["c1"], ["c2"]],
        [["c3"], ["c4"]],
    ]
    # Twice inside one strip.
    assert reconcile([strip(["c1", "c1"], ["c2"])], ["c1", "c2"]) == [strip(["c1"], ["c2"])]


def test_new_cells_go_last_in_cells_order():
    rows = [strip(["c1"], ["c2"])]
    assert shown(reconcile(rows, ["c3", "c1", "c4", "c2"])) == [[["c1"], ["c2"]], "c3", "c4"]


def test_a_row_off_the_shape_is_dropped_and_its_cells_go_last():
    rows = [{"kind": "x"}, cell("c2"), {"kind": "cell", "cell": "c1", "id": "x"}]
    assert reconcile(rows, ["c1", "c2"]) == [cell("c2"), cell("c1")]


def test_reconcile_is_pure():
    """New values only, inputs untouched, the same input the same output."""
    rows = [strip(["a", "gone"], ["b"], shares=[0.5, 0.5]), cell("a"), strip(["c"])]
    cells = ["c", "b", "a", "d"]
    frozen = copy.deepcopy(rows), list(cells)
    first = reconcile(rows, cells)
    for _ in range(3):
        assert reconcile(rows, cells) == first
    assert (rows, cells) == frozen
    # Nothing in the answer is a piece of the input: changing it changes nothing given.
    kept = reconcile([strip(["a"], ["b"])], ["a", "b"])
    given = [strip(["a"], ["b"])]
    out = reconcile(given, ["a", "b"])
    out[0]["columns"][0]["cells"].append("z")
    assert given == kept


def test_an_adds_token_is_swapped_for_the_id_it_made_wherever_it_sits():
    rows = [cell("c1"), strip(["c2", "t1"], ["c3"])]
    assert swapped(rows, "t1", "c9") == [cell("c1"), strip(["c2", "c9"], ["c3"])]
    assert rows == [cell("c1"), strip(["c2", "t1"], ["c3"])]
    assert swapped("nope", "t1", "c9") == "nope"
