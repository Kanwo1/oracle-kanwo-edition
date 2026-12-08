"""No host input is injected by these deterministic transport/lease tests."""
import ctypes
import importlib.util
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("oracle_exclusive", Path(__file__).parents[1]/"src/shared/exclusive_input.py")
oi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oi)


class FakeHooks:
    def __init__(self, *args):
        self.started = self.stopped = False
    def start(self): self.started = True
    def stop(self): self.stopped = True


class InputTests(unittest.TestCase):
    def setUp(self):
        self.clear_existing=patch.object(oi,"_oi_clear_existing_input")
        self.clear_existing.start()
        self.addCleanup(self.clear_existing.stop)

    def test_existing_modifiers_and_mouse_are_released_on_takeover(self):
        self.clear_existing.stop()
        events=[]
        held={0xA2,0xA4,0x5B,1}
        with patch.object(oi._oi_u,"GetAsyncKeyState",lambda vk:0x8000 if vk in held else 0), \
             patch.object(oi,"_oi_send",lambda *items:events.extend(items)):
            oi._oi_clear_existing_input()
        self.assertEqual(len(events),4)
        self.assertEqual(events[0].value.mi.flags,4)
        self.assertTrue(all(event.value.ki.flags & 2 for event in events[1:]))
        self.assertTrue(all(event.value.ki.extra==oi._OI_TAG for event in events[1:]))

    def test_markers_survive_32_bit_hooks(self):
        self.assertNotEqual(oi._OI_TAG,oi._OI_BAD_TAG)
        for marker in (oi._OI_TAG,oi._OI_BAD_TAG):
            self.assertEqual(ctypes.c_uint32(marker).value,marker)
            self.assertEqual(ctypes.c_int32(marker).value,marker)

    def test_windows_structure_sizes(self):
        self.assertEqual(ctypes.sizeof(oi._OIInput), 40)
        self.assertEqual(ctypes.sizeof(oi._OIKeyInput), 24)

    def test_all_physical_virtual_keys(self):
        for vk in range(1,255):
            if vk == 0xE7: continue
            down = oi._oi_key_event(oi.oracle_key_packet(vk))
            up = oi._oi_key_event(oi.oracle_key_packet(vk,pressed=False))
            self.assertEqual((down.value.ki.vk,up.value.ki.vk),(vk,vk))
            self.assertEqual(up.value.ki.flags & 2,2)

    def test_keypad_enter_arrows_and_right_modifiers(self):
        for vk,scan in [(13,0x1C),(0x27,0x4D),(0xA3,0x1D),(0xA5,0x38),(0x6F,0x35)]:
            plain = oi._oi_key_event(oi.oracle_key_packet(vk,scan))
            extra = oi._oi_key_event(oi.oracle_key_packet(vk,scan,True))
            self.assertEqual(plain.value.ki.scan,extra.value.ki.scan)
            self.assertFalse(plain.value.ki.flags & 1)
            self.assertTrue(extra.value.ki.flags & 1)
            self.assertTrue(extra.value.ki.flags & 8)
        self.assertTrue(oi.oracle_key_packet(0xA3,0x11D)["extended"])
        self.assertTrue(oi.oracle_key_packet(0xA3,0xE01D)["extended"])
        self.assertFalse(oi._oi_key_event(oi.oracle_key_packet(0x13,0xE11D)).value.ki.flags & 8)

    def test_unicode_surrogates(self):
        result=[]
        with patch.object(oi,"_oi_send",lambda *items:result.extend(items)):
            oi.oracle_inject_text("Ж😀")
        self.assertEqual([x.value.ki.scan for x in result],[0x416,0x416,0xD83D,0xD83D,0xDE00,0xDE00])
        self.assertEqual([x.value.ki.flags for x in result],[4,6,4,6,4,6])
        self.assertTrue(all(x.value.ki.extra==oi._OI_TAG for x in result))

    def test_windows_shell_keys_preserve_virtual_key_and_extended_flag(self):
        for vk in (0x5B,0x5C):
            for pressed in (True,False):
                event=oi._oi_key_event(oi.oracle_key_packet(vk,vk,True,pressed)).value.ki
                self.assertEqual(event.vk,vk)
                self.assertEqual(event.scan,vk)
                self.assertEqual(event.flags,1 if pressed else 3)

    def test_native_capture_system_keys_and_inactive_passthrough(self):
        active=[True];received=[]
        capture=oi.OracleKeyboardCapture(lambda:active[0],received.append)
        for vk,scan,flags in [(0x5B,0x5B,1),(9,15,0),(0xA5,0x38,1),(0x87,0x76,0)]:
            value=oi._OIKeyboard(vk,scan,flags,0,0)
            self.assertTrue(capture._keyboard(0x104,ctypes.addressof(value)))
            self.assertTrue(capture._keyboard(0x105,ctypes.addressof(value)))
        self.assertEqual(len(received),8)
        active[0]=False
        self.assertFalse(capture._keyboard(0x100,ctypes.addressof(value)))
        self.assertEqual(len(received),8)

    def test_gate_admits_only_marked_injected_events_and_releases(self):
        gate=oi.OracleInputGate()
        with patch.object(oi,"_OracleHookThread",FakeHooks):
            gate.start("a"*32)
            for flags,extra,blocked in [(0,0,True),(0,oi._OI_TAG,True),(16,0,True),(16,oi._OI_TAG,False)]:
                value=oi._OIKeyboard(65,30,flags,0,extra)
                self.assertEqual(gate._keyboard(0x100,ctypes.addressof(value)),blocked)
            for flags,extra,blocked in [(0,0,True),(1,0,True),(1,oi._OI_TAG,False)]:
                value=oi._OIMouse(oi._oi_w.POINT(0,0),0,flags,0,extra)
                self.assertEqual(gate._mouse(0x200,ctypes.addressof(value)),blocked)
            self.assertFalse(gate.keep("b"*32))
            self.assertTrue(gate.keep("a"*32))
            self.assertFalse(gate.stop("b"*32))
            gate.track(oi.oracle_key_packet(0xA3,29,True))
            gate.track(oi.oracle_key_packet(65,30))
            gate.track({"event":"mouse_down","button":"left"})
            outputs=[]
            with patch.object(oi,"_oi_send",lambda *v:outputs.extend(v)):
                self.assertTrue(gate.stop("a"*32))
            self.assertFalse(gate.active)
            self.assertFalse(gate.keys)
            self.assertFalse(gate.buttons)
            self.assertEqual(len(outputs),3)
            self.assertTrue(all(v.value.ki.flags & 2 for v in outputs[:2]))
            self.assertEqual(outputs[2].value.mi.flags,4)

    def test_expired_lease_is_fail_open(self):
        gate=oi.OracleInputGate()
        with patch.object(oi,"_OracleHookThread",FakeHooks):
            gate.start("c"*32)
            gate.deadline=0
            value=oi._OIKeyboard(65,30,0,0,0)
            self.assertFalse(gate._keyboard(0x100,ctypes.addressof(value)))
            self.assertFalse(gate.keep("c"*32))
            gate._tick()
            self.assertIsNone(gate.token)


if __name__=="__main__":
    unittest.main()
