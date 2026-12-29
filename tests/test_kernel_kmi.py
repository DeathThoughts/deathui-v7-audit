import contextlib
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import kernel_kmi  # noqa: E402


def module(imports=None, exports=None):
    """A minimal AArch64 ELF file with the modversion records that a kernel module has."""
    versions = b''.join(struct.pack('<Q56s', crc, name.encode()) for name, crc in (imports or {}).items())
    strings, symbols, table = b'\0', bytearray(24), b''
    for name, crc in (exports or {}).items():
        symbols += struct.pack('<IBBHQQ', len(strings), 0x11, 0, 0xfff1, crc, 0)
        strings += f'__crc_{name}'.encode() + b'\0'
    names = [b'', b'__versions', b'.symtab', b'.strtab', b'.shstrtab']
    shstrtab, offsets = b'', []
    for name in names:
        offsets.append(len(shstrtab))
        shstrtab += name + b'\0'
    payloads = [b'', versions, bytes(symbols), strings, shstrtab]
    kinds = [0, 1, 2, 3, 3]
    position, headers = 64, b''
    for index, (payload, kind) in enumerate(zip(payloads, kinds)):
        link, entry = (3, 24) if kind == 2 else (0, 0)
        headers += struct.pack('<IIQQQQIIQQ', offsets[index], kind, 0, 0, position, len(payload), link, 0, 1, entry)
        table += payload
        position += len(payload)
    header = bytearray(64)
    header[:7] = b'\x7fELF\x02\x01\x01'
    header[18:20] = struct.pack('<H', 0xb7)
    struct.pack_into('<Q', header, 40, position)
    struct.pack_into('<HHH', header, 58, 64, len(names), len(names) - 1)
    return bytes(header) + table + headers


class KmiTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'Module.symvers').write_text(
            '0x11111111\tprintk\tvmlinux\tEXPORT_SYMBOL\t\n'
            '0x22222222\tmodule_layout\tvmlinux\tEXPORT_SYMBOL\t\n'
            '0x99999999\tfrom_our_module\tdrivers/x\tEXPORT_SYMBOL_GPL\t\n')

    def write(self, folder, name, **content):
        path = self.root / folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(module(**content))
        return path.parent

    def check(self, *folders, **kwargs):
        kernel = kernel_kmi.read_symvers(self.root / 'Module.symvers')
        signed = kwargs.pop('signed', ())
        modules = kernel_kmi.read_modules(folders, signed)
        return [(p.kind, p.symbol) for p in kernel_kmi.check(kernel, modules, **kwargs)]

    def test_a_module_of_the_set_provides_symbols_and_the_kernel_others(self):
        folder = self.write('vendor', 'a.ko', imports={'printk': 0x11111111, 'module_layout': 0x22222222},
                            exports={'shared': 0x33333333})
        self.write('vendor', 'b.ko', imports={'shared': 0x33333333})
        self.assertEqual(self.check(folder), [])

    def test_changed_and_missing_symbols_are_named(self):
        folder = self.write('vendor', 'a.ko', imports={'printk': 0x44444444, 'gone': 1, 'from_our_module': 0x99999999},
                            exports={'shared': 5})
        self.write('vendor', 'b.ko', imports={'shared': 6})
        # A symbol that only a module of our build would export is missing: that module is not on the phone.
        self.assertEqual(self.check(folder),
                         [('missing', 'from_our_module'), ('missing', 'gone'), ('crc', 'printk'), ('crc', 'shared')])

    def test_a_module_may_not_export_a_name_of_the_kernel(self):
        folder = self.write('vendor', 'a.ko', exports={'printk': 0x11111111, 'own': 2})
        self.assertEqual(self.check(folder), [('duplicate export', 'printk')])

    def test_gki_rules_for_modules_that_our_build_did_not_sign(self):
        dlkm = self.write('dlkm', 'gki.ko', exports={'bt_protected': 7, 'hidden': 8})
        vendor = self.write('vendor', 'v.ko', imports={'hidden': 8, 'bt_protected': 7})
        rules = {'unprotected': {'printk', 'bt_protected'}, 'protected': {'bt_protected'}}
        # Stock GKI module: our kernel does not know its signature, so it may not export the protected symbol.
        self.assertEqual(self.check(dlkm, vendor, **rules), [('protected export', 'bt_protected')])
        # Signed by our build: fine, and the vendor module may only take what a KMI list names.
        self.assertEqual(self.check(dlkm, vendor, signed=[dlkm], **rules), [('protected access', 'hidden')])
        # A kernel without KMI lists enforces neither.
        self.assertEqual(self.check(dlkm, vendor, protected={'bt_protected'}), [])

    def test_symbol_lists_are_read_like_the_kernel_build_reads_them(self):
        (self.root / 'abi_gki_aarch64_x').write_text('# note\n[abi_symbol_list]\n  one  \n\ntwo\r\n')
        self.assertEqual(kernel_kmi.read_symbol_lists([self.root / 'abi_gki_aarch64_x']), {'one', 'two'})

    def test_the_command_fails_when_a_module_would_not_load(self):
        good = self.write('good', 'a.ko', imports={'printk': 0x11111111})
        bad = self.write('bad', 'a.ko', imports={'printk': 0x44444444})
        symvers = str(self.root / 'Module.symvers')
        report = self.root / 'report.md'
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(kernel_kmi.main(['--symvers', symvers, '--set', 'B', str(good)]), 0)
            self.assertEqual(kernel_kmi.main(['--symvers', symvers, '--set', 'B', str(good), '--set', 'E', str(bad),
                                              '--report', str(report)]), 1)
        self.assertIn('wants 0x44444444, kernel has 0x11111111', report.read_text())


if __name__ == '__main__':
    unittest.main()
