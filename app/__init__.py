"""The reloadable part of LiveOSCQuery: everything but the entry point."""

from . import paths

paths.install()

from .main import App  # noqa: E402


def create(host, **options):
    return App(host, **options)
