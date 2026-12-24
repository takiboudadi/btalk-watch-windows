"""Show what Windows lets the program see. Does not touch the watch."""
import asyncio

from winrt.windows.ui.notifications import NotificationKinds
from winrt.windows.ui.notifications.management import UserNotificationListener

from watch_forward import read


async def main():
    listener = UserNotificationListener.current
    print("Access:", await listener.request_access_async())
    seen = set()
    print("Watching for 60 seconds...")
    for _ in range(30):
        for item in await listener.get_notifications_async(NotificationKinds.TOAST):
            if item.id not in seen:
                seen.add(item.id)
                try:
                    print("Found:", read(item))
                except Exception as error:
                    print("Cannot read one:", repr(error))
        await asyncio.sleep(2)
    print("Total:", len(seen))


asyncio.run(main())
