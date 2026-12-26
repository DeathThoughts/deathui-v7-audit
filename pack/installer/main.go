// The recovery installer of a DeathUI pack: META-INF/com/google/android/update-binary.
//
// It writes the pack's system and vendor into the slot in use and touches nothing else: no firmware, no boot
// or recovery image, no data, no slot change. Every check comes before the first write, so a phone that is
// refused stays as it was. An update zip, from make_update.py, has the same program and only writes the parts
// of the system that changed.
//
// A program and not a shell script, because the recoveries' own unzip holds a whole file in memory and the
// system image is larger than what the phone has free.
package main

import (
	"fmt"
	"os"
	"strconv"
)

func main() {
	// A recovery passes its interface version, the descriptor of its screen pipe and the path of the zip.
	if len(os.Args) != 4 {
		fmt.Fprintln(os.Stderr, "usage: update-binary VERSION DESCRIPTOR ZIP")
		os.Exit(2)
	}
	descriptor, err := strconv.Atoi(os.Args[2])
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	if !run(&screen{out: os.NewFile(uintptr(descriptor), "screen")}, os.Args[3], recovery{}) {
		os.Exit(1)
	}
}
