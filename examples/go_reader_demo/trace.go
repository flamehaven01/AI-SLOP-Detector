package slopdemo

import f "fmt"

// Trace prints through an aliased fmt import.
func Trace(n int) {
	f.Println("trace", n)
}
