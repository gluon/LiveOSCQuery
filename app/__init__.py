# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""The reloadable part of LiveOSCQuery: everything but the entry point."""

from . import paths

paths.install()

from . import settings  # noqa: E402
from .main import App  # noqa: E402


def create(host, **options):
    """Inside Live, with no options: the settings file decides (app/settings.py).
    tools/fake_live.py gives its own options and reads no file."""
    if not options:
        found, notes = settings.read()
        for line in notes:
            host.log(line)
        options = settings.options(found)
    return App(host, **options)
