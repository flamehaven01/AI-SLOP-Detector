package slopdemo

import "errors"

// Check reports through a local function named panic; it never calls the built-in.
func Check(ok bool) error {
	var failed error
	panic := func(msg string) { failed = errors.New(msg) }
	if !ok {
		panic("check failed")
	}
	return failed
}

// MustParse panics three times; the third one is critical by order.
func MustParse(a, b, c bool) {
	if !a {
		panic("a")
	}
	if !b {
		panic("b")
	}
	if !c {
		panic("c")
	}
}
