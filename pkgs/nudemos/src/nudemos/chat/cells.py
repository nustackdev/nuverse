"""The chat's cells, as sources.

- :data:`MESSAGE`: one message, the one its cell's name keys. Every message cell runs it.
- :data:`COMPOSER`: the input, the plane's last cell. Writes your message and its cell just above itself, then a dummy reply.
"""

from __future__ import annotations


__all__ = ["COMPOSER", "MESSAGE"]


MESSAGE = """\
import nu
import nustd.ui
import nuspace
from nudemos.chat import kit


class View(nu.Shape):
    yours = nustd.ui.CardRef.slot(size="sm", variant="accent")
    theirs = nustd.ui.CardRef.slot(size="sm", variant="sunken")


yours = View.yours["text"].to(nustd.ui.MarkdownRef)
theirs = View.theirs["text"].to(nustd.ui.MarkdownRef)


def out(plane):
    me = nuspace.Cell.from_entry(nuspace.Here.cell)
    msg = nuspace.Cell.from_id(plane).state(kit.Thread).messages[me.entry().name]

    def draw(name, who, text):
        # Numbered from the cell's own name: m0042 reads #42.
        numbered = "`#" + nu.str(nu.int(nu.Str(name)[1:])) + "` " + nu.Str(text)
        return nu.IfDo(nu.Str(who) == "you", yours.set(numbered), theirs.set(numbered))

    shown = nu.let(
        draw,
        name=nuspace.atomic(me.entry().name),
        who=nuspace.atomic(msg.who.fallback("")),
        text=nuspace.atomic(msg.text.fallback("")),
    )
    return nu.Reconcile(nuspace.atomic(msg.text.on_change()), shown)
"""


COMPOSER = """\
import nu
import nustd.ui
import nuspace
from nudemos.chat import kit, cells


class View(nu.Shape):
    form = nustd.ui.FormRef.slot(clear_on_submit=True)


line = View.form["line"].to(nustd.ui.InputGroupRef.slot())
text = line["text"].to(nustd.ui.InputRef.slot(placeholder="Say something", required=True))
send = line["send"].to(nustd.ui.ButtonRef.slot(label="Send", icon="send", submit=True))


def say(plane, me, who, said):
    thread = nuspace.Cell.from_id(plane).state(kit.Thread)

    def put(n):
        name = "m" + nu.str(n).zfill(4)
        wrote = thread.messages[name].set(nu.Dict.of(who=who, text=said)) >> thread.count.set(n)
        # Just above the composer, so it stays the last cell.
        added = nuspace.cell.add(
            plane, cells.MESSAGE, name=name, before=me, classes=["web"], fabrics=["ui"], skip_validation=True
        )
        return nuspace.atomic(wrote) >> nuspace.atomic(added)

    return nu.let(put, n=nuspace.atomic(thread.count.fallback(0) + 1))


def out(plane, cell):
    def sent(sub):
        said = nu.Str(sub["values"]["line"]["text"]).strip()
        reply = "(dummy agent) heard: " + said
        return say(plane, cell, "you", said) >> nu.Delay(0.6) >> say(plane, cell, "agent", reply)

    return text.init() >> send.init() >> nu.ReactEvery(View.form.on_submit(), sent)
"""
