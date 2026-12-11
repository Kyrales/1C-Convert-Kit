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


@pytest.fixture
def popup_watchdog():
    """Завершает диалог при сбое тестового callback вместо бесконечного read()."""
    from contextlib import contextmanager
    import tkinter as tk

    @contextmanager
    def watch(parent, timeout_ms=5000):
        expired = []

        def close_popup():
            expired.append(True)
            for widget in parent.TKroot._root().winfo_children():
                if isinstance(widget, tk.Toplevel) and widget is not parent.TKroot:
                    close_command = widget.protocol('WM_DELETE_WINDOW')
                    if close_command:
                        widget.tk.eval(close_command)

        timer = parent.TKroot.after(timeout_ms, close_popup)
        try:
            yield
        finally:
            parent.TKroot.after_cancel(timer)
            if expired:
                raise TimeoutError('Тест не завершил диалог выбора пути')

    return watch


@pytest.mark.parametrize('picker', ['popup_get_file', 'popup_get_folder'])
@pytest.mark.parametrize('accept', [True, False])
@pytest.mark.parametrize('edit_action', ['typing', 'keyboard', 'paste', 'cut', 'delete', 'backspace'])
def test_path_popup_undo_redo_and_returned_value(picker, accept, edit_action, popup_watchdog):
    parent = sg.Window('parent', [[sg.Text('Parent')]], finalize=True)
    results = []
    errors = []
    initial = 'initial-path'

    def descendants(widget):
        for child in widget.winfo_children():
            yield child
            yield from descendants(child)
    try:
        install_text_shortcuts(parent)

        def edit_popup():
            import tkinter as tk
            entry = next(widget for widget in descendants(parent.TKroot._root())
                         if isinstance(widget, tk.Entry) and widget.get() == initial)
            popup_root = entry.winfo_toplevel()
            try:
                entry.focus_force()
                popup_root.update()
                entry.icursor('end')
                if edit_action == 'typing':
                    # Эта Tcl-процедура вызывается стандартной привязкой клавиш Entry.
                    entry.tk.call('::tk::EntryInsert', str(entry), '-edit')
                elif edit_action == 'keyboard':
                    entry.event_generate('<KeyPress-0>')
                elif edit_action == 'backspace':
                    entry.event_generate('<BackSpace>')
                elif edit_action == 'paste':
                    entry.clipboard_clear()
                    entry.clipboard_append('-edit')
                    entry.event_generate('<<Paste>>')
                else:
                    entry.select_range(0, 7)
                    entry.event_generate('<<Cut>>' if edit_action == 'cut' else '<Delete>')
                results.append(entry.get())
                if os.name == 'nt':
                    entry.event_generate('<Control-KeyPress>', keycode=90)
                else:
                    entry.event_generate('<Control-KeyPress-z>')
                results.append(entry.get())
                if os.name == 'nt':
                    entry.event_generate('<Control-KeyPress>', keycode=89)
                else:
                    entry.event_generate('<Control-KeyPress-y>')
                results.append(entry.get())
            except Exception as error:
                errors.append(error)
            finally:
                button = next(widget for widget in descendants(popup_root)
                              if isinstance(widget, tk.Button) and widget.cget('text') == ('Ok' if accept else 'Cancel'))
                button.invoke()

        parent.TKroot.after(100, edit_popup)
        with popup_watchdog(parent):
            selected = getattr(sg, picker)('Выберите путь', default_path=initial)
        assert not errors
        if edit_action == 'keyboard':
            edited = results[0]
            assert len(edited) == len(initial) + 1
        elif edit_action == 'backspace':
            edited = initial[:-1]
        else:
            edited = initial + '-edit' if edit_action in ('typing', 'paste') else '-path'
        assert results == [edited, initial, edited]
        assert selected == (edited if accept else None)
    finally:
        parent.close()


def test_dynamic_entry_destruction_preserves_existing_variable():
    import gc
    import tkinter as tk
    from src.gui.text_shortcuts import prepare_text_widget

    window = sg.Window('variable-owner', [[sg.Text('Parent')]], finalize=True)
    try:
        original = tk.StringVar(master=window.TKroot, value='keep')
        entry = tk.Entry(window.TKroot, textvariable=original)
        prepare_text_widget(entry)
        entry.insert('end', '-edit')
        assert original.get() == 'keep-edit'
        entry.destroy()
        del entry
        gc.collect()
        assert original.get() == 'keep-edit'
        original.set('still-owned')
        assert original.get() == 'still-owned'
    finally:
        window.close()


def test_existing_variable_trace_reads_global_value_inside_tcl_procedure():
    import tkinter as tk
    from src.gui.text_shortcuts import _VariableReference

    interpreter = tk.Tcl()
    variable = tk.StringVar(interpreter, value='original')
    reference = _VariableReference(interpreter, str(variable))
    changes = []
    trace = reference.trace_add('write', lambda *_: changes.append(reference.get()))
    try:
        interpreter.eval(f'proc change_value {{}} {{set ::{variable} changed}}; change_value')
        assert variable.get() == 'changed'
        assert changes == ['changed']
    finally:
        reference.trace_remove('write', trace)
        interpreter.eval('rename change_value {}')


def test_existing_variable_reference_updates_global_not_shadowing_local():
    import tkinter as tk
    from src.gui.text_shortcuts import _VariableReference

    interpreter = tk.Tcl()
    variable = tk.StringVar(interpreter, value='original')
    reference = _VariableReference(interpreter, str(variable))
    command = interpreter.register(lambda: reference.set('changed'))
    try:
        local = interpreter.eval(f'proc change_value {{}} {{set {variable} local; {command}; set {variable}}}; change_value')
        assert local == 'local'
        assert variable.get() == 'changed'
    finally:
        interpreter.deletecommand(command)
        interpreter.eval('rename change_value {}')


def test_repeated_path_popup_lifecycle_preserves_parent_field(popup_watchdog, monkeypatch):
    import tkinter as tk

    parent = sg.Window('parent', [[sg.Input('parent', key='-PARENT-')]], finalize=True)
    results = []
    try:
        install_text_shortcuts(parent)
        for index, picker in enumerate(('popup_get_file', 'popup_get_folder', 'popup_get_file')):
            initial = f'path-{index}'

            def edit_and_close():
                def descendants(widget):
                    for child in widget.winfo_children():
                        yield child
                        yield from descendants(child)
                entry = next(widget for widget in descendants(parent.TKroot._root())
                             if isinstance(widget, tk.Entry) and widget.get() == initial)
                popup_root = entry.winfo_toplevel()
                try:
                    popup_root.update()
                    entry.icursor('end')
                    entry.tk.call('::tk::EntryInsert', str(entry), '-edit')
                    handle_control_keypress(SimpleNamespace(widget=entry, keycode=90))
                    results.append(entry.get())
                finally:
                    button = next(widget for widget in descendants(popup_root)
                                  if isinstance(widget, tk.Button) and widget.cget('text') == 'Ok')
                    button.invoke()

            original_read = sg.Window.read
            scheduled = []
            def read_popup(window, *args, **kwargs):
                # Finalize may process timers before popup_get_file enters its
                # actual read loop. An early Ok can be lost on slower Tk builds.
                if window.Title == 'Choose' and not args and not kwargs and not scheduled:
                    scheduled.append(True)
                    if window.TKroot is None:
                        window.finalize()
                    window.TKroot.after(50, edit_and_close)
                return original_read(window, *args, **kwargs)
            monkeypatch.setattr(sg.Window, 'read', read_popup)
            with popup_watchdog(parent):
                assert getattr(sg, picker)('Choose', default_path=initial) == initial
            monkeypatch.setattr(sg.Window, 'read', original_read)
        assert results == ['path-0', 'path-1', 'path-2']
        entry = parent['-PARENT-'].Widget
        entry.tk.call('::tk::EntryInsert', str(entry), '-edit')
        handle_control_keypress(SimpleNamespace(widget=entry, keycode=90))
        assert entry.get() == 'parent'
        assert parent['-PARENT-'].TKStringVar.get() == 'parent'
    finally:
        parent.close()


def test_popup_watchdog_closes_unhandled_dialog(popup_watchdog):
    parent = sg.Window('parent', [[sg.Text('Parent')]], finalize=True)
    try:
        with pytest.raises(TimeoutError, match='диалог'):
            with popup_watchdog(parent, timeout_ms=1000):
                sg.popup_get_file('Unattended test dialog', default_path='initial')
    finally:
        parent.close()
