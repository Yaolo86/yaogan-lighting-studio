from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import lighting_devices as d
import lighting_worker as w
from yaoganctl import call
from sdk_fixture import Fixture
from openrgb import OpenRGBClient


class FakeHid:
    def __init__(self, version=13, channel=3):
        self.version, self.channel = version, channel
        self.writes = []
        self.values = {1:b'\x63', 2:b'\x03', 4:b'\x10\x20'}

    def write(self, packet):
        assert len(packet) == 33 and packet[0] == 0
        self.reply = bytearray(packet[1:])
        op, ch, k = self.reply[:3]
        if op == 1:
            self.reply[2] = self.version
        elif ch == self.channel:
            n = len(self.values[k])
            if op == 8:
                self.reply[3:3+n] = self.values[k]
            elif op == 7:
                self.writes.append(k)
                self.values[k] = bytes(self.reply[3:3+n])
            else:
                raise AssertionError('unexpected command')
        return len(packet)

    def read(self, size, timeout):
        return self.reply


class UniversalTests(unittest.TestCase):
    def test_sdk_transport(self):
        with Fixture() as server, patch('openrgb.OpenRGBClient', lambda addr,port,name:
                                       OpenRGBClient(addr,server.server_address[1],name)):
            rows = d.scan_rgb()
            self.assertEqual(len(rows),1)
            with d.output(rows[0]['id']) as (xs,dt,draw):
                draw([(1,2,3),(7,8,9)])
            time.sleep(.1)
            self.assertEqual(server.frames, [bytes([1,2,3,0,7,8,9,0]),bytes([1,2,3,0,4,5,6,0])])
            server.shutdown()

    def test_via_temporary_only(self):
        for ch in (2,3):
            dev = FakeHid(channel=ch)
            old = dev.values.copy()
            via = d.Via(dev)
            via.draw([(255,0,0)])
            self.assertEqual(dev.values[4],bytes([0,255]))
            via.restore()
            self.assertEqual(dev.values, old)

    def test_unknown_firmware_has_no_set_commands(self):
        for dev in (FakeHid(version=11),FakeHid(channel=6)):
            with self.assertRaises(ValueError):
                d.Via(dev)
            self.assertFalse(dev.writes)

    def test_native_excluded(self):
        with patch.object(d.hid,'enumerate',return_value=[
            dict(vendor_id=0x3854,product_id=0x303,usage_page=p,usage=u)
            for p,u in [(1,6),(0xff60,0x61)]]):
            self.assertEqual(list(d.via_devices()),[])

    def test_windows_projection(self):
        lamps=Mock(lamp_count=2,is_connected=True,is_available=True)
        lamps.min_update_interval.total_seconds.return_value=.05
        lamps.get_lamp_info.return_value.position.x=.5
        with patch.object(d,'windows',return_value=lamps):
            with d.output('windows:test') as (x,delay,draw):
                draw([(40,50,60),(1,2,3)])
                colors, indexes = lamps.set_colors_for_indices.call_args.args
                self.assertEqual(list(indexes),[0,1])
                self.assertEqual(colors[0].r,40)
                lamps.is_available=False
                with self.assertRaises(OSError):
                    draw([(0,0,0)]*2)
            self.assertFalse(lamps.is_enabled)

    def test_presets_and_invalid_input(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(w,'HOME',Path(tmp)):
            key='openrgb:'+'a'*20
            for changes in ({'brightness':True},{'brightness':101},{'mode':'bad'},{'color':'red'},{'path':'..'}):
                with self.assertRaises(ValueError):
                    w.command('set',key,changes)
            with self.assertRaises(ValueError):
                w.command('set','../test',{})
            with self.assertRaises(ValueError):
                call(None,dict(action='set',device='via:'+'1'*20,values={'mode':'music'}))
            w.command('set',key,dict(brightness=42))
            self.assertEqual(w.command('get',key)['values']['brightness'],42)
            self.assertEqual(w.command('get','windows:'+'b'*20)['values'],w.DEFAULT)
            self.assertEqual(w.command('status')['state'],'idle')

    def test_render(self):
        for mode in d.MODES:
            cfg=dict(w.DEFAULT,mode=mode,brightness=0)
            self.assertEqual(w.render(cfg,[0,1],.3,1),[(0,0,0)]*2)
        self.assertEqual(w.render(dict(w.DEFAULT,brightness=100),[0],1),[(64,138,255)])
