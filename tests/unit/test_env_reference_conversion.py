import os
import sys
from contextlib import nullcontext
from pathlib import Path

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
