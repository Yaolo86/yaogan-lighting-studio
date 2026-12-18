"""Sound, fingertip, and mouse-reactive white lighting for Logitech G610.
Run again with --stop to hand control back to Logitech G HUB."""
import argparse
import ctypes as ct
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
import time
import traceback

from g610_audio import Playback
from g610_effect import Effect, read_lamps
from g610_hid import G610Lights, GHubHandoff
from g610_inputs import Keyboard
from g610_ipc import FrameBus
from g610_settings import read_settings

K = ct.WinDLL('kernel32', use_last_error=True)
K.CreateEventW.argtypes = [ct.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]
K.CreateEventW.restype = wt.HANDLE
K.OpenEventW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
K.OpenEventW.restype = wt.HANDLE
K.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
K.SetEvent.argtypes = K.CloseHandle.argtypes = [wt.HANDLE]

U = ct.WinDLL('user32', use_last_error=True)
U.MsgWaitForMultipleObjects.argtypes = [wt.DWORD, ct.POINTER(wt.HANDLE), wt.BOOL, wt.DWORD, wt.DWORD]
U.MsgWaitForMultipleObjects.restype = wt.DWORD
QS_INPUT = 0x0407  # QS_MOUSE | QS_KEY | QS_RAWINPUT — wakes instantly on any keypress/click

EVENT = r'Local\G610LightingStudio.Stop'
FULL_SYNC_IDLE_INTERVAL = 2.5
FULL_SYNC_MAX_INTERVAL = 8.0
FPS = 35.0


def run(args):
    if args.stop:
        event = K.OpenEventW(2, False, EVENT)
        if event:
            K.SetEvent(event)
            K.CloseHandle(event)
        return
    event = K.CreateEventW(None, True, False, EVENT)
    if not event:
        raise ct.WinError(ct.get_last_error())
    if ct.get_last_error() == 183:
        K.CloseHandle(event)
        return

    event_arr = (wt.HANDLE * 1)(event)
    keyboard = lights = playback = None
    handoff = GHubHandoff()
    touch_count = click_count = audio_frames = overlap = writes = refreshes = failures = 0
    music_hits = 0
    try:
        bus = FrameBus()
        last_state = None
        lamps = read_lamps()
        keyboard, playback, effect = Keyboard(), Playback(), Effect(lamps)
        settings = read_settings()
        effect.configure(settings)
        start = time.monotonic()
        next_connect = next_status = next_full = next_settings = 0.0
        next_ghub = start + 2.0
        next_mouse_check = 0.0
        next_frame = start
        last_activity = start
        previous = None
        first_connect = True
        input_fired = False

        def press(usage):
            nonlocal touch_count, last_activity, input_fired
            last_activity = time.monotonic()
            effect.press(usage, last_activity)
            touch_count += 1
            input_fired = True

        def release(usage):
            nonlocal input_fired
            effect.release(usage, time.monotonic())
            input_fired = True

        def click(button):
            nonlocal click_count, last_activity, input_fired
            last_activity = time.monotonic()
            effect.click(button, last_activity)
            click_count += 1
            input_fired = True

        while K.WaitForSingleObject(event, 0) != 0:
            input_fired = False
            keyboard.poll(press, click, release)
            now = time.monotonic()
            if args.seconds and now - start >= args.seconds:
                break
            if not input_fired and now < next_frame:
                wait_ms = max(1, round(1000 * (next_frame - now)))
                if U.MsgWaitForMultipleObjects(1, event_arr, False, wait_ms, QS_INPUT) == 0:
                    break
                continue
            next_frame = now + 1.0 / FPS
            if now >= next_settings:
                latest = read_settings()
                if latest != settings:
                    effect.configure(latest)
                    settings = latest
                next_settings = now + 0.20
            if now >= next_ghub:
                intruded = bool(lights and lights.check_intrusion())
                if handoff.ensure_paused(force=intruded) or intruded:
                    previous = None
                next_ghub = now + (0.6 if intruded else 1.5)
            if keyboard.mouse_enabled != effect.mouse_enabled and now >= next_mouse_check:
                try:
                    keyboard.enable_mouse(effect.mouse_enabled)
                except OSError:
                    next_mouse_check = now + 2.0

            level, hits, detail, spectrum = playback.poll(now, settings['music_sensitivity'])
            now = time.monotonic()
            if level > 0.0015:
                last_activity = now
            frame = effect.frame(now, level, hits, detail, spectrum)
            music_hits += len(hits)
            audio_frames += int(level > 0.0015)
            overlap += int(bool((effect.beats or effect.energy) and (effect.touch or effect.held)))

            try:
                if lights is None and now >= next_connect:
                    if not first_connect:
                        handoff.ensure_paused(force=True)
                    lights = G610Lights(lamps, handoff=handoff).__enter__()
                    first_connect = False
                    previous = None
                if lights:
                    typing_active = bool(effect.touch or effect.held or effect.clicks)
                    due_full = now >= next_full and (not typing_active or now >= next_full + (FULL_SYNC_MAX_INTERVAL - FULL_SYNC_IDLE_INTERVAL))
                    force_full = (previous is None) or due_full
                    if frame != previous or force_full:
                        lights.display(frame, force_full=force_full)
                        bus.publish('live', frame)
                        last_state = 'live'
                        if frame == previous:
                            refreshes += 1
                        previous = frame
                        if force_full:
                            next_full = time.monotonic() + FULL_SYNC_IDLE_INTERVAL
                        writes += 1
                    elif time.monotonic_ns() - bus.last > 950_000_000:
                        bus.publish('live', frame)
                        last_state = 'live'
            except (OSError, TimeoutError):
                failures += 1
                if lights:
                    try:
                        lights.__exit__(None, None, None)
                    except OSError:
                        pass
                lights = previous = None
                next_connect = now + 2.0

            state = 'live' if lights else 'disconnected'
            if state != 'live' and (last_state != state or time.monotonic_ns() - bus.last > 950_000_000):
                bus.publish(state)
                last_state = state

            if args.status and now >= next_status:
                Path(args.status).write_text(json.dumps(dict(
                    touches=touch_count, clicks=click_count, audio_frames=audio_frames,
                    music_hits=music_hits, music_energy=round(effect.energy, 3),
                    music_extent=round(effect.extent, 3),
                    playback_connected=playback.device is not None,
                    ghub_paused=handoff._active,
                    settings=settings, overlap_frames=overlap,
                    frames_written=writes, still_refreshes=refreshes,
                    failures=failures, quiet_seconds=int(now - last_activity),
                    connected=lights is not None,
                )), encoding='utf-8')
                next_status = now + 1.0

            wait_ms = max(1, round(1000 * (next_frame - time.monotonic())))
            if U.MsgWaitForMultipleObjects(1, event_arr, False, wait_ms, QS_INPUT) == 0:
                break
    finally:
        try:
            if 'bus' in locals():
                bus.publish('offline')
                bus.close()
            if lights:
                lights.__exit__(None, None, None)
            handoff.release()
        finally:
            if playback:
                playback.close()
            if keyboard:
                keyboard.close()
            K.CloseHandle(event)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--stop', action='store_true')
    parser.add_argument('--seconds', type=float)
    parser.add_argument('--status', help=argparse.SUPPRESS)
    try:
        run(parser.parse_args())
    except BaseException:
        log = Path(os.environ.get('LOCALAPPDATA', '.')) / 'G610-Lighting' / 'error.log'
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(traceback.format_exc(), encoding='utf-8')
        except OSError:
            pass
        raise
