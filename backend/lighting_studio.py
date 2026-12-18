"""Multi-device Windows panel. Keep RPCs scoped to their originating model."""
import ctypes
import json
import sys
from threading import Timer
from pathlib import Path

import hid
import webview
import made90_panel
import lighting_devices
import lighting_worker

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'g610'))
import g610_panel

TITLE = '耀感灯控 · Yaogan Lighting'
MODELS = {
    'g610': ('Logitech G610', 'USB · 逐键白光', g610_panel, 0x046D, 0xC338,
             {(0xff43, 0x602), (0xff43, 0x604)}, None),
    'made90': ('MelGeek MADE90', '2.4G · RGB 与灯带', made90_panel, 0x3854, 0x0303,
               {(0xff60, 0x61)}, 'MADE90 PW-2.4G'),
}
METHODS = {'running', 'start_renderer', 'stop_renderer', 'state', 'startup',
           'set_startup', 'open_startup_settings', 'save', 'profile', 'frame',
           'preview_mouse', 'window_action'}


def detected(key):
    _, _, _, vid, pid, required, product = MODELS[key]
    try:
        interfaces = {(d['usage_page'], d['usage']) for d in hid.enumerate(vid, pid)
                      if not product or d['product_string'] == product}
        return required <= interfaces
    except OSError:
        return None


def page(key):
    assets = ROOT / 'studio'
    html = MODELS[key][2].page()
    config = dict(key=key, models={k: v[:2] for k, v in MODELS.items()})
    style = (assets / 'studio.css').read_text('utf8')
    script = (assets / 'studio.js').read_text('utf8')
    return html.replace('</head>', f'<style>{style}</style></head>').replace(
        '<body>', f'<body><script>const studio={json.dumps(config)};\n{script}</script>')


class Studio:
    def __init__(self):
        self._panels = {k: v[2].Panel() for k, v in MODELS.items()}

    def universal_scan(self):
        return lighting_devices.discover()

    def universal(self, action, target, changes):
        return lighting_worker.command(action, target, changes)

    def devices(self):
        return {k: detected(k) for k in MODELS}

    def initial(self):
        connected = self.devices()
        return max(MODELS, key=lambda k: (bool(connected[k]), self._panels[k].running()))

    def select(self, key):
        # Let WebView finish the RPC in the outgoing document before navigation.
        Timer(0.2, webview.windows[0].load_html, args=(page(key),)).start()

    def invoke(self, key, method, args):
        if method not in METHODS:
            raise ValueError('Unknown panel operation')
        if method == 'start_renderer' and not detected(key):
            raise ValueError('设备未连接')
        return getattr(self._panels[key], method)(*args)


if __name__ == '__main__':
    api = Studio()
    user = ctypes.windll.user32
    user.SetProcessDPIAware()
    webview.create_window(TITLE, html=page(api.initial()), js_api=api,
                          width=min(1200, user.GetSystemMetrics(0)-50),
                          height=min(890, user.GetSystemMetrics(1)-80),
                          frameless=True, easy_drag=False, min_size=(680, 480),
                          background_color='#0c1019', text_select=True)
    webview.start(gui='edgechromium', icon=str(made90_panel.ASSETS/'panel.ico'))
