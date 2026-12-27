"""Let the AI service offer only the functions that can run on an A55.

One UI 9 came with the apps that Samsung gives to its flagships for AI on the phone itself. Neither One UI 7 nor One UI 9 for
the A55 has them. One is SamsungAiCore. It is built for one chip, ours for the Exynos 2500 of the donor, and it has a list of
what every chip can do. For that one there are four functions that paint wallpapers and change photos.

Their model is a package of its own. The system only had a small placeholder for it, and the Galaxy Store replaced that with
1.5 GB by itself: version 300212310, which ends in 310, the number of the Exynos 2500 in the list. The store has another one
for each chip, and none for the A55. Such a model is compiled for the AI unit of its chip, and the A55's driver refuses the
others. So the wallpaper app and the photo editor asked for functions that cannot run.

The four are taken out of the list. Samsung's entry for chips without such a model has none either, so the apps know that
case: they leave the function out, or ask Samsung's servers. What the service does with text does not depend on the list and
stays. graft.py takes out the placeholder, and a55_features.py the wallpaper that only this model can paint.

The list is a compressed file in the app. The new one has only the entry that this app uses. It is not compressed and is
filled up with spaces, so it takes the same place, and nothing else in the app moves. The app is pinned by its hash, before
and after, and its signing block stays, as with the other changed apps (see apk.py).
"""
import hashlib
import io
import json
import struct
import zipfile
import zlib

PATH = "/system/priv-app/SamsungAiCore/SamsungAiCore.apk"
BEFORE = "eb04ef4e4104c0ddc44c5397f26639c354b9011f16f016ecb6b48efe16f4a6a1"
AFTER = "02cbe4c02257a548b719d2cb47fc2d034f4c9f9bf2c55bc796c26e1bba1eacda"
LIST = "assets/versionConfig.json"
CHIP = "ex2500"


def shorten(data):
    """The app with the shorter list, in the same number of bytes."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        info, config = z.getinfo(LIST), json.loads(z.read(LIST))
    config["chipsets"] = [{**chip, "features": []} for chip in config["chipsets"] if chip["name"] == CHIP]
    size = info.compress_size - 5
    text = json.dumps(config).encode().ljust(size)
    block = struct.pack("<BHH", 1, size, size ^ 0xFFFF) + text  # deflate: the last block, with its content as it is

    new = bytearray(data)
    place = info.header_offset + 30 + sum(struct.unpack_from("<2H", data, info.header_offset + 26))
    new[place:place + info.compress_size] = block
    # Checksum and lengths stand behind the file, and again in the directory at the end.
    for at in (place + info.compress_size + 4, data.rindex(LIST.encode()) - 30):
        struct.pack_into("<3I", new, at, zlib.crc32(text), info.compress_size, size)
    return bytes(new)


def patch(data):
    """The pinned app with the shorter list. Any other app is refused."""
    if hashlib.sha256(data).hexdigest() != BEFORE:
        raise ValueError(f"{PATH}: this is not the app of the frozen image")
    new = shorten(data)
    if hashlib.sha256(new).hexdigest() != AFTER:
        raise ValueError(f"{PATH}: the changed app is not the one that was checked")
    return new
