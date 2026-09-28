"""Остановка GUI не должна убивать процесс до восстановления Git-ветки."""

import io
import sys
import threading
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
    commands = []

    def start_process(command, **kwargs):
        commands.append(command)
        return process

    monkeypatch.setattr("src.gui.conversion_runner.subprocess.Popen", start_process)

    runner._run_single_conversion({"name": "project", "env_path": str(tmp_path / "project.env"), "custom_dst_path": ""})

    assert process.waited
    assert process.terminated == expected_terminated
    assert commands[0][0] == sys.executable


def test_stop_terminates_quiet_process_without_git_branch(monkeypatch, tmp_path):
    entered = threading.Event()
    released = threading.Event()

    class Output:
        def readline(self):
            entered.set()
            released.wait(3)
            return b''

    class Process:
        stdout = Output()
        returncode = 1
        terminated = False

        def terminate(self):
            self.terminated = True
            released.set()

        def wait(self):
            return self.returncode

    class Window:
        def __getitem__(self, key):
            return self

        def get(self):
            return False

        def write_event_value(self, key, value):
            pass

    process = Process()
    runner = ConversionRunner(Window())
    runner.is_running = True
    runner.project_start_time = time.time()
    (tmp_path / 'project.env').write_text('GIT_BRANCH_SRC=\n', encoding='utf-8')
    monkeypatch.setattr('src.gui.conversion_runner.PROJECTS_DIR', tmp_path / 'projects')
    monkeypatch.setattr('src.gui.conversion_runner.subprocess.Popen', lambda *args, **kwargs: process)
    worker = threading.Thread(target=runner._run_single_conversion, args=({
        'name': 'project', 'env_path': str(tmp_path / 'project.env'), 'custom_dst_path': ''
    },))
    worker.start()
    try:
        assert entered.wait(1)
        runner.stop()
        worker.join(1)
        assert process.terminated
        assert not worker.is_alive()
    finally:
        released.set()
        worker.join(3)
