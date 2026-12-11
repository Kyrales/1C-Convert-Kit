from types import SimpleNamespace

import pytest

from src.gui import main_window


@pytest.mark.parametrize('selected', [None, 'backup with spaces'])
def test_ib2dt_uses_save_dialog(tmp_path, monkeypatch, selected):
    env = tmp_path / 'project.env'
    env.write_text('ScriptName=ib2dt\nV8_DST_PATH=old.dt\n')
    project = {'script': 'ib2dt', 'path': str(tmp_path), 'relative_path': 'Demo', 'name': 'Demo'}
    gui = main_window.CyberpunkGUI.__new__(main_window.CyberpunkGUI)
    gui._get_selected_project = lambda: project
    gui._validate_project_cleanup = lambda values: None
    gui.project_tree = {}
    gui.update_table = lambda: None
    gui.log_output = SimpleNamespace(print=lambda *args, **kwargs: None)
    calls = []
    def choose(*args, **kwargs):
        calls.append(kwargs)
        return selected
    monkeypatch.setattr(main_window.sg, 'popup_get_file', choose)
    monkeypatch.setattr(main_window.sg, 'popup_get_folder', lambda *args, **kwargs: pytest.fail('folder dialog'))
    gui._change_path()
    assert calls[0]['default_extension'] == '.dt'
    if selected:
        assert project['custom_dst_path'] == selected + '.dt'
    else:
        assert 'custom_dst_path' not in project
    assert env.read_text() == 'ScriptName=ib2dt\nV8_DST_PATH=old.dt\n'
