"""Send test notifications from a Windows PC to a Btalk 3 Plus watch.

Protocol taken from Gadgetbridge's FitCloud (AK102) support, AGPL-3.0,
Copyright (C) 2026 Vladimir Tasic. This script is shared under the same license.

Usage:  python watch_notify.py
"""
import asyncio
import datetime
import pathlib
import secrets
import struct

from bleak import BleakClient, BleakScanner

SERVICE = "000001ff-3c17-d293-8e48-14fe2e4da212"
WRITE = "0000ff02-0000-1000-8000-00805f9b34fb"
NOTIFY = "0000ff03-0000-1000-8000-00805f9b34fb"

CMD_SETTINGS, CMD_AUTH, CMD_NOTIFICATION = 2, 3, 4
KEY_SET_TIME, KEY_CONFIG_REQUEST, KEY_CONFIG_RESPONSE, KEY_SDK_FUNCTION = 1, 32, 33, 80
KEY_BIND, KEY_BIND_REPLY, KEY_LOGIN, KEY_LOGIN_REPLY = 17, 18, 19, 20
TYPE_SMS = 4


def crc16(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def encode(cmd, key, data, seq):
    payload = struct.pack(">BBBH", cmd, 0, key, len(data)) + data
    return struct.pack(">BBHHH", 0xAB, 0, len(payload), crc16(payload), seq) + payload


def pack_time(t):
    value = ((t.year - 2000) << 26 | t.month << 22 | t.day << 17
             | t.hour << 12 | t.minute << 6 | t.second)
    return struct.pack(">I", value)


def cut(text, limit):
    return text.encode("utf-8")[:limit].decode("utf-8", "ignore").encode("utf-8")


def notification(name, text, long_format):
    if long_format:
        n = cut(name, 64)
        c = cut(text, 240 - len(n))
        return bytes([len(n)]) + n + struct.pack(">H", len(c)) + c
    c = cut(text, 221)
    return cut(name, 20).ljust(20, b" ") + struct.pack(">H", len(c)) + c


class Watch:
    def __init__(self, client):
        self.client = client
        self.seq = 0
        self.buffer = bytearray()
        self.replies = asyncio.Queue()
        self.acks = asyncio.Queue()
        self.tasks = set()
        service = client.services.get_service(SERVICE)
        self.write = service.get_characteristic(WRITE)
        self.notify = service.get_characteristic(NOTIFY)

    def received(self, _, data):
        if not self.buffer:
            if len(data) < 8 or data[0] != 0xAB:
                return
            if data[1] & 0x10:
                self.acks.put_nowait((struct.unpack(">H", data[6:8])[0], data[1]))
                return
        self.buffer += data
        length, crc, seq = struct.unpack(">HHH", self.buffer[2:8])
        if len(self.buffer) < 8 + length:
            return
        flags = self.buffer[1]
        payload = bytes(self.buffer[8:8 + length])
        self.buffer.clear()
        if flags & 0x40:
            print("The watch sent an encrypted message (not supported).")
            return
        ok = crc16(payload) == crc
        task = asyncio.create_task(self.ack(seq, ok))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        if not ok:
            return
        offset = 2
        while offset + 3 <= len(payload):
            key, size = struct.unpack(">BH", payload[offset:offset + 3])
            offset += 3
            self.replies.put_nowait((payload[0], key, payload[offset:offset + size]))
            offset += size

    async def ack(self, seq, ok):
        frame = struct.pack(">BBHHH", 0xAB, 0x10 if ok else 0x30, 0, 0, seq)
        await self.client.write_gatt_char(self.write, frame, response=True)

    async def send(self, cmd, key, data=b""):
        seq, self.seq = self.seq, (self.seq + 1) & 0xFFFF
        frame = encode(cmd, key, data, seq)
        size = max(20, self.client.mtu_size - 3)
        for i in range(0, len(frame), size):
            await self.client.write_gatt_char(self.write, frame[i:i + size], response=True)
        try:
            while True:
                acked, flags = await asyncio.wait_for(self.acks.get(), 3)
                if acked == seq:
                    return not flags & 0x20
        except asyncio.TimeoutError:
            return False

    async def wait_for(self, cmd, key, timeout):
        async def find():
            while True:
                c, k, data = await self.replies.get()
                if (c, k) == (cmd, key):
                    return data
        try:
            return await asyncio.wait_for(find(), timeout)
        except asyncio.TimeoutError:
            return None


def load_token():
    path = pathlib.Path(__file__).with_name("watch_token.txt")
    if not path.exists():
        path.write_text(secrets.token_hex(8))
    return path.read_text().strip().encode()[:28].ljust(32, b"\0")


async def login(watch):
    token = load_token()
    await watch.send(CMD_AUTH, KEY_LOGIN, token)
    reply = await watch.wait_for(CMD_AUTH, KEY_LOGIN_REPLY, 10)
    if not reply:
        print("No login reply from the watch.")
        return False
    if reply[0] == 0:
        return True
    if reply[0] != 1:
        print(f"Login failed, code {reply[0]}.")
        return False
    print("\nThe watch is not linked to this PC. Linking may remove the link")
    print("with the phone app, and you would have to pair the phone again.")
    if input("Link now? (y/n): ").strip().lower() != "y":
        return False
    await watch.send(CMD_AUTH, KEY_BIND, token)
    print("Confirm on the watch screen...")
    reply = await watch.wait_for(CMD_AUTH, KEY_BIND_REPLY, 60)
    if reply and reply[0] == 0:
        return True
    print(f"Linking failed: {reply.hex() if reply else 'no reply'}")
    return False


async def supports_long(watch):
    await watch.send(CMD_SETTINGS, KEY_CONFIG_REQUEST)
    blob = await watch.wait_for(CMD_SETTINGS, KEY_CONFIG_RESPONSE, 5) or b""
    offset = 0
    while offset + 2 <= len(blob):
        kind, size = blob[offset], blob[offset + 1]
        item = blob[offset + 2:offset + 2 + size]
        if kind == 17 and len(item) >= 38:
            return bool(item[36] & 0x08)
        offset += 2 + size
    return False


async def main():
    print("Searching for the watch...")
    device = await BleakScanner.find_device_by_filter(
        lambda d, adv: "btalk" in (d.name or adv.local_name or "").lower(), timeout=20)
    if not device:
        print("Watch not found. Turn off Bluetooth on the phone and try again.")
        return
    async with BleakClient(device) as client:
        watch = Watch(client)
        await client.start_notify(watch.notify, watch.received)
        print("Connected. Logging in...")
        if not await login(watch):
            return
        await watch.send(CMD_SETTINGS, KEY_SDK_FUNCTION, bytes([0, 0, 0, 7]))
        await watch.send(CMD_SETTINGS, KEY_SET_TIME, pack_time(datetime.datetime.now()))
        long_format = await supports_long(watch)

        text = "مرحباً"
        while True:
            ok = await watch.send(CMD_NOTIFICATION, TYPE_SMS,
                                  notification("PC", text, long_format))
            print("Sent, watch confirmed." if ok else "Sent, but no confirmation.")
            text = (await asyncio.to_thread(input, "Message (empty = exit): ")).strip()
            if not text:
                return


if __name__ == "__main__":
    asyncio.run(main())
