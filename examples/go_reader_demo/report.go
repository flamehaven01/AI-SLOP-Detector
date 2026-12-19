package slopdemo

import (
	"fmt"
	"io"
	"os"
)

// Render writes to the writer it was given: output, not a debug print.
func Render(w io.Writer, name string, n int) {
	fmt.Fprintf(w, "%s: %d\n", name, n)
}

// Debug prints to standard output.
func Debug(n int) {
	fmt.Println("debug", n)
	fmt.Fprintln(os.Stdout, "debug again", n)
}
