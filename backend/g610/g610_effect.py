"""Logitech G610 geometry and MADE90-faithful monochrome white lighting renderer."""
import json
import math
from pathlib import Path
import sys

from g610_settings import DEFAULTS


def _asset_path(name):
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    if (base / 'g610' / 'panel').is_dir():
        base = base / 'g610'
    candidate = base / 'panel' / name
    if candidate.is_file():
        return candidate
    return Path(__file__).resolve().with_name('panel') / name


def read_lamps():
    return json.loads(_asset_path('lamps.json').read_text(encoding='utf-8'))


class Effect:
    def __init__(self, lamps):
        self.lamps = lamps
        keys = [l for l in lamps if l['zone'] == 'key']
        xmin = min(l['x_mm'] for l in keys)
        xmax = max(l['x_mm'] for l in keys)
        ymin = min(l['y_mm'] for l in keys)
        ymax = max(l['y_mm'] for l in keys)
        cx = (xmin + xmax) / 2.0
        cy = (ymin + ymax) / 2.0

        def distances(x, y):
            return [math.hypot(l['x_mm'] - x, l['y_mm'] - y) for l in lamps]

        self.center = distances(cx, cy)
        self.full_span = max(d for d, l in zip(self.center, lamps) if l['zone'] == 'key')
        self.core_radius = min(d for d, l in zip(self.center, lamps) if l['zone'] == 'key')
        self.from_key = {l['usage']: distances(l['x_mm'], l['y_mm']) for l in keys if l['usage']}
        self.key_index = {l['usage']: l['id'] for l in keys if l['usage']}
        self.is_extra = [l['zone'] != 'key' for l in lamps]

        mouse_y = next((l['y_mm'] for l in keys if l['usage'] == 87), cy)
        self.mouse_maps = {}
        for side, edge_x, sign in (('right', xmax, -1.0), ('left', xmin, 1.0)):
            self.mouse_maps[side, 'linear'] = [max(0.0, sign * (l['x_mm'] - edge_x)) for l in lamps]
            self.mouse_maps[side, 'spot'] = distances(edge_x, mouse_y)

        self.spectrum_map = [
            (min(2.0, max(0.0, 2.0 * (l['x_mm'] - xmin) / (xmax - xmin))),
             min(1.0, max(0.0, (ymax - l['y_mm']) / (ymax - ymin))))
            for l in lamps
        ]

        self.band_energy = [0.0, 0.0, 0.0]
        self.touch = []
        self.held = {}
        self.clicks = []
        self.beats = []
        self.last_sound = -10.0
        self.energy = 0.0
        self.extent = 0.0
        self.previous_time = None
        self.configure(DEFAULTS)

    def configure(self, settings):
        self.brightness = settings['brightness'] / 100.0
        # Exact monochrome luminance equivalent of MADE90's #FFFFFF core -> #002AFF dim-blue edge (edge_lum=0.19, power=2.2 at contrast=100).
        c = settings['contrast']
        self.edge_lum = max(0.06, min(0.42, 0.19 * (100.0 / c) ** 0.85))
        self.power = max(1.30, min(3.40, 2.20 * (c / 100.0) ** 0.70))
        self.idle_level = (settings['idle_brightness'] / 100.0) ** 1.35 if settings['idle_brightness'] else 0.0
        self.extra_leds = settings['extra_leds']
        self.extra_gain = settings['extra_brightness'] / 100.0
        self.touch_speed = settings['touch_speed'] / 100.0
        self.music_speed = settings['music_speed'] / 100.0
        self.touch_range = settings['touch_range'] / 100.0
        self.mouse_range = settings['mouse_range'] / 100.0
        self.mouse_speed = settings['mouse_speed'] / 100.0
        self.mouse_shape = settings['mouse_shape']
        self.mouse_distance_mm = self.mouse_maps[settings['mouse_side'], self.mouse_shape]
        self.mouse_buttons = settings['mouse_buttons']
        self.mouse_gain = settings['mouse_brightness'] / 100.0
        self.touch_gain = settings['touch_brightness'] / 100.0
        self.music_gain = settings['music_brightness'] / 100.0
        self.span = self.full_span * settings['music_range'] / 100.0
        self.sensitivity = settings['music_sensitivity'] / 100.0
        self.mouse_enabled = settings['mouse_clicks']
        if not self.mouse_enabled:
            self.clicks.clear()
        self.music_mode = settings['music_mode']

    def _palette_lum(self, x):
        t = min(1.0, max(0.0, x))
        return self.edge_lum + (1.0 - self.edge_lum) * (t ** self.power)

    def press(self, usage, now):
        if usage in self.from_key:
            dists = self.from_key[usage]
            key_idx = self.key_index[usage]
            # Count nearby active ripples (<75mm) so consecutive taps progressively expand outward.
            nearby = sum(
                1 for t, _, prev_dists in self.touch
                if (now - t) * self.touch_speed < 0.95 and prev_dists[key_idx] < 75.0
            )
            self.touch = self.touch[-24:] + [(now, min(4, nearby), dists)]

    def release(self, usage, now):
        pass

    def click(self, button, now):
        if self.mouse_enabled and button in ('left', 'right') and self.mouse_buttons in ('both', button):
            active = sum(1 for t, _ in self.clicks if (now - t) * self.mouse_speed < 0.95)
            self.clicks = self.clicks[-15:] + [(now, min(4, active))]

    def _finalize_lamp(self, signal, is_extra):
        if is_extra:
            if self.extra_leds == 'off':
                return 0
            if self.extra_leds == 'steady':
                return min(255, max(0, round(255.0 * self.brightness * self.extra_gain)))
            scale = self.brightness * self.extra_gain
        else:
            scale = self.brightness
        s = min(1.0, max(0.0, signal))
        level = self.idle_level + (1.0 - self.idle_level) * s
        return min(255, max(0, round(255.0 * scale * level)))

    def frame(self, now, level, hits=(), detail=(0.0, 0.0, 0.0), spectrum=(0.0, 0.0, 0.0)):
        dt = 0.035 if self.previous_time is None else max(0.0, now - self.previous_time)
        self.previous_time = now
        audible = max(0.0, level - 0.0015)
        low, mid, high = detail
        base = (audible * (0.7 + 3.2 * self.sensitivity)) ** 0.55
        loudness = min(1.0, base)
        target = min(1.0, loudness * (1.0 + 0.42 * low + 0.16 * mid))
        reach = min(1.0, loudness ** 2.35 * (1.0 + 0.28 * low + 0.10 * mid))
        extent_target = 0.05 + 0.95 * reach if audible else 0.0
        extent_smoothing = 0.055 if extent_target > self.extent else 0.14
        self.extent += (extent_target - self.extent) * -math.expm1(-dt * self.music_speed / extent_smoothing)
        smoothing = 0.045 if target > self.energy else 0.12
        self.energy += (target - self.energy) * -math.expm1(-dt * self.music_speed / smoothing)
        if self.energy < 0.003:
            self.energy = 0.0
        if level > 0.0015 or hits:
            self.last_sound = now
        self.beats.extend((t, v, self.span * extent_target) for t, v in hits)
        self.touch = [(t, stk, d) for t, stk, d in self.touch if (now - t) * self.touch_speed < 0.95]
        self.clicks = [(t, stk) for t, stk in self.clicks if (now - t) * self.mouse_speed < 0.95]
        self.beats = [beat for beat in self.beats if (now - beat[0]) * self.music_speed < 0.95]
        tail = max(0.0, 1.0 - max(0.0, now - self.last_sound - 0.08) / 0.35)
        if not tail:
            self.beats.clear()
        if self.music_mode == 'spectrum':
            for j, amp in enumerate(spectrum):
                strength = min(1.0, (max(0.0, amp - 0.0015) * (0.7 + 3.2 * self.sensitivity)) ** 0.65)
                k = 0.045 if strength > self.band_energy[j] else 0.15
                self.band_energy[j] += (strength - self.band_energy[j]) * -math.expm1(-dt * self.music_speed / k)
                if self.band_energy[j] < 0.003:
                    self.band_energy[j] = 0.0
        else:
            self.band_energy = [0.0, 0.0, 0.0]

        if not self.touch and not self.clicks and not self.beats and not self.energy and not any(self.band_energy):
            return [self._finalize_lamp(0.0, ex) for ex in self.is_extra]

        # Exact MADE90 envelope with progressive stack reach boost on consecutive taps/clicks.
        def envelope(start, scale, speed):
            age = max(0.0, now - start) * speed
            reach_mm = (46.0 + 57.0 * -math.expm1(-age / 0.105)) * scale
            return 1.0 / reach_mm, (1.0 - age / 0.95) ** 1.2

        spots = [
            (dists, *envelope(t, self.touch_range * (1.0 + 0.12 * stk), self.touch_speed))
            for t, stk, dists in self.touch if self.touch_gain
        ]
        base_width = self.mouse_range * (3.8 if self.mouse_shape == 'linear' else 1.7)
        mouse_ramps = [
            envelope(t, base_width * (1.0 + 0.13 * stk), self.mouse_speed)
            for t, stk in self.clicks if self.mouse_gain
        ]
        radius = self.span * self.extent
        color_width = max(12.0, radius - self.core_radius)
        result = []

        for i, d in enumerate(self.center):
            is_extra = self.is_extra[i]
            if is_extra and self.extra_leds != 'follow':
                result.append(self._finalize_lamp(0.0, True))
                continue

            mouse_heat = touch_heat = 0.0
            for inverse_width, intensity in mouse_ramps:
                amount = max(0.0, 1.0 - self.mouse_distance_mm[i] * inverse_width)
                if self.mouse_shape == 'spot':
                    amount = amount ** 2 * (3.0 - 2.0 * amount)
                mouse_heat += intensity * amount
            for dists, inverse_radius, intensity in spots:
                u = dists[i] * inverse_radius
                if u < 1.0:
                    touch_heat += intensity * (1.0 - u) ** 2 * (1.0 + 2.0 * u)

            total = touch_heat + mouse_heat
            heat = min(1.0, total)
            if self.music_mode == 'spectrum':
                x, height = self.spectrum_map[i]
                j = min(1, int(x))
                amp = self.band_energy[j] + (self.band_energy[j + 1] - self.band_energy[j]) * (x - j)
                extent = amp * self.span / self.full_span if self.full_span else 0.0
                fill = min(1.0, max(0.0, (extent - height) * 6.0 + 0.45))
                music = amp * fill if self.span else 0.0
                edge_mix = 1.0 - amp
            else:
                fill = max(0.0, min(1.0, (radius + 12.0 - d) / 23.0))
                position = min(2.0, 2.0 * d / max(19.0, radius))
                if position < 1.0:
                    accent = low + position * (mid - low)
                else:
                    accent = mid + (position - 1.0) * (high - mid)
                music = min(1.0, self.energy * fill * (0.58 + 0.42 * max(0.0, 1.0 - abs(d - radius) / 25.0))
                            * (1.0 + 0.85 * accent))
                for t, v, limit in self.beats:
                    age = max(0.0, now - t) * self.music_speed
                    delta = abs(d - (120.0 + 155.0 * v) * age) / (16.0 + 12.0 * v)
                    if delta < 1.0 and d < limit + 10.0:
                        edge = min(1.0, (limit + 10.0 - d) / 12.0)
                        music = max(music, (1.0 - delta) ** 1.5 * v * (1.0 - age / 0.95) * tail * edge)
                music *= max(0.0, min(1.0, (self.span + 10.0 - d) / 10.0))
                if self.span == 0:
                    music = 0.0
                edge_mix = min(1.0, max(0.0, d - self.core_radius) / color_width)

            hot_lum = self._palette_lum(heat)
            weighted = touch_heat * self.touch_gain + mouse_heat * self.mouse_gain
            opacity = heat * (weighted / total) if total else 0.0
            music_scaled = music * self.music_gain
            music_lum = self._palette_lum(1.0 - edge_mix)
            signal = music_lum * music_scaled * (1.0 - opacity) + hot_lum * opacity
            result.append(self._finalize_lamp(signal, is_extra))
        return result
