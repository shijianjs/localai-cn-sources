module github.com/shijianjs/localai-cn-sources/addons/cn-model-search

go 1.26.0

require github.com/mudler/LocalAI v0.0.0

require (
	github.com/libp2p/go-buffer-pool v0.1.0 // indirect
	github.com/libp2p/go-yamux/v5 v5.1.0 // indirect
	github.com/mudler/xlog v0.0.6 // indirect
	golang.org/x/net v0.60.0 // indirect
	golang.org/x/sys v0.48.0 // indirect
	golang.org/x/term v0.46.0 // indirect
	golang.org/x/text v0.42.0 // indirect
)

// The build script injects a replace to the checked-out LocalAI source, like
// the upstream examples/addon-hello does. A released LocalAI version cannot be
// required directly: its v5.x tags do not use the /v5 module path.
