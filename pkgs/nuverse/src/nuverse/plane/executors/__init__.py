"""Executors: how a plane's children run. A growing collection, one per plane.

An executor is an object with ``requires`` (the mixins it needs in the
line, checked at build), ``windowed`` (it runs List's window) and ``term(plane)``, the prog part that runs the
children. It decides itself what it does on a tab and headless.

- :func:`supervise` (:mod:`.supervise`): every live cell, where ``place`` puts it.
- :mod:`.web`: executors that run what a tab shows: :func:`~.web.lazy_list`.
"""

from __future__ import annotations

from . import web
from .base import Executor
from .supervise import Supervise, supervise


__all__ = ["Executor", "Supervise", "supervise", "web"]
