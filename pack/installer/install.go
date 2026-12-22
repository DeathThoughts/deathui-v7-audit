package main

import (
	"archive/zip"
	"bufio"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"maps"
	"os"
	"slices"
	"strings"
)

// phone is what the installer needs from the device. The tests bring their own.
type phone interface {
	// property returns a system property, or "" if it is not set.
	property(name string) string
	// open opens a partition for reading.
	open(name string) (partition, error)
	// claim opens a partition for writing, and only if nothing else is using it.
	claim(name string) (partition, error)
}

type partition interface {
	io.ReaderAt
	io.WriterAt
	io.Closer
	size() (int64, error)
	// settle moves everything written to the storage and drops the cached copy, so that the next read shows
	// what the storage holds.
	settle() error
}

// run installs the pack and tells the user how it ended.
func run(s *screen, path string, p phone) bool {
	started, err := install(s, path, p)
	s.print("")
	switch {
	case err == nil:
		s.print("DeathUI is installed.")
		s.print("If you came from stock or another ROM, do Format Data now.")
		s.print("Then restart to the system.")
	case started:
		s.print("The install stopped: %v.", err)
		s.print("Android cannot start like this. Flash this zip again before you restart.")
	default:
		s.print("Not installed: %v.", err)
		s.print("Nothing on the phone was changed.")
	}
	return err == nil
}

// install reports whether it had started to write, next to the error.
func install(s *screen, path string, p phone) (started bool, err error) {
	file, err := os.Open(path)
	if err != nil {
		return false, err
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil {
		return false, err
	}
	pack, err := zip.NewReader(file, info.Size())
	if err != nil {
		return false, fmt.Errorf("the zip is damaged or incomplete, copy it again (%w)", err)
	}
	m, err := readManifest(pack)
	if err != nil {
		return false, err
	}
	s.print("%s", m.Name)
	s.print("")
	name, slot, err := identify(m, p)
	if err != nil {
		return false, err
	}
	phoneModel := m.Models[name]
	s.print("Phone: %s, %s, slot %s", name, phoneModel.Firmware, strings.ToUpper(slot[1:]))
	images, files, err := m.imagesFor(name, pack)
	if err != nil {
		return false, err
	}

	// Take the partitions first: a phone that cannot be written should say so at once, not after minutes.
	targets := make([]partition, len(images))
	for n, i := range images {
		if targets[n], err = p.claim(i.Partition + slot); err != nil {
			return false, err
		}
		defer targets[n].Close()
		room, err := targets[n].size()
		if err != nil {
			return false, err
		}
		if room < i.Size {
			return false, fmt.Errorf("%s has %s and the image needs %s, install %s with Odin first",
				i.Partition, size(room), size(i.Size), phoneModel.Firmware)
		}
	}

	for _, i := range images {
		s.total += 3 * i.Size
	}
	for _, stock := range phoneModel.Stock {
		s.total += stock.Size
	}
	s.print("This takes a few minutes. Keep the phone on.")
	s.print("- Checking the stock partitions")
	for _, part := range slices.Sorted(maps.Keys(phoneModel.Stock)) {
		if err := checkStock(s, p, part+slot, phoneModel.Stock[part]); err != nil {
			return false, fmt.Errorf("%s is not the one of %s, install that firmware with Odin first (%w)",
				part, phoneModel.Firmware, err)
		}
	}
	s.print("- Checking the images in the zip")
	for n, i := range images {
		if err := unpack(files[n], i, s); err != nil {
			return false, fmt.Errorf("the %s image in the zip is damaged, copy the zip again (%w)", i.Partition, err)
		}
	}
	for n, i := range images {
		s.print("- Writing %s (%s)", i.Partition, size(i.Size))
		// The zip hands out small odd pieces, and the storage takes large even ones faster.
		to := bufio.NewWriterSize(io.NewOffsetWriter(targets[n], 0), 4<<20)
		err := unpack(files[n], i, s, to)
		if err == nil {
			err = to.Flush()
		}
		if err == nil {
			err = targets[n].settle()
		}
		if err != nil {
			return true, fmt.Errorf("writing %s failed (%w)", i.Partition, err)
		}
	}
	s.print("- Reading them back")
	for n, i := range images {
		if err := check(io.NewSectionReader(targets[n], 0, i.Size), i.pin, s); err != nil {
			return true, fmt.Errorf("%s does not hold what was written (%w)", i.Partition, err)
		}
	}
	return true, nil
}

// identify returns the phone's model and slot if the pack is made for it.
func identify(m *manifest, p phone) (name, slot string, err error) {
	// Apps that flash kernels in Android run any zip that looks like this one.
	if p.property("sys.boot_completed") == "1" {
		return "", "", errors.New("flash this zip in the recovery, not in Android")
	}
	name = p.property("ro.boot.em.model")
	known, ok := m.Models[name]
	if !ok {
		return "", "", fmt.Errorf("this pack is for the %s, and this phone is %s",
			strings.Join(slices.Sorted(maps.Keys(m.Models)), " and the "), or(name, "an unknown model"))
	}
	if firmware := p.property("ro.boot.bootloader"); firmware != known.Firmware {
		return "", "", fmt.Errorf("the %s needs the firmware %s and this one has %s, install it with Odin first",
			name, known.Firmware, or(firmware, "an unknown one"))
	}
	if slot = p.property("ro.boot.slot_suffix"); slot != "_a" && slot != "_b" {
		return "", "", errors.New("the recovery does not say which slot is in use")
	}
	return name, slot, nil
}

func or(value, other string) string {
	if value == "" {
		return other
	}
	return value
}

func checkStock(s *screen, p phone, name string, stock pin) error {
	held, err := p.open(name)
	if err != nil {
		return err
	}
	defer held.Close()
	if room, err := held.size(); err != nil || room != stock.Size {
		return fmt.Errorf("%d bytes instead of %d", room, stock.Size)
	}
	return check(io.NewSectionReader(held, 0, stock.Size), stock, s)
}

// unpack streams an image out of the zip, into the writers.
func unpack(file *zip.File, i image, to ...io.Writer) error {
	from, err := file.Open()
	if err != nil {
		return err
	}
	defer from.Close()
	return check(from, i.pin, to...)
}

// check copies a stream into the writers and compares it with its pin.
func check(from io.Reader, want pin, to ...io.Writer) error {
	sum := sha256.New()
	n, err := io.CopyBuffer(io.MultiWriter(append(to, sum)...), from, make([]byte, 4<<20))
	if err != nil {
		return err
	}
	if got := hex.EncodeToString(sum.Sum(nil)); n != want.Size || got != want.SHA256 {
		return fmt.Errorf("%d bytes with SHA-256 %s", n, got)
	}
	return nil
}
