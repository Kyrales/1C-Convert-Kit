"""Ошибки Tk callback должны проваливать GUI-тесты, а не теряться в stderr."""
import gc
import traceback
import tkinter as tk

import pytest


@pytest.fixture(autouse=True)
def fail_on_tk_callback_exception(monkeypatch):
    errors = []

    def report(root, exc_type, value, tb):
        errors.append(''.join(traceback.format_exception(exc_type, value, tb)))

    monkeypatch.setattr(tk.Tk, 'report_callback_exception', report)
    yield errors
    gc.collect()
    assert not errors, 'Ошибка Tkinter callback:\n' + '\n'.join(errors)
