/*
 * The external scanner shared by every parser. Each folder's src/scanner.c
 * defines LANGUAGE, the grammar's name, and includes this file.
 *
 * - An `{% else %}` or `{% elif %}` tag, and all that follows up to the end
 *   tag of its block, is one extra token, `skipped_branch`, so that the SQL
 *   parser reads the first branch alone. Nested blocks are counted.
 * - A separator block of a loop, `{% if not loop.last %} , {% endif %}` or
 *   `{% if not loop.first %}`, is skipped whole, as the separator of a pass
 *   the parser does not read.
 * - `{% macro … %}`, `{% endmacro %}`, `{% set name %}` and `{% endset %}`
 *   are a boundary between statements, `jinja_block_tag`, where the grammar
 *   allows one; elsewhere they stay extras.
 *
 * SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
 */
#include "tree_sitter/parser.h"
#include <string.h>
#include <wctype.h>

#ifndef LANGUAGE
#error "LANGUAGE must name the grammar"
#endif
#define SCANNER_PASTE(a, b, c) a##b##c
#define SCANNER_EXPAND(a, b, c) SCANNER_PASTE(a, b, c)
/* tree_sitter_LANGUAGE_external_scanner_SUFFIX, LANGUAGE expanded. */
#define SCANNER(suffix) SCANNER_EXPAND(tree_sitter_, LANGUAGE, _external_scanner_##suffix)

enum { SKIPPED_BRANCH, BLOCK_TAG };

void *SCANNER(create)(void) { return NULL; }
void SCANNER(destroy)(void *payload) { (void)payload; }
unsigned SCANNER(serialize)(void *payload, char *buffer) {
  (void)payload; (void)buffer; return 0;
}
void SCANNER(deserialize)(void *payload, const char *buffer, unsigned length) {
  (void)payload; (void)buffer; (void)length;
}

static void advance(TSLexer *lexer) { lexer->advance(lexer, false); }

/* After `{%`: the trim mark and white space skipped, the tag's first word into WORD. */
static void read_word(TSLexer *lexer, char *word, size_t size) {
  if (lexer->lookahead == '-' || lexer->lookahead == '+') advance(lexer);
  while (iswspace(lexer->lookahead)) advance(lexer);
  size_t i = 0;
  while (i + 1 < size && (iswalpha(lexer->lookahead) || lexer->lookahead == '_')) {
    word[i++] = (char)lexer->lookahead;
    advance(lexer);
  }
  word[i] = '\0';
}

/*
 * The rest of a tag's text into REST, spaces squeezed and the trim mark
 * dropped, then on past `%}`.
 */
static void read_rest(TSLexer *lexer, char *rest, size_t size) {
  size_t j = 0;
  bool space = true;
  while (!lexer->eof(lexer)) {
    int32_t c = lexer->lookahead;
    advance(lexer);
    if (c == '%' && lexer->lookahead == '}') { advance(lexer); break; }
    bool blank = iswspace(c);
    if (j + 1 < size && !(blank && space)) rest[j++] = blank ? ' ' : (char)c;
    space = blank;
  }
  while (j > 0 && strchr(" -+", rest[j - 1])) j--;
  rest[j] = '\0';
}

/* After `{%`: the tag's first word into WORD, the rest into REST, then on past `%}`. */
static void read_tag(TSLexer *lexer, char *word, size_t size, char *rest, size_t rest_size) {
  read_word(lexer, word, size);
  read_rest(lexer, rest, rest_size);
}

static bool opens(const char *word) { return !strcmp(word, "if") || !strcmp(word, "for"); }
static bool closes(const char *word) { return !strcmp(word, "endif") || !strcmp(word, "endfor"); }

/* On past the end tag that closes the block now open, nested blocks counted. */
static void skip_block(TSLexer *lexer) {
  char word[16], rest[8];
  int depth = 0;
  while (!lexer->eof(lexer)) {
    if (lexer->lookahead != '{') { advance(lexer); continue; }
    advance(lexer);
    if (lexer->lookahead != '%') continue;
    advance(lexer);
    read_tag(lexer, word, sizeof word, rest, sizeof rest);
    if (opens(word)) depth++;
    else if (closes(word) && depth-- == 0) return;
  }
}

static bool separator(const char *word, const char *rest) {
  return !strcmp(word, "if") && (!strcmp(rest, "not loop.last") || !strcmp(rest, "not loop.first"));
}

static bool boundary(const char *word, const char *rest) {
  if (!strcmp(word, "macro") || !strcmp(word, "endmacro") || !strcmp(word, "endset")) return true;
  return !strcmp(word, "set") && !strchr(rest, '=');
}

/* The token that a tag of WORD and REST makes where VALID allows it, or -1. */
static int classify(const char *word, const char *rest, const bool *valid) {
  if (valid[BLOCK_TAG] && boundary(word, rest)) return BLOCK_TAG;
  if (!valid[SKIPPED_BRANCH]) return -1;
  if (!strcmp(word, "else") || !strcmp(word, "elif") || separator(word, rest)) return SKIPPED_BRANCH;
  return -1;
}

bool SCANNER(scan)(void *payload, TSLexer *lexer, const bool *valid_symbols) {
  (void)payload;
  if (!valid_symbols[SKIPPED_BRANCH] && !valid_symbols[BLOCK_TAG]) return false;
  while (iswspace(lexer->lookahead)) lexer->advance(lexer, true);
  char word[16], rest[64];
  if (lexer->lookahead != '{') return false;
  advance(lexer);
  if (lexer->lookahead != '%') return false;
  advance(lexer);
  read_tag(lexer, word, sizeof word, rest, sizeof rest);
  int symbol = classify(word, rest, valid_symbols);
  if (symbol < 0) return false;
  if (symbol == SKIPPED_BRANCH) skip_block(lexer);
  lexer->mark_end(lexer);
  lexer->result_symbol = symbol;
  return true;
}
