import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from src.core.conversion_lock import ConversionBusy, conversion_lock, run_tool


def test_repeated_tools_in_same_lease():
    with conversion_lock():
        for _ in range(3):
            result = run_tool([sys.executable, '-c', 'print("tool")'], capture_output=True)
            assert result.returncode == 0, result.stderr
            assert result.stdout.strip() == b'tool'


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

def test_tool_timeout_stops_descendants_and_keeps_lease_usable():
    script = (
        "import subprocess,sys,time;"
        "subprocess.Popen([sys.executable,'-c','import time; time.sleep(20)']);"
        "time.sleep(20)"
    )
    started = time.monotonic()
    with conversion_lock():
        with pytest.raises(subprocess.TimeoutExpired):
            run_tool([sys.executable, "-c", script], timeout=0.8, capture_output=True)
        assert time.monotonic() - started < 8
        assert run_tool([sys.executable, "-c", "pass"]).returncode == 0

def test_batch_keeps_lock_between_projects_and_releases_after_stop(tmp_path):
    import json

    root = Path(__file__).resolve().parents[2]
    marker, second = (tmp_path / name for name in ('ready', 'second'))
    code = '''
import pathlib, sys
from src.core import convert
ready, second = map(pathlib.Path, sys.argv[1:])
original_lock = convert.conversion_lock
def capture_stop(event):
    global stopped
    stopped = event
    return original_lock(event)
convert.conversion_lock = capture_stop
def fake_project(path, output, debug, **kwargs):
    if path == 'first':
        ready.touch()
        assert stopped.wait(8)
    else:
        second.touch()
    return 0
convert._run_project = fake_project
raise SystemExit(convert.run_batch())
'''
    projects = [{'path': name, 'name': name, 'output': None, 'debug': False} for name in ('first', 'second')]
    with subprocess.Popen(
        [sys.executable, '-c', code, str(marker), str(second)],
        cwd=root, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
    ) as worker:
        worker.stdin.write((json.dumps(projects) + chr(10)).encode('ascii'))
        worker.stdin.flush()
        try:
            until = time.monotonic() + 8
            while not marker.exists() and worker.poll() is None and time.monotonic() < until:
                time.sleep(.02)
            assert marker.exists()
            with pytest.raises(ConversionBusy):
                with conversion_lock():
                    pass
        finally:
            worker.stdin.close()
            try:
                worker.wait(timeout=8)
            except subprocess.TimeoutExpired:
                worker.kill()
                raise
    assert worker.returncode == 1
    assert not second.exists()
    with conversion_lock():
        pass


def test_batch_tool_starts_with_cancel_pipe_open():
    root = Path(__file__).resolve().parents[2]
    script = """
import sys
from src.core import convert

def convert_project(*args, **kwargs):
    child = convert.run_tool([sys.executable, '-c', 'print("tool started")'],
                             capture_output=True, timeout=5)
    if child.returncode != 0 or child.stdout.strip() != b'tool started':
        return 1
    print('tool finished', flush=True)
    return 0

convert._run_project = convert_project
raise SystemExit(convert.run_batch())
"""
    with subprocess.Popen(
        [sys.executable, '-c', script], cwd=root,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    ) as worker:
        worker.stdin.write(b'[{"path":"demo","name":"demo","output":null,"debug":false}]\n')
        worker.stdin.flush()
        try:
            result = worker.wait(timeout=12)
            output = worker.stdout.read()
        finally:
            worker.stdin.close()
            if worker.poll() is None:
                worker.kill()
        assert result == 0, output
        assert b'tool finished' in output
