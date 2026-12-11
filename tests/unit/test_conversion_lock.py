import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from src.core.conversion_lock import ConversionBusy, conversion_lock


def test_second_conversion_is_rejected(tmp_path):
    with conversion_lock():
        script = "from src.core.conversion_lock import conversion_lock; " \
                 "exec('with conversion_lock(): pass')"
        root = str(Path(__file__).resolve().parents[2])
        result = subprocess.run(
            [sys.executable, "-c", script], cwd=tmp_path,
            env={**os.environ, "PYTHONPATH": root}, capture_output=True,
        )
        assert result.returncode != 0
        assert b'ConversionBusy' in result.stderr
    with conversion_lock():
        pass


def test_lock_tracks_active_tools_after_worker_exit(tmp_path):
    root = Path(__file__).resolve().parents[2]
    marker, stop = tmp_path / "ready", tmp_path / "stop"
    tool = (
        "import pathlib, sys, time;"
        "pathlib.Path(sys.argv[1]).touch();"
        "exec('while not pathlib.Path(sys.argv[2]).exists(): time.sleep(0.02)')"
    )
    script = (
        "import sys; from src.core.conversion_lock import conversion_lock, run_tool;"
        "exec('with conversion_lock(): run_tool([sys.executable, *sys.argv[1:]])')"
    )
    owner = subprocess.Popen([sys.executable, "-c", script, "-c", tool, str(marker), str(stop)], cwd=root)
    try:
        until = time.monotonic() + 8
        while not marker.exists() and owner.poll() is None and time.monotonic() < until:
            time.sleep(0.02)
        assert marker.exists()
        owner.kill()
        owner.wait(timeout=5)
        with pytest.raises(ConversionBusy):
            with conversion_lock():
                pass
    finally:
        stop.touch()
        if owner.poll() is None:
            owner.kill()
            owner.wait(timeout=5)
    until = time.monotonic() + 8
    while True:
        try:
            with conversion_lock():
                break
        except ConversionBusy:
            if time.monotonic() >= until:
                raise
            time.sleep(0.02)
