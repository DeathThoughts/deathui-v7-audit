#!/usr/bin/env python3
"""Merge the verified S741B Knox Guard UID and GID records into BYI4."""
import argparse
import hashlib
from pathlib import Path


ACCOUNT = b"vendor_kg"
RECORDS = {
    "passwd": (
        b"vendor_kg::5959:5959::/:/bin/sh",
        "0e065e2c9a3b47c77396bfcfdaf4366bfb66a7708367099d3f2edac2d5fafaea",
        "252f5d0f11b7c52309cc1e47f0257cfe2208478e449855f4ec15b444607df208",
    ),
    "group": (
        b"vendor_kg::5959:",
        "8f0bb4424eaa82ca97d10504cd0c3f28952d2ded38f88cc13f0030ceb11e4edd",
        "a14161d6ab6ee3a030bbe4a8d883a7e82171869c7d52822c1f5db75f595b51ae",
    ),
}


def merged_record(stock, donor, filename):
    entry, donor_digest, stock_digest = RECORDS[filename]
    if hashlib.sha256(donor).hexdigest() != donor_digest or donor.splitlines().count(entry) != 1:
        raise ValueError(f"unverified S741B {filename}")

    matches = []
    for line in stock.splitlines():
        fields = line.split(b":")
        if fields[0] == ACCOUNT or (len(fields) >= 3 and fields[2] == b"5959"):
            matches.append(line)
    appended = entry + b"\n"
    if matches == [entry] and stock.endswith(appended):
        if hashlib.sha256(stock.removesuffix(appended)).hexdigest() != stock_digest:
            raise ValueError(f"unverified BYI4 {filename}")
        return stock
    if matches:
        raise ValueError(f"vendor_kg account or numeric ID is already assigned in {filename}")
    if hashlib.sha256(stock).hexdigest() != stock_digest or not stock.endswith(b"\n"):
        raise ValueError(f"unverified BYI4 {filename}")
    return stock + appended


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_etc", type=Path)
    parser.add_argument("donor_etc", type=Path)
    parser.add_argument("output_etc", type=Path)
    args = parser.parse_args()
    results = {
        name: merged_record((args.stock_etc / name).read_bytes(),
                            (args.donor_etc / name).read_bytes(), name)
        for name in RECORDS
    }
    args.output_etc.mkdir()
    for name, data in results.items():
        (args.output_etc / name).write_bytes(data)


if __name__ == "__main__":
    main()
