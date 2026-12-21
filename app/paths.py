# SPDX-FileCopyrightText: 2026 Julien Bayle
# SPDX-License-Identifier: MIT
"""Where the vendored packages are, put on sys.path.

Live's Python has no package manager: the script imports only what this
folder holds. The packages of vendor/ come first on sys.path.

ifaddr, which zeroconf imports, needs CPython's ctypes package. Live 12.4.6's
Python has none: its built-in module registered as `ctypes` is the C module
`_ctypes` (introspection in Live: `ctypes.__name__ == "_ctypes"`, loaded by
BuiltinImporter, `import _ctypes` fails). ifaddr is therefore imported with
the package of vendor/cpython-ctypes put over that module as `ctypes` and
`_ctypes`; sys.modules is then left as Live had it, ifaddr keeping the
package it was given.
"""

import importlib
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR = os.path.join(ROOT, "vendor")
PACKAGES = [os.path.join(VENDOR, p) for p in ("prism-oscquery/src", "websockets", "zeroconf", "ifaddr")]
CTYPES = os.path.join(VENDOR, "cpython-ctypes")


def install(packages=PACKAGES):
    """Put the vendored packages on sys.path, once, and import ifaddr."""
    for path in reversed(packages):
        if path not in sys.path:
            sys.path.insert(0, path)
    importlib.invalidate_caches()
    import_ifaddr()


def import_ifaddr():
    loaded = sys.modules.get("ifaddr")
    if loaded is not None and hasattr(loaded, "get_adapters"):
        return
    import ctypes as present
    if hasattr(present, "c_uint8"):
        return                      # the ctypes package is there: ifaddr imports it when needed
    saved = {name: sys.modules.get(name) for name in ("ctypes", "_ctypes")}
    sys.modules["_ctypes"] = present
    try:
        # loaded from its file: BuiltinImporter, first on sys.meta_path, would find Live's module again
        folder = os.path.join(CTYPES, "ctypes")
        spec = importlib.util.spec_from_file_location("ctypes", os.path.join(folder, "__init__.py"),
                                                      submodule_search_locations=[folder])
        package = importlib.util.module_from_spec(spec)
        sys.modules["ctypes"] = package
        spec.loader.exec_module(package)
        import ifaddr  # noqa: F401
    finally:
        for name in [n for n in sys.modules if n == "ctypes" or n.startswith("ctypes.")]:
            del sys.modules[name]
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
        importlib.invalidate_caches()
