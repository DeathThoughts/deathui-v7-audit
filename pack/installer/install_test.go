package main

import (
	"archive/zip"
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"maps"
	"math/rand/v2"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"testing"
)

// fakePartition holds its contents in memory and can fail like a bad storage.
type fakePartition struct {
	data     []byte
	writes   int
	failAt   int64 // a write that reaches this offset fails, if it is not 0
	forgets  bool  // what is written does not stay
	settled  bool
	closed   int
	claimErr error
}

func (p *fakePartition) ReadAt(b []byte, at int64) (int, error) {
	return bytes.NewReader(p.data).ReadAt(b, at)
}

func (p *fakePartition) WriteAt(b []byte, at int64) (int, error) {
	if p.failAt != 0 && at+int64(len(b)) > p.failAt {
		return 0, errors.New("input/output error")
	}
	if at+int64(len(b)) > int64(len(p.data)) {
		return 0, errors.New("no space left on device")
	}
	p.writes++
	p.settled = false
	copy(p.data[at:], b)
	return len(b), nil
}

func (p *fakePartition) Close() error         { p.closed++; return nil }
func (p *fakePartition) size() (int64, error) { return int64(len(p.data)), nil }
func (p *fakePartition) settle() error {
	p.settled = true
	if p.forgets {
		p.data[len(p.data)/3] ^= 1
	}
	return nil
}

type fakePhone struct {
	properties map[string]string
	partitions map[string]*fakePartition
}

func (p *fakePhone) property(name string) string { return p.properties[name] }

func (p *fakePhone) open(name string) (partition, error) {
	if held, ok := p.partitions[name]; ok {
		return held, nil
	}
	return nil, fmt.Errorf("the recovery has not mapped %s", name)
}

func (p *fakePhone) claim(name string) (partition, error) {
	if held, ok := p.partitions[name]; ok && held.claimErr != nil {
		return nil, held.claimErr
	}
	return p.open(name)
}

func (p *fakePhone) contents() map[string]string {
	sums := map[string]string{}
	for name, held := range p.partitions {
		sum := sha256.Sum256(held.data)
		sums[name] = hex.EncodeToString(sum[:])
	}
	return sums
}

// noise is half random and half constant, so that it deflates but not to nothing.
func noise(seed uint64, size int) []byte {
	r := rand.New(rand.NewPCG(seed, 9))
	data := make([]byte, size)
	for n := range data {
		if n/4096%2 == 0 {
			data[n] = byte(r.Uint32())
		}
	}
	return data
}

func pinOf(data []byte) pin {
	sum := sha256.Sum256(data)
	return pin{Size: int64(len(data)), SHA256: hex.EncodeToString(sum[:])}
}

const (
	systemFile  = "DeathUI 9 Revived [Beta 1]/Fastboot Flashable Files/DeathUI 9 Revived.img"
	vendorBFile = "DeathUI 9 Revived [Beta 1]/Fastboot Flashable Files/Vendor for B Variant/B.img"
	vendorEFile = "DeathUI 9 Revived [Beta 1]/Fastboot Flashable Files/Vendor for E Variant/E.img"
)

var (
	system  = noise(1, 9<<20+4096)
	vendorB = noise(2, 1<<20+4096)
	vendorE = noise(3, 1<<20)
	stockB  = map[string][]byte{"product": noise(4, 2<<20), "odm": noise(5, 65536)}
	stockE  = map[string][]byte{"product": noise(6, 2<<20+4096), "odm": noise(7, 65536)}
)

// writePack makes a small pack. The change edits what goes in before it is written.
func writePack(t *testing.T, change func(m *manifest, files map[string][]byte)) string {
	t.Helper()
	stock := func(parts map[string][]byte) map[string]pin {
		pins := map[string]pin{}
		for name, data := range parts {
			pins[name] = pinOf(data)
		}
		return pins
	}
	m := &manifest{
		Name: "DeathUI 9: Revived - Beta 1",
		Models: map[string]model{
			"SM-A556B": {Firmware: "A556BXXSABYI1", Stock: stock(stockB)},
			"SM-A556E": {Firmware: "A556EXXSABYI4", Stock: stock(stockE)},
		},
		Images: []image{
			{pin: pinOf(vendorB), Partition: "vendor", File: vendorBFile, Models: []string{"SM-A556B"}},
			{pin: pinOf(vendorE), Partition: "vendor", File: vendorEFile, Models: []string{"SM-A556E"}},
			{pin: pinOf(system), Partition: "system", File: systemFile, Models: []string{"SM-A556B", "SM-A556E"}},
		},
	}
	files := map[string][]byte{systemFile: system, vendorBFile: vendorB, vendorEFile: vendorE}
	if change != nil {
		change(m, files)
	}
	return writeZip(t, m, files)
}

func writeZip(t *testing.T, m *manifest, files map[string][]byte) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "pack.zip")
	out, err := os.Create(path)
	if err != nil {
		t.Fatal(err)
	}
	defer out.Close()
	z := zip.NewWriter(out)
	text, err := json.Marshal(m)
	if err != nil {
		t.Fatal(err)
	}
	files[manifestName] = text
	for _, name := range slices.Sorted(maps.Keys(files)) {
		w, err := z.Create(name)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := w.Write(files[name]); err != nil {
			t.Fatal(err)
		}
	}
	if err := z.Close(); err != nil {
		t.Fatal(err)
	}
	return path
}

// newPhone has the stock firmware in slot A and an old one in slot B.
func newPhone(model, firmware string, stock map[string][]byte) *fakePhone {
	p := &fakePhone{
		properties: map[string]string{
			"ro.boot.em.model": model, "ro.boot.bootloader": firmware, "ro.boot.slot_suffix": "_a"},
		partitions: map[string]*fakePartition{},
	}
	for n, slot := range []string{"_a", "_b"} {
		p.partitions["system"+slot] = &fakePartition{data: noise(uint64(20+n), 11<<20)}
		p.partitions["vendor"+slot] = &fakePartition{data: noise(uint64(30+n), 3<<20)}
		for name, data := range stock {
			p.partitions[name+slot] = &fakePartition{data: slices.Clone(data)}
		}
	}
	p.partitions["product_b"].data[0] ^= 1
	return p
}

func phoneB() *fakePhone { return newPhone("SM-A556B", "A556BXXSABYI1", stockB) }
func phoneE() *fakePhone { return newPhone("SM-A556E", "A556EXXSABYI4", stockE) }

func TestInstallsTheImagesOfTheModelInTheSlotInUse(t *testing.T) {
	pack := writePack(t, nil)
	for _, test := range []struct {
		phone  *fakePhone
		vendor []byte
		slot   string
	}{{phoneB(), vendorB, "_a"}, {phoneE(), vendorE, "_a"}, {phoneB(), vendorB, "_b"}} {
		if test.slot == "_b" {
			test.phone.properties["ro.boot.slot_suffix"] = "_b"
			test.phone.partitions["product_b"].data[0] ^= 1 // the stock one, like slot A
		}
		before := test.phone.contents()
		tail := slices.Clone(test.phone.partitions["system"+test.slot].data[len(system):])
		var out bytes.Buffer
		if !run(&screen{out: &out}, pack, test.phone) {
			t.Fatalf("not installed:\n%s", out.String())
		}
		held := test.phone.partitions
		if !bytes.HasPrefix(held["system"+test.slot].data, system) || !bytes.HasPrefix(held["vendor"+test.slot].data, test.vendor) {
			t.Errorf("slot %s does not hold the images", test.slot)
		}
		if !bytes.Equal(held["system"+test.slot].data[len(system):], tail) {
			t.Error("bytes behind the system image changed")
		}
		for name, sum := range test.phone.contents() {
			if wrote := name == "system"+test.slot || name == "vendor"+test.slot; (sum != before[name]) != wrote {
				t.Errorf("slot %s: %s changed: %v", test.slot, name, sum != before[name])
			}
		}
		if !strings.Contains(out.String(), "ui_print DeathUI is installed.\n") {
			t.Errorf("no final message:\n%s", out.String())
		}
		for name, p := range held {
			if p.writes > 0 && !p.settled {
				t.Errorf("%s was not settled after its last write", name)
			}
		}
	}
}

func TestTheScreenProtocol(t *testing.T) {
	update := phoneB()
	copy(update.partitions["system_a"].data, system)
	for path, p := range map[string]*fakePhone{writePack(t, nil): phoneB(), writeUpdate(t, nil): update} {
		var out bytes.Buffer
		if !run(&screen{out: &out}, path, p) {
			t.Fatal(out.String())
		}
		checkScreen(t, out)
	}
}

func checkScreen(t *testing.T, out bytes.Buffer) {
	t.Helper()
	last := 0.0
	for line := range strings.Lines(out.String()) {
		line = strings.TrimSuffix(line, "\n")
		if text, ok := strings.CutPrefix(line, "ui_print "); ok {
			if text == "" || len(text) > 90 {
				t.Errorf("a line that a recovery drops or wraps: %q", line)
			}
			continue
		}
		value, err := strconv.ParseFloat(strings.TrimPrefix(line, "set_progress "), 64)
		if err != nil || value < last || value > 1 {
			t.Errorf("bad progress after %v: %q", last, line)
		}
		last = value
	}
	if last != 1 {
		t.Errorf("the progress bar ends at %v", last)
	}
}

func TestRefusesBeforeTheFirstWrite(t *testing.T) {
	good := writePack(t, nil)
	flipped := func(name string) string {
		// One bit inside the compressed image, as after a bad download.
		data, err := os.ReadFile(good)
		if err != nil {
			t.Fatal(err)
		}
		z, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
		if err != nil {
			t.Fatal(err)
		}
		for _, f := range z.File {
			if f.Name == name {
				at, err := f.DataOffset()
				if err != nil {
					t.Fatal(err)
				}
				data[at+int64(f.CompressedSize64)/2] ^= 4
			}
		}
		path := filepath.Join(t.TempDir(), "damaged.zip")
		if err := os.WriteFile(path, data, 0o600); err != nil {
			t.Fatal(err)
		}
		return path
	}
	cut := func() string {
		data, err := os.ReadFile(good)
		if err != nil {
			t.Fatal(err)
		}
		path := filepath.Join(t.TempDir(), "cut.zip")
		if err := os.WriteFile(path, data[:len(data)*2/3], 0o600); err != nil {
			t.Fatal(err)
		}
		return path
	}
	set := func(name, value string) func(*fakePhone) {
		return func(p *fakePhone) { p.properties[name] = value }
	}
	for name, test := range map[string]struct {
		pack   string
		change func(*fakePhone)
		reason string
	}{
		"another phone":         {good, set("ro.boot.em.model", "SM-S741B"), "this pack is for the SM-A556B and the SM-A556E, and this phone is SM-S741B"},
		"no model":              {good, set("ro.boot.em.model", ""), "this phone is an unknown model"},
		"newer firmware":        {good, set("ro.boot.bootloader", "A556BXXUBBZA1"), "needs the firmware A556BXXSABYI1 and this one has A556BXXUBBZA1"},
		"firmware of the other": {good, set("ro.boot.bootloader", "A556EXXSABYI4"), "needs the firmware A556BXXSABYI1"},
		"in Android":            {good, set("sys.boot_completed", "1"), "flash this zip in the recovery, not in Android"},
		"no slot":               {good, set("ro.boot.slot_suffix", ""), "which slot"},
		"strange slot":          {good, set("ro.boot.slot_suffix", "_c"), "which slot"},
		"not mapped":            {good, func(p *fakePhone) { delete(p.partitions, "system_a") }, "has not mapped system_a"},
		"in use":                {good, func(p *fakePhone) { p.partitions["vendor_a"].claimErr = errors.New("this recovery is using vendor_a") }, "is using vendor_a"},
		"too small":             {good, func(p *fakePhone) { p.partitions["system_a"].data = make([]byte, len(system)-4096) }, "system has 9 MB and the image needs 9 MB, install A556BXXSABYI1"},
		"product of another ROM": {good, func(p *fakePhone) { p.partitions["product_a"].data[70000] ^= 1 },
			"product is not the one of A556BXXSABYI1"},
		"product of another size": {good, func(p *fakePhone) { p.partitions["product_a"].data = make([]byte, 4096) },
			"product is not the one of A556BXXSABYI1"},
		"no ODM":           {good, func(p *fakePhone) { delete(p.partitions, "odm_a") }, "odm is not the one of"},
		"damaged system":   {flipped(systemFile), nil, "the system image in the zip is damaged"},
		"damaged vendor":   {flipped(vendorBFile), nil, "the vendor image in the zip is damaged"},
		"cut off":          {cut(), nil, "the zip is damaged or incomplete"},
		"not there":        {filepath.Join(t.TempDir(), "none.zip"), nil, "no such file"},
		"another system":   {writePack(t, func(m *manifest, f map[string][]byte) { f[systemFile] = noise(99, len(system)) }), nil, "the system image in the zip is damaged"},
		"system left out":  {writePack(t, func(m *manifest, f map[string][]byte) { delete(f, systemFile) }), nil, "the system image is missing"},
		"system too short": {writePack(t, func(m *manifest, f map[string][]byte) { f[systemFile] = system[:4096] }), nil, "the system image is missing in this zip or has the wrong size"},
		"nothing for it":   {writePack(t, func(m *manifest, f map[string][]byte) { m.Images = m.Images[1:2] }), nil, "no images for the SM-A556B"},
	} {
		t.Run(name, func(t *testing.T) {
			p := phoneB()
			if test.change != nil {
				test.change(p)
			}
			before := p.contents()
			var out bytes.Buffer
			if run(&screen{out: &out}, test.pack, p) {
				t.Fatalf("installed:\n%s", out.String())
			}
			if !strings.Contains(out.String(), "ui_print Not installed: ") || !strings.Contains(out.String(), test.reason) ||
				!strings.HasSuffix(out.String(), "ui_print Nothing on the phone was changed.\n") {
				t.Errorf("wrong message:\n%s", out.String())
			}
			if !maps.Equal(before, p.contents()) {
				t.Error("a partition changed")
			}
			for name, held := range p.partitions {
				if held.writes != 0 {
					t.Errorf("%s was written", name)
				}
			}
		})
	}
}

func TestDamageInTheOtherModelsImageDoesNotMatter(t *testing.T) {
	pack := writePack(t, func(m *manifest, f map[string][]byte) { f[vendorEFile] = noise(98, len(vendorE)) })
	var out bytes.Buffer
	if !run(&screen{out: &out}, pack, phoneB()) {
		t.Errorf("the B does not need the E's vendor:\n%s", out.String())
	}
	if run(&screen{out: &out}, pack, phoneE()) {
		t.Error("the E got a damaged vendor")
	}
}

func TestSaysWhenItStoppedHalfway(t *testing.T) {
	pack := writePack(t, nil)
	for name, change := range map[string]func(*fakePhone){
		"write fails":   func(p *fakePhone) { p.partitions["system_a"].failAt = 5 << 20 },
		"does not stay": func(p *fakePhone) { p.partitions["vendor_a"].forgets = true },
	} {
		p := phoneB()
		// The changed byte has to be inside the image, not behind it.
		p.partitions["vendor_a"].data = p.partitions["vendor_a"].data[:len(vendorB)]
		change(p)
		var out bytes.Buffer
		if run(&screen{out: &out}, pack, p) {
			t.Fatalf("%s: installed:\n%s", name, out.String())
		}
		if !strings.Contains(out.String(), "ui_print The install stopped: ") || strings.Contains(out.String(), "Nothing on the phone") ||
			!strings.HasSuffix(out.String(), "Flash this zip again before you restart.\n") {
			t.Errorf("%s: wrong message:\n%s", name, out.String())
		}
	}
}

// The next system, which differs in three places: the first block, some in the middle and the last one.
var (
	pieces     = [][2]int64{{0, 4096}, {5 << 20, 12288}, {int64(len(system)) - 4096, 4096}}
	nextSystem = func() []byte {
		next := slices.Clone(system)
		for n, piece := range pieces {
			copy(next[piece[0]:], noise(uint64(50+n), int(piece[1])))
		}
		return next
	}()
)

func writeUpdate(t *testing.T, change func(m *manifest, files map[string][]byte)) string {
	t.Helper()
	m := &manifest{
		Name:   "DeathUI 9: Revived - Update to BUILD 2",
		From:   "DeathUI 9: Revived, BUILD 1",
		Models: map[string]model{"SM-A556B": {Firmware: "A556BXXSABYI1"}, "SM-A556E": {Firmware: "A556EXXSABYI4"}},
		Images: []image{{pin: pinOf(nextSystem), Partition: "system", File: "system.pieces", Models: []string{"SM-A556B", "SM-A556E"}, Pieces: pieces}},
	}
	var held []byte
	for _, piece := range pieces {
		held = append(held, nextSystem[piece[0]:piece[0]+piece[1]]...)
	}
	files := map[string][]byte{"system.pieces": held}
	if change != nil {
		change(m, files)
	}
	return writeZip(t, m, files)
}

func TestAnUpdateWritesOnlyWhatChanged(t *testing.T) {
	update := writeUpdate(t, nil)
	for name, prepare := range map[string]func([]byte){
		"from BUILD 1": func(data []byte) { copy(data, system) },
		"stopped halfway before": func(data []byte) {
			copy(data, system)
			copy(data, nextSystem[:5<<20+4096])
		},
		"already updated": func(data []byte) { copy(data, nextSystem) },
	} {
		for _, p := range []*fakePhone{phoneB(), phoneE()} {
			held := p.partitions["system_a"]
			prepare(held.data)
			tail := slices.Clone(held.data[len(system):])
			before := p.contents()
			var out bytes.Buffer
			if !run(&screen{out: &out}, update, p) {
				t.Fatalf("%s: not updated:\n%s", name, out.String())
			}
			if !bytes.Equal(held.data, append(slices.Clone(nextSystem), tail...)) {
				t.Errorf("%s: the partition does not hold the next system", name)
			}
			if held.writes != len(pieces) || !held.settled {
				t.Errorf("%s: %d writes, settled %v", name, held.writes, held.settled)
			}
			for other, sum := range p.contents() {
				if other != "system_a" && sum != before[other] {
					t.Errorf("%s: %s changed", name, other)
				}
			}
			if text := out.String(); !strings.HasSuffix(text, "ui_print DeathUI is updated. Your apps and files stay as they are.\nui_print Restart to the system.\n") ||
				strings.Contains(text, "Format Data") || strings.Contains(text, "stock") {
				t.Errorf("%s: wrong message:\n%s", name, text)
			}
		}
	}
}

func TestAnUpdateRefusesEverythingElse(t *testing.T) {
	const reason = "this phone does not have DeathUI 9: Revived, BUILD 1, or the zip is damaged"
	const incomplete = "the system image is missing in this zip or has the wrong size"
	list := func(pieces ...[2]int64) string {
		return writeUpdate(t, func(m *manifest, f map[string][]byte) { m.Images[0].Pieces = pieces })
	}
	last := int64(len(system))
	for name, test := range map[string]struct {
		update string
		change func(*fakePhone)
		reason string
	}{
		"another system":    {writeUpdate(t, nil), func(p *fakePhone) { p.partitions["system_a"].data[3<<20] ^= 1 }, reason},
		"another firmware":  {writeUpdate(t, nil), func(p *fakePhone) { p.properties["ro.boot.bootloader"] = "A556BXXUBBZA1" }, "needs the firmware A556BXXSABYI1"},
		"system too small":  {writeUpdate(t, nil), func(p *fakePhone) { p.partitions["system_a"].data = make([]byte, 4096) }, "system has 4 KB"},
		"damaged pieces":    {writeUpdate(t, func(m *manifest, f map[string][]byte) { f["system.pieces"][9000] ^= 1 }), nil, reason},
		"pieces cut off":    {writeUpdate(t, func(m *manifest, f map[string][]byte) { f["system.pieces"] = f["system.pieces"][:4096] }), nil, incomplete},
		"pieces swapped":    {list(pieces[1], pieces[0], pieces[2]), nil, incomplete},
		"pieces overlap":    {list(pieces[0], [2]int64{4095, 12288}, pieces[2]), nil, incomplete},
		"behind the image":  {list(pieces[0], pieces[1], [2]int64{last, 4096}), nil, incomplete},
		"before the image":  {list([2]int64{-4096, 4096}, pieces[1], pieces[2]), nil, incomplete},
		"a negative length": {list(pieces[0], pieces[1], pieces[2], [2]int64{last, 4096}, [2]int64{last + 4096, -4096}), nil, incomplete},
	} {
		p := phoneB()
		copy(p.partitions["system_a"].data, system)
		if test.change != nil {
			test.change(p)
		}
		before := p.contents()
		var out bytes.Buffer
		if run(&screen{out: &out}, test.update, p) {
			t.Fatalf("%s: updated:\n%s", name, out.String())
		}
		if !strings.Contains(out.String(), "ui_print Not installed: ") || !strings.Contains(out.String(), test.reason) ||
			!strings.HasSuffix(out.String(), "ui_print Nothing on the phone was changed.\n") {
			t.Errorf("%s: wrong message:\n%s", name, out.String())
		}
		if !maps.Equal(before, p.contents()) || p.partitions["system_a"].writes != 0 {
			t.Errorf("%s: something was written", name)
		}
	}
}

func TestEveryPartitionIsClosed(t *testing.T) {
	p := phoneB()
	if !run(&screen{out: &bytes.Buffer{}}, writePack(t, nil), p) {
		t.Fatal("not installed")
	}
	for name, held := range p.partitions {
		if want := map[bool]int{true: 1, false: 0}[strings.HasSuffix(name, "_a")]; held.closed != want {
			t.Errorf("%s was closed %d times", name, held.closed)
		}
	}
}

func TestSize(t *testing.T) {
	for bytes, want := range map[int64]string{8192: "8 KB", 608006144: "608 MB", 6429159424: "6.4 GB", 1481334784: "1.5 GB"} {
		if got := size(bytes); got != want {
			t.Errorf("%d: %s", bytes, got)
		}
	}
}
