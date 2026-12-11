import os
import sys
from contextlib import nullcontext
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from core import convert
from converters.registry import ConverterRegistry


def test_merged_branch_expands_destination(tmp_path, monkeypatch):
    base = tmp_path / "base.env"
    project = tmp_path / "project.env"
    destination = tmp_path / "sppr_develop.cf"
    base.write_text("GIT_BRANCH_SRC=main\n", encoding="utf-8")
    project.write_text("ScriptName=conf2cf\nV8_SRC_PATH=source\nV8_DST_PATH=" + str(tmp_path / "sppr_%GIT_BRANCH_SRC%.cf") + "\nGIT_BRANCH_SRC=develop\n", encoding="utf-8")
    seen = []

    class Converter:
        def __init__(self, values, **kwargs):
            seen.append(values)

        def validate(self):
            pass

        def convert(self):
            return 0

    monkeypatch.setattr(ConverterRegistry, "get_converter", lambda self, name: Converter)
    monkeypatch.setattr(convert, "source_git_branch", lambda *args: nullcontext())
    assert convert.run_conversion([str(base), str(project)]) == 0
    assert seen[0]["V8_DST_PATH"] == str(destination)


def test_branch_path_separator_is_sanitized_in_output_only(tmp_path, monkeypatch):
    env = tmp_path / "project.env"
    branch = "origin/feature/00-00001871_requests_subsystem"
    env.write_text(
        "ScriptName=conf2cf\nV8_SRC_PATH=source\nGIT_BRANCH_SRC=" + branch + "\n",
        encoding="utf-8",
    )
    seen = []
    branches = []

    class Converter:
        def __init__(self, values, **kwargs):
            seen.append(values)

        def validate(self):
            pass

        def convert(self):
            return 0

    monkeypatch.setattr(ConverterRegistry, "get_converter", lambda self, name: Converter)
    monkeypatch.setattr(convert, "source_git_branch", lambda _src, branch_name, _dst: branches.append(branch_name) or nullcontext())
    output = str(tmp_path / "sppr_%GIT_BRANCH_SRC%.cf")
    assert convert.run_conversion([str(env)], output) == 0
    assert seen[0]["V8_DST_PATH"] == str(tmp_path / "sppr_origin_feature_00-00001871_requests_subsystem.cf")
    assert branches == [branch]


def test_output_expands_absolute_root_before_normalizing(tmp_path, monkeypatch):
    env = tmp_path / "project.env"
    env.write_text("ScriptName=conf2cf\nV8_SRC_PATH=source\nROOT=" + str(tmp_path) + "\n", encoding="utf-8")
    seen = []

    class Converter:
        def __init__(self, values, **kwargs):
            seen.append(values["V8_DST_PATH"])

        def validate(self):
            pass

        def convert(self):
            return 0

    monkeypatch.setattr(ConverterRegistry, "get_converter", lambda self, name: Converter)
    assert convert.run_conversion([str(env)], "%ROOT%" + os.sep + "out.cf") == 0
    assert seen == [str(tmp_path / "out.cf")]


def test_unknown_reference_fails_before_converter_and_hides_values(tmp_path, monkeypatch, capsys):
    base = tmp_path / "base.env"
    project = tmp_path / "project.env"
    base.write_text("V8_DST_PATH=oldsecret\n", encoding="utf-8")
    project.write_text("ScriptName=conf2cf\nV8_SRC_PATH=source\nV8_DST_PATH=private%UNKNOWN%\n", encoding="utf-8")
    monkeypatch.setattr(ConverterRegistry, "get_converter", lambda self, name: None)
    assert convert.run_conversion([str(base), str(project)]) == 1
    log = capsys.readouterr().out
    assert "UNKNOWN" in log
    assert "private" not in log
    assert "oldsecret" not in log


@pytest.mark.parametrize('script', ['conf2ib', 'dt2ib', 'ext2ib'])
@pytest.mark.parametrize('reference', ['/Sserver1c/Demo', 'Srvr=server1c;Ref=Demo;', '/F{db}', 'File={db};'])
def test_output_preserves_explicit_ib_reference(tmp_path, monkeypatch, script, reference):
    db = tmp_path / 'base with spaces'
    db.mkdir()
    (db / '1cv8.1cd').touch()
    reference = reference.format(db=db)
    source = tmp_path / ('source.dt' if script == 'dt2ib' else 'source.cfe' if script == 'ext2ib' else 'source.cf')
    source.touch()
    env = tmp_path / 'project.env'
    env.write_text(f'ScriptName={script}\nV8_SRC_PATH={source}\nV8_DST_PATH=old\nV8_EXT_NAME=Test\nTARGET={reference}\n', encoding='utf-8')
    original = ConverterRegistry().get_converter(script)
    seen = []

    class CheckedConverter(original):
        def convert(self):
            seen.append(self.dst_path)
            self._validate_specific()
            return 0

        def validate(self):
            self._validate_specific()

    monkeypatch.setattr(ConverterRegistry, 'get_converter', lambda self, name: CheckedConverter)
    monkeypatch.setattr(CheckedConverter, 'validate_cleanup', lambda self: None)
    assert convert.run_conversion([str(env)], '%TARGET%') == 0
    assert seen == [reference]


@pytest.mark.parametrize('script', ['conf2ib', 'dt2ib', 'ext2ib'])
def test_incomplete_output_reference_rejected(tmp_path, script):
    env = tmp_path / 'project.env'
    source = tmp_path / ('source.dt' if script == 'dt2ib' else 'source.cfe' if script == 'ext2ib' else 'source.cf')
    source.touch()
    env.write_text(f'ScriptName={script}\nV8_SRC_PATH={source}\nV8_EXT_NAME=Test\n', encoding='utf-8')
    assert convert.run_conversion([str(env)], '/Sserver') == 1


@pytest.mark.skipif(os.name == 'nt', reason='POSIX absolute path semantics')
def test_posix_path_is_not_server_reference(tmp_path):
    from converters.base.ib_utils import is_explicit_ib_reference
    from converters.configuration.converter import ConfigurationConverter
    assert not is_explicit_ib_reference('/srv/data')
    converter = ConfigurationConverter({
        'ScriptName': 'conf2ib', 'V8_SRC_PATH': str(tmp_path / 'source.cf'),
        'V8_DST_PATH': '/srv/data',
    }, silent=True)
    converter._validate_specific()
