"""Unit tests for Logitech G610 Lighting Studio."""
import base64
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'backend' / 'g610'))

from g610_effect import Effect, read_lamps
from g610_hid import encode_commit_packet, encode_key_packets
from g610_inputs import scan_to_usage
from g610_ipc import FrameBus, LAMP_COUNT
from g610_settings import DEFAULTS, restore_snapshot, valid


class TestGeometryAndInputs(unittest.TestCase):
    def test_lamps_integrity(self):
        lamps = read_lamps()
        self.assertEqual(len(lamps), LAMP_COUNT)
        self.assertEqual([l['id'] for l in lamps], list(range(LAMP_COUNT)))
        self.assertEqual(sum(l['zone'] == 'key' for l in lamps), 104)
        self.assertEqual(sum(l['zone'] == 'media' for l in lamps), 5)
        self.assertEqual(sum(l['zone'] == 'logo' for l in lamps), 1)

    def test_special_104_key_scancodes(self):
        self.assertEqual(scan_to_usage(0x37, 2, 0x2C), 70)   # PrintScreen (E0 37)
        self.assertEqual(scan_to_usage(0x45, 4, 0x13), 72)   # Pause/Break (E1 45)
        self.assertEqual(scan_to_usage(0x45, 0, 0x90), 83)   # NumLock (45)
        self.assertEqual(scan_to_usage(0x46, 0, 0x91), 71)   # ScrollLock
        self.assertEqual(scan_to_usage(0x5B, 2, 0x5B), 227)  # LWin
        self.assertEqual(scan_to_usage(0x5C, 2, 0x5C), 231)  # RWin
        self.assertEqual(scan_to_usage(0x5D, 2, 0x5D), 101)  # Menu
        self.assertEqual(scan_to_usage(0x1D, 2, 0xA3), 228)  # RCtrl
        self.assertEqual(scan_to_usage(0x22, 0, 0x47), 10)   # G


class TestSettings(unittest.TestCase):
    def test_validation_and_restore(self):
        self.assertTrue(valid('brightness', 100))
        self.assertFalse(valid('brightness', 101))
        self.assertFalse(valid('brightness', True))
        self.assertTrue(valid('extra_leds', 'follow'))
        self.assertFalse(valid('extra_leds', 'rainbow'))
        snap = restore_snapshot({'brightness': 75, 'contrast': 150, 'bad_field': 123, 'idle_brightness': 999})
        self.assertEqual(snap['brightness'], 75)
        self.assertEqual(snap['contrast'], 150)
        self.assertEqual(snap['idle_brightness'], DEFAULTS['idle_brightness'])
        self.assertNotIn('bad_field', snap)


class TestEffect(unittest.TestCase):
    def setUp(self):
        self.lamps = read_lamps()
        self.effect = Effect(self.lamps)

    def test_idle_zero_and_idle_backlight(self):
        frame = self.effect.frame(1.0, 0.0)
        self.assertEqual(frame, [0] * LAMP_COUNT)
        cfg = dict(DEFAULTS, idle_brightness=20, extra_leds='off')
        self.effect.configure(cfg)
        frame2 = self.effect.frame(1.1, 0.0)
        self.assertGreater(frame2[0], 0)
        self.assertEqual(frame2[109], 0)  # G logo off
        self.assertEqual(frame2[104], 0)  # media off

    def test_touch_bloom_peaks_at_pressed_key(self):
        self.effect.press(10, 1.0)  # G key
        frame1 = self.effect.frame(1.03, 0.0)
        g_idx = next(l['id'] for l in self.lamps if l['usage'] == 10)
        d_idx = next(l['id'] for l in self.lamps if l['usage'] == 7)   # 2 keys away
        s_idx = next(l['id'] for l in self.lamps if l['usage'] == 22)  # 3 keys away
        esc_idx = next(l['id'] for l in self.lamps if l['usage'] == 41)
        # Single tap: pressed key is bright, 2-3 keys away is gently dim, far keys off
        self.assertGreater(frame1[g_idx], 220)
        self.assertLess(frame1[d_idx], 80)
        self.assertEqual(frame1[esc_idx], 0)

    def test_consecutive_taps_stack_brighter_and_expand_outward(self):
        d_idx = next(l['id'] for l in self.lamps if l['usage'] == 7)
        s_idx = next(l['id'] for l in self.lamps if l['usage'] == 22)
        self.effect.press(10, 1.00)
        single = self.effect.frame(1.16, 0.0)
        self.effect.press(10, 1.10)
        self.effect.press(10, 1.20)
        triple = self.effect.frame(1.24, 0.0)
        self.assertGreater(triple[d_idx], single[d_idx] * 2)
        self.assertGreater(triple[s_idx], single[s_idx] * 2)

    def test_mouse_click_sides(self):
        self.effect.configure(dict(DEFAULTS, mouse_clicks=True, mouse_side='right', mouse_shape='linear'))
        self.effect.click('left', 1.0)
        frame = self.effect.frame(1.05, 0.0)
        right_key = next(l['id'] for l in self.lamps if l['usage'] == 87)  # KP+
        left_key = next(l['id'] for l in self.lamps if l['usage'] == 41)   # Esc
        self.assertGreater(frame[right_key], frame[left_key])

    def test_music_radial_and_spectrum(self):
        frame_rad = self.effect.frame(1.0, 0.35, hits=[(0.98, 0.8)], detail=(0.5, 0.2, 0.1))
        self.assertGreater(max(frame_rad), 50)
        self.effect.configure(dict(DEFAULTS, music_mode='spectrum'))
        frame_spec = self.effect.frame(1.04, 0.35, spectrum=(0.4, 0.2, 0.1))
        self.assertGreater(max(frame_spec), 30)


class TestHIDEncodingAndIPC(unittest.TestCase):
    def test_hid_packet_encoding(self):
        items = [(i, i * 10) for i in range(1, 31)]  # 30 keys -> 14 + 14 + 2 = 3 packets
        pkts = encode_key_packets(0x0C, 0x01, items)
        self.assertEqual(len(pkts), 3)
        self.assertTrue(all(len(p) == 64 for p in pkts))
        self.assertEqual(list(pkts[0][:8]), [0x12, 0xFF, 0x0C, 0x3A, 0x00, 0x01, 0x00, 14])
        self.assertEqual(list(pkts[2][:8]), [0x12, 0xFF, 0x0C, 0x3A, 0x00, 0x01, 0x00, 2])
        # Value clamping check (30 * 10 = 300 -> 255)
        self.assertEqual(list(pkts[2][12:16]), [30, 255, 255, 255])
        commit = encode_commit_packet(0x0C)
        self.assertEqual(len(commit), 20)
        self.assertEqual(list(commit[:4]), [0x11, 0xFF, 0x0C, 0x5A])

    def test_framebus_roundtrip(self):
        from unittest.mock import patch
        import uuid
        with patch('g610_ipc.PREFIX', 'Local\\G610.Test.' + uuid.uuid4().hex):
            bus = FrameBus()
        try:
            sample = [(i * 2) % 256 for i in range(LAMP_COUNT)]
            bus.publish('live', sample)
            read1 = bus.read()
            self.assertEqual(read1['state'], 'live')
            self.assertEqual(list(base64.b64decode(read1['levels'])), sample)
            read2 = bus.read(after=read1['seq'])
            self.assertNotIn('levels', read2)
            bus.publish('offline')
            self.assertEqual(bus.read()['state'], 'offline')
        finally:
            bus.close()


if __name__ == '__main__':
    unittest.main()
