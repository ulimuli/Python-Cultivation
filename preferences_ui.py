"""Shared, validated preferences for the title menu and a running game."""
from dataclasses import replace
import tkinter as tk
from tkinter import ttk, colorchooser

from app_settings import AppSettings, WINDOW_MODES, WINDOW_SIZES, UI_THEMES, MAP_DETAILS, save_settings


BOOLEAN_FIELDS=('high_contrast','show_outliner','map_hints','pause_on_menus','pause_on_gu','confirm_exit')
EXTRA_FIELDS=('window_mode','window_size','ui_scale','ui_theme','accent_color','background_color',
              *BOOLEAN_FIELDS,'autosave_days','default_speed')


def add_tabs(parent,variables,settings,include_map=False):
    """Each page fits the minimum desktop window; no duplicate settings model."""
    root=parent.winfo_toplevel()
    for name in EXTRA_FIELDS: variables[name]=tk.StringVar(root,value=str(getattr(settings,name)))
    display=ttk.Frame(parent,padding=15);colors=ttk.Frame(parent,padding=15);gameplay=ttk.Frame(parent,padding=15)
    for page,name in ((display,'Display'),(colors,'Appearance'),(gameplay,'Gameplay')):
        parent.add(page,text=name);page.columnconfigure(1,weight=1)
    def field(page,row,label,name,values=None,limits=None):
        ttk.Label(page,text=label).grid(row=row,column=0,sticky='w',padx=(0,12),pady=8)
        if values: widget=ttk.Combobox(page,textvariable=variables[name],values=values,state='readonly',width=21)
        elif limits:widget=ttk.Spinbox(page,textvariable=variables[name],from_=limits[0],to=limits[1],increment=5,width=21)
        else:widget=ttk.Entry(page,textvariable=variables[name],width=21)
        widget.grid(row=row,column=1,sticky='ew',pady=8)
        return widget
    def check(page,row,label,name):
        ttk.Checkbutton(page,text=label,variable=variables[name],onvalue='True',offvalue='False').grid(
            row=row,column=0,columnspan=2,sticky='w',pady=8)
    field(display,0,'Window mode', 'window_mode',WINDOW_MODES)
    field(display,1,'Windowed resolution','window_size',WINDOW_SIZES)
    field(display,2,'Interface scale (%)','ui_scale',limits=(75,175))
    ttk.Label(display,text='F11 / Alt+Enter toggles fullscreen. Windowed size is clamped to your display.\n'
                          'UI scale changes menus; map zoom stays independent.',wraplength=590).grid(
        row=3,column=0,columnspan=2,sticky='w',pady=8)
    if include_map:
        for name in ('map_font_size','map_detail'):variables[name]=tk.StringVar(root,value=str(getattr(settings,name)))
        field(display,4,'Starting map letter size','map_font_size',limits=(6,32))
        field(display,5,'Distant map detail','map_detail',tuple(MAP_DETAILS))
    field(colors,0,'Interface theme','ui_theme',UI_THEMES)
    for row,label,name in ((1,'Accent color','accent_color'),(2,'Background color','background_color')):
        field(colors,row,label,name)
        def choose(key=name):
            initial=variables[key].get() or '#ceb37b'
            try:root.winfo_rgb(initial)
            except tk.TclError:initial='#ceb37b'
            color=colorchooser.askcolor(color=initial,parent=root,title='Choose interface color')[1]
            if color:variables[key].set(color)
        ttk.Button(colors,text='Choose…',command=choose).grid(row=row,column=2,padx=(8,0))
    ttk.Label(colors,text='Use #RRGGBB, or leave blank to use the theme. Text contrast follows the background.',
              wraplength=590).grid(row=3,column=0,columnspan=3,sticky='w',pady=8)
    check(colors,4,'High contrast text and borders','high_contrast')
    check(colors,5,'Show activity outliner','show_outliner')
    check(colors,6,'Show map legend and hints','map_hints')
    check(gameplay,0,'Pause when opening menus','pause_on_menus')
    check(gameplay,1,'Pause when Gu need feeding','pause_on_gu')
    check(gameplay,2,'Ask about saving before leaving','confirm_exit')
    field(gameplay,3,'Autosave interval (game days; 0 = off)','autosave_days',('0','7','30'))
    field(gameplay,4,'Starting time speed','default_speed',('1','2','3','4','5'))
    ttk.Label(gameplay,text='Autosaves use a separate file and write in the background after a complete world step.\n'
                           'Loaded games always start paused.',wraplength=590).grid(row=5,column=0,columnspan=2,sticky='w',pady=8)


def extra_values(variables):
    values={name:variables[name].get().strip() for name in EXTRA_FIELDS}
    for name in ('ui_scale','autosave_days','default_speed'):
        try:values[name]=int(values[name])
        except ValueError:raise ValueError(name.replace('_',' ').capitalize()+' must be a whole number.') from None
    for name in BOOLEAN_FIELDS:
        if values[name] not in ('True','False'):raise ValueError('Invalid checkbox: '+name)
        values[name]=values[name]=='True'
    return values


def game_settings(game):
    panel=game.open_overlay('SETTINGS')
    footer=ttk.Frame(panel);footer.pack(side='bottom',fill='x',pady=8)
    error=ttk.Label(footer,text='',wraplength=650);error.pack(fill='x',pady=4)
    row=ttk.Frame(footer);row.pack(fill='x')
    tabs=ttk.Notebook(panel);tabs.pack(fill='both',expand=True,pady=8)
    variables={};add_tabs(tabs,variables,game.display_settings,include_map=True)
    game.settings_vars=variables
    def defaults():
        default=AppSettings()
        for name,var in variables.items():var.set(str(getattr(default,name)))
    def apply():
        try:
            values=extra_values(variables)
            values.update(map_font_size=int(variables['map_font_size'].get()),map_detail=variables['map_detail'].get())
            settings=replace(game.display_settings,**values)
            path=game.controller.settings_path if game.controller is not None else getattr(game,'settings_path',None)
            if path is None:
                from saves import SAVE_DIR
                path=SAVE_DIR/'settings.json'
            save_settings(path,settings)
        except (ValueError,OSError) as exc:error.configure(text=str(exc));return
        game.apply_display_settings(settings)
        game.close_overlay()
    ttk.Button(row,text='Apply and close',command=apply,style='Primary.TButton').pack(side='left',padx=3)
    ttk.Button(row,text='Restore defaults',command=defaults).pack(side='left',padx=3)
    ttk.Button(row,text='Cancel',command=game.close_overlay).pack(side='right',padx=3)

