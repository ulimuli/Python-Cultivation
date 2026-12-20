"""Validated, persistent preferences separate from each saved world's state."""
from dataclasses import dataclass, field, fields
import re
import json
import os
from pathlib import Path
import tempfile

from world_options import WorldOptions


MAP_DETAILS = {'Fast': 12000, 'Balanced': 24000, 'Detailed': 96000}
WINDOW_MODES = ('Windowed', 'Maximized', 'Fullscreen')
WINDOW_SIZES = ('1024x768', '1280x800', '1366x768', '1600x900', '1920x1080', '2560x1440')
UI_THEMES = ('Jade', 'Obsidian', 'Parchment', 'Midnight')
WORLD_SIZES = {
    'Compact (4,000 × 4,000)': (4000, 4000),
    'Medium (8,000 × 8,000)': (8000, 8000),
    'Large (16,000 × 16,000)': (16000, 16000),
    'Huge (32,000 × 32,000)': (32000, 32000),
    'Vast (64,000 × 64,000)': (64000, 64000),
}


@dataclass(frozen=True)
class AppSettings:
    world: WorldOptions = field(default_factory=WorldOptions)
    seed: int | None = None
    map_font_size: int = 12
    map_detail: str = 'Balanced'
    window_mode: str = 'Maximized'
    window_size: str = '1280x800'
    ui_scale: int = 100
    ui_theme: str = 'Jade'
    accent_color: str = ''
    background_color: str = ''
    high_contrast: bool = False
    show_outliner: bool = True
    map_hints: bool = True
    pause_on_menus: bool = False
    pause_on_gu: bool = True
    confirm_exit: bool = True
    autosave_days: int = 0
    default_speed: int = 1

    def __post_init__(self):
        if not isinstance(self.world, WorldOptions):
            raise ValueError('Invalid world settings.')
        if self.seed is not None and (type(self.seed) is not int or not 0 <= self.seed < 2**63):
            raise ValueError(f'World seed must be blank or an integer from 0 to {2**63-1}.')
        if type(self.map_font_size) is not int or not 6 <= self.map_font_size <= 32:
            raise ValueError('Map letter size must be an integer from 6 to 32.')
        if not isinstance(self.map_detail, str) or self.map_detail not in MAP_DETAILS:
            raise ValueError('Choose Fast, Balanced or Detailed map detail.')
        if self.window_mode not in WINDOW_MODES or self.window_size not in WINDOW_SIZES:
            raise ValueError('Choose a supported window mode and resolution.')
        if type(self.ui_scale) is not int or not 75 <= self.ui_scale <= 175:
            raise ValueError('Interface scale must be between 75% and 175%.')
        if self.ui_theme not in UI_THEMES:
            raise ValueError('Choose a supported interface theme.')
        for name in ('accent_color','background_color'):
            color = getattr(self,name)
            if not isinstance(color,str) or color and re.fullmatch(r'#[0-9a-fA-F]{6}',color) is None:
                raise ValueError('Custom colors must be blank or a six-digit hex color such as #ceb37b.')
        for name in ('high_contrast','show_outliner','map_hints','pause_on_menus','pause_on_gu','confirm_exit'):
            if type(getattr(self,name)) is not bool:
                raise ValueError('Invalid checkbox value: '+name)
        if type(self.autosave_days) is not int or self.autosave_days not in (0,7,30):
            raise ValueError('Autosave must be off, every 7 days or every 30 days.')
        if type(self.default_speed) is not int or not 1 <= self.default_speed <= 5:
            raise ValueError('Default time speed must be between 1 and 5.')

    @property
    def preview_limit(self):
        return MAP_DETAILS[self.map_detail]

    def to_state(self):
        return dict(version=3, **{f.name:(self.world.to_state() if f.name == 'world' else getattr(self,f.name))
                                  for f in fields(self)})

    @classmethod
    def from_state(cls, state):
        if not isinstance(state,dict) or type(state.get('version')) is not int:
            raise ValueError('Invalid options file version or fields.')
        expected = {'version','world','seed','map_font_size','map_detail'} if state['version'] == 1 else {'version',*(f.name for f in fields(cls))}
        if state['version'] not in (1,2,3) or set(state) != expected:
            raise ValueError('Invalid options file version or fields.')
        values = {k:v for k,v in state.items() if k != 'version'}
        if state['version']<3:values['pause_on_menus']=False
        values['world'] = WorldOptions.from_state(values['world'])
        return cls(**values)


def load_settings(path):
    """A missing or damaged options file must not prevent opening existing saves."""
    try:
        with Path(path).open('rb') as stream:
            data = stream.read(16385)
        if len(data) > 16384:
            raise ValueError('Options file is too large.')
        return AppSettings.from_state(json.loads(data)), ''
    except FileNotFoundError:
        return AppSettings(), ''
    except (OSError, ValueError, UnicodeError, RecursionError) as exc:
        return AppSettings(), f'Could not read saved options; using defaults. {exc}'


def save_settings(path, settings):
    """Replace preferences atomically; preserve the previous file if writing fails."""
    if not isinstance(settings, AppSettings):
        raise ValueError('Invalid application settings.')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.options-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(settings.to_state(), stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
