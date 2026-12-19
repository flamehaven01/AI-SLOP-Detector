package slopdemo

import (
	"io"
	"strconv"
)

// Store writes records to a writer.
type Store struct {
	w    io.Writer
	seen map[string]int
}

// Close signals the worker and returns. Not empty: struct{} is in the signature.
func (s *Store) Close(done chan struct{}) error {
	close(done)
	return nil
}

// Flush is empty on one line.
func (s *Store) Flush() {}

// Reset is empty across two lines.
func (s *Store) Reset() {
}

// Put drops the Write error with :=.
func (s *Store) Put(b []byte) int {
	n, _ := s.w.Write(b)
	return n
}

// Count drops the Atoi error with =.
func (s *Store) Count(raw string) int {
	var v int
	v, _ = strconv.Atoi(raw)
	return v
}

// Mark keeps a value on purpose; nothing is called.
func (s *Store) Mark(key string) {
	cfg := s.seen[key]
	_ = cfg
	s.seen[key]++
}
