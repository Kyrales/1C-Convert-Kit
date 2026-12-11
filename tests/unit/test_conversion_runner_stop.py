"""The GUI runs one batch worker and cancels it through its input pipe."""

import io
import json
import sys
import threading

from src.gui.conversion_runner import ConversionRunner


def test_gui_starts_a_single_worker_for_the_batch(monkeypatch, tmp_path):
    class Window:
        def __getitem__(self, _key):
            return self

        def get(self):
            return False

        def write_event_value(self, key, value):
            events.append((key, value))

    class Input(io.BytesIO):
        def close(self):
            if not self.closed:
                inputs.append(self.getvalue())
            super().close()

    class Process:
        def __init__(self):
            self.stdin = Input()
            self.stdout = io.BytesIO('[ПРОЕКТ 2/2] beta\n'.encode('utf-8'))

        def wait(self):
            return 0

    commands, inputs, events = [], [], []

    def start(command, **_kwargs):
        commands.append(command)
        return Process()

    monkeypatch.setattr('src.gui.conversion_runner.subprocess.Popen', start)
    runner = ConversionRunner(Window())
    runner.run_conversions([
        {'name': name, 'env_path': str(tmp_path / name / 'project.env'), 'custom_dst_path': ''}
        for name in ('alpha', 'beta')
    ])

    assert len(commands) == 1
    assert commands[0][0] == sys.executable
    assert commands[0][-1] == '--batch'
    assert [project['name'] for project in json.loads(inputs[0])] == ['alpha', 'beta']
    assert [event for event, _ in events] == ['-UPDATE_STATUS-', '-CONVERSION_DONE-']


def test_gui_stop_signals_quiet_worker_and_waits_for_exit(monkeypatch, tmp_path):
    entered = threading.Event()
    cancelled = threading.Event()
    waited = threading.Event()

    class Input(io.BytesIO):
        def close(self):
            cancelled.set()
            super().close()

    class Output(io.BytesIO):
        def readline(self):
            entered.set()
            cancelled.wait(3)
            return b''

    class Process:
        stdin = Input()
        stdout = Output()

        def wait(self):
            waited.set()
            return 1

    class Window:
        def __getitem__(self, key):
            return self

        def get(self):
            return False

        def write_event_value(self, key, value):
            pass

    monkeypatch.setattr('src.gui.conversion_runner.subprocess.Popen', lambda *args, **kwargs: Process())
    runner = ConversionRunner(Window())
    project = {'name': 'demo', 'env_path': str(tmp_path / 'project.env'), 'custom_dst_path': ''}
    worker = threading.Thread(target=runner.run_conversions, args=([project],))
    worker.start()
    try:
        assert entered.wait(1)
        runner.stop()
        worker.join(1)
        assert cancelled.is_set()
        assert waited.is_set()
        assert not worker.is_alive()
    finally:
        cancelled.set()
        worker.join(3)
