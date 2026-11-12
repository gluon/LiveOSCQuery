# SPDX-FileCopyrightText: 2026 CNRS
# SPDX-FileContributor: Julien Bayle, PRISM <https://www.prism.cnrs.fr/>
# SPDX-License-Identifier: MIT

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
def demo_tree():
    """Recorded from the ossia-prism demo device (expose oscquery 7001 7002)."""
    return load("demo_tree.json")


@pytest.fixture
def demo_host_info():
    return load("demo_host_info.json")


@pytest.fixture
def forms_tree():
    """Hand-written: scalar and array forms, null booleans, every type case."""
    return load("forms.json")
