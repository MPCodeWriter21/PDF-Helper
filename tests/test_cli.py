import sys
import subprocess

import pytest

from pdf_helper import __version__


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_version_flag(flag: str) -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "pdf_helper", flag],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0
    assert f"pdf-helper {__version__}" in completed.stdout
    assert "Python" in completed.stdout
