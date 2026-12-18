"""Keyboard-only discovery. Enumerating candidates never sends VIA commands."""
import asyncio
import colorsys
from contextlib import contextmanager
from hashlib import sha256
import re

import hid

NATIVE = {(0x046D, 0xC338), (0x3854, 0x0303)}
MODES = ['solid', 'breath', 'wave', 'music', 'reactive']


def item(kind, identity, name, count, available=True, note=''):
    digest = sha256(str(identity).encode()).hexdigest()[:20]
    return dict(id=f'{kind}:{digest}', name=name or kind, count=count, available=available,
                note=note, modes=['solid'] if kind == 'via' else MODES)


async def windows_devices(target=None):
    from winrt.windows.devices.lights import LampArray, LampArrayKind
    from winrt.windows.devices.enumeration import DeviceInformation
    result = []
    # The one-parameter projection takes a DeviceClass, not an AQS selector.
    entries = await DeviceInformation.find_all_async(LampArray.get_device_selector(), [])
    for info in entries:
        try:
            lamps = await LampArray.from_id_async(info.id)
            if not lamps or lamps.lamp_array_kind != LampArrayKind.KEYBOARD:
                continue
            native = (lamps.hardware_vendor_id, lamps.hardware_product_id) in NATIVE
            ready = lamps.is_connected and lamps.is_available and 0 < lamps.lamp_count <= 4096
            row = item('windows', info.id, info.name, lamps.lamp_count, ready and not native,
                       '请使用原生面板' if native else '' if ready else '请检查动态照明权限与优先级')
            if target == row['id'] and row['available']:
                return lamps
            result.append(row)
        except OSError:
            continue
    if target:
        raise ValueError('Windows 未授予该键盘的灯控权限，或已有原生驱动')
    return result


def windows(target=None):
    return asyncio.run(asyncio.wait_for(windows_devices(target), 6))


@contextmanager
def sdk():
    from openrgb import OpenRGBClient
    client = OpenRGBClient('127.0.0.1', 6742, 'Yaogan Lighting')
    try:
        yield client
    finally:
        client.disconnect()


def rgb_devices(client):
    from openrgb.utils import DeviceType, ModeColors
    rows = []
    for d in client.devices:
        if not d or d.type != DeviceType.KEYBOARD:
            continue
        m = d.metadata
        native = re.search(r'\b(G610|MADE90)\b', d.name, re.I)
        ready = 0 < len(d.leds) <= 4096 and any(
            mode.color_mode == ModeColors.PER_LED for mode in d.modes)
        row = item('openrgb', (d.name, m.location, m.serial), d.name, len(d.leds),
                   bool(ready and not native), '请使用原生面板' if native else
                   '' if ready else '需要支持逐灯模式')
        rows.append((row, d))
    for row, _ in rows:
        if sum(other['id'] == row['id'] for other, _ in rows) > 1:
            row.update(available=False, note='无法区分相同设备，请仅连接一把')
    return rows


def via_devices():
    devices = hid.enumerate()
    keyboards = {(d['vendor_id'], d['product_id']) for d in devices
                 if (d['usage_page'], d['usage']) == (1, 6)}
    for d in devices:
        pair = (d['vendor_id'], d['product_id'])
        if pair in NATIVE or pair not in keyboards or (d['usage_page'], d['usage']) != (0xff60, 0x61):
            continue
        yield item('via', d['path'], d['product_string'], None,
                   note='候选 · 启动时验证 VIA 标准 RGB 通道'), d['path']


def discover():
    rows, errors = [], {}
    for kind, scan in [('windows', windows), ('via', lambda: [r for r, _ in via_devices()]),
                       ('openrgb', scan_rgb)]:
        try:
            rows.extend(scan())
        except Exception as exc:
            errors[kind] = type(exc).__name__
    return dict(devices=rows, errors=errors)


def scan_rgb():
    with sdk() as client:
        return [row for row, _ in rgb_devices(client)]


class Via:
    """VIA protocol 12/13, standard RGB Matrix / RGBLight channels only."""
    def __init__(self, device):
        self.device = device
        version = int.from_bytes(self.exchange([1])[1:3], 'big')
        if version not in (12, 13):
            raise ValueError('需要 VIA 12 或 13 协议')
        for channel in (3, 2):
            self.channel = channel
            try:
                self.saved = {key: self.read(key) for key in (1, 2, 4)}
                if self.saved[2][0] == 0:
                    raise RuntimeError('请先在键盘上打开 RGB 灯效')
                return
            except ValueError:
                continue
        raise ValueError('未检测到标准 VIA RGB Matrix 或 RGBLight 通道')

    def exchange(self, data):
        packet = bytes(data).ljust(32, b'\0')
        if self.device.write(b'\0' + packet) != 33:
            raise OSError('VIA 写入失败')
        reply = bytes(self.device.read(32, 450))
        if len(reply) != 32 or reply[0] != data[0] or (data[0] != 1 and reply[1:3] != packet[1:3]):
            raise ValueError('VIA 未确认指令')
        return reply

    def read(self, key):
        size = 2 if key == 4 else 1
        # Reject unsupported values that simply echo the raw HID request.
        a, b = [self.exchange([8, self.channel, key, pad, pad])[3:3+size] for pad in (0, 255)]
        if a != b:
            raise ValueError('VIA 灯效字段不可读')
        return a

    def write(self, key, values):
        self.exchange([7, self.channel, key, *values])

    def draw(self, colors):
        h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in colors[0]))
        self.write(2, [1])
        self.write(4, [round(h * 255), round(s * 255)])
        self.write(1, [round(v * 255)])

    def restore(self):
        for key in (4, 1, 2):
            self.write(key, self.saved[key])


@contextmanager
def output(target):
    if target.startswith('windows:'):
        from winrt.system import Array, Int32
        from winrt.windows.ui import Color
        lamps = windows(target)
        indexes = Array(Int32, list(range(lamps.lamp_count)))
        positions = [lamps.get_lamp_info(i).position.x for i in range(lamps.lamp_count)]
        def draw(colors):
            if not lamps.is_connected or not lamps.is_available:
                raise OSError('Windows 灯控已断开或被其他程序占用')
            lamps.set_colors_for_indices(Array(Color, [Color(255, *c) for c in colors]), indexes)
        lamps.is_enabled = True
        try:
            yield positions, max(.04, lamps.min_update_interval.total_seconds()), draw
        finally:
            lamps.is_enabled = False
    elif target.startswith('openrgb:'):
        from openrgb.utils import RGBColor, ModeColors
        with sdk() as client:
            d = next((d for r, d in rgb_devices(client) if r['id'] == target and r['available']), None)
            if not d:
                raise ValueError('OpenRGB 键盘不可用')
            old, colors = d.active_mode, list(d.colors)
            if not 0 <= old < len(d.modes):
                raise ValueError('OpenRGB 未报告有效的活动模式')
            identity = (d.name, d.metadata.location, d.metadata.serial)
            def current():
                return (0 <= d.id < len(client.devices) and client.devices[d.id] is d
                        and d.type.name == 'KEYBOARD'
                        and (d.name, d.metadata.location, d.metadata.serial) == identity)
            def draw(frame):
                if not current() or d.modes[d.active_mode].color_mode != ModeColors.PER_LED:
                    raise OSError('OpenRGB 设备或模式已变更')
                d.set_colors([RGBColor(*rgb) for rgb in frame], fast=True)
            try:
                d.set_custom_mode()
                yield list(range(len(d.leds))), .04, draw
            finally:
                if current() and 0 <= old < len(d.modes):
                    d.set_mode(old)
                    if d.modes[old].color_mode == ModeColors.PER_LED:
                        d.set_colors(colors)
    elif target.startswith('via:'):
        path = next((p for r, p in via_devices() if r['id'] == target), None)
        if not path:
            raise ValueError('找不到指定的 VIA 键盘')
        dev = hid.device()
        dev.open_path(path)
        try:
            via = Via(dev)
            try:
                previous = None
                def draw(colors):
                    nonlocal previous
                    if colors != previous:
                        via.draw(colors)
                        previous = colors
                    if via.read(2)[0] != 1:
                        raise ValueError('固件没有进入常亮模式')
                yield [0], .15, draw
            finally:
                via.restore()
        finally:
            dev.close()
    else:
        raise ValueError('未知设备')
