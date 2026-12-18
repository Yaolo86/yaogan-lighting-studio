"""Multi-model routing checks without connecting or controlling a keyboard."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import lighting_studio as studio


class RoutingTests(unittest.TestCase):
    @patch.object(studio.hid, 'enumerate')
    def test_g610_requires_both_interfaces(self, scan):
        scan.return_value = [dict(usage_page=0xff43, usage=0x602)]
        self.assertFalse(studio.detected('g610'))
        scan.return_value.append(dict(usage_page=0xff43, usage=0x604))
        self.assertTrue(studio.detected('g610'))
        scan.assert_called_with(0x046d, 0xc338)

    @patch.object(studio.hid, 'enumerate')
    def test_receiver_product(self, scan):
        scan.return_value = [dict(usage_page=0xff60, usage=0x61, product_string='Other')]
        self.assertFalse(studio.detected('made90'))
        scan.return_value[0]['product_string'] = 'MADE90 PW-2.4G'
        self.assertTrue(studio.detected('made90'))
        scan.assert_called_with(0x3854, 0x0303)

    def test_scoped_dispatch(self):
        api = studio.Studio.__new__(studio.Studio)
        api._panels = {key: Mock() for key in studio.MODELS}
        api.invoke('g610', 'save', [{'brightness': 48}])
        api._panels['g610'].save.assert_called_once_with({'brightness': 48})
        api._panels['made90'].save.assert_not_called()
        with self.assertRaises(ValueError):
            api.invoke('g610', '__init__', [])
        with patch.object(studio, 'detected', return_value=False):
            with self.assertRaises(ValueError):
                api.invoke('made90', 'start_renderer', [])
        api._panels['made90'].start_renderer.assert_not_called()

    def test_assets(self):
        for key, model in studio.MODELS.items():
            html = studio.page(key)
            self.assertIn(model[0], html)
            self.assertIn('window.mountStudio', html)
            self.assertNotIn('<!--PANEL_', html)
            for method in studio.METHODS:
                self.assertTrue(callable(getattr(model[2].Panel, method)))
