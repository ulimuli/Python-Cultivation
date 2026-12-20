"""Own Tk event callbacks so retired sessions can release their Tcl commands."""
from tkinter import TclError


def bind_owned(owner, widget, sequence, callback, add=None):
    """Replace this owner's callback while retaining other owners' bindings.

    Tk's plain ``unbind(sequence)`` clears the event script but leaves its
    registered Python callback alive. Keep the returned command ID so replacing
    or retiring a session can remove that command as well.
    """
    bindings = getattr(owner, '_ui_bindings', None)
    if bindings is None:
        bindings = owner._ui_bindings = {}
    # Register before releasing the previous callback. Tk derives command names
    # from Python object IDs; freeing first can reuse that ID for the new command.
    ident = widget.bind(sequence, callback, add='+' if add is None else add)
    unbind_owned(owner, widget, sequence)
    bindings[widget, sequence] = ident
    return ident


def unbind_owned(owner, widget, sequence):
    """Remove only this owner's callback; tolerate an already destroyed widget."""
    bindings = getattr(owner, '_ui_bindings', None)
    if not bindings:
        return
    ident = bindings.pop((widget, sequence), None)
    if ident is None:
        return
    try:
        widget.unbind(sequence, ident)
    except TclError:
        # Destroying a widget/interpreter has already disposed its commands.
        pass


def release_owned(owner):
    """Detach all registered callbacks belonging to a completed UI session."""
    bindings = getattr(owner, '_ui_bindings', None)
    if bindings:
        for widget, sequence in list(bindings):
            unbind_owned(owner, widget, sequence)
