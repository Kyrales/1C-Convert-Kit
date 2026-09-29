"""Переключение ветки источника на время конвертации."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from core.convert import run_conversion, source_git_branch
from converters.registry import ConverterRegistry


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


@pytest.fixture(params=["xml", "edt"])
def source_repo(tmp_path, request):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
    source = repo / "source"
    source.mkdir()
    if request.param == "edt":
        (source / "DT-INF").mkdir()
        (source / "DT-INF" / "project.xml").write_text("project", encoding="utf-8")
    (source / "Configuration.xml").write_text("main", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "initial"], check=True)
    original = git(repo, "branch", "--show-current")
    subprocess.run(["git", "-C", str(repo), "branch", "release"], check=True)
    subprocess.run(["git", "-C", str(repo), "switch", "-q", "release"], check=True)
    (source / "Configuration.xml").write_text("release", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "commit", "-qam", "release"], check=True)
    subprocess.run(["git", "-C", str(repo), "switch", "-q", original], check=True)
    return repo, source, original


def run_with_converter(tmp_path, source, monkeypatch, convert_result=0, branch="release", destination=None):
    seen = []

    class FakeConverter:
        def __init__(self, env_vars, **kwargs):
            self.source = Path(env_vars["V8_SRC_PATH"])

        def validate(self):
            seen.append(self.source.joinpath("Configuration.xml").read_text(encoding="utf-8"))

        def convert(self):
            return convert_result

    monkeypatch.setattr(ConverterRegistry, "get_converter", lambda self, name: FakeConverter)
    env_file = tmp_path / "project.env"
    env_file.write_text(
        f"ScriptName=conf2cf\nV8_SRC_PATH={source}\n"
        f"V8_DST_PATH={destination or tmp_path / 'out.cf'}\nGIT_BRANCH_SRC={branch}\n",
        encoding="utf-8",
    )
    return run_conversion([str(env_file)]), seen


@pytest.mark.parametrize("result", [0, 1])
def test_switches_source_branch_and_restores_after_conversion(source_repo, tmp_path, monkeypatch, result):
    repo, source, original = source_repo
    exit_code, seen = run_with_converter(tmp_path, source, monkeypatch, convert_result=result)

    assert exit_code == result
    assert seen == ["release"]
    assert git(repo, "branch", "--show-current") == original


@pytest.mark.parametrize("result", [0, 1])
def test_switches_to_remote_tracking_ref_and_restores_original_branch(source_repo, tmp_path, monkeypatch, result):
    repo, source, original = source_repo
    branch = "origin/feature/00-00001871_requests_subsystem"
    git(repo, "update-ref", "refs/remotes/" + branch, "release")

    exit_code, seen = run_with_converter(
        tmp_path, source, monkeypatch, convert_result=result, branch=branch
    )

    assert exit_code == result
    assert seen == ["release"]
    assert git(repo, "branch", "--show-current") == original
    assert not git(repo, "branch", "--list", branch)


@pytest.mark.parametrize("problem", ["dirty", "untracked", "missing_branch"])
def test_git_problem_stops_conversion(source_repo, tmp_path, monkeypatch, problem):
    repo, source, original = source_repo
    if problem == "dirty":
        (source / "Configuration.xml").write_text("local", encoding="utf-8")
    elif problem == "untracked":
        (source / "new.txt").write_text("local", encoding="utf-8")
    exit_code, seen = run_with_converter(
        tmp_path, source, monkeypatch, branch="absent" if problem == "missing_branch" else "release"
    )

    assert exit_code == 1
    assert seen == []
    assert git(repo, "branch", "--show-current") == original


def test_restores_branch_when_source_disappears_on_target(source_repo, tmp_path, monkeypatch):
    repo, source, original = source_repo
    subprocess.run(["git", "-C", str(repo), "switch", "-q", "release"], check=True)
    subprocess.run(["git", "-C", str(repo), "rm", "-qr", "source"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "remove source"], check=True)
    subprocess.run(["git", "-C", str(repo), "switch", "-q", original], check=True)

    exit_code, _ = run_with_converter(tmp_path, source, monkeypatch)

    assert exit_code == 1
    assert git(repo, "branch", "--show-current") == original
    assert source.exists()


@pytest.mark.parametrize("directory_exists", [False, True])
def test_switches_when_source_markers_exist_only_on_target(source_repo, tmp_path, monkeypatch, directory_exists):
    repo, source, original = source_repo
    subprocess.run(["git", "-C", str(repo), "rm", "-qr", "source"], check=True)
    if directory_exists:
        source.mkdir()
        (source / "placeholder.txt").write_text("placeholder", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "remove markers"], check=True)

    exit_code, seen = run_with_converter(tmp_path, source, monkeypatch)

    assert exit_code == 0
    assert seen == ["release"]
    assert git(repo, "branch", "--show-current") == original


def test_rejects_destination_inside_source_repository(source_repo, tmp_path, monkeypatch):
    repo, source, original = source_repo

    exit_code, seen = run_with_converter(tmp_path, source, monkeypatch, destination=repo / "out.cf")

    assert exit_code == 1
    assert seen == []
    assert git(repo, "branch", "--show-current") == original


def test_allows_ignored_destination_inside_repository_and_restores_branch(source_repo):
    repo, source, original = source_repo
    (repo / '.gitignore').write_text('build/\n', encoding='utf-8')
    git(repo, 'add', '.gitignore')
    git(repo, 'commit', '-qm', 'ignore build')
    git(repo, 'switch', '-q', 'release')
    (repo / '.gitignore').write_text('build/\n', encoding='utf-8')
    git(repo, 'add', '.gitignore')
    git(repo, 'commit', '-qm', 'ignore build')
    git(repo, 'switch', '-q', original)
    output = repo / 'build' / 'out.cf'

    with source_git_branch(str(source), 'release', str(output)):
        output.parent.mkdir()
        output.write_text('artifact', encoding='utf-8')

    assert git(repo, 'branch', '--show-current') == original
    assert git(repo, 'status', '--porcelain') == ''
    assert output.read_text(encoding='utf-8') == 'artifact'


def test_rejects_destination_not_ignored_on_target_branch_and_restores(source_repo):
    repo, source, original = source_repo
    (repo / '.gitignore').write_text('build/\n', encoding='utf-8')
    git(repo, 'add', '.gitignore')
    git(repo, 'commit', '-qm', 'ignore build on original')

    with pytest.raises(RuntimeError, match='целевой ветке'):
        with source_git_branch(str(source), 'release', str(repo / 'build' / 'out.cf')):
            pytest.fail('conversion must not start')

    assert git(repo, 'branch', '--show-current') == original
    assert git(repo, 'status', '--porcelain') == ''


def test_empty_branch_uses_original_conversion_flow(source_repo, tmp_path, monkeypatch):
    repo, source, original = source_repo
    monkeypatch.setattr("core.convert.SourceDetector.detect", lambda path: (_ for _ in ()).throw(AssertionError("called")))

    exit_code, seen = run_with_converter(tmp_path, source, monkeypatch, branch="")

    assert exit_code == 0
    assert seen == ["main"]
    assert git(repo, "branch", "--show-current") == original


def test_switches_when_nested_source_exists_only_on_target(source_repo, tmp_path, monkeypatch):
    repo, _, original = source_repo
    nested_source = repo / "a" / "b" / "source"
    subprocess.run(["git", "-C", str(repo), "switch", "-q", "release"], check=True)
    nested_source.mkdir(parents=True)
    (nested_source / "Configuration.xml").write_text("release", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "nested source"], check=True)
    subprocess.run(["git", "-C", str(repo), "switch", "-q", original], check=True)

    exit_code, seen = run_with_converter(tmp_path, nested_source, monkeypatch)

    assert exit_code == 0
    assert seen == ["release"]
    assert git(repo, "branch", "--show-current") == original


def test_missing_drive_does_not_hang_ancestor_search():
    script = (
        "from pathlib import Path\n"
        "Path.is_dir = lambda self: False\n"
        "from core.convert import source_git_branch\n"
        "with source_git_branch('Z:/missing/source', 'release', 'C:/out'): pass\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[2] / "src",
        capture_output=True, timeout=2,
    )
    assert result.returncode != 0


def test_logs_when_requested_branch_is_already_active(source_repo, tmp_path, monkeypatch):
    repo, source, original = source_repo
    messages = []
    monkeypatch.setattr("core.convert.logger.info", messages.append)

    exit_code, seen = run_with_converter(tmp_path, source, monkeypatch, branch=original)

    assert exit_code == 0
    assert seen == ["main"]
    assert git(repo, "branch", "--show-current") == original
    assert any("уже активна" in message and original in message for message in messages)
