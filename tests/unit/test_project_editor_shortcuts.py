"""Горячие клавиши текстовых полей редактора проекта."""

import tkinter as tk
from types import SimpleNamespace

from src.gui.project_editor import ProjectEditorDialog


def test_shortcuts_are_bound_when_entry_has_no_undo_options():
    dialog = ProjectEditorDialog({}, mode='add')
    root = tk.Tk()
    root.withdraw()
    try:
        entry = tk.Entry(root)
        dialog._prepare_input_widget(entry)
        assert entry.bind('<Control-KeyPress>')
    finally:
        root.destroy()


def test_ctrl_copy_and_paste_on_entry():
    dialog = ProjectEditorDialog({}, mode='add')
    root = tk.Tk()
    root.withdraw()
    try:
        entry = tk.Entry(root)
        entry.pack()
        dialog._prepare_input_widget(entry)
        entry.insert(0, 'develop')
        entry.select_range(0, 'end')
        assert dialog._handle_control_keypress(SimpleNamespace(widget=entry, keycode=67)) == 'break'
        assert root.clipboard_get() == 'develop'
        entry.delete(0, 'end')
        assert dialog._handle_control_keypress(SimpleNamespace(widget=entry, keycode=86)) == 'break'
        assert entry.get() == 'develop'
    finally:
        root.destroy()
