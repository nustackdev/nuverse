"""nudemos mnist: found through the entry point, its Planes seeded, every cell loads through the kernel."""

from __future__ import annotations

from dataclasses import replace

import pytest
from _support import fixed

import nu
import nuspace
from nudemos.mnist import PLANE, compare, launch, read, run, views
from nudemos.mnist.job import job_source
from nuspace import Space
from nuspace.shapes import CELL
from nuspace.shapes import PLANE as PLANE_KIND
from nuspace.web.refs.shell import Shell
from nuspace.web.tab.rooting import CellRoot
from nuverse.plane import BoardPlane
from nuverse.progs import parallel


SPECS = [PLANE, launch.PLANE, compare.PLANE, read.PLANE, run.PAGE]
SOURCES = {f"{spec.name}.{c.name}": c.source for spec in SPECS for c in spec.install.cells}
SOURCES["job.train"] = job_source({})


def _planes(p):
    """A plane's live child planes, in order: a read."""
    return (
        nuspace.plane.children(p)
        .iter()
        .filter(lambda n: Space.nodes[nu.Str(n)].kind == PLANE_KIND)
        .to_list()
    )


def _cells(p):
    """A plane's live cells, in order: a read."""
    return (
        nuspace.plane.children(p)
        .iter()
        .filter(lambda n: Space.nodes[nu.Str(n)].kind == CELL)
        .to_list()
    )


def test_discovery_finds_the_mnist_plane():
    from nuspace.specs import discover

    ext = discover()["nudemos"]
    assert replace(PLANE, name=f"nudemos.{PLANE.name}") in ext.planes


def test_the_mnist_plane_nests_launch_compare_and_read():
    assert PLANE.group == "Demos"
    assert PLANE.install.planes == (launch.PLANE, compare.PLANE, read.PLANE)
    assert all(
        spec.install.prog == BoardPlane.SOURCE and spec.icon and spec.description for spec in SPECS
    )


async def test_the_mnist_plane_is_created_with_its_children(store):
    m = await store.installed(PLANE)
    kids = await store.read(_planes(m))
    assert [await store.read(Space.nodes[k].spec) for k in kids] == [
        "mnist_launch",
        "mnist_compare",
        "mnist_read",
    ]
    for kid, spec in zip(kids, PLANE.install.planes, strict=True):
        ids = await store.read(_cells(kid))
        cells = [
            (
                await store.read(nuspace.cell.title(nuspace.Cell.from_id(c))),
                await store.read(Space.nodes[c].prog),
            )
            for c in ids
        ]
        assert cells == [(c.name, c.source) for c in spec.install.cells]


@pytest.mark.parametrize("name", list(SOURCES))
async def test_each_cell_loads_through_the_kernel_rewrites(store, name):
    source = SOURCES[name]
    await store.do(fixed.plane("root", parallel.serve.async_.SOURCE, id="p"))
    await store.do(fixed.cell("p", source, id="c"))
    rewrite = CellRoot(Shell.shell, "slot", "r", "c")
    load = Space.nodes["c"].prog.construct(scope={"plane": "p", "cell": "c"}).transform(rewrite)
    term = await store.run(nuspace.atomic(load))
    assert isinstance(term, nu.Nu)
    nu.validate(nu.compile(term))


def test_lr_text_reads_like_people_write_it():
    assert [views.lr_text(x) for x in (3e-4, 1e-3, 0.0003162, 0.01, 0.03, 0)] == [
        "3e-4",
        "1e-3",
        "3.2e-4",
        "0.01",
        "0.03",
        "-",
    ]


async def test_compare_ticks_are_made_once_and_kept(store):
    from nudemos.mnist.state import Pick, picks_made

    m = await store.installed(PLANE)
    kids = await store.read(_planes(m))
    specs = [await store.read(Space.nodes[k].spec) for k in kids]
    c = kids[specs.index("mnist_compare")]
    ticks = nuspace.Cell.from_id(c).state(Pick).planes
    read = nuspace.atomic(nu.list(ticks.fallback([])))
    # A fresh Compare has no ticks container: its table and overlay read them first.
    with pytest.raises(Exception, match="Container does not exist"):
        await store.read(read)
    await store.run(nuspace.atomic(picks_made(nuspace.Cell.from_id(c).state(Pick))))
    assert await store.read(read) == []
    await store.run(nuspace.atomic(ticks.set(["r"])))
    await store.run(nuspace.atomic(picks_made(nuspace.Cell.from_id(c).state(Pick))))
    assert await store.read(read) == ["r"]


@pytest.mark.parametrize("cell", ["table", "overlay"])
def test_compare_makes_its_ticks_before_reading_them(cell):
    source = {c.name: c.source for c in compare.PLANE.install.cells}[cell]
    assert "return TICKS >> " in source


async def test_a_series_never_written_samples_as_empty(store):
    from nudemos.mnist.state import Run, sampled

    await store.do(fixed.plane("root", parallel.serve.async_.SOURCE, id="j"))
    await store.do(fixed.cell("j", "def out(cell):\n    return None\n", id="c"))
    run = nuspace.Cell.from_id("c").state(Run)
    # A fresh run has no test scores before its first eval: the curves read nothing, not fail.
    assert await store.read(nuspace.atomic(nu.list(sampled(run.test_loss, 10)))) == []
    await store.run(nuspace.atomic(run.test_loss.set_item(200, 0.5)))
    assert len(await store.read(nuspace.atomic(nu.list(sampled(run.test_loss, 10))))) == 1
