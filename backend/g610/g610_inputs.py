"""Windows Raw Input listener for Logitech G610 keys and mouse clicks.
No text translation, clipboard access, audio capture or input history."""
import ctypes as ct
from ctypes import wintypes as wt


u = ct.WinDLL('user32', use_last_error=True)
ptr = ct.c_void_p
u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                              ct.c_int, ct.c_int, ct.c_int, ct.c_int, ptr, ptr, ptr, ptr]
u.CreateWindowExW.restype = ptr
u.RegisterRawInputDevices.argtypes = [ptr, wt.UINT, wt.UINT]
u.GetRawInputData.argtypes = [ptr, wt.UINT, ptr, ct.POINTER(wt.UINT), wt.UINT]
u.GetRawInputData.restype = wt.UINT
u.GetRawInputDeviceInfoW.argtypes = [ptr, wt.UINT, ptr, ct.POINTER(wt.UINT)]
u.GetRawInputDeviceInfoW.restype = wt.UINT
u.PeekMessageW.argtypes = [ct.POINTER(wt.MSG), ptr, wt.UINT, wt.UINT, wt.UINT]
u.DispatchMessageW.argtypes = [ct.POINTER(wt.MSG)]
u.DispatchMessageW.restype = ct.c_ssize_t
u.DestroyWindow.argtypes = [ptr]


class Subscription(ct.Structure):
    _fields_ = [('page', wt.WORD), ('usage', wt.WORD), ('flags', wt.DWORD), ('window', ptr)]


class Header(ct.Structure):
    _fields_ = [('type', wt.DWORD), ('size', wt.DWORD), ('device', ptr), ('param', ct.c_size_t)]


class Key(ct.Structure):
    _fields_ = [('scan', wt.WORD), ('flags', wt.WORD), ('reserved', wt.WORD),
                ('vkey', wt.WORD), ('message', wt.UINT), ('extra', wt.ULONG)]


class Mouse(ct.Structure):
    _fields_ = [('flags', wt.WORD), ('buttons', wt.DWORD), ('raw_buttons', wt.DWORD),
                ('dx', wt.LONG), ('dy', wt.LONG), ('extra', wt.DWORD)]


class Payload(ct.Union):
    _fields_ = [('key', Key), ('mouse', Mouse)]


class Packet(ct.Structure):
    _fields_ = [('header', Header), ('data', Payload)]


# Physical PC set-1 scan codes to USB HID keyboard usages (104-key US ANSI).
SCAN = dict(enumerate([
    0, 41, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 45, 46, 42, 43,
    20, 26, 8, 21, 23, 28, 24, 12, 18, 19, 47, 48, 40, 224, 4, 22,
    7, 9, 10, 11, 13, 14, 15, 51, 52, 53, 225, 49, 29, 27, 6, 25,
    5, 17, 16, 54, 55, 56, 229, 85, 226, 44, 57, 58, 59, 60, 61, 62,
    63, 64, 65, 66, 67, 83, 71, 95, 96, 97, 86, 92, 93, 94, 87, 89,
    90, 91, 98, 99]))
SCAN.update({0x54: 70, 0x57: 68, 0x58: 69})
EXT = {
    0x1c: 88, 0x1d: 228, 0x35: 84, 0x37: 70, 0x38: 230,
    0x46: 72, 0x47: 74, 0x48: 82, 0x49: 75, 0x4b: 80,
    0x4d: 79, 0x4f: 77, 0x50: 81, 0x51: 78, 0x52: 73,
    0x53: 76, 0x5b: 227, 0x5c: 231, 0x5d: 101,
}


def scan_to_usage(scan, flags, vkey=0):
    if flags & 4 and vkey == 0x13:
        return 72  # Pause/Break (E1 1D 45)
    return (EXT if flags & 2 else SCAN).get(scan)


class Keyboard:
    def __init__(self):
        self.window = u.CreateWindowExW(0, 'STATIC', 'G610 lighting input', 0, 0, 0, 0, 0,
                                        ptr(-3), None, None, None)
        if not self.window:
            raise ct.WinError(ct.get_last_error())
        sub = Subscription(1, 6, 0x2100, self.window)  # INPUTSINK and DEVNOTIFY
        if not u.RegisterRawInputDevices(ct.byref(sub), 1, ct.sizeof(sub)):
            raise ct.WinError(ct.get_last_error())
        self.sources = {}
        self.held = set()
        self.mouse_enabled = False
        self.packet = Packet()

    def enable_mouse(self, enabled):
        if self.mouse_enabled == enabled:
            return
        sub = Subscription(1, 2, 0x100 if enabled else 1, self.window if enabled else None)
        if not u.RegisterRawInputDevices(ct.byref(sub), 1, ct.sizeof(sub)):
            raise ct.WinError(ct.get_last_error())
        self.mouse_enabled = enabled

    def _accept_keyboard(self, device):
        # Accept real hardware/Logitech keyboards (G610 MI_00, MI_01 NKRO, and G HUB Virtual C232);
        # ignore synthetic software-injected events (device == 0).
        if not device:
            return False
        if device not in self.sources:
            name = ct.create_unicode_buffer(1024)
            size = wt.UINT(len(name))
            n = u.GetRawInputDeviceInfoW(device, 0x20000007, name, ct.byref(size))
            dev = name.value.upper() if n != 0xffffffff else ''
            self.sources[device] = ('VID_046D&PID_C338' in dev
                                    or 'VID_046D&PID_C232' in dev
                                    or dev.startswith(r'\\?\HID#'))
        return self.sources[device]

    def _read(self, ref, press, click, release=None):
        packet = self.packet
        size = wt.UINT(ct.sizeof(packet))
        length = u.GetRawInputData(ref, 0x10000003, ct.byref(packet), ct.byref(size), ct.sizeof(Header))
        if length == 0xffffffff or length < ct.sizeof(Header):
            return
        header = packet.header
        if header.type == 0:
            if self.mouse_enabled and length >= Packet.data.offset + ct.sizeof(Mouse):
                buttons = packet.data.mouse.buttons
                if buttons & 1:
                    click('left')
                if buttons & 4:
                    click('right')
            return
        if header.type != 1 or length < Packet.data.offset + ct.sizeof(Key) or not self._accept_keyboard(header.device):
            return
        key = packet.data.key
        usage = scan_to_usage(key.scan, key.flags, key.vkey)
        if not usage:
            return
        identity = (header.device, usage)
        if key.flags & 1:
            if identity in self.held:
                self.held.discard(identity)
                if release and not any(u_ == usage for _, u_ in self.held):
                    release(usage)
        elif identity not in self.held:
            self.held.add(identity)
            press(usage)

    def poll(self, press, click, release=None):
        msg = wt.MSG()
        while u.PeekMessageW(ct.byref(msg), None, 0, 0, 1):
            if msg.message == 0xff:
                self._read(msg.lParam, press, click, release)
            elif msg.message == 0xfe:
                self.sources.clear()
                if release:
                    for _, usage in list(self.held):
                        release(usage)
                self.held.clear()
            u.DispatchMessageW(ct.byref(msg))

    def close(self):
        self.enable_mouse(False)
        sub = Subscription(1, 6, 1, None)
        u.RegisterRawInputDevices(ct.byref(sub), 1, ct.sizeof(sub))
        u.DestroyWindow(self.window)
