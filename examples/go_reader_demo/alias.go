package slopdemo

// List is a generic slice type.
type List[T any] []T

// Items is a generic type alias (Go 1.24).
type Items[T any] = List[T]

// Size returns the length.
func Size(v List[int]) int {
	return len(v)
}
