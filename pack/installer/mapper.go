package main

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"os"
	"unsafe"
)

// The part of the kernel's linux/dm-ioctl.h that makes a mapped partition writable. A recovery maps system and
// vendor read-only when the phone's partition table says so, and blockdev --setrw does not undo that: only
// loading the same table again without the read-only flag does. OrangeFox and TWRP for the A55 already do it
// with dmctl when they start, so this is for a partition that they missed. The status of the mapper reports a
// device as read-only for either reason, the table or the device's own flag.
const (
	dmSuspend     = 0xc138fd06
	dmTableLoad   = 0xc138fd09
	dmTableStatus = 0xc138fd0c

	dmReadOnly    = 1 << 0
	dmStatusTable = 1 << 4
	dmBufferFull  = 1 << 8

	dmHeaderSize = 312
	dmTargetSize = 40
)

type dmTarget struct {
	start, sectors uint64
	kind, params   string
}

func makeWritable(name string) error {
	control, err := os.OpenFile("/dev/device-mapper", os.O_RDWR, 0)
	if errors.Is(err, os.ErrNotExist) {
		control, err = os.OpenFile("/dev/mapper/control", os.O_RDWR, 0)
	}
	if err != nil {
		return err
	}
	defer control.Close()
	table, readOnly, err := mappedTable(control, name)
	if err != nil {
		return err
	}
	for _, t := range table {
		if t.kind != "linear" {
			// A snapshot: the partition belongs to an update that Android has not finished.
			return fmt.Errorf("Android has not finished an update of %s, install the stock firmware with Odin first", name)
		}
	}
	if !readOnly {
		return nil
	}
	fmt.Fprintf(os.Stderr, "deathui: %s is read-only, loading its table again: %+v\n", name, table)
	if err := ioctlMapper(control, dmTableLoad, encodeTable(name, table)); err != nil {
		return fmt.Errorf("%s stays read-only (%w)", name, err)
	}
	// Without the suspend flag this resumes the device, with the table that was just loaded.
	if err := ioctlMapper(control, dmSuspend, encodeTable(name, nil)); err != nil {
		return fmt.Errorf("%s stays read-only (%w)", name, err)
	}
	// Android's tools also set a flag of the device itself when they mount it read-only, and that one stays.
	if err := clearReadOnly(name); err != nil {
		return fmt.Errorf("%s stays read-only (%w)", name, err)
	}
	if _, readOnly, err = mappedTable(control, name); err != nil {
		return err
	} else if readOnly {
		return fmt.Errorf("%s stays read-only", name)
	}
	return nil
}

func mappedTable(control *os.File, name string) ([]dmTarget, bool, error) {
	request := append(encodeTable(name, nil), make([]byte, 64<<10)...)
	binary.LittleEndian.PutUint32(request[12:], uint32(len(request)))
	binary.LittleEndian.PutUint32(request[28:], dmStatusTable)
	if err := ioctlMapper(control, dmTableStatus, request); err != nil {
		return nil, false, fmt.Errorf("the recovery has not mapped %s, restart it and try again (%w)", name, err)
	}
	return decodeTable(request)
}

func ioctlMapper(control *os.File, request uintptr, buffer []byte) error {
	return ioctl(control, request, unsafe.Pointer(&buffer[0]))
}

// encodeTable builds a request for a mapped device: struct dm_ioctl and one struct dm_target_spec per target.
func encodeTable(name string, table []dmTarget) []byte {
	b := make([]byte, dmHeaderSize)
	for _, t := range table {
		spec := make([]byte, dmTargetSize, dmTargetSize+len(t.params)+8)
		binary.LittleEndian.PutUint64(spec[0:], t.start)
		binary.LittleEndian.PutUint64(spec[8:], t.sectors)
		copy(spec[24:39], t.kind)
		spec = append(append(spec, t.params...), 0)
		for len(spec)%8 != 0 {
			spec = append(spec, 0)
		}
		binary.LittleEndian.PutUint32(spec[20:], uint32(len(spec))) // where the next one starts, from this one
		b = append(b, spec...)
	}
	for n, value := range []uint32{4, 0, 0, uint32(len(b)), dmHeaderSize, uint32(len(table))} {
		binary.LittleEndian.PutUint32(b[4*n:], value)
	}
	copy(b[48:48+127], name)
	return b
}

// decodeTable reads the answer to dmTableStatus.
func decodeTable(b []byte) (table []dmTarget, readOnly bool, err error) {
	flags := binary.LittleEndian.Uint32(b[28:])
	if flags&dmBufferFull != 0 {
		return nil, false, errors.New("the partition's table is too long")
	}
	start, count := binary.LittleEndian.Uint32(b[16:]), binary.LittleEndian.Uint32(b[20:])
	if int(start) > len(b) || count == 0 {
		return nil, false, errors.New("the partition has no table")
	}
	data := b[start:]
	at := uint32(0)
	for range count {
		if int(at)+dmTargetSize > len(data) {
			return nil, false, errors.New("the partition's table is cut off")
		}
		spec := data[at:]
		table = append(table, dmTarget{
			start:   binary.LittleEndian.Uint64(spec[0:]),
			sectors: binary.LittleEndian.Uint64(spec[8:]),
			kind:    text(spec[24:40]),
			params:  text(spec[40:]),
		})
		at = binary.LittleEndian.Uint32(spec[20:]) // here it counts from the first one
	}
	return table, flags&dmReadOnly != 0, nil
}

func text(b []byte) string {
	b, _, _ = bytes.Cut(b, []byte{0})
	return string(b)
}
