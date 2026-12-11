"""Сочетания клавиш ввода во всех окнах GUI."""

import os
from types import SimpleNamespace

import pytest

from src.gui.sg_import import sg
from src.gui.text_shortcuts import install_text_shortcuts, handle_control_keypress


def test_entry_undo_redo_and_clipboard_with_real_window():
    window = sg.Window('shortcuts', [[sg.Input('a', key='-INPUT-')]], finalize=True)
    try:
        install_text_shortcuts(window)
        entry = window['-INPUT-'].Widget
        window.TKroot.update()
        entry.focus_force()
        window.TKroot.update()
        entry.insert('end', 'b')
        if os.name == 'nt':
            entry.event_generate('<Control-KeyPress>', keycode=90)
        else:
            entry.event_generate('<Control-KeyPress-z>')
        assert entry.get() == 'a'
        if os.name == 'nt':
            entry.event_generate('<Control-KeyPress>', keycode=89)
        else:
            entry.event_generate('<Control-KeyPress-y>')
        assert entry.get() == 'ab'
        entry.select_range(0, 'end')
        handle_control_keypress(SimpleNamespace(widget=entry, keycode=67))
        assert window.TKroot.clipboard_get() == 'ab'
        entry.delete(0, 'end')
        handle_control_keypress(SimpleNamespace(widget=entry, keycode=86))
        assert entry.get() == 'ab'
    finally:
        window.close()


def test_multiline_uses_native_undo_redo():
    window = sg.Window('shortcuts', [[sg.Multiline('a', key='-TEXT-')]], finalize=True)
    try:
        install_text_shortcuts(window)
        widget = window['-TEXT-'].Widget
        assert str(widget.cget('undo')) == '1'
        widget.insert('end', 'b')
        assert handle_control_keypress(SimpleNamespace(widget=widget, keycode=90)) == 'break'
        assert widget.get('1.0', 'end-1c') == 'a'
        assert handle_control_keypress(SimpleNamespace(widget=widget, keycode=89)) == 'break'
        assert widget.get('1.0', 'end-1c') == 'ab'
    finally:
        window.close()


def test_entry_enabled_after_window_creation_has_undo():
    window = sg.Window('shortcuts', [[sg.Input('a', key='-INPUT-', disabled=True)]], finalize=True)
    try:
        install_text_shortcuts(window)
        window['-INPUT-'].update(disabled=False)
        entry = window['-INPUT-'].Widget
        entry.insert('end', 'b')
        handle_control_keypress(SimpleNamespace(widget=entry, keycode=90))
        assert entry.get() == 'a'
    finally:
        window.close()


@pytest.mark.parametrize('keysym,action', [('Cyrillic_ya', 'undo'), ('Cyrillic_en', 'redo'), ('я', 'undo'), ('н', 'redo')])
def test_russian_undo_redo_when_tk_has_no_physical_keycode(keysym, action):
    seen = []
    history = SimpleNamespace(undo=lambda: seen.append('undo'), redo=lambda: seen.append('redo'))
    widget = SimpleNamespace(_convert_kit_entry_history=history, cget=lambda name: 'normal')
    result = handle_control_keypress(SimpleNamespace(widget=widget, keycode=0, keysym=keysym))
    assert result == 'break'
    assert seen == [action]
