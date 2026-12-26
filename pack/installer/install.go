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
	update, started, err := install(s, path, p)
	s.print("")
	switch {
	case err == nil && update:
		s.print("DeathUI is updated. Your apps and files stay as they are.")
		s.print("Restart to the system.")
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

// install reports whether the zip is an update and whether it had started to write, next to the error.
func install(s *screen, path string, p phone) (update, started bool, err error) {
	file, err := os.Open(path)
	if err != nil {
		return false, false, err
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil {
		return false, false, err
	}
	pack, err := zip.NewReader(file, info.Size())
	if err != nil {
		return false, false, fmt.Errorf("the zip is damaged or incomplete, copy it again (%w)", err)
	}
	m, err := readManifest(pack)
	if err != nil {
		return false, false, err
	}
	s.print("%s", m.Name)
	s.print("")
	started, err = m.install(s, pack, p)
	return m.From != "", started, err
}

func (m *manifest) install(s *screen, pack *zip.Reader, p phone) (started bool, err error) {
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
		s.total += 2*i.Size + i.fileSize()
	}
	for _, stock := range phoneModel.Stock {
		s.total += stock.Size
	}
	s.print("This can take a few minutes. Keep the phone on.")
	if len(phoneModel.Stock) > 0 {
		s.print("- Checking the stock partitions")
	}
	for _, part := range slices.Sorted(maps.Keys(phoneModel.Stock)) {
		if err := checkStock(s, p, part+slot, phoneModel.Stock[part]); err != nil {
			return false, fmt.Errorf("%s is not the one of %s, install that firmware with Odin first (%w)",
				part, phoneModel.Firmware, err)
		}
	}
	if m.From != "" {
		s.print("- Checking the DeathUI on the phone")
	} else {
		s.print("- Checking the images in the zip")
	}
	for n, i := range images {
		if err := preview(files[n], i, targets[n], s); err != nil {
			if m.From != "" {
				return false, fmt.Errorf("this phone does not have %s, or the zip is damaged (%w)", m.From, err)
			}
			return false, fmt.Errorf("the %s image in the zip is damaged, copy the zip again (%w)", i.Partition, err)
		}
	}
	for n, i := range images {
		s.print("- Writing %s (%s)", i.Partition, size(i.fileSize()))
		err := write(files[n], i, targets[n], s)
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

// preview checks what the partition will hold: the pieces from the zip, and between them what is there now. So an update
// also fits a phone where it stopped halfway or is already installed, and no other system.
func preview(file *zip.File, i image, held io.ReaderAt, s *screen) error {
	from, err := file.Open()
	if err != nil {
		return err
	}
	defer from.Close()
	var parts []io.Reader
	at := int64(0)
	for _, piece := range i.pieces() {
		parts = append(parts, io.NewSectionReader(held, at, piece[0]-at), io.LimitReader(from, piece[1]))
		at = piece[0] + piece[1]
	}
	// The zip compares its own checksum at the end of the file, so it has to be read up to there.
	parts = append(parts, io.NewSectionReader(held, at, i.Size-at), from)
	return check(io.MultiReader(parts...), i.pin, s)
}

// write puts each piece in its place.
func write(file *zip.File, i image, held io.WriterAt, s *screen) error {
	from, err := file.Open()
	if err != nil {
		return err
	}
	defer from.Close()
	for _, piece := range i.pieces() {
		// The zip hands out small odd parts, and the storage takes large even ones faster.
		to := bufio.NewWriterSize(io.NewOffsetWriter(held, piece[0]), 4<<20)
		if _, err := io.CopyN(io.MultiWriter(to, s), from, piece[1]); err != nil {
			return err
		}
		if err := to.Flush(); err != nil {
			return err
		}
	}
	return nil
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
