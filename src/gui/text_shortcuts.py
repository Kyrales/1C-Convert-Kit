"""Общие сочетания клавиш для текстовых полей GUI."""

import tkinter as tk
from tkinter import ttk


class _VariableReference:
    """Доступ к существующей Tcl-переменной без владения её временем жизни."""

    def __init__(self, widget, name):
        self.widget = widget
        self.name = name if name.startswith('::') else '::' + name

    def get(self):
        return str(self.widget.tk.globalgetvar(self.name))

    def set(self, value):
        self.widget.tk.globalsetvar(self.name, value)

    def trace_add(self, mode, callback):
        command = self.widget.register(callback)
        self.widget.tk.call('trace', 'add', 'variable', self.name, mode, command)
        return command

    def trace_remove(self, mode, command):
        self.widget.tk.call('trace', 'remove', 'variable', self.name, mode, command)
        self.widget.deletecommand(command)


class _EntryHistory:
    """История для Entry: в отличие от Text, Tk не предоставляет ей undo."""

    def __init__(self, widget, variable):
        self.widget = widget
        self.variable = variable
        self.states = [variable.get()]
        self.redo_states = []
        self.restoring = False
        self.trace_id = variable.trace_add('write', self._changed)
        widget.bind('<Destroy>', self._destroyed, add='+')

    def _destroyed(self, event):
        if event.widget is self.widget:
            self.variable.trace_remove('write', self.trace_id)

    def _changed(self, *_args):
        if self.restoring:
            return
        value = self.variable.get()
        if value != self.states[-1]:
            self.states.append(value)
            del self.states[:-101]
            self.redo_states.clear()

    def _restore(self, value):
        self.restoring = True
        try:
            self.variable.set(value)
            self.widget.icursor('end')
        finally:
            self.restoring = False

    def undo(self):
        if len(self.states) > 1:
            self.redo_states.append(self.states.pop())
            self._restore(self.states[-1])

    def redo(self):
        if self.redo_states:
            value = self.redo_states.pop()
            self.states.append(value)
            self._restore(value)


def handle_control_keypress(event):
    """Обрабатывает Ctrl+букву, включая русскую раскладку Windows."""
    keycode = getattr(event, 'keycode', None)
    keysym = str(getattr(event, 'keysym', '')).lower()
    keysym = {
        'cyrillic_ef': 'a', 'ф': 'a', 'cyrillic_es': 'c', 'с': 'c',
        'cyrillic_em': 'v', 'м': 'v', 'cyrillic_che': 'x', 'ч': 'x',
        'cyrillic_en': 'y', 'н': 'y', 'cyrillic_ya': 'z', 'я': 'z',
    }.get(keysym, keysym)
    actions = {65: 'select', 67: 'copy', 86: 'paste', 88: 'cut',
               89: 'redo', 90: 'undo'}
    action = actions.get(keycode) or {
        'a': 'select', 'c': 'copy', 'v': 'paste', 'x': 'cut',
        'y': 'redo', 'z': 'undo',
    }.get(keysym)
    if action is None:
        return None

    widget = event.widget
    try:
        if action == 'select' and hasattr(widget, 'select_range'):
            widget.select_range(0, 'end')
        elif action in ('undo', 'redo') and hasattr(widget, '_convert_kit_entry_history'):
            if str(widget.cget('state')) == 'normal':
                getattr(widget._convert_kit_entry_history, action)()
        elif action in ('paste', 'cut', 'undo', 'redo') and str(widget.cget('state')) != 'normal':
            pass
        else:
            widget.event_generate('<<{}>>'.format({
                'select': 'SelectAll', 'copy': 'Copy', 'paste': 'Paste',
                'cut': 'Cut', 'undo': 'Undo', 'redo': 'Redo',
            }[action]))
    except tk.TclError:
        pass
    return 'break'


def prepare_text_widget(widget, variable=None):
    """Подключает сочетания к одному Tk виджету без повторной установки."""
    if getattr(widget, '_convert_kit_shortcuts', False):
        return
    if isinstance(widget, tk.Text):
        if str(widget.cget('state')) == 'normal':
            widget.configure(undo=True, maxundo=100)
    elif isinstance(widget, (tk.Entry, ttk.Entry)):
        if not isinstance(widget, ttk.Combobox) and variable is None:
            variable_name = str(widget.cget('textvariable'))
            if variable_name:
                variable = _VariableReference(widget, variable_name)
            else:
                variable = tk.StringVar(master=widget, value=widget.get())
                widget.configure(textvariable=variable)
        if not isinstance(widget, ttk.Combobox):
            widget._convert_kit_entry_history = _EntryHistory(widget, variable)
    else:
        return
    widget.bind('<Control-KeyPress>', handle_control_keypress)
    widget._convert_kit_shortcuts = True


def install_text_shortcuts(window):
    """Подключает текстовые сочетания ко всем полям окна FreeSimpleGUI."""
    root = window.TKroot._root()
    if not getattr(root, '_convert_kit_shortcuts_map_binding', None):
        root._convert_kit_shortcuts_map_binding = root.bind_all(
            '<Map>', lambda event: prepare_text_widget(event.widget), add='+'
        )
    for element in window.AllKeysDict.values():
        widget = getattr(element, 'Widget', None)
        if widget is not None:
            prepare_text_widget(widget, getattr(element, 'TKStringVar', None))
