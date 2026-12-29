#!/usr/bin/env python3
"""Turn a copy of a system image into the build after it, for a try of the Updates page on the virtual phone.

    next_build.py COPY.img [stable|experimental]

Only its number, its channel and its version change. They are written over the old ones in the same place, because a
finished image has no free blocks. A remark in the same file gives or takes the difference in length.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'afterlife'))
import erofs  # noqa: E402
import graft  # noqa: E402


def renamed(text, versions, channel):
    """A build.prop with the next number, exactly as long as before. versions are the names of the lines with a version."""
    def next_one(line):
        return re.sub(r'(?<=\.rev)\d+', lambda number: str(int(number[0]) + 1), line[0])

    new = re.sub(fr'(?m)^(?:{"|".join(map(re.escape, versions))})=.*', next_one, text)
    new = re.sub(r'\[(?:STABLE|EXPERIMENTAL) - BUILD (\d+)\]',
                 lambda name: f'[{channel.upper()} - BUILD {int(name[1]) + 1}]', new)
    if new == text:
        raise ValueError('this is no build of DeathUI 9')
    more = len(new) - len(text)
    remark = max(re.findall(r'(?m)^# .*', new), key=len)
    if len(remark) < more + 2:
        raise ValueError('no remark is long enough')
    return new.replace(remark, remark[:-more] if more > 0 else remark + ' ' * -more, 1)


def main():
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ['stable'], ['experimental']):
        sys.exit(__doc__)
    image = erofs.Graft(sys.argv[1])
    for path, versions in graft.VERSION_LINES.items():
        text = image.image.read(path).decode()
        image.edit(path, renamed(text, versions, (sys.argv[2:] or ['experimental'])[0]).encode())
    image.commit()


if __name__ == '__main__':
    main()
