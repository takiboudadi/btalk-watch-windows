"""Read-only BLE scan of a Btalk watch. Saves results to watch_report.txt.

Usage:  pip install bleak
        python watch_scan.py
"""
import asyncio

from bleak import BleakClient, BleakScanner

lines = []


def log(text):
    print(text)
    lines.append(text)


def on_data(char, data):
    log(f"DATA {char.uuid}: {data.hex(' ')}")


async def main():
    log("Scanning for 20 seconds...")
    found = await BleakScanner.discover(timeout=20, return_adv=True)
    log(f"Devices seen: {len(found)}")
    choices = []
    for d, adv in sorted(found.values(), key=lambda x: x[1].rssi, reverse=True):
        name = d.name or adv.local_name or "(no name)"
        log(f"  {name}  {d.address}  signal={adv.rssi}")
        choices.append(d)
    matches = [d for d in choices if "btalk" in (d.name or "").lower()]
    if matches:
        choices = matches
    if not choices:
        log("Nothing seen at all. Check that Bluetooth is on in Windows.")
        return

    for i, d in enumerate(choices):
        print(f"[{i}] {d.name}  {d.address}")
    index = 0 if len(matches) == 1 else int(input("Watch number: "))
    device = choices[index]

    async with BleakClient(device) as client:
        log(f"Connected to {device.name}")
        for service in client.services:
            log(f"\nSERVICE {service.uuid}  {service.description}")
            for char in service.characteristics:
                log(f"  CHAR {char.uuid}  {','.join(char.properties)}")
                if "notify" in char.properties or "indicate" in char.properties:
                    try:
                        await client.start_notify(char, on_data)
                    except Exception as error:
                        log(f"    cannot subscribe: {error}")

        log("\nListening for 30 seconds. Press the watch buttons now.")
        await asyncio.sleep(30)


try:
    asyncio.run(main())
finally:
    with open("watch_report.txt", "w", encoding="utf-8") as report:
        report.write("\n".join(lines))
    print("\nSaved: watch_report.txt")
