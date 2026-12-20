"""Existing Location drawers for real local contracts and wilderness visits.

These panels read the canonical ledgers.  Accepting a notice delegates to the
mission system; travel and completion stay with Loc_sys's ordinary action hooks.
No map inspection creates a resident, a reward, or another mission.
"""
import math
from simulation_time import time_action
import tkinter as tk
from tkinter import ttk

from village_missions import ident_from_place, mission_sites, resolve_site, site_for_place


def _amount(value):
    return f'{value:,.0f}' if value == int(value) else f'{value:,.2f}'


def _deadline(deadline, now):
    if not math.isfinite(deadline):
        return 'No active deadline'
    seconds = max(0, int(deadline-now))
    if deadline <= now:
        return 'Deadline reached'
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes = seconds//60
    return 'Due in '+(' '.join(value for value in
                              (f'{days}d' if days else '', f'{hours}h' if hours else '',
                               f'{minutes}m' if minutes or not days and not hours else '') if value))


def _serial(ident):
    if type(ident) is int:
        return ident
    try:
        return int(str(ident).rsplit('/', 1)[-1])
    except (TypeError, ValueError):
        return None


def _person(population, ident):
    serial = _serial(ident)
    person = population.resident(serial) if serial is not None else None
    # A serial from a different clan is never a substitute for the actual host.
    return person if person and (type(ident) is int or '/' not in str(ident)
                                 or person['id'] == ident) else None


class VillageLocationPanels:
    """Location-only UI mixin; all widgets belong to the existing service drawer."""

    def _local_panel(self, title):
        self.activity_panel(title)
        frame = ttk.Frame(self.acf, padding=7)
        frame.pack(fill='both', expand=True)
        return frame

    @staticmethod
    def _local_text(parent, content, *, height=15):
        holder = ttk.Frame(parent)
        holder.pack(fill='both', expand=True, pady=(0, 6))
        text = tk.Text(holder, wrap='word', width=40, height=height,
                       relief='flat', borderwidth=0, padx=4, pady=4)
        scroll = ttk.Scrollbar(holder, orient='vertical', command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        text.insert('1.0', content)
        text.configure(state='disabled')
        return text

    def _local_message(self, message):
        if message:
            self.logger.insert('end', str(message).rstrip()+'\n')
            self.logger.see('end')

    def _local_find_resident(self, serial):
        view = getattr(self, 'village_view', None)
        if view is not None and view.select_resident(serial):
            self.hide_location_services()

    def local_mission_hall(self):
        tribe = self.selected_clan()
        if tribe and self.cur_col == tribe['name'] and self.cur_plc == 'Mission Board' and not self.ttt:
            self.game.missions.board()
        self.show_local_missions()

    def show_local_missions(self, tupleids=None):
        """Browse cached notices and actual claimants without posting new work."""
        tribe = self.selected_clan()
        frame = self._local_panel('Local missions')
        if tribe is None:
            self._local_text(frame, 'No village is selected.')
            return
        scene = self.village_scene(tribe)
        sites = mission_sites(self, tribe, scene.layout)
        if tupleids is not None:
            wanted = {str(ident) for ident in tupleids}
            sites = tuple(site for site in sites if site.id in wanted)
        ttk.Label(frame, text=f'{len(sites):,} existing contracts · {tribe["name"]}',
                  wraplength=390).pack(fill='x', pady=(0, 7))
        hall = ttk.Frame(frame)
        hall.pack(fill='x',pady=(0,7))
        at_hall = self.cur_col == tribe['name'] and self.cur_plc == 'Mission Board' and not self.ttt
        ttk.Button(hall,text='Refresh hall notices' if at_hall else 'Visit mission hall',
                   command=self.local_mission_hall if at_hall else self.return_to_mission_hall).pack(fill='x')
        active = getattr(self.game.missions,'active',None)
        if active and active.get('clan_name') == tribe['name']:
            ttk.Button(hall,text='Report completed mission' if active.get('work_done') else 'Your contract',
                       command=lambda value=active['id']:self.show_local_mission(value)).pack(fill='x',pady=3)
        if not sites:
            self._local_text(frame, 'No current contracts are shown here. Open the Mission Board '
                             'to refresh the clan’s funded notices. Claimed work disappears '
                             'when its group finishes; new notices use the same mission ledger.')
            return
        holder = ttk.Frame(frame)
        holder.pack(fill='both', expand=True)
        table = ttk.Treeview(holder, columns=('status', 'title'), show='headings', height=11,
                             selectmode='browse')
        table.heading('status', text='Status')
        table.heading('title', text='Contract')
        table.column('status', width=100, minwidth=80, stretch=False)
        table.column('title', width=260, minwidth=100)
        scroll = ttk.Scrollbar(holder, orient='vertical', command=table.yview)
        table.configure(yscrollcommand=scroll.set)
        table.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        for site in sites:
            table.insert('', 'end', iid=site.id, values=(site.status, site.title))
        table.selection_set(sites[0].id)
        actions = ttk.Frame(frame)
        actions.pack(fill='x', pady=(7, 0))

        def inspect(event=None):
            selected = table.selection()
            if selected:
                self.show_local_mission(selected[0])

        def focus():
            selected = table.selection()
            if selected:
                self.focus_local_mission(selected[0])

        ttk.Button(actions, text='Inspect contract', command=inspect).pack(side='left', padx=2)
        ttk.Button(actions, text='Show on map', command=focus).pack(side='left', padx=2)
        table.bind('<Double-1>', inspect)

    def show_local_mission(self, ident):
        """Inspect the current ledger record; stale markers cannot accept work."""
        self._local_mission_inspected = ident
        tribe = self.selected_clan()
        frame = self._local_panel('Mission site')
        if tribe is None:
            self._local_text(frame, 'No village is selected.')
            return
        scene = self.village_scene(tribe)
        site = resolve_site(self, tribe, scene.layout, ident)
        if site is None:
            site = site_for_place(self, tribe, scene.layout, ident)
        if site is None and ident_from_place(getattr(self, 'cur_plc', '')) == str(ident):
            site = site_for_place(self, tribe, scene.layout, self.cur_plc)
        if site is None:
            self._local_text(frame, 'This contract has closed, expired, or been claimed. '
                             'The mission ledger has changed since the marker was displayed.')
            ttk.Button(frame, text='Current local missions', command=self.show_local_missions).pack(fill='x')
            return
        if site.kind == 'trail':
            self._local_text(frame, f'{site.title}  ·  Local trail\nPosition   {site.coord}')
            ttk.Button(frame,text='Return to village',command=self.return_to_mission_hall).pack(fill='x')
            return
        population = tribe['market'].population
        now = self.economy_time
        issuer = _person(population, site.issuer)
        issuer_name = issuer['name'] if issuer else 'Former or unavailable issuer'
        lines = [site.title, f'{site.status} · {site.place}', '',
                 f'Issuer: {issuer_name}'+(f' · {site.role}' if site.role else ''),
                 f'Minimum cultivation: Rank {site.rank}',
                 f'Group reward: {_amount(site.reward)} primeval stones',
                 f'Clan merit/contribution: {site.merit}', _deadline(site.deadline, now)]
        if getattr(site,'stage',''):
            lines.insert(2,site.stage)
        if site.coord is not None:
            lines.append(f'Local position: ({site.coord[0]:,}, {site.coord[1]:,})')
        else:
            lines.append('Away from this village with the world caravan.')
        if site.duration:
            lines.append(f'Work duration: {_amount(site.duration)} hours')
        active = getattr(self.game.missions,'active',None)
        own_contract = bool(active and active['id'] == site.id)
        work_done = bool(own_contract and active.get('work_done'))
        if site.kind == 'escort':
            lines += ['', 'World caravan escort: this convoy travels between world-map settlements.']
        elif own_contract:
            lines += ['', 'Work completed. Return to the mission hall to report and collect the reserved reward.'
                      if work_done else 'Travel from the mission hall to this site, perform the duty, then return to report.']
        if site.reason:
            lines += ['', site.reason]
        requirements = []
        if site.member:
            requirements.append('Membership in the issuing clan; field contracts require '
                                'academy graduation and a ready group under the mission rules.')
        else:
            requirements.append('Visitors may apply if the existing mission requirements are met.')
        if site.quantity and site.item:
            requirements.append(f'Deliver {site.quantity:,} units of {site.item}.')
        if site.materials:
            requirements.append('Materials: '+ '; '.join(f'{quantity:,} {item}'
                                                         for item, quantity in site.materials)+'.')
        if requirements:
            lines += ['', 'Requirements:', *requirements]
        if site.group or site.members:
            lines += ['', 'Assigned group: '+str(site.group or 'Your group')]
            members = [_person(population, member) for member in site.members[:5]]
            for person in members:
                if person:
                    lines.append(f"#{person['serial']} {person['name']} · {person['job']} · Rank {person['rank']}")
            if not any(members):
                lines.append('No living listed teammate is currently available.')
        if site.finishes:
            remaining = max(0, int(site.finishes-now))
            lines.append(f'Group duty remaining: {remaining//3600}h {(remaining%3600)//60}m')
        self._local_text(frame, '\n'.join(lines))
        actions = ttk.Frame(frame)
        actions.pack(fill='x')
        if site.available:
            button = ttk.Button(actions, text='Accept contract',
                                command=lambda value=site.id: self._local_mission_action(value, 'accept'))
            button.grid(row=0, column=0, sticky='ew', padx=2, pady=2)
            if (getattr(self, 'cur_col', '') != tribe['name'] or getattr(self, 'ttt', 0)
                    or self.cur_plc != 'Mission Board'):
                button.configure(state='disabled')
                ttk.Button(actions,text='Visit mission hall',command=self.return_to_mission_hall).grid(
                    row=3,column=0,columnspan=2,sticky='ew',padx=2,pady=2)
        if site.coord is not None:
            ttk.Button(actions, text='Travel to site',
                       command=lambda value=site.place_key: self.choose_mission_destination(value)).grid(
                           row=0, column=1, sticky='ew', padx=2, pady=2)
            ttk.Button(actions, text='Show on map',
                       command=lambda value=site.place_key: self.focus_local_mission(value)).grid(
                           row=1, column=0, sticky='ew', padx=2, pady=2)
        if site.status == 'Your contract':
            ttk.Button(actions, text='Report and collect reward' if work_done else 'Carry out contract',
                       command=lambda value=site.id: self.carry_out_local_mission(value)).grid(
                           row=1, column=1, sticky='ew', padx=2, pady=2)
            ttk.Button(actions,text='Return to mission hall',command=self.return_to_mission_hall).grid(
                row=3,column=0,columnspan=2,sticky='ew',padx=2,pady=2)
        ttk.Button(actions, text='All local missions', command=self.show_local_missions).grid(
            row=2, column=0, columnspan=2, sticky='ew', padx=2, pady=(5, 0))
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)

    @time_action
    def _local_mission_action(self, ident, action):
        tribe = self.selected_clan()
        if tribe is None:
            return
        scene = self.village_scene(tribe)
        site = resolve_site(self, tribe, scene.layout, ident)
        if action != 'accept' or site is None or not site.available:
            self._local_message('This contract is no longer available. Inspect the current mission ledger.')
        elif self.cur_col != tribe['name'] or self.ttt or self.cur_plc != 'Mission Board':
            self._local_message('Visit the issuing mission hall before accepting its contract.')
        else:
            self._local_message(self.game.missions.accept(site.id))
        self.village_view.refresh()
        self.show_local_mission(ident)

    def refresh_local_inspection(self):
        if not getattr(self,'_services_visible',False): return False
        title = self.acf.cget('text')
        if title == 'Wilderness':
            from wild_ui import show
            show(self,*self._wild_selection)
        elif title == 'Mission site' and hasattr(self,'_local_mission_inspected'):
            self.show_local_mission(self._local_mission_inspected)
        elif title == 'Local missions':
            self.show_local_missions()
        else:
            return False
        return True
