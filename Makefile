# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
# Run in `nix develop`. Each parser has its own folder; common/ holds what
# they share.

TS ?= tree-sitter
# The CLI the grammar is generated with, and the ABI it targets.
TS_VERSION := 0.27.1
ABI := 15
PARSERS := standard snowflake plain snowflake-plain
# The parsers that read Jinja, which the benchmark measures.
JINJA := standard snowflake
# Where `tree-sitter test` and `fuzz` compile the parsers: here, not ~/.cache.
export TREE_SITTER_LIBDIR := $(CURDIR)/build/lib
# A fixed seed, so that a failure can be replayed.
export TREE_SITTER_SEED ?= 1
LIZARD_DIRS := $(wildcard common bench else-view tests conform ci)
# Where the pinned inputs are fetched; the benchmark reads the corpus there
# unless DBT_PRAGMATIC_CORPUS names another folder.
CACHE ?= $(HOME)/.cache/tree-sitter-dbt-pragmatic
export DBT_PRAGMATIC_CORPUS ?= $(CACHE)/corpus

.PHONY: generate test fuzz scanner lint refs python-tests check dist fetch figures bench-public bench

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
	actionlint .github/workflows/*.yml

# The references refs.scm finds on test/fixtures/, as the fixtures hold them.
refs: generate
	@python3 -I tests/refs.py

# The Python unit tests: conform/, the else view it imports, bench/'s and ci/'s.
python-tests: generate
	python3 -I -m unittest discover -s conform
	python3 -I -m unittest discover -s else-view
	python3 -I -m unittest discover -s bench -p 'test_*.py'
	python3 -I -m unittest discover -s ci

check: test fuzz scanner lint refs python-tests

VERSION := $(shell python3 -I -c 'import json; print(json.load(open("tree-sitter.json"))["metadata"]["version"])')
# Per parser, its library and its sources, named in kebab case after its
# folder (dbt-pragmatic for standard/): src/ at the root of the tarball,
# symbolic links dereferenced.
dist: generate
	@mkdir -p dist/$(VERSION)
	@for p in $(PARSERS); do \
	  n=dbt-pragmatic; [ $$p = standard ] || n=$$n-$$p; \
	  cc -shared -fPIC -O2 -I $$p/src $$p/src/parser.c $$p/src/scanner.c -o dist/$(VERSION)/libtree-sitter-$$n.so || exit 1; \
	  tar -czhf dist/$(VERSION)/tree-sitter-$$n-src.tar.gz -C $$p \
	    src/parser.c src/scanner.c src/scanner.h src/tree_sitter src/grammar.json src/node-types.json || exit 1; \
	done

# The pinned inputs: the two sets' projects and the external grammar, each
# at its commit. Needs the network the first time.
fetch:
	bench/fetch $(CACHE)/corpus bench/corpus.tsv
	bench/fetch $(CACHE)/heldout bench/heldout.tsv
	bench/fetch $(CACHE)/grammars bench/grammars.tsv

# Whether the how-to's tables are those the grammar gives on the fetched
# inputs, and the README's charts those the tables draw, byte for byte.
figures: generate
	bench/support $(CACHE)/corpus $(CACHE)/heldout $(CACHE)/grammars/DerekStride__tree-sitter-sql \
	  --check docs/how-to/reproduce-figures.md
	@mkdir -p build/charts
	bench/charts docs/how-to/reproduce-figures.md build/charts
	cmp build/charts/support-tuned.svg docs/support-tuned.svg
	cmp build/charts/support-held-out.svg docs/support-held-out.svg

# The benchmark's public half, on $$DBT_PRAGMATIC_CORPUS: fails on a
# regression against bench/baseline/ that bench/accepted-losses.tsv does
# not list, or on a verdict of conform on the corpus that
# bench/conform-rules.tsv does not hold.
bench-public: generate
	@mkdir -p build
	@for p in $(JINJA); do \
	  bench/run $$p > build/rows-$$p.tsv && bench/compare $$p build/rows-$$p.tsv || exit 1; \
	done
	@bench/slots
	@bench/conform

# The whole benchmark: the public half, then each Jinja parser against
# spike 4 on $$DBT_PRAGMATIC_FIRST_LISTS, the user's local files.
bench: bench-public
	@for p in $(JINJA); do bench/first $$p 2>/dev/null || exit 1; done
