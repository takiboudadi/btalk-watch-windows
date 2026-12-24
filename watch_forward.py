"""Forward Windows notifications to the watch. Needs watch_notify.py beside it.

Install:
  pip install bleak winrt-runtime winrt-Windows.Foundation
  pip install winrt-Windows.Foundation.Collections winrt-Windows.ApplicationModel
  pip install winrt-Windows.UI.Notifications winrt-Windows.UI.Notifications.Management
Usage:  python watch_forward.py   (Ctrl+C to stop)
"""
import asyncio
import datetime

from bleak import BleakClient, BleakScanner
from winrt.windows.ui.notifications import KnownNotificationBindings, NotificationKinds
from winrt.windows.ui.notifications.management import (
    UserNotificationListener,
    UserNotificationListenerAccessStatus,
)

import watch_notify as w


HIDDEN = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e"
                                "\u2066\u2067\u2068\u2069"))


def read(item):
    """Return (app name, text) of a Windows notification."""
    try:
        app = item.app_info.display_info.display_name
    except OSError:
        app = "Windows"
    binding = item.notification.visual.get_binding(KnownNotificationBindings.toast_generic)
    lines = [e.text for e in binding.get_text_elements()] if binding else []
    text = "\n".join(line for line in lines if line)
    # Drop invisible direction marks, the watch may show them as boxes.
    return app, text.translate(HIDDEN)


async def current(listener):
    return list(await listener.get_notifications_async(NotificationKinds.TOAST))


async def session(listener, seen):
    device = await BleakScanner.find_device_by_filter(
        lambda d, adv: "btalk" in (d.name or adv.local_name or "").lower(), timeout=20)
    if not device:
        print("Watch not found, will try again.")
        return
    print("Watch found, connecting...")
    async with BleakClient(device, timeout=30,
                           winrt={"use_cached_services": False}) as client:
        if client.services.get_service(w.SERVICE) is None:
            print("Connected, but the watch channel is missing. Restart the watch.")
            return
        watch = w.Watch(client)
        await client.start_notify(watch.notify, watch.received)
        if not await w.login(watch):
            return
        await watch.send(w.CMD_SETTINGS, w.KEY_SET_TIME,
                         w.pack_time(datetime.datetime.now()))
        long_format = await w.supports_long(watch)
        print("Ready. Waiting for notifications...")

        while client.is_connected:
            for item in await current(listener):
                if item.id in seen:
                    continue
                app, text = read(item)
                if text:
                    ok = await watch.send(w.CMD_NOTIFICATION, w.TYPE_SMS,
                                          w.notification(app, text, long_format))
                    print(f"{app}: {'sent' if ok else 'not confirmed'}")
                    if not ok:
                        continue  # try this one again on the next round
                seen.add(item.id)
            while not watch.replies.empty():
                watch.replies.get_nowait()
            await asyncio.sleep(2)


async def main():
    listener = UserNotificationListener.current
    status = await listener.request_access_async()
    if status != UserNotificationListenerAccessStatus.ALLOWED:
        print("Windows refused access to notifications. Allow it in")
        print("Settings > Privacy & security > Notifications, then run again.")
        return
    seen = {item.id for item in await current(listener)}  # skip old ones
    while True:
        try:
            await session(listener, seen)
        except Exception as error:
            print(f"Connection problem: {error!r}")
        await asyncio.sleep(5)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped.")
