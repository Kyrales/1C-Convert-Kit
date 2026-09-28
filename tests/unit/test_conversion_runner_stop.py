"""Остановка GUI не должна убивать процесс до восстановления Git-ветки."""

import io
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.gui.conversion_runner import ConversionRunner


@pytest.mark.parametrize("branch, expected_terminated", [("release", False), ("", True), ("%EMPTY%", True)])
def test_stop_preserves_previous_behavior_without_git_branch(monkeypatch, tmp_path, branch, expected_terminated):
    class Process:
        stdout = io.BytesIO(b"first line\nsecond line\n")
        returncode = 0
        terminated = False
        waited = False

        def terminate(self):
            self.terminated = True

        def wait(self):
            self.waited = True
            return self.returncode

    process = Process()

    class Window:
        def __getitem__(self, key):
            return self

        def get(self):
            return False

        def write_event_value(self, key, value):
            if key == "-LOG-" and "first line" in value["text"]:
                runner.stop()

    runner = ConversionRunner(Window())
    runner.is_running = True
    runner.project_start_time = time.time()
    (tmp_path / "project.env").write_text(f"GIT_BRANCH_SRC={branch}\nEMPTY=\n", encoding="utf-8")
    monkeypatch.setenv("EMPTY", "secret")
    monkeypatch.setattr("src.gui.conversion_runner.PROJECTS_DIR", tmp_path / "projects", raising=False)
    monkeypatch.setattr("src.gui.conversion_runner.subprocess.Popen", lambda *args, **kwargs: process)

    runner._run_single_conversion({"name": "project", "env_path": str(tmp_path / "project.env"), "custom_dst_path": ""})

    assert process.waited
    assert process.terminated == expected_terminated
