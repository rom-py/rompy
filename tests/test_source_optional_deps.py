"""rompy without the optional oceanum package (the ``datamesh`` extra)."""

import subprocess
import sys

import pytest

from rompy.core.source import SourceDatamesh

BLOCK_OCEANUM = "import sys; sys.modules['oceanum'] = None; sys.modules['oceanum.datamesh'] = None; "


def test_rompy_imports_without_oceanum():
    # A fresh interpreter, so this test's own import of oceanum is not reused
    code = BLOCK_OCEANUM + (
        "import rompy, rompy.core.source, rompy.core.data; "
        "from rompy.core.source import SourceDatamesh, SourceFile; print('ok')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().endswith("ok")


def test_datamesh_without_oceanum_names_the_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "oceanum", None)
    monkeypatch.setitem(sys.modules, "oceanum.datamesh", None)
    source = SourceDatamesh(datasource="some_datasource", token="token")
    with pytest.raises(ImportError, match=r"rompy\[datamesh\]"):
        _ = source.connector
