// SPDX-License-Identifier: MIT

// Command cn-model-search is the executable of two LocalAI model-search
// add-ons: hf-mirror-search and modelscope-search. The mode comes from the
// executable name, so one binary can be packed into two unsigned add-on zips.
package main

import (
	"os"
	"path/filepath"
	"strings"

	"github.com/mudler/LocalAI/pkg/addons/contract"
	"github.com/mudler/LocalAI/pkg/addons/sdk/protocol"
)

func main() {
	mode := ModeHFMirror
	if strings.Contains(strings.ToLower(filepath.Base(os.Args[0])), "modelscope") {
		mode = ModeModelScope
	}
	os.Exit(protocol.Run(os.Args, func(protocol.Startup) contract.Runtime {
		return New(mode)
	}))
}
