package main

import (
	"encoding/binary"
	"reflect"
	"testing"
)

func TestTheMapperRequests(t *testing.T) {
	table := []dmTarget{
		{0, 12000, "linear", "259:15 2048"},
		{12000, 8, "linear", "259:15 9000000"},
	}
	request := encodeTable("system_a", table)
	if size := binary.LittleEndian.Uint32(request[12:]); int(size) != len(request) || len(request)%8 != 0 {
		t.Fatalf("size %d of %d", size, len(request))
	}
	if flags := binary.LittleEndian.Uint32(request[28:]); flags != 0 {
		t.Errorf("flags %#x would load the table read-only or suspend the device", flags)
	}
	if text(request[48:]) != "system_a" || binary.LittleEndian.Uint32(request[20:]) != 2 {
		t.Error("wrong name or number of targets")
	}
	// In a request each target counts from itself, in the kernel's answer from the first one.
	first := binary.LittleEndian.Uint32(request[dmHeaderSize+20:])
	second := request[dmHeaderSize+first:]
	if binary.LittleEndian.Uint64(second) != 12000 || int(first)+int(binary.LittleEndian.Uint32(second[20:])) != len(request)-dmHeaderSize {
		t.Error("the targets do not follow each other")
	}
	binary.LittleEndian.PutUint32(second[20:], uint32(len(request)-dmHeaderSize))
	binary.LittleEndian.PutUint32(request[28:], dmReadOnly|dmStatusTable)
	got, readOnly, err := decodeTable(request)
	if err != nil || !readOnly || !reflect.DeepEqual(got, table) {
		t.Errorf("%+v %v %v", got, readOnly, err)
	}
	binary.LittleEndian.PutUint32(request[28:], dmStatusTable)
	if _, readOnly, _ = decodeTable(request); readOnly {
		t.Error("a writable partition is read as read-only")
	}
}

func TestRefusesABadMapperAnswer(t *testing.T) {
	table := []dmTarget{{0, 8, "linear", "259:15 2048"}}
	for name, damage := range map[string]func(b []byte) []byte{
		"too long": func(b []byte) []byte { binary.LittleEndian.PutUint32(b[28:], dmBufferFull); return b },
		"empty":    func(b []byte) []byte { binary.LittleEndian.PutUint32(b[20:], 0); return b },
		"cut off":  func(b []byte) []byte { return b[:dmHeaderSize+20] },
		"no data":  func(b []byte) []byte { binary.LittleEndian.PutUint32(b[16:], 1<<30); return b },
	} {
		if _, _, err := decodeTable(damage(encodeTable("vendor_a", table))); err == nil {
			t.Errorf("%s: accepted", name)
		}
	}
}

func TestFindsTheMountsOfADevice(t *testing.T) {
	const table = `21 1 254:3 / /mnt/vendor_stock ro,relatime - erofs /dev/block/dm-3 ro
22 1 254:4 / /system_root ro,relatime shared:3 - ext4 /dev/block/dm-4 ro
23 21 254:3 /tee /vendor/tee\040two ro,relatime - erofs /dev/block/dm-3 ro
24 1 0:22 / /tmp rw - tmpfs tmpfs rw
25 1 259:260 / /data rw - f2fs /dev/block/sda34 rw
`
	if got := mountPoints(table, 254<<8|3); !reflect.DeepEqual(got, []string{"/mnt/vendor_stock", "/vendor/tee two"}) {
		t.Errorf("%q", got)
	}
	// A minor number over 255 is split in the device number.
	if got := mountPoints(table, 259<<8|260&0xff|260&^0xff<<12); !reflect.DeepEqual(got, []string{"/data"}) {
		t.Errorf("%q", got)
	}
}

func TestPropertyValues(t *testing.T) {
	for _, good := range []string{"SM-A556B", "A556BXXSABYI1", "_a"} {
		if !oneWord.MatchString(good) {
			t.Errorf("%q", good)
		}
	}
	for _, bad := range []string{"", "BusyBox v1.36 multi-call binary.\nUsage: busybox", "two words"} {
		if oneWord.MatchString(bad) {
			t.Errorf("%q", bad)
		}
	}
}
