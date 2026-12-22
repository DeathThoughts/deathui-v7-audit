// A stand-in for fastboot, for the tests of the pack's flash scripts. FAKE_PHONE names a JSON file with the
// phone's variables, the partition that fails and the log of what was flashed.
package main

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"io"
	"os"
)

func main() {
	text, err := os.ReadFile(os.Getenv("FAKE_PHONE"))
	if err != nil {
		panic(err)
	}
	var phone struct {
		Variables map[string]string
		Fails     string
		Log       string
	}
	if err := json.Unmarshal(text, &phone); err != nil {
		panic(err)
	}
	switch {
	case len(os.Args) == 3 && os.Args[1] == "getvar":
		value, ok := phone.Variables[os.Args[2]]
		if !ok {
			fmt.Fprintf(os.Stderr, "getvar:%s FAILED (remote: 'Could not open partition')\n", os.Args[2])
			os.Exit(1)
		}
		fmt.Fprintf(os.Stderr, "%s: %s\nFinished. Total time: 0.001s\n", os.Args[2], value)
	case len(os.Args) == 4 && os.Args[1] == "flash":
		log, err := os.OpenFile(phone.Log, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
		if err != nil {
			panic(err)
		}
		image, err := os.Open(os.Args[3])
		if err != nil {
			fmt.Fprintf(os.Stderr, "fastboot: error: cannot load '%s'\n", os.Args[3])
			os.Exit(1)
		}
		sum := sha256.New()
		if _, err := io.Copy(sum, image); err != nil {
			panic(err)
		}
		fmt.Fprintf(log, "%s %x\n", os.Args[2], sum.Sum(nil))
		if os.Args[2] == phone.Fails {
			fmt.Fprintf(os.Stderr, "Writing '%s'  FAILED (remote: 'No such file or directory')\nfastboot: error: Command failed\n", os.Args[2])
			os.Exit(1)
		}
	default:
		fmt.Fprintf(os.Stderr, "unexpected: %q\n", os.Args[1:])
		os.Exit(9)
	}
}
