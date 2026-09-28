import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from core.env_references import EnvReferenceError, resolve_env_references


def test_expands_nested_and_unicode_references():
    values = {"ИМЯ": "develop", "GIT_BRANCH_SRC": "%ИМЯ%", "V8_DST_PATH": "sppr_%GIT_BRANCH_SRC%.cf"}
    assert resolve_env_references(values, {})["V8_DST_PATH"] == "sppr_develop.cf"
    assert values["V8_DST_PATH"] == "sppr_%GIT_BRANCH_SRC%.cf"


def test_branch_reference_is_safe_in_destination_but_branch_stays_literal():
    branch = "origin/feature/00-00001871_requests_subsystem"
    values = {
        "GIT_BRANCH_SRC": branch,
        "V8_DST_PATH": "build/sppr_%GIT_BRANCH_SRC%.cf",
        "LABEL": "%GIT_BRANCH_SRC%",
    }
    result = resolve_env_references(values, {})
    assert result["V8_DST_PATH"] == "build/sppr_origin_feature_00-00001871_requests_subsystem.cf"
    assert result["GIT_BRANCH_SRC"] == branch
    assert result["LABEL"] == branch


def test_branch_reference_is_safe_through_nested_destination_reference():
    values = {
        "GIT_BRANCH_SRC": "origin/feature/work",
        "OUTPUT_NAME": "sppr_%GIT_BRANCH_SRC%.cf",
        "V8_DST_PATH": "build/%OUTPUT_NAME%",
    }
    result = resolve_env_references(values, {})
    assert result["V8_DST_PATH"] == "build/sppr_origin_feature_work.cf"
    assert result["OUTPUT_NAME"] == "sppr_origin/feature/work.cf"


def test_env_values_even_empty_take_precedence_over_system():
    values = {"EMPTY": "", "BRANCH": "develop", "A": "%EMPTY%", "B": "%BRANCH%"}
    result = resolve_env_references(values, {"EMPTY": "secret", "BRANCH": "system"})
    assert result["A"] == ""
    assert result["B"] == "develop"


def test_system_name_with_parentheses_and_literal_percent():
    values = {"A": "%ProgramFiles(x86)%", "B": "100%% done %"}
    result = resolve_env_references(values, {"ProgramFiles(x86)": "C:\\Program Files (x86)"})
    assert result == {"A": "C:\\Program Files (x86)", "B": "100% done %"}


def test_unknown_reference_identifies_field_without_value():
    with pytest.raises(EnvReferenceError) as error:
        resolve_env_references({"V8_DST_PATH": "private%UNKNOWN%"}, {})
    assert "V8_DST_PATH" in str(error.value)
    assert "UNKNOWN" in str(error.value)
    assert "private" not in str(error.value)


def test_cycle_reports_chain():
    with pytest.raises(EnvReferenceError) as error:
        resolve_env_references({"A": "%B%", "B": "%A%"}, {})
    assert "A" in str(error.value) and "B" in str(error.value)
