# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

import ast
import os
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).parent.parent / "src" / "prism_oscquery"
TD_MODULES = {"td", "tdu", "TDFunctions", "TDJSON", "TDStoreTools"}


def imported_modules(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            out.add(node.module.split(".")[0])
    return out


def test_core_never_imports_touchdesigner():
    files = sorted(SRC.glob("*.py"))
    assert files
    for path in files:
        assert not imported_modules(path) & TD_MODULES, path.name


def test_detector_sees_a_td_import(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text("import os\nfrom td import op\n")
    assert imported_modules(probe) & TD_MODULES == {"td"}


def test_the_core_uses_the_standard_library_only_and_no_concurrency():
    allowed = set(sys.stdlib_module_names) - {"asyncio", "threading", "_thread", "concurrent", "multiprocessing",
                                              "socket", "selectors"}
    for path in sorted(SRC.glob("*.py")):
        assert imported_modules(path) <= allowed, path.name


def test_importing_the_package_loads_no_network_layer():
    # TouchDesigner imports the core on its main thread: asyncio must not load there
    code = ("import sys, prism_oscquery, prism_oscquery.server, prism_oscquery.session\n"
            "print(sorted(m for m in ('asyncio', 'websockets', 'zeroconf', 'prism_oscquery.net') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": str(SRC.parent)},
                         capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
