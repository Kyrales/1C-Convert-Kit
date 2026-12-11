"""Проверки P2 на небольших артефактах с реальными инструментами 1С."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))

from core.convert import load_env_file, run_conversion


def test_conf2edt_real(tmp_path):
    settings = ROOT / 'tests/fixtures/base_test.env'
    values = load_env_file(str(settings), silent=True) or {}
    if not Path(values.get('EDTCLI_TOOL', '')).is_file():
        pytest.skip('EDTCLI_TOOL не настроен')
    output = tmp_path / 'project'
    env = tmp_path / 'conversion.env'
    env.write_text(
        f'ScriptName=conf2edt\nV8_SRC_PATH={ROOT / "tests/fixtures/cf/ConfXML"}\n'
        f'V8_DST_PATH={output}\nV8_TEMP={tmp_path / "work"}\n', encoding='utf-8',
    )
    assert run_conversion([str(settings), str(env)]) == 0
    assert (output / '.project').is_file()
    assert (output / 'src').is_dir()
    assert list((output / 'src').rglob('*.mdo'))
