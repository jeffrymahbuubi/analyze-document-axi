import sys

import pytest

from analyze_document_axi import __version__, main


def test_version_flag(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["analyze-document-axi", "--version"])
    main()
    assert capsys.readouterr().out.strip() == __version__
