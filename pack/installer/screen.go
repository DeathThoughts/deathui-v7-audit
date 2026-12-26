package main

import (
	"fmt"
	"io"
	"os"
)

// screen speaks the protocol of the recovery's installer pipe. What it prints goes to the recovery's log too.
type screen struct {
	out         io.Writer
	total, done int64
	shown       int64
}

func (s *screen) print(format string, values ...any) {
	line := fmt.Sprintf(format, values...)
	if line == "" {
		line = " " // the recoveries leave out an empty line
	}
	fmt.Fprintf(s.out, "ui_print %s\n", line)
	fmt.Fprintf(os.Stderr, "deathui: %s\n", line)
}

// Write counts the bytes of the work that is under way, for the progress bar.
func (s *screen) Write(data []byte) (int, error) {
	s.done += int64(len(data))
	if step := s.done * 200 / max(s.total, 1); step > s.shown {
		s.shown = step
		fmt.Fprintf(s.out, "set_progress %.3f\n", float64(step)/200)
	}
	return len(data), nil
}

func size(bytes int64) string {
	if bytes < 1e6 {
		return fmt.Sprintf("%d KB", (bytes+500)/1000)
	}
	if bytes < 1e9 {
		return fmt.Sprintf("%d MB", (bytes+5e5)/1e6)
	}
	return fmt.Sprintf("%.1f GB", float64(bytes)/1e9)
}
