"""A single palette and named fonts; no theme work on the map-rendering path."""
import tkinter as tk
from tkinter import ttk, font as tkfont


PALETTES = {
    'Jade': ('#111c18','#1b2922','#e5e4d3','#aab8a8','#415346','#ceb37b'),
    'Obsidian': ('#141517','#232428','#eeece3','#b4b5b8','#45474c','#d4b786'),
    'Parchment': ('#e9e4d7','#f5f0e4','#303a30','#5c6557','#b6b7a4','#795628'),
    'Midnight': ('#111923','#1b2938','#e3e7e8','#a9b8c8','#41566b','#9cc4d5'),
}


def rgb(color): return tuple(int(color[i:i+2],16) for i in (1,3,5))


def mix(a,b,weight):
    return '#'+''.join(f'{round(x*(1-weight)+y*weight):02x}' for x,y in zip(rgb(a),rgb(b)))


def contrast(color):
    values = [v/255 for v in rgb(color)]
    light = sum(weight*(v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4)
                for v,weight in zip(values,(.2126,.7152,.0722)))
    return '#17201b' if light > .35 else '#f0f0e6'


class UiTheme:
    def __init__(self,root):
        self.root=root
        self.style=ttk.Style(root)
        self.style.theme_use('clam')
        self.fonts={}
        root.bind('<Destroy>',self._destroyed,add='+')

    def _destroyed(self,event):
        if event.widget is self.root:
            # Release named Font objects on Tk's owning thread even if a
            # finished render job still retains the retired game for a moment.
            self.fonts.clear()

    def apply(self,settings):
        bg,panel,fg,muted,border,accent=PALETTES[settings.ui_theme]
        if settings.background_color:
            bg=settings.background_color
            fg=contrast(bg)
            panel=mix(bg,fg,.065)
            muted=mix(bg,fg,.7)
            border=mix(bg,fg,.25)
        accent=settings.accent_color or accent
        if settings.high_contrast:
            fg=contrast(panel); muted=fg; border=mix(panel,fg,.6)
        self.colors=dict(bg=bg,panel=panel,fg=fg,muted=muted,border=border,accent=accent,
                         selected=mix(panel,accent,.22),accent_text=contrast(accent))
        scale=settings.ui_scale/100
        for name,family,size in (('GuText','Segoe UI',10),('GuSmall','Segoe UI',9),
                                 ('GuTitle','Georgia',17),('GuMetric','Georgia',30),('GuArt','Consolas',10)):
            if name not in self.fonts:
                self.fonts[name]=tkfont.Font(self.root,name=name,family=family,size=max(8,round(size*scale)))
            else: self.fonts[name].configure(size=max(8,round(size*scale)))
        c=self.colors; s=self.style
        s.configure('.',background=panel,foreground=fg,font='GuText',bordercolor=border,
                    lightcolor=border,darkcolor=border,troughcolor=bg,selectbackground=c['selected'],selectforeground=fg)
        for style in ('TFrame','TLabel','TLabelframe','TLabelframe.Label','TNotebook','TNotebook.Tab'):
            s.configure(style,background=panel,foreground=fg)
        s.configure('TButton',padding=(8,5),background=panel,foreground=fg,borderwidth=1)
        s.map('TButton',background=[('active',c['selected']),('pressed',bg)],foreground=[('disabled',muted)])
        s.configure('Primary.TButton',background=c['selected'],bordercolor=accent)
        s.configure('Nav.TButton',padding=(7,6),borderwidth=0)
        s.configure('TCheckbutton',background=panel,foreground=fg)
        s.map('TCheckbutton',background=[('active',c['selected'])])
        s.configure('Toolbutton',padding=4,background=panel)
        s.map('Toolbutton',background=[('selected',c['selected']),('active',c['selected'])],foreground=[('selected',accent)])
        for style in ('TEntry','TCombobox','TSpinbox'):
            s.configure(style,fieldbackground=bg,foreground=fg,insertcolor=fg,arrowcolor=accent)
            s.map(style,fieldbackground=[('readonly',bg)],foreground=[('readonly',fg)])
        s.configure('Treeview',background=bg,fieldbackground=bg,foreground=fg,rowheight=round(25*scale),font='GuText')
        s.configure('Treeview.Heading',background=panel,foreground=accent,font='GuSmall',padding=(5,6))
        s.map('Treeview',background=[('selected',c['selected'])],foreground=[('selected',fg)])
        s.configure('TNotebook.Tab',padding=(12,7))
        s.map('TNotebook.Tab',background=[('selected',c['selected'])],foreground=[('selected',accent)])
        s.configure('TProgressbar',background=accent,troughcolor=bg,borderwidth=0)
        for orientation in ('Vertical','Horizontal'):
            scrollbar=orientation+'.TScrollbar'
            s.configure(scrollbar,background=border,troughcolor=bg,bordercolor=bg,
                        lightcolor=border,darkcolor=border,arrowcolor=muted,
                        borderwidth=0,arrowsize=max(9,round(11*scale)))
            s.map(scrollbar,background=[('pressed',accent),('active',mix(border,accent,.35))],
                  arrowcolor=[('active',fg)])
        s.configure('Title.TLabel',font='GuTitle',foreground=fg)
        s.configure('Muted.TLabel',font='GuSmall',foreground=muted)
        s.configure('Accent.TLabel',foreground=accent)
        s.configure('ApertureMetric.TLabel',font='GuMetric',foreground=fg)
        s.configure('ApertureRank.TLabel',font='GuTitle',foreground=accent)
        s.configure('ApertureCaption.TLabel',background=bg,foreground=muted,font='GuSmall')
        s.configure('ApertureCard.TFrame',background=panel,bordercolor=mix(border,accent,.28))
        s.configure('Shell.TFrame',background=bg)
        self.root.configure(background=bg)
        for cls in ('Text','Listbox','Menu','Button','Label','Radiobutton','Checkbutton','Entry','Spinbox',
                    'TEntry','TCombobox','TSpinbox'):
            self.root.option_add(f'*{cls}.font','GuText')
        for pattern,value in (('*Text.background',bg),('*Text.foreground',fg),
                              ('*Text.insertBackground',fg),('*Listbox.background',bg),('*Listbox.foreground',fg),
                              ('*Listbox.selectBackground',c['selected']),('*Listbox.selectForeground',fg),
                              ('*Menu.background',panel),('*Menu.foreground',fg),('*Menu.activeBackground',c['selected'])):
            self.root.option_add(pattern,value)
        self.root.option_add('*TCombobox*Listbox.background',bg)
        self.root.option_add('*TCombobox*Listbox.foreground',fg)
        self.settings=settings

    def restyle(self,parent):
        """Run on menu creation/settings changes only, never on camera movement."""
        c=self.colors
        for widget in parent.winfo_children():
            apply_theme=getattr(widget,'_apply_gu_theme',None)
            if callable(apply_theme):apply_theme(c)
            if getattr(widget,'_preserve_palette',False) or hasattr(widget,'_map_zoom_controller'): continue
            cls=widget.winfo_class()
            try:
                if cls in ('Text','Listbox'):
                    widget.configure(background=c['bg'],foreground=c['fg'])
                    if cls=='Text':widget.configure(insertbackground=c['fg'])
                elif cls in ('Frame','Label','Radiobutton','Checkbutton','Button'):
                    opts={'background':c['panel']}
                    if cls!='Frame': opts['foreground']=c['fg']
                    if cls in ('Radiobutton','Checkbutton'): opts.update(selectcolor=c['selected'],activebackground=c['selected'])
                    widget.configure(**opts)
                elif cls=='Canvas' and getattr(widget,'_gu_ui_canvas',False):
                    widget.configure(background=c['panel'])
                elif cls=='Menu':
                    widget.configure(background=c['panel'],foreground=c['fg'],
                                     activebackground=c['selected'],activeforeground=c['fg'])
                if cls in ('Text','TLabel','Label'):
                    if not str(widget.cget('font')):continue
                    original=getattr(widget,'_gu_original_font',None)
                    if original is None:
                        original=tkfont.Font(self.root,font=widget.cget('font')).actual()
                        widget._gu_original_font=original
                    # Named fonts already scale centrally. Explicit legacy art
                    # and headings keep their family and scale once per apply.
                    if str(widget.cget('font')) not in self.fonts:
                        size=max(8,round(abs(original['size'])*self.settings.ui_scale/100))
                        widget.configure(font=(original['family'],size,original['weight']))
            except tk.TclError: pass
            self.restyle(widget)


def theme_for(root,settings):
    theme=getattr(root,'_gu_theme',None)
    if theme is None: root._gu_theme=theme=UiTheme(root)
    theme.apply(settings)
    return theme


def apply_window(root,settings):
    """Clamp windowed size to the display; fullscreen and zoom retain its mode."""
    root.attributes('-fullscreen',False)
    root.state('normal')
    width,height=map(int,settings.window_size.split('x'))
    width=min(width,max(760,root.winfo_screenwidth()-32))
    height=min(height,max(600,root.winfo_screenheight()-80))
    root.geometry(f'{width}x{height}')
    if settings.window_mode=='Fullscreen': root.attributes('-fullscreen',True)
    elif settings.window_mode=='Maximized':
        try: root.state('zoomed')
        except tk.TclError: root.geometry(f'{root.winfo_screenwidth()}x{root.winfo_screenheight()-60}')


def configure_dpi():
    """Request Windows' per-monitor scaling before creating an app-owned Tk."""
    import sys
    if sys.platform=='win32':
        import ctypes
        try:ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError,OSError):pass
