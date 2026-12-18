"""Windows desktop control panel for Logitech G610 per-key white lighting."""
import base64
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys

import webview

from g610_effect import Effect, read_lamps
from g610_ipc import FrameBus
from g610_settings import DEFAULTS, LIMITS, profiles, read_settings, restore_snapshot, save_settings
from g610_startup import startup_status

TITLE = 'G610 灯效面板'
EVENT = r'Local\G610LightingStudio.Stop'
kernel = ctypes.WinDLL('kernel32', use_last_error=True)
kernel.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel.OpenEventW.restype = wintypes.HANDLE
kernel.SetEvent.argtypes = kernel.CloseHandle.argtypes = [wintypes.HANDLE]


def _assets_dir():
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    if (base / 'g610' / 'panel').is_dir():
        base = base / 'g610'
    candidate = base / 'panel'
    if candidate.is_dir():
        return candidate
    return Path(__file__).resolve().with_name('panel')


class Panel:
    def __init__(self):
        self._frames = FrameBus()
        self._lamps = read_lamps()

    def running(self):
        handle = kernel.OpenEventW(0x100000, False, EVENT)
        if handle:
            kernel.CloseHandle(handle)
        return bool(handle)

    def start_renderer(self):
        if self.running():
            return True
        if getattr(sys, 'frozen', False):
            cmd = [str(Path(sys.executable).with_name('G610-Lighting.exe'))]
        else:
            cmd = [sys.executable, str(Path(__file__).with_name('g610_live.py'))]
        subprocess.Popen(cmd, creationflags=subprocess.CREATE_NO_WINDOW)
        return True

    def stop_renderer(self):
        handle = kernel.OpenEventW(2, False, EVENT)
        if handle:
            kernel.SetEvent(handle)
            kernel.CloseHandle(handle)
            return True
        return False

    def state(self):
        return dict(values=read_settings(), defaults=DEFAULTS, limits=LIMITS, running=self.running())

    def startup(self):
        return startup_status()

    def set_startup(self, enabled):
        if type(enabled) is not bool:
            raise ValueError('启动开关必须为布尔值')
        return startup_status(enabled)

    def open_startup_settings(self):
        os.startfile('ms-settings:startupapps')

    def save(self, changes):
        save_settings(changes)
        return True

    def profile(self, action, name=''):
        return profiles(action, name)

    def frame(self, after=''):
        return self._frames.read(after)

    def preview_mouse(self, settings):
        config = restore_snapshot(settings)
        config['mouse_clicks'] = True
        effect = Effect(self._lamps)
        effect.configure(config)
        effect.click('left' if config['mouse_buttons'] == 'both' else config['mouse_buttons'], 0.0)
        frames = []
        for tick in range(60):
            levels = effect.frame(tick / 30.0, 0.0)
            frames.append(base64.b64encode(bytes(levels)).decode('ascii'))
            if not effect.clicks:
                break
        return frames

    def window_action(self, action):
        win = webview.windows[0]
        if action == 'minimize':
            win.minimize()
        elif action == 'maximize':
            hwnd = win.native.Handle.ToInt64()
            if ctypes.windll.user32.IsZoomed(wintypes.HWND(hwnd)):
                win.restore()
            else:
                win.maximize()
        elif action == 'close':
            win.destroy()
        elif action in ('left', 'right', 'top', 'top-left', 'top-right', 'bottom', 'bottom-left', 'bottom-right'):
            sides = ('left', 'right', 'top', 'top-left', 'top-right', 'bottom', 'bottom-left', 'bottom-right')
            hwnd = wintypes.HWND(win.native.Handle.ToInt64())
            if not ctypes.windll.user32.IsZoomed(hwnd):
                ctypes.windll.user32.PostMessageW(hwnd, 0x0112, 0xF001 + sides.index(action), 0)
        else:
            raise ValueError('未知窗口操作')


def page():
    assets = _assets_dir()
    html = (assets / 'index.html').read_text(encoding='utf-8-sig')
    for tag, name in (('PANEL_STYLE', 'panel.css'), ('PANEL_LAMPS', 'lamps.json'), ('PANEL_SCRIPT', 'panel.js')):
        html = html.replace('<!--' + tag + '-->', (assets / name).read_text(encoding='utf-8-sig'))
    return html


if __name__ == '__main__':
    api = Panel()
    ctypes.windll.user32.SetProcessDPIAware()
    width, height = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
    if not api.running():
        try:
            api.start_renderer()
        except OSError:
            pass
    assets = _assets_dir()
    webview.create_window(
        TITLE, html=page(), js_api=api,
        width=min(1180, width - 60), height=min(840, height - 85),
        frameless=True, easy_drag=False, min_size=(680, 460),
        background_color='#121215', text_select=True,
    )
    webview.start(gui='edgechromium', icon=str(assets / 'panel.ico'))
