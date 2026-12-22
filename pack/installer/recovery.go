package main

import (
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"regexp"
	"strings"
	"syscall"
	"unsafe"
)

const mapped = "/dev/block/mapper/"

// recovery is the phone as a running recovery sees it.
type recovery struct{}

var oneWord = regexp.MustCompile(`^[\w.:-]+$`)

func (recovery) property(name string) string {
	// getprop in H-Death and AERA only prints BusyBox's help, but both have resetprop.
	for _, tool := range []string{"/system/bin/getprop", "/system/bin/resetprop", "/sbin/resetprop"} {
		output, err := exec.Command(tool, name).Output()
		if value := strings.TrimSpace(string(output)); err == nil && oneWord.MatchString(value) {
			return value
		}
	}
	return ""
}

func (recovery) open(name string) (partition, error) {
	return openDevice(name, os.O_RDONLY)
}

func (recovery) claim(name string) (partition, error) {
	if err := makeWritable(name); err != nil {
		return nil, err
	}
	// O_EXCL on a block device fails while it is mounted, in any namespace, or held by another device. It
	// also keeps the recovery from mounting the partition while it is being written.
	held, err := openDevice(name, os.O_RDWR|syscall.O_EXCL)
	if errors.Is(err, syscall.EBUSY) {
		if err := unmount(mapped + name); err != nil {
			return nil, err
		}
		held, err = openDevice(name, os.O_RDWR|syscall.O_EXCL)
	}
	if errors.Is(err, syscall.EBUSY) {
		// H-Death and AERA keep the vendor mounted for the services that decrypt the data.
		return nil, fmt.Errorf("this recovery is using %s, install from the OrangeFox or TWRP of the pack", name)
	}
	if err != nil {
		return nil, err
	}
	if err := held.(device).allowWrites(); err != nil {
		held.Close()
		return nil, fmt.Errorf("%s stays read-only (%w)", name, err)
	}
	return held, nil
}

// device is a block device.
type device struct{ *os.File }

// openDevice returns the interface so that an error comes with a nil partition.
func openDevice(name string, flags int) (partition, error) {
	file, err := os.OpenFile(mapped+name, flags, 0)
	if errors.Is(err, os.ErrNotExist) {
		return nil, fmt.Errorf("the recovery has not mapped %s, restart it and try again", name)
	}
	if err != nil {
		return nil, err
	}
	return device{file}, nil
}

func (d device) size() (int64, error) {
	return d.Seek(0, io.SeekEnd)
}

func (d device) settle() error {
	if err := d.Sync(); err != nil {
		return err
	}
	return ioctl(d.File, blkFlushBuffers, nil)
}

// allowWrites clears the device's own read-only flag, which Android's tools set when they mount it read-only.
func (d device) allowWrites() error {
	readOnly := int32(0)
	if err := ioctl(d.File, blkSetReadOnly, unsafe.Pointer(&readOnly)); err != nil {
		return err
	}
	if err := ioctl(d.File, blkGetReadOnly, unsafe.Pointer(&readOnly)); err != nil {
		return err
	}
	if readOnly != 0 {
		return syscall.EROFS
	}
	return nil
}

const (
	blkSetReadOnly  = 0x125d
	blkGetReadOnly  = 0x125e
	blkFlushBuffers = 0x1261
)

func ioctl(file *os.File, request uintptr, argument unsafe.Pointer) error {
	if _, _, errno := syscall.Syscall(syscall.SYS_IOCTL, file.Fd(), request, uintptr(argument)); errno != 0 {
		return errno
	}
	return nil
}

// unmount removes the mounts of a block device that this process can see, the newest first.
func unmount(path string) error {
	var stat syscall.Stat_t
	if err := syscall.Stat(path, &stat); err != nil {
		return err
	}
	table, err := os.ReadFile("/proc/self/mountinfo")
	if err != nil {
		return err
	}
	points := mountPoints(string(table), stat.Rdev)
	for n := len(points) - 1; n >= 0; n-- {
		// The claim after this tells whether the partition is free, so a failure needs no answer here.
		err := syscall.Unmount(points[n], 0)
		fmt.Fprintf(os.Stderr, "deathui: unmount %s: %v\n", points[n], err)
	}
	return nil
}

func mountPoints(table string, device uint64) (points []string) {
	major := device>>8&0xfff | device>>32&^0xfff
	minor := device&0xff | device>>12&^0xff
	for line := range strings.Lines(table) {
		// 36 35 98:0 /root /mount/point options...
		if f := strings.Fields(line); len(f) > 4 && f[2] == fmt.Sprintf("%d:%d", major, minor) {
			points = append(points, strings.NewReplacer(`\040`, " ", `\011`, "\t", `\012`, "\n", `\134`, `\`).Replace(f[4]))
		}
	}
	return points
}
