# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
# Run in `nix develop`. Each parser has its own folder; common/ holds what
# they share.

TS ?= tree-sitter
# The CLI the grammar is generated with, and the ABI it targets.
TS_VERSION := 0.27.1
ABI := 15
PARSERS := standard snowflake
# Where `tree-sitter test` and `fuzz` compile the parsers: here, not ~/.cache.
export TREE_SITTER_LIBDIR := $(CURDIR)/build/lib
# A fixed seed, so that a failure can be replayed.
export TREE_SITTER_SEED ?= 1
LIZARD_DIRS := $(wildcard common bench else-view tests)

.PHONY: generate test fuzz scanner lint check

generate:
	@$(TS) --version | grep -qx 'tree-sitter $(TS_VERSION)' \
	  || { echo "tree-sitter $(TS_VERSION) needed, as nix develop gives"; exit 1; }
	@for p in $(PARSERS); do (cd $$p && $(TS) generate --abi=$(ABI)) || exit 1; done

test: generate
	@for p in $(PARSERS); do echo "== $$p"; (cd $$p && $(TS) test) || exit 1; done

fuzz: generate
	@for p in $(PARSERS); do echo "== fuzz $$p"; (cd $$p && $(TS) fuzz >/dev/null) || exit 1; done

# The scanner alone, with every warning an error.
scanner: generate
	@for p in $(PARSERS); do cc -std=c11 -Wall -Wextra -Werror -fsyntax-only -I $$p/src $$p/src/scanner.c || exit 1; done

lint:
	lizard -C 10 -w $(LIZARD_DIRS)

check: test fuzz scanner lint
