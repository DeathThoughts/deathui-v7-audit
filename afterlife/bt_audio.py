"""Tell the A55's audio driver about Bluetooth headphones with the names that it knows.

When the phone's audio chip encodes the sound for Bluetooth headphones, the audio driver has to open a path to them. It
does that when one message brings two keys: connect=128, the number of an A2DP output, and format=2097152, which says that
the chip encodes. One UI for the A55 sends just that. The donor's library, libaudiopolicymanagerdefault.so, sends the same
two numbers as l_device_connect and l_a2dp_format. The A55's driver does not know these names, never opens the path, and
the headphones stay silent. The driver is the same file on the SM-A556B and on the SM-A556E.

The library makes the message out of names and numbers. This gives it another name for the format, and only when headphones
connect: "l_deathui=1;connect=128;format". Before that it said

    l_a2dp_format=2097152;l_device_connect=128

and now it says

    l_deathui=1;connect=128;format=2097152;l_device_connect=128

The new names stay where the system itself reads them: the audio server looks for l_device_connect. l_deathui means nothing
to anybody. It keeps the message in the order above, and it shows in a phone's log that this library is at work. When
headphones leave, nothing changes: the driver already gets a disconnect=128 of its own.

The file is pinned by its hash, before and after, and no byte of Samsung's is in here.
"""
import hashlib

PATH = "/system/lib64/libaudiopolicymanagerdefault.so"
BEFORE = "2896f0689945b4f41b1810ac3ceadbd201a504720b15d87ce771705f5860a542"
AFTER = "65af5dcf43565d1c47e554946158dfe46367d299b8c464ec64ebbcf4646046ca"

# The two names stand in the empty space behind the read-only data, which ended at 0x3c594. The next part begins at 0x40000.
NAMES = {0x3C5A0: b"l_deathui=1;connect=128;format",  # connected
         0x3C5C0: b"l_a2dp_format"}                   # disconnected, as before
END = 0x3C5CE  # behind the zero that closes the second name
PLACES = {
    # AudioPolicyManager::broadcastDeviceConnectionState, where it takes the name of the format. x19 is 0 or 1 there.
    0x6235C: bytes.fromhex("2112ed10"    # adr x1, 0x3c5a0
                           "2114138b"),  # add x1, x1, x19, lsl #5
    **NAMES,
    # The size of the first part of the file, in the file and in memory.
    152: END.to_bytes(8, "little"),
    160: END.to_bytes(8, "little"),
}


def patch(data):
    """The library with our names in it. Any other file is refused."""
    if hashlib.sha256(data).hexdigest() != BEFORE:
        raise ValueError(f"{PATH}: this is not the library of the frozen image")
    new = bytearray(data)
    for place, own in PLACES.items():
        new[place:place + len(own)] = own
    if hashlib.sha256(new).hexdigest() != AFTER:
        raise ValueError(f"{PATH}: the changed library is not the one that was checked")
    return bytes(new)
