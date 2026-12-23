# SPDX-FileCopyrightText: 2026 ICCS EREVNITIKO PANEPISTIMIAKO INSTITOUTO SYSTIMATON EPIKOINONION KAI YPOLOGISTON
# SPDX-License-Identifier: Apache-2.0

"""The licensing a release promises: headers, the notice, one version.

A header that is missing from a new file is not noticed by anybody until a
downstream user's licence scanner reports it, so it is checked here.
"""
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = ("plugins", "dags", "scripts", "clients", "tests", "verify")


def _sources():
    for name in SOURCE_DIRS:
        for path in (ROOT / name).rglob("*"):
            if path.suffix in (".py", ".sh") and "__pycache__" not in path.parts:
                yield path


def test_every_source_file_has_an_spdx_header():
    missing = [str(p.relative_to(ROOT)) for p in _sources()
               if "SPDX-License-Identifier: Apache-2.0" not in p.read_text(encoding="utf-8")[:400]]
    assert not missing, f"no SPDX header in: {missing}"


def test_licence_files_are_present_and_name_the_funding():
    assert "Apache License" in (ROOT / "LICENSE").read_text(encoding="utf-8")[:200]
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert "Copyright" in notice and "101147855" in notice
    assert (ROOT / "THIRD_PARTY_LICENSES.md").exists()


def test_every_declared_dependency_is_in_the_inventory():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    declared = list(project["dependencies"])
    for extra in project["optional-dependencies"].values():
        declared += extra
    names = {re.split(r"[<>=;\[ ]", d, maxsplit=1)[0].lower() for d in declared}
    inventory = (ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8").lower()
    assert not [n for n in sorted(names) if n not in inventory]


def test_the_version_is_the_same_everywhere():
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert f"version: {version}" in (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert f'__version__ = "{version}"' in (ROOT / "plugins/datagates/__init__.py").read_text(encoding="utf-8")
    assert f"## {version} " in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
