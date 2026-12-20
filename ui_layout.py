"""Small scrollable panels that keep controls reachable with large UI fonts."""
import tkinter as tk
from tkinter import ttk

from ui_bindings import bind_owned, release_owned


class ScrollPane(ttk.Frame):
    def __init__(self,parent,height=360,horizontal=False):
        super().__init__(parent)
        self.horizontal=horizontal
        self._content_size=None
        self._bar_visible={'x':False,'y':False}
        self._layout_watch=None
        self.rowconfigure(0,weight=1);self.columnconfigure(0,weight=1)
        theme=getattr(self.winfo_toplevel(),'_gu_theme',None)
        self.canvas=tk.Canvas(self,width=1,height=height,highlightthickness=0,borderwidth=0,
                              background=theme.colors['panel'] if theme else '#1b2922')
        self.canvas._gu_ui_canvas=True
        self.canvas.grid(row=0,column=0,sticky='nsew')
        self.scroll=ttk.Scrollbar(self,command=self.canvas.yview)
        self.scroll.grid(row=0,column=1,sticky='ns')
        self.scroll.grid_remove()
        self.canvas.configure(yscrollcommand=self._vertical_view)
        self.horizontal_scroll=ttk.Scrollbar(self,orient='horizontal',command=self.canvas.xview)
        self.horizontal_scroll.grid(row=1,column=0,sticky='ew')
        self.horizontal_scroll.grid_remove()
        self.canvas.configure(xscrollcommand=self._horizontal_view)
        self.content=ttk.Frame(self.canvas)
        self.window=self.canvas.create_window(0,0,window=self.content,anchor='nw')
        self.canvas.bind('<Configure>',self._resize)
        self.content.bind('<Configure>',self._contents)
        self.bind('<Map>',self._mapped,add='+')
        self.bind('<Unmap>',self._unmapped,add='+')
        bind_owned(self,self.winfo_toplevel(),'<MouseWheel>',self._wheel)
        self.bind('<Destroy>',self._destroyed,add='+')

    def _resize(self,event):
        self._contents()

    def _set_bar(self,axis,bar,first,last):
        bar.set(first,last)
        needed=(float(first)>1e-6 or float(last)<1-1e-6) and (axis=='y' or self.horizontal)
        if needed!=self._bar_visible[axis]:
            self._bar_visible[axis]=needed
            if needed:bar.grid()
            else:bar.grid_remove()

    def _vertical_view(self,first,last):
        self._set_bar('y',self.scroll,first,last)

    def _horizontal_view(self,first,last):
        self._set_bar('x',self.horizontal_scroll,first,last)

    def _mapped(self,event):
        if event.widget is self:self._watch_layout()

    def _unmapped(self,event):
        if event.widget is self:self._cancel_watch()

    def _watch_layout(self):
        self._cancel_watch()
        if self.winfo_ismapped():
            # The canvas holds its child at the viewport size. A change in
            # requested size can therefore leave actual size unchanged and
            # emit no Configure event. This cheap local check catches it.
            self._contents()
            self._layout_watch=self.after(250,self._watch_layout)

    def _cancel_watch(self):
        if self._layout_watch is not None:
            try:self.after_cancel(self._layout_watch)
            except tk.TclError:pass
            self._layout_watch=None

    def _contents(self,event=None):
        height=max(self.content.winfo_reqheight(),self.canvas.winfo_height())
        width=max(1,self.canvas.winfo_width(),self.content.winfo_reqwidth() if self.horizontal else 1)
        if self._content_size!=(width,height):
            yview=self.canvas.yview();xview=self.canvas.xview()
            at_bottom=yview[0]>0 and yview[1]>=.99999
            at_right=xview[0]>0 and xview[1]>=.99999
            self._content_size=width,height
            self.canvas.itemconfigure(self.window,width=width,height=height)
            self.canvas.configure(scrollregion=(0,0,width,height))
            if at_bottom:self.canvas.yview_moveto(1)
            if at_right:self.canvas.xview_moveto(1)

    def _wheel(self,event):
        if event.state&4:return
        widget=event.widget
        if not str(widget).startswith(str(self)+'.'):return
        if widget.winfo_class() in ('Text','Treeview','Listbox','TCombobox','TSpinbox'):return
        if self.content.winfo_reqheight()>self.canvas.winfo_height():
            self.canvas.yview_scroll(-1 if event.delta>0 else 1,'units')
            return 'break'

    def _destroyed(self,event):
        if event.widget is self:
            self._cancel_watch()
            release_owned(self)
