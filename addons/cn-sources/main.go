// SPDX-License-Identifier: MIT

// Command cn-sources is the executable of the LocalAI CN Sources add-on.
//
// The add-on has a UI and no tools. LocalAI still requires every add-on to
// ship an executable, so this is the official idle runtime: it speaks the
// add-on protocol, declares nothing and refuses every operation. All work
// happens in the browser through sdk.core.fetch.
package main

import (
	"os"

	"github.com/mudler/LocalAI/pkg/addons/sdk/idle"
)

func main() {
	os.Exit(idle.Run(os.Args))
}
