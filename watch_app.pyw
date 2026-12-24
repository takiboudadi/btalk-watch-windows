"""Tray app: notifications to the watch, watch buttons control the PC.

Needs watch_notify.py and watch_forward.py in the same folder.
Install:  pip install pystray pillow
Usage:    python watch_app.pyw
"""
import asyncio
import ctypes
import datetime
import pathlib
import sys
import threading
import winreg

FOLDER = pathlib.Path(__file__).resolve().parent
# Under pythonw there is no console, so messages go to a log file.
sys.stdout = sys.stderr = open(FOLDER / "watch_app.log", "w", encoding="utf-8", buffering=1)

import pystray
from bleak import BleakClient, BleakScanner
from PIL import Image, ImageDraw
from winrt.windows.ui.notifications.management import (
    UserNotificationListener,
    UserNotificationListenerAccessStatus,
)

import watch_forward as f
import watch_notify as w

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "BtalkWatch"
VK_RIGHT, VK_VOL_DOWN, VK_VOL_UP, VK_NEXT, VK_PREV, VK_PLAY = 0x27, 0xAE, 0xAF, 0xB0, 0xB1, 0xB3

state = {"status": "Starting...", "paused": False, "slides": True}
icon = None
loop = None
main_task = None


def press(key):
    ctypes.windll.user32.keybd_event(key, 0, 1, 0)
    ctypes.windll.user32.keybd_event(key, 0, 3, 0)


def button(cmd, key, data):
    """Turn a message from the watch into a key press."""
    if cmd != 7:
        return
    if key == 1:  # camera shutter
        press(VK_RIGHT if state["slides"] else VK_PLAY)
    elif key == 3 and data:  # music screen
        kind = data[0]
        if kind <= 2:
            press(VK_PLAY)
        else:
            keys = {3: VK_NEXT, 4: VK_PREV, 5: VK_VOL_UP, 6: VK_VOL_DOWN}
            if kind in keys:
                press(keys[kind])
    print("Watch button:", key, data.hex())


def picture(color):
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((22, 2, 42, 62), fill=color)
    draw.ellipse((8, 8, 56, 56), fill=color, outline="white", width=4)
    draw.line((32, 18, 32, 32, 43, 38), fill="white", width=4)
    return image


def set_status(text, connected=False):
    state["status"] = text
    print(text)
    if icon:
        icon.title = "Watch: " + text
        icon.icon = picture("#1a9e4b" if connected else "#777777")


async def buttons(watch):
    while True:
        button(*await watch.replies.get())


async def session(listener, seen):
    set_status("Searching...")
    device = await BleakScanner.find_device_by_filter(
        lambda d, adv: "btalk" in (d.name or adv.local_name or "").lower(), timeout=20)
    if not device:
        set_status("Watch not found")
        return
    async with BleakClient(device, timeout=30,
                           winrt={"use_cached_services": False}) as client:
        if client.services.get_service(w.SERVICE) is None:
            set_status("Restart the watch")
            return
        watch = w.Watch(client)
        await client.start_notify(watch.notify, watch.received)
        if not await w.login(watch):
            set_status("Run watch_notify.py to link")
            return
        await watch.send(w.CMD_SETTINGS, w.KEY_SET_TIME,
                         w.pack_time(datetime.datetime.now()))
        long_format = await w.supports_long(watch)
        set_status("Connected", True)
        task = asyncio.create_task(buttons(watch))
        try:
            while client.is_connected:
                for item in await f.current(listener):
                    if item.id in seen:
                        continue
                    if not state["paused"]:
                        app, text = f.read(item)
                        if text and not await watch.send(
                                w.CMD_NOTIFICATION, w.TYPE_SMS,
                                w.notification(app, text, long_format)):
                            continue  # try again on the next round
                    seen.add(item.id)
                await asyncio.sleep(2)
        finally:
            task.cancel()
        set_status("Disconnected")


async def run():
    listener = UserNotificationListener.current
    if await listener.request_access_async() != UserNotificationListenerAccessStatus.ALLOWED:
        set_status("No access to notifications")
        return
    seen = {item.id for item in await f.current(listener)}
    while True:
        try:
            await session(listener, seen)
        except Exception as error:
            set_status("Connection problem")
            print(repr(error))
        await asyncio.sleep(10)


def worker():
    global loop, main_task
    loop = asyncio.new_event_loop()
    main_task = loop.create_task(run())
    try:
        loop.run_until_complete(main_task)
    except asyncio.CancelledError:
        pass


def autostart_on(_=None):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, APP_NAME)
        return True
    except OSError:
        return False


def toggle_autostart():
    enabled = autostart_on()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.DeleteValue(key, APP_NAME)
        else:
            pythonw = pathlib.Path(sys.executable).with_name("pythonw.exe")
            command = f'"{pythonw}" "{pathlib.Path(__file__).resolve()}"'
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)


def toggle(name):
    state[name] = not state[name]


def quit_app():
    if loop and main_task:
        loop.call_soon_threadsafe(main_task.cancel)
    thread.join(10)
    icon.stop()


if __name__ == "__main__":
    # Only one copy may run, the watch accepts one connection.
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, APP_NAME)
    if ctypes.windll.kernel32.GetLastError() == 183:
        sys.exit()
    menu = pystray.Menu(
        pystray.MenuItem(lambda _: state["status"], None, enabled=False),
        pystray.MenuItem("Pause notifications", lambda: toggle("paused"),
                         checked=lambda _: state["paused"]),
        pystray.MenuItem("Camera button = next slide (off: play/pause)",
                         lambda: toggle("slides"), checked=lambda _: state["slides"]),
        pystray.MenuItem("Start with Windows", toggle_autostart, checked=autostart_on),
        pystray.MenuItem("Exit", quit_app),
    )
    icon = pystray.Icon(APP_NAME, picture("#777777"), "Watch", menu)
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    icon.run()
