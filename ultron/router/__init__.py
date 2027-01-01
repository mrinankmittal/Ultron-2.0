"""Deterministic command routing: text in, Intent or None out. No tools run here."""

from ultron.router.intents import Intent
from ultron.router.router import normalize, route

__all__ = ["Intent", "normalize", "route"]
