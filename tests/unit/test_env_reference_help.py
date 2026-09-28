import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.gui.project_editor import ProjectEditorDialog, copy_selected_help_text
from src.gui.variable_help import format_variable_help


def test_help_lists_full_values_and_escapes_newlines():
    text = format_variable_help({"GIT_BRANCH_SRC": "develop", "TOKEN": "secret\nsecond"}, {"TEMP": "C:\\Temp"})
    assert "%GIT_BRANCH_SRC% = develop" in text
    assert "%TOKEN% = secret\\nsecond" in text
    assert "%TEMP% = C:\\Temp" in text


def test_copy_selected_help_text_uses_widget_clipboard():
    class Widget:
        copied = None

        def get(self, start, end):
            assert (start, end) == ("sel.first", "sel.last")
            return "%GIT_BRANCH_SRC%"

        def clipboard_clear(self):
            self.copied = ""

        def clipboard_append(self, value):
            self.copied = value

    widget = Widget()
    assert copy_selected_help_text(widget) == "break"
    assert widget.copied == "%GIT_BRANCH_SRC%"


def test_help_uses_all_project_files_and_active_form_values(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    project = projects / "sample"
    project.mkdir(parents=True)
    (projects / "base.env").write_text("BRANCH=base\n", encoding="utf-8")
    (project / "a.env").write_text("BRANCH=first\nEXTRA=kept\n", encoding="utf-8")
    (project / "b.env").write_text("BRANCH=second\n", encoding="utf-8")
    monkeypatch.setattr("src.gui.project_editor.PROJECTS_DIR", projects)
    dialog = ProjectEditorDialog({}, mode="edit", project_data={"env_path": str(project / "a.env")})
    values = {"-SCRIPT-": "conf2cf", "-CHK_BRANCH-": True, "-VAL_BRANCH-": "unsaved",
              "-CHK_EXTRA-": False, "-VAL_EXTRA-": "ignored"}
    result = dialog._collect_variable_help_values(values)
    assert result["BRANCH"] == "unsaved"
    assert result["EXTRA"] == "kept"
    assert result["ScriptName"] == "conf2cf"

    values["-VAL_BRANCH-"] = "first"
    assert dialog._collect_variable_help_values(values)["BRANCH"] == "second"
