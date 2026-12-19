# Go reader demo

Six small Go files, each written to show one thing the Go rules read. Nothing
here is meant to run; `broken.go` has a syntax error on purpose.

```bash
pip install "ai-slop-detector[go]"     # syntax tree reader (Python 3.10+)
slop-detector --project examples/go_reader_demo
slop-detector --project examples/go_reader_demo --json
```

| File | What it shows |
|---|---|
| `store.go` | `struct{}` in a signature is not an empty body; an empty body on two lines is; `v, _ := f()` and `v, _ = f()` discard a call result; `_ = x` does not |
| `report.go` | `fmt.Fprintf(w, ...)` writes to the writer it was given; `fmt.Println` and `fmt.Fprintln(os.Stdout, ...)` print to standard output |
| `trace.go` | `fmt` imported under another name |
| `must.go` | a local function named `panic` is not the built-in; from the third built-in `panic` in a file on, the finding is critical |
| `broken.go` | a file the parser cannot read goes to the regex reader (`fallback_reason: syntax_error`); every check still runs |
| `alias.go` | a generic type alias (Go 1.24): tree-sitter-go 0.25.0 reads it from the syntax tree, 0.23.0 sends it to the regex reader |

With tree-sitter-go 0.25.0 the scan reports 10 findings (1 critical, 4 high,
5 medium) and the summary says `go: mixed; 1 of 6 files read without the
syntax tree (syntax_error 1); every check still runs`. Without the `[go]`
extra all six files are read by the regex reader and the summary says so.
