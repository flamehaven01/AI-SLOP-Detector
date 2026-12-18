package store

import (
	"fmt"
	"os"
)

// TODO: remove the legacy path
func WithSet(seen map[string]struct{}) int { return len(seen) }

func WithAny(v interface{}) error { return nil }

func Multi() {
}

func CommentOnly() {
	// intentionally left blank
}

func Asm(x int) int

func (s *Store) Close() {}

func Blanks(m map[string]int, x interface{}, ch chan int) {
	v, _ := load()
	w, _ = load()
	_ = save()
	_ = v
	k, _ := m["a"]
	t, _ := x.(string)
	r, _ := <-ch
	_, err := load()
	var _ Saver = (*Store)(nil)
	var _ = save()
	use(w, k, t, r, err)
}

func Prints(w *os.File) {
	fmt.Println("debug")
	fmt.Fprintf(os.Stdout, "out %d\n", 1)
	fmt.Fprintf(os.Stderr, "err\n")
	fmt.Fprintf(w, "to writer\n")
	fmt.Println("a"); panic("x"); panic("y")
}

func Shadowed() {
	fmt := newFormatter()
	fmt.Println("not the package")
}

func Panics() {
	panic("one")
	msg := "panic(not a call)"
	panic(msg)
}
