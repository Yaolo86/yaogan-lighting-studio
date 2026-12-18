"""Logitech G610 USB HID++ 0x8080 per-key white LED driver with clean G HUB handoff."""
import ctypes as ct
import os
from pathlib import Path
import time

import hid
import psutil

VENDOR_ID = 0x046D
PRODUCT_ID = 0xC338
USAGE_PAGE = 0xFF43
USAGE_SHORT = 0x0602  # 20-byte report ID 0x11
USAGE_LONG = 0x0604   # 64-byte report ID 0x12
SW_ID = 0x0A
DEFAULT_PERKEY_FEATURE = 0x0C
MAX_KEYS_PER_PACKET = 14
LOGI_DEVICETYPE_MONOCHROME = 1

SDK_CANDIDATES = (
    Path(os.environ.get('PROGRAMFILES', r'C:\Program Files')) / 'LGHUB' / 'sdks' / 'sdk_legacy_led_x64.dll',
    Path(os.environ.get('PROGRAMFILES', r'C:\Program Files')) / 'Logitech Gaming Software' / 'SDK' / 'LED' / 'x64' / 'LogitechLed.dll',
)


def _lghub_pid():
    for proc in psutil.process_iter(['pid', 'name']):
        try:
            if (proc.info.get('name') or '').lower() == 'lghub_agent.exe':
                return proc.info['pid']
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return None


class GHubHandoff:
    """Pause Logitech G HUB monochrome keyboard effects while our renderer runs,
    and cleanly hand control back to G HUB on exit."""

    def __init__(self):
        self._dll = None
        self._active = False
        self._agent_pid = None

    def _load_dll(self):
        if self._dll is not None:
            return self._dll
        for path in SDK_CANDIDATES:
            if path.is_file():
                try:
                    dll = ct.CDLL(str(path))
                    dll.LogiLedInitWithName.argtypes = [ct.c_char_p]
                    dll.LogiLedInitWithName.restype = ct.c_bool
                    dll.LogiLedSetTargetDevice.argtypes = [ct.c_int]
                    dll.LogiLedSetTargetDevice.restype = ct.c_bool
                    dll.LogiLedSetLighting.argtypes = [ct.c_int, ct.c_int, ct.c_int]
                    dll.LogiLedSetLighting.restype = ct.c_bool
                    dll.LogiLedShutdown.argtypes = []
                    dll.LogiLedShutdown.restype = None
                    self._dll = dll
                    return dll
                except OSError:
                    continue
        return None

    def ensure_paused(self, force=False):
        pid = _lghub_pid()
        if pid is None:
            if self._active:
                self.release()
            return False
        if self._active and pid == self._agent_pid and not force:
            return False
        if self._active:
            self.release()
        dll = self._load_dll()
        if dll is None:
            return False
        try:
            if dll.LogiLedInitWithName(b'G610 Lighting Studio'):
                time.sleep(0.25)
                dll.LogiLedSetTargetDevice(LOGI_DEVICETYPE_MONOCHROME)
                dll.LogiLedSetLighting(0, 0, 0)
                time.sleep(0.22)
                self._active = True
                self._agent_pid = pid
                return True
        except OSError:
            pass
        return False

    def release(self):
        if self._active and self._dll is not None:
            try:
                self._dll.LogiLedShutdown()
            except OSError:
                pass
        self._active = False
        self._agent_pid = None


def encode_key_packets(feature_idx, group, items):
    """Encode (code, brightness) pairs into 64-byte HID++ 0x8080 fn=3 packets."""
    packets = []
    for i in range(0, len(items), MAX_KEYS_PER_PACKET):
        chunk = items[i:i + MAX_KEYS_PER_PACKET]
        pkt = bytearray(64)
        pkt[0] = 0x12
        pkt[1] = 0xFF
        pkt[2] = feature_idx
        pkt[3] = 0x30 | SW_ID
        pkt[4] = 0x00
        pkt[5] = group
        pkt[6] = 0x00
        pkt[7] = len(chunk)
        offset = 8
        for code, level in chunk:
            v = 0 if level < 0 else 255 if level > 255 else int(level)
            pkt[offset] = code & 0xFF
            pkt[offset + 1] = v
            pkt[offset + 2] = v
            pkt[offset + 3] = v
            offset += 4
        packets.append(bytes(pkt))
    return packets


def encode_commit_packet(feature_idx):
    pkt = bytearray(20)
    pkt[0] = 0x11
    pkt[1] = 0xFF
    pkt[2] = feature_idx
    pkt[3] = 0x50 | SW_ID
    return bytes(pkt)


class G610Lights:
    """Direct HID++ 0x8080 monochrome per-key controller for Logitech G610."""

    def __init__(self, lamps, handoff=None):
        self.lamps = lamps
        self.handoff = handoff or GHubHandoff()
        self._owns_handoff = handoff is None
        self.short_handle = None
        self.long_handle = None
        self.feature_idx = DEFAULT_PERKEY_FEATURE
        self._sent = None
        self.ghub_intruded = False

    def _drain(self):
        while self.short_handle.read(20, 4):
            pass

    def _resolve_feature(self):
        req = bytearray(20)
        req[0] = 0x11
        req[1] = 0xFF
        req[2] = 0x00
        req[3] = SW_ID
        req[4] = 0x80
        req[5] = 0x80
        self.short_handle.write(bytes(req))
        deadline = time.monotonic() + 0.4
        while time.monotonic() < deadline:
            resp = self.short_handle.read(20, 40)
            if resp and resp[0] == 0x11 and resp[1] == 0xFF and resp[2] == 0x00 and resp[3] == SW_ID:
                if resp[4]:
                    return resp[4]
                break
        return DEFAULT_PERKEY_FEATURE

    def _wait_commit_ack(self):
        fn_sw = 0x50 | SW_ID
        deadline = time.monotonic() + 0.45
        while time.monotonic() < deadline:
            resp = self.short_handle.read(20, 45)
            if not resp:
                continue
            if resp[0] == 0x11 and resp[1] == 0xFF:
                if resp[2] == self.feature_idx and resp[3] == fn_sw:
                    return
                if resp[2] == self.feature_idx and (resp[3] & 0x0F) != SW_ID:
                    self.ghub_intruded = True
                    continue
                if resp[2] == 0xFF and resp[3] == self.feature_idx and resp[4] == fn_sw:
                    raise OSError('G610 HID++ commit error ' + bytes(resp[:8]).hex())
        raise TimeoutError('No G610 commit acknowledgement')

    def check_intrusion(self):
        """Return True if _wait_commit_ack observed any foreign (G HUB) HID++ LED packets."""
        if self.ghub_intruded:
            self.ghub_intruded = False
            return True
        return False

    def __enter__(self):
        devices = hid.enumerate(VENDOR_ID, PRODUCT_ID)
        short_dev = next((d for d in devices if d['usage_page'] == USAGE_PAGE and d['usage'] == USAGE_SHORT), None)
        long_dev = next((d for d in devices if d['usage_page'] == USAGE_PAGE and d['usage'] == USAGE_LONG), None)
        if not short_dev or not long_dev:
            raise OSError('Logitech G610 HID lighting interface not found')
        self.handoff.ensure_paused()
        self.short_handle = hid.device()
        self.long_handle = hid.device()
        try:
            self.short_handle.open_path(short_dev['path'])
            self.long_handle.open_path(long_dev['path'])
            self._drain()
            self.feature_idx = self._resolve_feature()
            self._sent = None
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def display(self, levels, force_full=False):
        if len(levels) != len(self.lamps):
            raise ValueError('Unexpected G610 lamp count')
        full = force_full or self._sent is None
        groups = {}
        for i, lamp in enumerate(self.lamps):
            v = levels[i]
            if full or v != self._sent[i]:
                groups.setdefault(lamp['group'], []).append((lamp['code'], v))
        if not groups and not full:
            return False
        for group in (0x01, 0x02, 0x10):
            items = groups.get(group)
            if not items:
                continue
            for pkt in encode_key_packets(self.feature_idx, group, items):
                if self.long_handle.write(pkt) != 64:
                    raise OSError('Incomplete G610 key packet write')
        commit = encode_commit_packet(self.feature_idx)
        if self.short_handle.write(commit) != 20:
            raise OSError('Incomplete G610 commit packet write')
        self._wait_commit_ack()
        self._sent = list(levels)
        return True

    def __exit__(self, *_):
        try:
            if not self.handoff._active and self.short_handle and self.long_handle:
                # Without G HUB, leave a clean medium-bright white backlight on exit.
                try:
                    self.display([180] * len(self.lamps), force_full=True)
                except (OSError, TimeoutError):
                    pass
        finally:
            for h in (self.long_handle, self.short_handle):
                if h:
                    try:
                        h.close()
                    except OSError:
                        pass
            self.long_handle = self.short_handle = None
            self._sent = None
            if self._owns_handoff:
                self.handoff.release()
