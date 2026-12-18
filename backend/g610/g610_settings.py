"""Shared settings schema, atomic partial updates and profiles for Logitech G610."""
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from g610_ipc import Mutex

SETTINGS_FILE = Path(os.environ['LOCALAPPDATA']) / 'G610-Lighting' / 'settings.json'

DEFAULTS = dict(
    brightness=100,
    contrast=100,
    idle_brightness=0,
    extra_leds='follow',
    extra_brightness=70,
    touch_speed=80,
    touch_range=100,
    touch_brightness=100,
    mouse_clicks=True,
    mouse_buttons='both',
    mouse_shape='linear',
    mouse_side='right',
    mouse_range=45,
    mouse_speed=80,
    mouse_brightness=100,
    music_mode='radial',
    music_speed=75,
    music_range=90,
    music_sensitivity=80,
    music_brightness=90,
)

LIMITS = dict(
    brightness=(0, 100),
    contrast=(50, 200),
    idle_brightness=(0, 40),
    extra_brightness=(0, 100),
    touch_speed=(50, 200),
    touch_range=(20, 220),
    touch_brightness=(0, 100),
    mouse_range=(20, 220),
    mouse_speed=(50, 200),
    mouse_brightness=(0, 100),
    music_speed=(50, 200),
    music_range=(0, 100),
    music_sensitivity=(0, 100),
    music_brightness=(0, 100),
)

CHOICES = dict(
    extra_leds=('follow', 'steady', 'off'),
    music_mode=('radial', 'spectrum'),
    mouse_shape=('linear', 'spot'),
    mouse_side=('right', 'left'),
    mouse_buttons=('both', 'left', 'right'),
)

SWITCHES = ('mouse_clicks',)


def valid(key, value):
    if key in LIMITS:
        lo, hi = LIMITS[key]
        return type(value) is int and lo <= value <= hi
    if key in SWITCHES:
        return isinstance(value, bool)
    if key in CHOICES:
        return value in CHOICES[key]
    return False


def merge(values, patch):
    values.update(deepcopy(patch))
    return values


def restore_snapshot(saved):
    values = deepcopy(DEFAULTS)
    if not isinstance(saved, dict):
        return values
    return merge(values, {k: v for k, v in saved.items() if valid(k, v)})


def read_settings():
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        saved = {}
    return restore_snapshot(saved)


def save_settings(changes):
    if not isinstance(changes, dict) or not all(valid(k, v) for k, v in changes.items()):
        raise ValueError('设置字段或数值无效')
    lock = Mutex('Settings')
    try:
        with lock.locked():
            values = merge(read_settings(), changes)
            SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=SETTINGS_FILE.parent, delete=False, mode='w', encoding='utf-8') as tmp:
                try:
                    json.dump(values, tmp, ensure_ascii=False)
                    tmp.close()
                    os.replace(tmp.name, SETTINGS_FILE)
                finally:
                    Path(tmp.name).unlink(missing_ok=True)
            return values
    finally:
        lock.close()


def profiles(action='list', name=''):
    """Save named copies in one user-owned file. Names are never paths."""
    if action != 'list' and (not isinstance(name, str) or not 1 <= len(name.strip()) <= 48):
        raise ValueError('请输入 1 至 48 字的方案名称')
    name = name.strip()
    path = SETTINGS_FILE.with_name('profiles.json')
    lock = Mutex('Profiles')
    try:
        with lock.locked():
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
            except FileNotFoundError:
                data = {}
            if action == 'list':
                return sorted(data)
            if action == 'save':
                if name in data:
                    raise ValueError('名称已存在，请换一个名称')
                data[name] = read_settings()
            elif name not in data:
                raise ValueError('未找到这个方案')
            elif action == 'apply':
                if not isinstance(data[name], dict) or not all(valid(k, v) for k, v in data[name].items()):
                    raise ValueError('方案中的设置无效')
                return save_settings(restore_snapshot(data[name]))
            elif action == 'delete':
                del data[name]
            else:
                raise ValueError('未知操作')
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=path.parent, delete=False, mode='w', encoding='utf-8') as out:
                try:
                    json.dump(data, out, ensure_ascii=False)
                    out.close()
                    os.replace(out.name, path)
                finally:
                    Path(out.name).unlink(missing_ok=True)
            return sorted(data)
    finally:
        lock.close()
