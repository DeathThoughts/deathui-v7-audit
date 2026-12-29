"""Read an EROFS image, and replace, add or remove files in it without changing its size.

mkfs.erofs could build the whole image again, but then every one of its 7,538 files would be new, and the image could
become larger than the partition. Here the new files go into the blocks of the files that they replace. Everything
else in the image stays as it is, byte for byte.

A new file gets a new inode in a free place, and only the number of that inode changes in the folder that lists the
file. Its compressed pieces have the plain 8-byte index ("legacy"), which can stand anywhere; the original files have
the compact one, whose blocks have to follow each other.
"""
import ctypes
import ctypes.util
import struct
from collections import namedtuple

BLOCK = 4096
SUPER = 1024
MAGIC = 0xE0F5E1E2
PLAIN, HEAD, NONHEAD = 0, 1, 2  # the kinds of logical cluster
FLAT_PLAIN, COMPRESSED_FULL, FLAT_INLINE, COMPRESSED_COMPACT = 0, 1, 2, 3  # the ways to store a file
BIG_PCLUSTER, BIG_PCLUSTERS, COMPACTED_2B, BLOCK_COUNT = 0x2, 0x6, 0x1, 0x800
PIECE = 16  # blocks in one compressed piece. The image's superblock allows no more.
LONGEST = 1 << 20  # bytes of a file in one compressed piece

Extent = namedtuple('Extent', 'start end block blocks raw')  # bytes of the file, and where they are in the image


class Lz4:
    """The three functions of liblz4 that EROFS needs."""

    def __init__(self):
        lib = ctypes.CDLL(ctypes.util.find_library('lz4') or 'liblz4.so.1')
        self.version = lib.LZ4_versionNumber()
        self.lib = lib
        lib.LZ4_compress_HC_destSize.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
                                                 ctypes.POINTER(ctypes.c_int), ctypes.c_int, ctypes.c_int)
        lib.LZ4_decompress_safe_partial.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_int)
        self.state = ctypes.create_string_buffer(lib.LZ4_sizeofStateHC() + 16)

    def decompress(self, data, size):
        out = ctypes.create_string_buffer(size)
        if self.lib.LZ4_decompress_safe_partial(data, out, len(data), size, size) != size:
            raise ValueError('a compressed piece is damaged')
        return out.raw

    def fill(self, data, room):
        """Compress as much of the start of data as fits in room: the number of bytes taken, and the result."""
        taken, out = ctypes.c_int(len(data)), ctypes.create_string_buffer(room)
        size = self.lib.LZ4_compress_HC_destSize(self.state, data, out, ctypes.byref(taken), room, 12)
        return (taken.value, out.raw[:size]) if size > 0 else (0, b'')


def crc32c(data, crc=0xffffffff):
    """The checksum of the superblock."""
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = crc >> 1 ^ (0x82f63b78 if crc & 1 else 0)
    return crc


def align(value, to):
    return (value + to - 1) // to * to


class Inode:
    """One inode, read from its place in the image."""

    def __init__(self, image, nid):
        self.image, self.nid, self.offset = image, nid, image.meta + 32 * nid
        head = image.data(self.offset, 64)
        fmt, xattrs, self.mode = struct.unpack_from('<HHH', head)
        self.size_of_core = 64 if fmt & 1 else 32
        self.layout = fmt >> 1 & 7
        if fmt & 1:
            self.size, self.union, self.number, self.uid, self.gid, self.mtime, _, self.links = struct.unpack_from('<QIIIIQII', head, 8)
        else:
            self.links, self.size, _, self.union, self.number, self.uid, self.gid = struct.unpack_from('<HIIIIHH', head, 6)
            self.mtime = image.build_time
        self.xattr_size = 12 + 4 * (xattrs - 1) if xattrs else 0
        self.after = self.offset + self.size_of_core + self.xattr_size  # what follows: the index, or the end of the file

    @property
    def is_dir(self):
        return self.mode & 0xf000 == 0x4000

    @property
    def is_file(self):
        return self.mode & 0xf000 == 0x8000


class Image:
    """An EROFS image with blocks of 4 KiB and LZ4, like the system image of DeathUI."""

    def __init__(self, path, write=False):
        self.file = open(path, 'r+b' if write else 'rb')
        self.lz4 = Lz4()
        head = self.data(SUPER, 128)
        magic, _, _, bits, slots, root, self.inodes, self.build_time, _, self.blocks, meta, self.xattr_block = struct.unpack_from('<IIIBBHQQIIII', head)
        incompatible, = struct.unpack_from('<I', head, 80)
        if magic != MAGIC or bits != 12 or slots or incompatible != 0x3:
            raise ValueError('not an EROFS image of the expected kind')
        self.meta, self.root = meta * BLOCK, root

    def data(self, offset, size):
        self.file.seek(offset)
        out = self.file.read(size)
        if len(out) != size:
            raise ValueError('the image is cut off')
        return out

    def inode(self, nid):
        return Inode(self, nid)

    # Files and folders

    def lookup(self, path):
        """The inode of a path. Symbolic links are not followed."""
        inode = self.inode(self.root)
        for name in path.strip('/').split('/'):
            if name:
                try:
                    inode = self.inode(self.entries(inode)[name][0])
                except KeyError:
                    raise FileNotFoundError(path) from None
        return inode

    def entries(self, folder):
        """{name: (nid, kind)} of a folder, without . and .."""
        if not folder.is_dir:
            raise NotADirectoryError(f'inode {folder.nid}')
        return {name: (nid, kind) for name, nid, kind, _ in self.records(folder) if name not in ('.', '..')}

    def records(self, folder):
        """(name, nid, kind, place of the record in the folder's data), as they stand in the folder."""
        data = self.read(folder)
        for start in range(0, len(data), BLOCK):
            block = data[start:start + BLOCK]
            count = struct.unpack_from('<H', block, 8)[0] // 12
            offsets = [struct.unpack_from('<H', block, 12 * i + 8)[0] for i in range(count)] + [len(block)]
            for i in range(count):
                nid, _, kind = struct.unpack_from('<QHB', block, 12 * i)
                yield block[offsets[i]:offsets[i + 1]].rstrip(b'\0').decode(), nid, kind, start + 12 * i

    def walk(self, path='/'):
        """Every path below a folder with its inode number, sorted."""
        inode = self.lookup(path)
        for name, (nid, kind) in sorted(self.entries(inode).items()):
            child = f'{path.rstrip("/")}/{name}'
            yield child, nid
            if kind == 2:
                yield from self.walk(child)

    def read(self, inode):
        """The contents of a file, a folder or a symbolic link."""
        if isinstance(inode, str):
            inode = self.lookup(inode)
        out = bytearray(inode.size)
        for extent in self.extents(inode):
            size, data = extent.end - extent.start, self.data(extent.block * BLOCK, extent.blocks * BLOCK)
            out[extent.start:extent.end] = data[:size] if extent.raw else self.lz4.decompress(data.lstrip(b'\0'), size)
        if inode.layout == FLAT_INLINE and inode.size:
            start = (inode.size - 1) // BLOCK * BLOCK
            out[start:] = self.data(inode.after, inode.size - start)
        return bytes(out)

    def extents(self, inode):
        """Where the blocks of a file are."""
        if inode.layout in (FLAT_PLAIN, FLAT_INLINE):
            whole = align(inode.size, BLOCK) // BLOCK - (inode.layout == FLAT_INLINE and inode.size > 0)
            return [Extent(0, min(inode.size, whole * BLOCK), inode.union, whole, True)] if whole else []
        if inode.layout not in (COMPRESSED_FULL, COMPRESSED_COMPACT):
            raise ValueError(f'inode {inode.nid} is stored in a way that is not known here')
        base = align(inode.after, 8)
        advise, algorithm, cluster = struct.unpack_from('<HBB', self.data(base, 8), 4)
        if advise & ~(BIG_PCLUSTERS | COMPACTED_2B) or algorithm or cluster:
            raise ValueError(f'inode {inode.nid} is compressed in a way that is not known here')
        count = align(inode.size, BLOCK) // BLOCK
        clusters = self.full_index(base + 16, count) if inode.layout == COMPRESSED_FULL else self.compact_index(base + 8, count, advise)
        heads = []
        for i, (kind, low, block) in enumerate(clusters):
            if kind == NONHEAD:
                if low & BLOCK_COUNT:
                    heads[-1][2] = low & ~BLOCK_COUNT
            elif i * BLOCK + low < inode.size:  # else it only marks the end of the file
                heads.append([i * BLOCK + low, block, 1, kind == PLAIN])
        ends = [head[0] for head in heads[1:]] + [inode.size]
        return [Extent(start, end, block, blocks, raw) for (start, block, blocks, raw), end in zip(heads, ends)]

    def full_index(self, at, count):
        for advise, offset, value in struct.iter_unpack('<HHI', self.data(at, 8 * count)):
            kind = advise & 3
            yield kind, value & 0xffff if kind == NONHEAD else offset, value

    def compact_index(self, at, count, advise):
        first = min((32 - at % 32) // 4 % 8, count)
        middle = (count - first) // 16 * 16 if advise & COMPACTED_2B else 0
        place = at
        for pack, size, number in ((2, 4, first), (16, 2, middle), (2, 4, count - first - middle)):
            for i in range(0, number, pack):
                data = self.data(place, pack * size)
                bits, value = int.from_bytes(data[:-4], 'little'), struct.unpack('<I', data[-4:])[0]
                width, block = (pack * size - 4) * 8 // pack, value
                # The pack holds only one block number. The pieces that begin in it follow each other from there on.
                for n in range(min(pack, number - i)):
                    kind, low = bits >> width * n + 12 & 3, bits >> width * n & 0xfff
                    if kind == NONHEAD:
                        if low & BLOCK_COUNT:
                            block += (low & ~BLOCK_COUNT) - (n > 0)
                        yield kind, low, 0
                    else:
                        yield kind, low, block
                        block += 1
                place += pack * size


class Graft:
    """Changes to an image: first say what to remove, replace and add, then write everything at once."""

    def __init__(self, path):
        self.image = Image(path, write=True)
        self.free, self.folders, self.files, self.pieces, self.gone = [], {}, [], [], 0

    def folder(self, path):
        """The records of a folder, to be changed: {name: [nid, kind]}."""
        if path not in self.folders:
            inode = self.image.lookup(path)
            self.folders[path] = inode, {name: [nid, kind] for name, nid, kind, _ in self.image.records(inode)}, [0]
        return self.folders[path]

    def release(self, inode):
        if inode.links != 1:
            raise ValueError(f'inode {inode.nid} has more than one name')
        self.free += [(extent.block, extent.blocks) for extent in self.image.extents(inode)]
        self.gone += 1

    def remove(self, path):
        """Take a file, or a folder with everything in it, out of the image."""
        parent, name = path.rsplit('/', 1)
        _, records, subfolders = self.folder(parent or '/')
        inode = self.image.inode(records.pop(name)[0])
        if inode.is_dir:
            subfolders[0] -= 1
            for child, nid in self.image.walk(path):
                child = self.image.inode(nid)
                if child.is_dir:
                    self.free += [(extent.block, extent.blocks) for extent in self.image.extents(child)]
                    self.gone += 1
                else:
                    self.release(child)
            self.free += [(extent.block, extent.blocks) for extent in self.image.extents(inode)]
            self.gone += 1
        else:
            self.release(inode)

    def replace(self, path, data):
        """New contents for a file. Its owner, mode, date and labels stay."""
        parent, name = path.rsplit('/', 1)
        record = self.folder(parent or '/')[1][name]
        inode = self.image.inode(record[0])
        if not inode.is_file:
            raise ValueError(f'{path} is not a file')
        self.release(inode)
        self.gone -= 1
        self.files.append((record, inode, inode.number, data))

    def edit(self, path, data):
        """New contents of the same length for a file that stays where it is: only the pieces with a difference are written."""
        inode = self.image.lookup(path)
        old = self.image.read(inode)
        if not inode.is_file or len(data) != len(old):
            raise ValueError(f'{path} is not a file of the same length')
        done = bytearray(old)
        for start, end, block, blocks, raw in self.image.extents(inode):
            new = data[start:end]
            if new == old[start:end]:
                continue
            if raw:
                piece = new + self.image.data(block * BLOCK, blocks * BLOCK)[len(new):]
            else:
                taken, out = self.image.lz4.fill(new, blocks * BLOCK)
                # The kernel looks for the data behind the zeros in the first block only.
                if taken != len(new) or len(out) <= (blocks - 1) * BLOCK:
                    raise ValueError(f'a piece of {path} does not fit in its place any more')
                piece = bytes(blocks * BLOCK - len(out)) + out
            self.pieces.append((block, piece))
            done[start:end] = new
        if done != data:
            raise ValueError(f'{path} has a difference outside of its pieces')

    def add(self, path, data, like):
        """A new file with the owner, mode, date and labels of another one."""
        parent, name = path.rsplit('/', 1)
        records = self.folder(parent or '/')[1]
        if name in records:
            raise FileExistsError(path)
        model = self.image.lookup(like)
        if not model.is_file or model.links != 1:
            raise ValueError(f'{like} is not a plain file')
        records[name] = record = [0, 1]
        self.gone -= 1
        self.files.append((record, model, None, data))

    # Room in the image

    def merge(self):
        runs = []
        for start, size in sorted(self.free):
            if runs and start < sum(runs[-1]):
                raise ValueError('two files use the same block')
            if runs and start == sum(runs[-1]):
                runs[-1][1] += size
            else:
                runs.append([start, size])
        self.free = runs

    def take(self, blocks):
        """The first run with enough room. The first ones are the largest, so the pieces of a file stay together."""
        for run in self.free:
            if run[1] >= blocks:
                start = run[0]
                run[0] += blocks
                run[1] -= blocks
                return start
        raise ValueError(f'no room for {blocks} blocks')

    def write(self, block, data):
        self.image.file.seek(block * BLOCK)
        self.image.file.write(data + bytes(-len(data) % BLOCK))

    # Files

    def commit(self, map=map, hold=(0, 0)):
        """Write everything, and fill the rest of the freed blocks with zeros. The map of a thread pool compresses faster.

        The files get their places in the order in which they were given. "hold" keeps the first blocks of the largest place
        back, for the files behind them to be where an earlier image has them: some stay empty, and the ones after them are
        for the last file. What does not fit there goes somewhere else."""
        packed = list(map(compress, [data for *_, data in self.files]))
        self.merge()
        self.free.sort(key=lambda run: -run[1])
        empty, room = hold
        held = self.take(empty + room) if empty + room else 0
        number = self.image.inodes  # new files get numbers after the last one
        for left, ((record, model, inode_number, data), pieces) in zip(range(len(self.files), 0, -1), zip(self.files, packed)):
            if left == 1 and room:
                self.free.insert(0, [held + empty, room])
            if inode_number is None:
                number += 1
                inode_number = number
            record[0] = self.write_file(model, inode_number, data, pieces)
        for inode, records, subfolders in self.folders.values():
            self.write_folder(inode, records, subfolders[0])
        for block, piece in self.pieces:
            self.write(block, piece)
        self.free.append([held, empty])
        for start, blocks in self.free:
            for i in range(start, start + blocks, 1024):
                self.write(i, bytes(min(1024, start + blocks - i) * BLOCK))
        self.write_super()
        self.image.file.flush()

    def write_file(self, model, number, data, pieces):
        """Write a file and its inode; the answer is the number that the folder needs."""
        xattrs = self.image.data(model.offset + model.size_of_core, model.xattr_size)
        used = sum(len(piece) // BLOCK for _, piece, _ in pieces)
        plain = used >= align(len(data), BLOCK) // BLOCK  # nothing gained: store it as it is
        if plain:
            layout, union, tail = FLAT_PLAIN, self.take(align(len(data), BLOCK) // BLOCK) if data else 0, b''
            if data:
                self.write(union, data)
        else:
            layout, union, tail = COMPRESSED_FULL, used, bytes(4) + struct.pack('<HBB', BIG_PCLUSTER, 0, 0) + bytes(8) + self.index(data, pieces)
        xattr_count = (len(xattrs) - 12) // 4 + 1 if xattrs else 0
        core = struct.pack('<HHHHQIIIIQII16x', layout << 1 | 1, xattr_count, model.mode, 0, len(data), union,
                           number, model.uid, model.gid, model.mtime, 0, 1)
        body = core + xattrs
        body += bytes(-len(body) % 8) + tail if tail else b''
        start = self.take(align(len(body), BLOCK) // BLOCK)
        self.write(start, body)
        return (start * BLOCK - self.image.meta) // 32

    def index(self, data, pieces):
        """Write the pieces, and tell for every 4 KiB of the file in which piece it is."""
        out, offset = bytearray(), 0
        for size, piece, raw in pieces:
            blocks = len(piece) // BLOCK
            block = self.take(blocks)
            self.write(block, piece)
            kind, clusters = PLAIN if raw else HEAD, (offset + size) // BLOCK
            out += struct.pack('<HHI', kind, offset, block)
            if not clusters:  # the last piece begins and ends in the same 4 KiB, so there is no mark for the end
                offset = 0
                break
            for i in range(1, clusters):
                out += struct.pack('<HHHH', NONHEAD, 0, BLOCK_COUNT | blocks if i == 1 else min(i, BLOCK_COUNT - 1), clusters - i)
            offset = (offset + size) % BLOCK
        if offset:
            out += struct.pack('<HHI', PLAIN, offset, 0)
        if len(out) != 8 * (align(len(data), BLOCK) // BLOCK):
            raise ValueError('the index does not cover the file')
        return out

    # Folders and the superblock

    def write_folder(self, inode, records, subfolders):
        """Write the records of a folder. Its inode stays where it is, and names have to be sorted."""
        blocks, block, used = [], [], 0
        for name in sorted(records, key=str.encode):
            need = 12 + len(name.encode())
            if used + need > BLOCK:
                blocks.append(block)
                block, used = [], 0
            block.append(name)
            used += need
        blocks.append(block)
        out = b''
        for block in blocks:
            head, names, at = b'', b'', 12 * len(block)
            for name in block:
                nid, kind = records[name]
                head += struct.pack('<QHBB', nid, at + len(names), kind, 0)
                names += name.encode()
            out += bytes(-len(out) % BLOCK) + head + names
        if out == self.image.read(inode):
            return
        tail = len(out) - (len(out) - 1) // BLOCK * BLOCK
        old = self.image.extents(inode)
        core = bytearray(self.image.data(inode.offset, inode.size_of_core))
        size_field = '<Q' if inode.size_of_core == 64 else '<I'
        if len(out) == inode.size:  # the same length: only numbers differ
            for extent in old:
                self.write(extent.block, out[extent.start:extent.end])
            if inode.layout == FLAT_INLINE:
                self.put(inode.after, out[-tail:])
        else:
            start = self.take(align(len(out), BLOCK) // BLOCK)
            self.write(start, out)
            struct.pack_into('<H', core, 0, FLAT_PLAIN << 1 | inode.size_of_core // 64)
            struct.pack_into(size_field, core, 8, len(out))
            struct.pack_into('<I', core, 16, start)
            for extent in old:
                self.write(extent.block, bytes(extent.blocks * BLOCK))
        links = inode.links + subfolders
        struct.pack_into(*('<I', core, 44, links) if inode.size_of_core == 64 else ('<H', core, 6, links))
        self.put(inode.offset, core)

    def put(self, offset, data):
        self.image.file.seek(offset)
        self.image.file.write(data)

    def write_super(self):
        """Correct the number of files, and the checksum over it."""
        head = bytearray(self.image.data(SUPER, BLOCK - SUPER))
        struct.pack_into('<Q', head, 16, self.image.inodes - self.gone)
        struct.pack_into('<I', head, 4, 0)
        if struct.unpack_from('<I', head, 8)[0] & 1:
            struct.pack_into('<I', head, 4, crc32c(head))
        self.put(SUPER, head)


def compress(data):
    """Cut a file into pieces for EROFS: (bytes of the file, blocks of the image, stored as it is)."""
    lz4, pieces, at = Lz4(), [], 0
    while at < len(data):
        taken, out = lz4.fill(data[at:at + LONGEST], PIECE * BLOCK)
        blocks = align(len(out), BLOCK) // BLOCK
        if taken <= blocks * BLOCK:  # nothing gained
            taken = min(BLOCK, len(data) - at)
            pieces.append((taken, data[at:at + taken] + bytes(BLOCK - taken), True))
        else:  # the kernel looks for the data behind the zeros
            pieces.append((taken, bytes(blocks * BLOCK - len(out)) + out, False))
        at += taken
    return pieces
