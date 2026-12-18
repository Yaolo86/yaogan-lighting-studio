"""Loopback test fixture for the SDK client, never accesses physical devices."""
import socketserver
import struct
from threading import Thread
from openrgb import utils as u


def controller():
    mode = u.ModeData(0, 'Direct', 0, u.ModeFlags.HAS_PER_LED_COLOR, *([None]*9),
                      u.ModeColors.PER_LED, None)
    meta = u.MetaData('QA', 'Fixture', '1', '123', 'Virtual')
    return u.ControllerData('Test Keyboard', meta, u.DeviceType.KEYBOARD,
                            [u.LEDData('A',0), u.LEDData('B',1)], [], [mode],
                            [u.RGBColor(1,2,3), u.RGBColor(4,5,6)], 0).pack(4)


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        while True:
            header = self.rfile.read(16)
            if not header:
                return
            magic, number, op, size = struct.unpack('<4sIII', header)
            data = self.rfile.read(size)
            if op == 1050:
                self.server.frames.append(data[6:])
            result = self.server.responses.get(op)
            if result:
                self.wfile.write(struct.pack('<4sIII',magic,number,op,len(result))+result)


class Fixture(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __exit__(self, *args):
        self.shutdown()
        self.server_close()

    def __init__(self, port=0):
        super().__init__(('127.0.0.1',port), Handler)
        self.frames = []
        self.responses = {0:struct.pack('<I',1), 1:controller(), 40:struct.pack('<I',4),
                          150:struct.pack('<IH',6,0), 200:struct.pack('<IH',6,0)}
        Thread(target=self.serve_forever, daemon=True).start()
