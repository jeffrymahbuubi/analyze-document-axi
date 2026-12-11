from pathlib import Path

import pytest


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fresh store home: `ANALYZE_DOCUMENT_AXI_HOME` points to it for the test."""
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(path))
    return path
