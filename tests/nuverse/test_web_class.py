"""Who draws on a tab: the ``web`` class on what nuverse's specs make.

The web device's ``.web`` selector wraps a cell in its tab's session only when
the cell's classes say ``web``, and nothing derives it: a spec gives it to
the cells it makes that draw. Checked two ways:

- every cell an install builds in nuverse, nudemos and nulog, whether a
  plane install lays it, a CellSpec's install makes it from the ``/`` menu
  or a cell builds a spec at run time: ``web`` exactly when its source
  draws (``"ui"`` among its fabrics);
- what the install trees make, every registered plane spec seeded into a
  store: each cell that draws is ``web``, and the web's real selector wraps it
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

import nu
import nu.meta
from nudemos import bases, headless
from nuspace import Cell
from nuspace.selector import Selectors, ordered
from nuspace.shapes import ROOT, Space
from nuspace.shapes.node import CELL
from nuspace.specs import CellSpec, PlaneSpec, autoseed
from nuspace.specs.registry import _installed
from nuspace.utils.fabrics import GetFabricsList
from nuspace.web.tab import selectors as web_selectors
from nuverse import installs
from nuverse.planes import agent, jobs


#: Seeds ``/.init`` and the supervisor in each store: install trees boot through them.
SYSTEM = True

WEB = "web"

#: The web device's own selectors, as the kernel gets them, at an address nobody asks.
SELECTORS = Selectors(ordered([web_selectors.selectors(lambda: "127.0.0.1:9")]))

#: A run asked from a tab, and one with no tab.
TAB = {"web": {"sid": "s1", "slot": "a", "plane": "a"}}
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


def _cells_in(value: object, into: dict[tuple, tuple[str, str, tuple]], where: str) -> None:
    """The cells ``value``'s installs make, as ``(source, classes)``: a spec, an install, a tuple, list or dict of them."""
    if isinstance(value, (CellSpec, PlaneSpec)):
        _cells_in(value.install, into, where)
    elif isinstance(value, installs.CellInstall):
        into.setdefault((value.source, value.classes), (where, value.source, value.classes))
    elif isinstance(value, installs.PlaneInstall):
        for c in value.cells:
            into.setdefault((c.source, c.classes), (f"{where}/{c.name}", c.source, c.classes))
        for child in value.planes:
            _cells_in(child, into, f"{where}/{child.label}")
    elif isinstance(value, bases.Once):
        _cells_in(value.inner, into, where)
    elif isinstance(value, (tuple, list)):
        for item in value:
            _cells_in(item, into, where)
    elif isinstance(value, Mapping):
        for key, item in value.items():
            _cells_in(item, into, f"{where}[{key}]")


def _every_cell() -> list[tuple[str, str, tuple]]:
    """Every cell the packages' installs make, held at module level, the registry's included."""
    found: dict[tuple, tuple[str, str, tuple]] = {}
    for name, spec in (*REGISTRY.planes.items(), *REGISTRY.cells.items()):
        _cells_in(spec, found, name)
    for module in _modules():
        for attr, value in vars(module).items():
            _cells_in(value, found, f"{module.__name__}.{attr}")
    return sorted(found.values(), key=lambda made: made[0])


def test_a_cell_is_web_exactly_when_its_source_draws():
    cells = _every_cell()
    wrong = []
    for where, source, classes in cells:
        draws = (
            "ui"
            in nu.run(
                nu.TryCatch(
                    GetFabricsList(
                        nu.MSource(source).construct(scope={"plane": "p0", "cell": "c0"})
                    ),
                    errors=nu.meta.ConstructionError,
                    catch=nu.Literal([]),
                )
            )[0]
        )
        if draws != (WEB in classes):
            wrong.append((where, draws, classes))
    assert wrong == []
    # Both kinds are there: the check is not vacuous.
    bare = {source for _, source, classes in cells if WEB not in classes}
    assert bare >= {agent.PLANE.install.cells[0].source, jobs.JOB.install.cells[0].source}
    assert len(cells) - len(bare) > 100


async def _cells(store) -> dict[str, dict]:
    """Every cell node in the store, by id."""
    rows = await store.read(Space.nodes.extract())
    return {nid: row for nid, row in rows.items() if row.get("kind") == CELL}


def _wrapped(cid: str, classes: list[str], env: dict) -> bool:
    """Whether the web's selector draws the cell's program on the tab for a run with ``env``.

    Every node of a run on a tab gets the ``*`` entry, which hides the tab's
    session; drawing is a transform beyond what a classless node gets.
    """
    cell = Cell.from_entry(ROOT, cid)
    return len(SELECTORS.matching(classes, cell, env)) > len(SELECTORS.matching([], cell, env))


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
    await store.installed(REGISTRY.planes[name])
    drawn, _ = _check(await _cells(store))
    if name != "nuverse.empty":
        assert drawn > 0


def test_the_empty_plane_has_no_cell_to_tag():
    assert REGISTRY.planes["nuverse.empty"].install.cells == ()


async def test_the_system_planes_draw_where_they_show_and_stay_headless_elsewhere(store):
    await store.run(autoseed())
    cells = await _cells(store)
    drawn, bare = _check(cells)
    # Home, search and settings draw; supervisor, reactions, indexer, pruner and /.init do not.
    assert drawn >= 5 and bare > 0


async def test_headless_planes_stay_headless(store):
    await store.run(
        headless.make(parent=ROOT, name="job", spec="demo_job", cells=[("run", "x = 1")])
    )
    await store.installed(jobs.JOB, parent=ROOT, name="a-job")
    await store.installed(agent.PLANE, parent=ROOT, name="an-agent")
    drawn, bare = _check(await _cells(store))
    assert drawn == 0 and bare >= 3
