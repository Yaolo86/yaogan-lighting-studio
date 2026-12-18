"""Local, per-user generic keyboard renderer. One transport at a time."""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from uuid import uuid4
from contextlib import contextmanager, ExitStack

from made90_ipc import Mutex
from lighting_devices import output, MODES

HOME = Path(os.environ['LOCALAPPDATA']) / 'Yaogan-Lighting'
DEFAULT = dict(mode='solid', color='#408AFF', brightness=60, speed=50)
ID = re.compile(r'(windows|openrgb|via):[0-9a-f]{20}')


def validate(target, patch):
    if not isinstance(target, str) or not ID.fullmatch(target) or type(patch) is not dict or patch.keys()-DEFAULT.keys():
        raise ValueError('设备或字段无效')
    v = {**DEFAULT, **patch}
    if v['mode'] not in (['solid'] if target.startswith('via:') else MODES):
        raise ValueError('设备不支持该模式')
    if not isinstance(v['color'], str) or not re.fullmatch('#[0-9a-fA-F]{6}', v['color']):
        raise ValueError('颜色格式应为 #RRGGBB')
    if not all(type(v[k]) is int and 0 <= v[k] <= 100 for k in ('brightness', 'speed')):
        raise ValueError('亮度和速度应为 0–100 的整数')


@contextmanager
def guard():
    lock = Mutex('YaoganUniversal2')
    try:
        with lock.locked():
            yield
    finally:
        lock.close()


def read(name):
    try:
        return json.loads((HOME / name).read_text('utf8'))
    except FileNotFoundError:
        return {}


def write(name, data):
    HOME.mkdir(parents=True, exist_ok=True)
    temp = HOME / (uuid4().hex + '.tmp')
    try:
        temp.write_text(json.dumps(data), 'utf8')
        os.replace(temp, HOME / name)
    finally:
        temp.unlink(missing_ok=True)


def status():
    state = read('status.json')
    if state.get('state') in ('starting', 'live', 'stopping') and time.time()-state['time'] > 25:
        state.update(state='error', error='后台响应超时')
    return state or {'state': 'idle'}


def public(st):
    return {k:v for k,v in st.items() if k != 'token'}


def command(action, target='', patch=None):
    with guard():
        st = status()
        if action == 'status' and not target:
            return public(st)
        validate(target, patch if patch is not None else {})
        path = target.replace(':', '-') + '.json'
        values = {**DEFAULT, **read(path)}
        validate(target, values)
        active = st['state'] in ('starting', 'live', 'stopping')
        if action == 'stop':
            if active and st['id'] == target:
                st.update(state='stopping')
                write('status.json', st)
        elif action in ('start', 'set'):
            if active and (st['id'] != target or st['state'] == 'stopping'):
                raise ValueError('请先停止正在使用的通用设备，等待释放后再切换')
            if patch is not None:
                values.update(patch)
                write(path, values)
            if action == 'start' and not active:
                token = uuid4().hex
                st = dict(state='starting', id=target, time=time.time(), token=token)
                write('status.json', st)
                cmd = ([str(Path(sys.executable).with_name('YaoganCtl.exe'))]
                       if getattr(sys, 'frozen', False) else
                       [sys.executable, str(Path(__file__).with_name('yaoganctl.py'))])
                try:
                    subprocess.Popen(cmd + ['--worker', token], creationflags=subprocess.CREATE_NO_WINDOW,
                                     env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"),
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except OSError:
                    write('status.json', dict(state='error', id=target, error='启动失败，请完整解压'))
                    raise
        elif action not in ('status', 'get'):
            raise ValueError('未知操作')
        return dict(values=values, status=public(st) if st.get('id') == target else {'state':'idle'})


def render(v, xs, now, signal=0):
    base = bytes.fromhex(v['color'][1:])
    t = now * (.12 + v['speed'] / 70)
    def pixel(x):
        k = v['brightness'] / 100
        if v['mode'] in ('music', 'reactive'):
            k *= max(.035, min(1., signal))
        elif v['mode'] != 'solid':
            phase = t - (x if v['mode'] == 'wave' else 0)
            k *= .08 + .92 * (.5 + .5 * math.sin(math.tau * phase)) ** 2
        return tuple(round(c * k) for c in base)
    return [pixel(x) for x in xs]


def worker(token):
    with guard():
        st = status()
        if st.get('token') != token:
            return
        if st['state'] == 'stopping':
            write('status.json', {'state':'idle'})
            return
        if st['state'] != 'starting':
            return
        target = st['id']
    final = dict(state='idle', id=target)
    try:
        with output(target) as (positions, delay, draw), ExitStack() as resources:
            lo, hi = min(positions), max(positions)
            xs = [(x-lo)/(hi-lo) if hi>lo else 0 for x in positions]
            last = previous = applied = None
            check = beat = refresh = 0
            pulse = -100.
            def trigger(_):
                nonlocal pulse
                pulse = time.monotonic()
            while True:
                now = time.monotonic()
                if now >= check:
                    with guard():
                        current = status()
                        if current.get('token') != token or current['state'] not in ('starting', 'live'):
                            break
                        v = {**DEFAULT, **read(target.replace(':', '-')+'.json')}
                        validate(target, v)
                    check = now + .15
                mode = v['mode']
                if mode != previous:
                    resources.close()
                    if mode == 'music':
                        from made90_audio import Playback
                        source = Playback()
                        resources.callback(source.close)
                    elif mode == 'reactive':
                        from made90_inputs import Keyboard
                        source = Keyboard(all_keyboards=True)
                        resources.callback(source.close)
                        source.enable_mouse(True)
                    previous = mode
                signal = 0
                if mode == 'music':
                    signal = source.poll(now, v['speed'])[0] * 2.5
                if mode == 'reactive':
                    source.poll(trigger, trigger)
                    signal = math.exp(-max(0, now-pulse) * (2 + v['speed']/9))
                frame = render(v, xs, now, signal)
                if frame != last or now >= refresh:
                    draw(frame)
                    last, refresh = frame, now+(3 if target.startswith('via:') else 1)
                if now >= beat or applied != v:
                    with guard():
                        current = status()
                        if current.get('token') != token or current['state'] not in ('starting', 'live'):
                            break
                        write('status.json', dict(state='live', time=time.time(), token=token,
                                                  id=target, applied=v))
                    applied = v
                    beat = now + 2
                time.sleep(max(.005, delay - (time.monotonic()-now)))
    except Exception as exc:
        final.update(state='error', error=str(exc)[:180] or type(exc).__name__)
    finally:
        with guard():
            if status().get('token') == token:
                write('status.json', final)
