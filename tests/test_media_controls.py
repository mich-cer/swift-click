import copy
import ctypes
import unittest
from unittest.mock import Mock, patch

from swift_click.ble.controller import DEFAULT, Controller, validate
from swift_click.system.media_controls import MEDIA_KEYS, Input, key_events, send_media_key


class MediaTests(unittest.TestCase):
    def test_input_layout_and_all_key_pairs(self):
        self.assertEqual(ctypes.sizeof(Input),40 if ctypes.sizeof(ctypes.c_void_p)==8 else 28)
        for action,vk in MEDIA_KEYS.items():
            events=key_events(action)
            self.assertEqual([event.type for event in events],[1,1])
            self.assertEqual([event.ki.wVk for event in events],[vk,vk])
            self.assertEqual([event.ki.dwFlags for event in events],[1,3])

    def test_sendinput_success_and_partial_failure_release(self):
        api=Mock();api.SendInput.return_value=2
        with patch('swift_click.system.media_controls.sys.platform','win32'),patch('swift_click.system.media_controls._api',return_value=api):
            send_media_key('media_play_pause')
        self.assertEqual(api.SendInput.call_args.args[0],2)
        api.SendInput.side_effect=[1,1]
        with patch('swift_click.system.media_controls.sys.platform','win32'),patch('swift_click.system.media_controls._api',return_value=api):
            with self.assertRaises(RuntimeError):send_media_key('volume_up')
        self.assertEqual(api.SendInput.call_args.args[0],1)


class MediaRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_media_without_mywhoosh_does_not_use_network(self):
        shifter=Mock();shifter.supports.side_effect=AssertionError('network should not be consulted')
        controller=Controller(shifter)
        with patch('swift_click.ble.controller.send_media_key') as send:
            await controller.emit('a','short','volume_up')
            send.assert_called_once_with('volume_up')
        shifter.shift.assert_not_called()
