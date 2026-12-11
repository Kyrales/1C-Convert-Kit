"""Реальный запуск Linux GUI через публичный shell-скрипт."""
import os
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(os.name == 'nt', reason='Linux launcher')
@pytest.mark.parametrize('external_cwd', [False, True])
def test_linux_launcher_opens_real_gui(tmp_path, external_cwd):
    root = Path(__file__).resolve().parents[2]
    hook = tmp_path / 'hook'
    hook.mkdir()
    marker = tmp_path / 'opened'
    (hook / 'sitecustomize.py').write_text('''
import os
from pathlib import Path
from src.gui.main_window import CyberpunkGUI
from src.gui.sg_import import sg
original = CyberpunkGUI.handle_events
def handle(self):
    assert Path.cwd() == Path(os.environ['GUI_TEST_ROOT'])
    def close():
        if self.window.TKroot.winfo_viewable():
            Path(os.environ['GUI_TEST_MARKER']).write_text('visible')
        self.window.write_event_value(sg.WIN_CLOSED, None)
    self.window.TKroot.after(300, close)
    return original(self)
CyberpunkGUI.handle_events = handle
''', encoding='utf-8')
    environment = {**os.environ, 'PYTHONPATH': os.pathsep.join([str(hook), str(root)]),
                   'GUI_TEST_MARKER': str(marker), 'GUI_TEST_ROOT': str(root)}
    result = subprocess.run([str(root / 'run_gui.sh')], cwd=tmp_path if external_cwd else root,
                            env=environment, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert marker.read_text() == 'visible'
