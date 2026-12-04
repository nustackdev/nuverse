"""Who draws on a tab: the ``web`` class on what nuverse's specs make.

The web device's ``.web`` rule wraps a cell in its tab's session only when
the cell's classes say ``web``, and nothing derives it: a spec gives it to
the cells it makes that draw. Checked two ways:

- every CellSpec in nuverse, nudemos and nulog, whether a plane spec nests
  it, the ``/`` menu offers it or a cell builds it at run time: ``web``
  exactly when its source draws (``"ui"`` among its fabrics);
- what the install trees make, every registered plane spec seeded into a
  store: each cell that draws is ``web``, and the web's real rule wraps it
  for a tab and leaves it bare headless; each headless cell (jobs, agents,
  the supervisor, reactions, indexer, pruner, the headless demos) is left
  as loaded, from a tab too.
"""

from __future__ import annotations

import importlib
import pkgutil
import warnings
from collections.abc import Mapping

import pytest
from _support.made import MADE

import nu
import nuspace
from nudemos import headless
from nuspace.kernel import Rules, rule_list
from nuspace.ops.interactions import Fabrics
from nuspace.places import Cell
from nuspace.shapes import ROOT, Space
from nuspace.shapes.node import CELL
from nuspace.specs import CellSpec, PlaneSpec, autoseed, install
from nuspace.specs.registry import _installed
from nuspace.web import rules as web_rules
from nuverse.planes import agent, jobs


#: Seeds ``/.init`` and the supervisor in each store: install trees boot through them.
SYSTEM = True

WEB = "web"

#: The web device's own rules, as the kernel gets them, at an address nobody asks.
RULES = Rules(rule_list([web_rules.rules(lambda: "127.0.0.1:9")]))

#: A run asked from a tab, and one with no tab.
TAB = {"web": {"sid": "s1", "pane": "a"}}
BARE: dict = {}

REGISTRY = _installed().registry


def _modules() -> list[object]:
    """Every module of the three packages, imported."""
    found = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for top in ("nuverse", "nudemos", "nulog"):
            pkg = importlib.import_module(top)
            found.append(pkg)
            for info in pkgutil.walk_packages(pkg.__path__, f"{top}."):
                found.append(importlib.import_module(info.name))
    return found


def _specs_in(value: object, into: dict[int, tuple[str, CellSpec]], where: str) -> None:
    """The CellSpecs ``value`` holds: itself, a plane spec's tree, a tuple, list or dict of them."""
    if isinstance(value, CellSpec):
        into.setdefault(id(value), (where, value))
    elif isinstance(value, PlaneSpec):
        for cs in value.cells:
            _specs_in(cs, into, f"{where}/{cs.name}")
        for child in value.planes:
            _specs_in(child, into, f"{where}/{child.label}")
    elif isinstance(value, (tuple, list)):
        for item in value:
            _specs_in(item, into, where)
    elif isinstance(value, Mapping):
        for key, item in value.items():
            _specs_in(item, into, f"{where}[{key}]")


def _every_cell_spec() -> list[tuple[str, CellSpec]]:
    """Every CellSpec the packages hold at module level, the registry's included."""
    found: dict[int, tuple[str, CellSpec]] = {}
    for name, spec in (*REGISTRY.planes.items(), *REGISTRY.cells.items()):
        _specs_in(spec, found, name)
    for module in _modules():
        for attr, value in vars(module).items():
            _specs_in(value, found, f"{module.__name__}.{attr}")
    return sorted(found.values(), key=lambda pair: pair[0])


def test_a_cell_spec_is_web_exactly_when_its_source_draws():
    specs = _every_cell_spec()
    wrong = []
    for where, cs in specs:
        draws = "ui" in nu.run(Fabrics(cs.source, "p0", "c0"))[0]
        if draws != (WEB in cs.classes):
            wrong.append((where, draws, cs.classes))
    assert wrong == []
    # Both kinds are there: the check is not vacuous.
    headless = [cs for _, cs in specs if WEB not in cs.classes]
    assert {id(cs) for cs in headless} >= {id(agent.PLANE.cells[0]), id(jobs.JOB.cells[0])}
    assert len(specs) - len(headless) > 100


async def _cells(store) -> dict[str, dict]:
    """Every cell node in the store, by id."""
    rows = await store.read(Space.nodes.extract())
    return {nid: row for nid, row in rows.items() if row.get("kind") == CELL}


def _wrapped(cid: str, classes: list[str], env: dict) -> bool:
    """Whether the web's rule wraps the cell's program for a run with ``env``."""
    program = nu.Noop()
    return RULES.apply(program, Cell((ROOT, cid)), env, classes) is not program


def _check(cells: dict[str, dict]) -> tuple[int, int]:
    """Each drawing cell ``web`` and wrapped for a tab only; each other one bare. Counts both."""
    drawn = bare = 0
    for cid, row in cells.items():
        classes = list(row.get("classes") or [])
        if "ui" in (row.get("fabrics") or []):
            assert WEB in classes, (cid, row.get("prog", "")[:80])
            assert _wrapped(cid, classes, TAB)
            assert not _wrapped(cid, classes, BARE)
            drawn += 1
        else:
            assert WEB not in classes, (cid, row.get("prog", "")[:80])
            assert not _wrapped(cid, classes, TAB)
            bare += 1
    return drawn, bare


#: The plane specs ``+`` offers: each a web plane.
OFFERED = [name for name, spec in REGISTRY.planes.items() if not spec.autoseed]


@pytest.mark.parametrize("name", OFFERED)
async def test_a_web_plane_spec_makes_cells_the_web_rule_wraps(store, name):
    await store.run(install(REGISTRY.planes[name]))
    drawn, _ = _check(await _cells(store))
    if name != "nuverse.empty":
        assert drawn > 0


def test_the_empty_plane_has_no_cell_to_tag():
    assert REGISTRY.planes["nuverse.empty"].cells == ()


async def test_the_system_planes_draw_where_they_show_and_stay_headless_elsewhere(store):
    await store.run(autoseed())
    cells = await _cells(store)
    drawn, bare = _check(cells)
    # Home, search and settings draw; supervisor, reactions, indexer, pruner and /.init do not.
    assert drawn >= 5 and bare > 0


async def test_headless_planes_stay_headless(store):
    await store.run(
        headless.make("j", parent=ROOT, name="job", spec="demo_job", cells=[("run", "x = 1")])
    )
    await store.made(nuspace.plane.add(ROOT, spec=jobs.JOB, name="a-job", into=MADE))
    await store.made(nuspace.plane.add(ROOT, spec=agent.PLANE, name="an-agent", into=MADE))
    drawn, bare = _check(await _cells(store))
    assert drawn == 0 and bare >= 3
