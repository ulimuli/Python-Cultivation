"""One bounded refresh job for the visible read-only management panel.

Only committed world states are rendered. Draft editors and the aperture's
incremental renderer keep their own views. Selection and scroll survive refresh.
"""
import tkinter as tk
from tkinter import ttk


def manager(game):
    if '_live_panels' not in game.__dict__:game._live_panels=LivePanels(game)
    return game._live_panels


class LivePanels:
    def __init__(self,game):
        self.game=game;self.job=None;self.owner=None;self.callback=None
        self.kind=None;self.stamp=None;self.rendering=False;self.closed=False
        self.attach_job=None

    def watch(self,kind,callback):
        if self.closed:return
        if self.rendering:
            self.kind=kind;self.callback=callback
            return
        self.unwatch()
        self.kind=kind;self.callback=callback
        self.owner=getattr(self.game.inv,'canvas',None) if kind=='inventory' else getattr(self.game,'overlay',None)
        self.stamp=self.signature();self.job=self.game.root.after(750,self.refresh)

    def created(self,title,owner):
        methods={'CHARACTER':'show_character','INVENTORY · CARE':'show_gu','PERSONAL JOURNAL':'show_journal','AWAKENING':'show_academy',
                 'JOURNAL':'show_journal','GROUPS &':'show_teams','CLAN MISSION':'show_missions',
                 'REGIONAL CITIES':'show_caravans','CLAN CONTRIBUTION':'show_clan_exchange','CLANS &':'sects'}
        method=next((name for prefix,name in methods.items() if title.startswith(prefix)),None)
        prices=title.startswith('LOCAL RESOURCE PRICES')
        if prices:method='prices'
        if method is None:return
        def callback():
            if prices:
                from gameplay_ui import prices_panel
                prices_panel(self.game)
            else:getattr(self.game,method)()
        def attach():
            if (not self.closed and owner.winfo_exists() and self.game.overlay is owner and self.owner is not owner):
                self.watch(method,callback)
        if self.attach_job is not None:
            try:self.game.root.after_cancel(self.attach_job)
            except tk.TclError:pass
        def attached():
            self.attach_job=None
            attach()
        self.attach_job=self.game.root.after_idle(attached)

    def unwatch(self):
        if self.rendering:return
        if self.job is not None:
            try:self.game.root.after_cancel(self.job)
            except tk.TclError:pass
        self.job=None;self.owner=None;self.callback=None;self.stamp=None

    def signature(self):
        g=self.game;gu=getattr(g,'gu',None);active=getattr(g.missions,'active',None) or {}
        state=g.clans or {};entry=state.get('records',{}).get(state.get('member'),{})
        return (g.loc_sys.economy_time//60,g.rea,round(g.cue,3),g.loc_sys.primeval_stones,
                g.academy['status'],g.academy['lesson'],len(gu.state['worms']) if gu else 0,
                active.get('id'),active.get('work_done'),entry.get('relation'),entry.get('contribution'),
                tuple((i['item'],i['amount']) for i in g.user_items) if self.kind=='inventory' else None)

    @staticmethod
    def widgets(parent):
        for child in parent.winfo_children():
            yield child
            yield from LivePanels.widgets(child)

    def snapshot(self):
        saved=[]
        for widget in self.widgets(self.owner):
            if isinstance(widget,ttk.Treeview):
                saved.append(('tree',widget.focus(),widget.selection(),widget.yview()))
            elif isinstance(widget,ttk.Notebook):saved.append(('book',widget.index(widget.select()) if widget.select() else 0))
            elif isinstance(widget,tk.Canvas) and 'scrollregion' in widget.keys():saved.append(('scroll',widget.xview(),widget.yview()))
        return saved

    def restore(self,saved):
        buckets={kind:iter([row for row in saved if row[0]==kind]) for kind in ('tree','book','scroll')}
        for widget in self.widgets(self.owner):
            kind='tree' if isinstance(widget,ttk.Treeview) else 'book' if isinstance(widget,ttk.Notebook) else 'scroll' if isinstance(widget,tk.Canvas) else None
            row=next(buckets[kind],None) if kind else None
            if row is None:continue
            if kind=='tree':
                if row[1] and widget.exists(row[1]):widget.focus(row[1])
                selected=[value for value in row[2] if widget.exists(value)]
                if selected:widget.selection_set(selected)
                if row[3]:widget.yview_moveto(row[3][0])
            elif kind=='book':
                if row[1]<len(widget.tabs()):widget.select(row[1])
            elif kind=='scroll':
                if row[1]:widget.xview_moveto(row[1][0])
                if row[2]:widget.yview_moveto(row[2][0])

    def refresh(self):
        self.job=None
        if self.closed or self.owner is None or not self.owner.winfo_exists():self.unwatch();return
        g=self.game
        if not g.time_busy():
            focused=g.root.focus_get()
            editing=focused is not None and focused.winfo_class() in ('TEntry','Entry','TCombobox','TSpinbox','Spinbox')
            if focused is not None and focused.winfo_class()=='Text':editing=str(focused.cget('state'))!='disabled'
            signature=self.signature()
            if signature!=self.stamp and not editing:
                saved=self.snapshot();callback=self.callback;self.rendering=True
                try:
                    callback()
                    self.owner=getattr(g.inv,'canvas',None) if self.kind=='inventory' else g.overlay
                    self.restore(saved);self.stamp=self.signature()
                finally:self.rendering=False
        if not self.closed and self.owner is not None:self.job=g.root.after(750,self.refresh)

    def close(self):
        self.unwatch();self.closed=True
        if self.attach_job is not None:
            try:self.game.root.after_cancel(self.attach_job)
            except tk.TclError:pass
            self.attach_job=None
