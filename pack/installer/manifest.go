package main

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"fmt"
	"slices"
)

const manifestName = "META-INF/com/deathui/install.json"

type pin struct {
	Size   int64  `json:"size"`
	SHA256 string `json:"sha256"`
}

// image is what a partition holds after the install.
type image struct {
	pin
	Partition string   `json:"partition"`
	File      string   `json:"file"`
	Models    []string `json:"models"`
	// An update brings only the parts that change, each as its place in the partition and its length. The file holds
	// them one after the other. Without this list the file is the whole image.
	Pieces [][2]int64 `json:"pieces"`
}

// pieces is the list for a whole image too: one piece.
func (i image) pieces() [][2]int64 {
	if i.Pieces == nil {
		return [][2]int64{{0, i.Size}}
	}
	return i.Pieces
}

// ordered reports whether the pieces follow each other and lie inside of the image.
func (i image) ordered() bool {
	end := int64(0)
	for _, piece := range i.pieces() {
		if piece[0] < end || piece[1] < 0 || piece[1] > i.Size-piece[0] {
			return false
		}
		end = piece[0] + piece[1]
	}
	return true
}

// fileSize is the length of the file, which is also what gets written to the partition.
func (i image) fileSize() (sum int64) {
	for _, piece := range i.pieces() {
		sum += piece[1]
	}
	return sum
}

type model struct {
	Firmware string `json:"firmware"`
	// The partitions that DeathUI takes from the stock firmware.
	Stock map[string]pin `json:"stock"`
}

// manifest is what the pack's builder writes for the installer.
type manifest struct {
	Name string `json:"name"`
	// The DeathUI that an update needs on the phone. A whole pack does not have this.
	From   string           `json:"from"`
	Models map[string]model `json:"models"`
	Images []image          `json:"images"`
}

func readManifest(pack *zip.Reader) (*manifest, error) {
	file, err := pack.Open(manifestName)
	if err != nil {
		return nil, errors.New("this zip is not a complete DeathUI pack")
	}
	defer file.Close()
	m := &manifest{}
	if err := json.NewDecoder(file).Decode(m); err != nil {
		return nil, fmt.Errorf("the pack's list of images cannot be read: %w", err)
	}
	return m, nil
}

// imagesFor returns the images of one model with their files in the pack.
func (m *manifest) imagesFor(name string, pack *zip.Reader) ([]image, []*zip.File, error) {
	var images []image
	var files []*zip.File
	for _, i := range m.Images {
		if !slices.Contains(i.Models, name) {
			continue
		}
		at := slices.IndexFunc(pack.File, func(f *zip.File) bool { return f.Name == i.File })
		if at < 0 || !i.ordered() || pack.File[at].UncompressedSize64 != uint64(i.fileSize()) {
			return nil, nil, fmt.Errorf("the %s image is missing in this zip or has the wrong size", i.Partition)
		}
		images, files = append(images, i), append(files, pack.File[at])
	}
	if len(images) == 0 {
		return nil, nil, fmt.Errorf("the pack has no images for the %s", name)
	}
	return images, files, nil
}
