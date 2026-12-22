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

type image struct {
	pin
	Partition string   `json:"partition"`
	File      string   `json:"file"`
	Models    []string `json:"models"`
}

type model struct {
	Firmware string `json:"firmware"`
	// The partitions that DeathUI takes from the stock firmware.
	Stock map[string]pin `json:"stock"`
}

// manifest is what the pack's builder writes for the installer.
type manifest struct {
	Name   string           `json:"name"`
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
		if at < 0 || pack.File[at].UncompressedSize64 != uint64(i.Size) {
			return nil, nil, fmt.Errorf("the %s image is missing in this zip or has the wrong size", i.Partition)
		}
		images, files = append(images, i), append(files, pack.File[at])
	}
	if len(images) == 0 {
		return nil, nil, fmt.Errorf("the pack has no images for the %s", name)
	}
	return images, files, nil
}
