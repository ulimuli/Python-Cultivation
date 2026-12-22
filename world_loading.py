"""Build the complete logical world in a worker without touching Tkinter."""
import copy
import random
from concurrent.futures import CancelledError


def _callbacks(progress, cancel):
    def checkpoint():
        if cancel is not None and cancel.is_set():
            raise CancelledError('World preparation was canceled.')
    def report(message):
        checkpoint()
        if progress is not None:
            progress(message)
    return checkpoint, report


def _attach_systems(game, checkpoint):
    from location import Loc_sys
    from missions import ClanMissions
    from teams import TeamNetwork
    from gu import GuNetwork
    local = Loc_sys(None, items=game.Items, user_items=game.user_items,
                    coins=game.coins, dwt=game.dwt, headless=True)
    game.loc_sys = local
    local.game = game
    local._world_build_checkpoint = checkpoint
    local.dtp = game.hours
    for field in ('second', 'minute', 'hour', 'day', 'month', 'year'):
        setattr(local, field, getattr(game, field))
    game.missions = ClanMissions(game)
    game.teams = TeamNetwork(game)
    game.gu = GuNetwork(game)
    return local


def build_new_game(name, character=None, seed=None, generation=7, progress=None, cancel=None, options=None,
                   simulation_policy='monthly'):
    """Return a prepared Game whose UI can subsequently attach on the main thread.

    All indexed settlements receive population, market, Gu and group ledgers
    before this function returns. Terrain chunks alone remain generated on demand.
    """
    from main import Game
    from map_modes import WorldEconomy
    from Map import Map
    from mao_generator import Map_generator
    from geography import TERRAIN_NAMES

    checkpoint, report = _callbacks(progress, cancel)

    seed = random.SystemRandom().getrandbits(63) if seed is None else seed
    report('Preparing your character and the five regions...')
    game = Game()
    if options is not None:
        from world_options import WorldOptions
        options = options if isinstance(options,WorldOptions) else WorldOptions.from_state(options)
        if generation != 7: raise ValueError('World scale settings require generation 7.')
        game.world_options = options.to_state()
    game.nm = name.strip()[:40] or 'Wanderer'
    if character is not None:
        game.character = copy.deepcopy(character)
        rules=game.character.pop('world_rules',None)
        game.nm = game.character['name']
        game.gs = game.character['gender']
    local = _attach_systems(game, checkpoint)
    local.population_multiplier = options.population_multiplier if options else 1
    local.world_economy = WorldEconomy(seed, generation)
    try:
        scale = dict(width=options.width,height=options.height,settlements=options.settlements) if options else {}
        generator = Map_generator(seed=seed, generation=generation,
                                  travel_version=local.world_economy.travel_version,**scale)
        game.current_map = Map()
        game.current_map.terrain = generator.generate()
        checkpoint()
        game.current_map.player_pos = generator.start_position
        r, c = game.current_map.player_pos
        game.current_map.terrain[r][c] = '2'
        game.cur_loc = game.current_map.player_pos
        game.loc_nr = 2
        game.place = TERRAIN_NAMES['2']
        local.current_map = game.current_map
        local.place_nr = 2
        local.update_place(game.place)
        local.col_list_update(game.cur_loc)
        local.world_economy.attach(game.current_map.terrain)
        checkpoint()
        total = len(local.world_economy.geography.settlements)
        report(f'Preparing all {total:,} settlements: people, goods, Gu and trade routes...')
        local.caravans.bootstrap()
        from simulation_policy import configure_world
        report('Scheduling household markets, clan councils and habitat cycles...')
        configure_world(game,simulation_policy)
        from wilderness import new_world
        game.wild = new_world(game,rules if character is not None else None)
        if character is not None and rules:
            from world_rules import visit
            game.wild['rules']=rules
            visit(game)
        report(f'All {total:,} settlements are ready. Entering your home village...')
        game._world_prepared = True
        return game
    finally:
        del local._world_build_checkpoint


def build_loaded_game(path, progress=None, cancel=None, *, ui_only=False):
    """Read, validate and restore all saved ledgers away from the Tk thread."""
    from main import Game
    from saves import PLAYER_FIELDS, read_save, restore_world
    checkpoint, report = _callbacks(progress, cancel)
    report('Reading and validating the saved world...')
    snapshot = read_save(path,checkpoint=checkpoint)
    checkpoint()
    game = Game()
    for field in PLAYER_FIELDS:
        checkpoint()
        setattr(game, field, copy.deepcopy(snapshot['player'][field]))
    local = _attach_systems(game, checkpoint)
    try:
        report(f'Restoring all {len(snapshot["tribes"]):,} saved settlements and caravan journeys...')
        restore_world(game, snapshot)
        checkpoint()
        game._world_prepared = True
        report('The saved world is ready. Returning to your character...')
        # The title screen needs only display preferences and the log after
        # restoration. Release the large parsed ledger on this worker instead
        # of transferring a second full world to Tk.
        return game, ({key:snapshot[key] for key in ('map_mode','map_goods','log')}
                      if ui_only else snapshot)
    finally:
        del local._world_build_checkpoint
