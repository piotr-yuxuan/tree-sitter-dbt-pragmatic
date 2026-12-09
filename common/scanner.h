/*
 * The external scanner shared by every parser. Each folder's src/scanner.c
 * defines LANGUAGE, the grammar's name, and the family's switches, then
 * includes this file:
 * - JINJA: 0 in a plain build, where `{{`, `{%` and `{#` are SQL;
 * - NESTED_COMMENTS: block comments nest (standard), or not (Snowflake);
 * - SNOWFLAKE: a backslash escapes in a string, and `//` opens a comment.
 *
 * The scanner owns the lexical structure that regular expressions cannot
 * hold (decisions 7 to 12 of plan 019):
 * - a tag, `{% … %}`, read whole, Jinja's strings in it, then classified:
 *   `skipped_branch` for an `{% else %}` or `{% elif %}` branch up to its
 *   block's end tag, nested blocks counted, and for a loop's separator
 *   block; `jinja_block_tag` for `{% macro %}`, `{% endmacro %}`,
 *   `{% set x %}` and `{% endset %}` where a statement may end; `jinja_raw`
 *   for `{% raw %}` up to `{% endraw %}`; an opener, `{% set` and the like,
 *   for a head the whitelist parses; else an opaque `jinja_tag`;
 * - comments, `--`, block and Snowflake's `//`, whose `{{ }}` the grammar
 *   parses: the text up to a `{{`, then the text after its `}}`;
 * - `$tag$` strings, the same way, their tag at most TAG_MAX bytes;
 * - a string's text, so that `--` in a string opens no comment;
 * - before a `}}` where a call's `)` may stand, nothing: a half-typed
 *   `{{ f( }}` ends at its `}}`.
 * A comment ends before its trailing white space, so that no node ends on it.
 *
 * SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
 */
#include "tree_sitter/parser.h"
#include <ctype.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <wctype.h>

#ifndef LANGUAGE
#error "LANGUAGE must name the grammar"
#endif
#ifndef JINJA
#define JINJA 1
#endif
#ifndef NESTED_COMMENTS
#define NESTED_COMMENTS 1
#endif
#ifndef SNOWFLAKE
#define SNOWFLAKE 0
#endif
#define SCANNER_PASTE(a, b, c) a##b##c
#define SCANNER_EXPAND(a, b, c) SCANNER_PASTE(a, b, c)
/* tree_sitter_LANGUAGE_external_scanner_SUFFIX, LANGUAGE expanded. */
#define SCANNER(suffix) SCANNER_EXPAND(tree_sitter_, LANGUAGE, _external_scanner_##suffix)

/* In the order of the grammar's externals. */
enum TokenType {
  SKIPPED_BRANCH, BLOCK_TAG, JINJA_TAG, SET_OPEN, IF_OPEN, FOR_OPEN, DO_OPEN, RAW_BLOCK,
  COMMENT, COMMENT_HEAD, COMMENT_MIDDLE, COMMENT_TAIL,
  DOLLAR_STRING, DOLLAR_HEAD, DOLLAR_MIDDLE, DOLLAR_TAIL,
  STRING_TEXT, UNCLOSED,
};

/* A `$tag$` holds at most TAG_MAX bytes; comments nest DEPTH_MAX deep, then flat. */
enum { TAG_MAX = 32, DEPTH_MAX = 255, WORD_MAX = 16, REST_MAX = 1024 };

/* What a `{{ }}` interrupted: a line or block comment, or a dollar string. */
enum Mode { NONE, LINE, BLOCK, DOLLAR };

typedef struct {
  uint8_t mode;
  uint8_t count;     /* a block comment's depth, or the length of a dollar string's tag */
  char tag[TAG_MAX]; /* a dollar string's tag */
} Scanner;

/* A tag read whole: its first word, and its text after the word, squeezed. */
typedef struct {
  char word[WORD_MAX];
  char rest[REST_MAX];
  size_t length;
  bool overflow; /* the text did not fit in rest */
  bool closed;   /* `%}` was reached */
} Tag;

void *SCANNER(create)(void) { return calloc(1, sizeof(Scanner)); }

void SCANNER(destroy)(void *payload) { free(payload); }

/*
 * Nothing when no comment or dollar string is open: tree-sitter compares
 * versions by this state, and one always written keeps error recovery from
 * merging versions it otherwise would.
 */
unsigned SCANNER(serialize)(void *payload, char *buffer) {
  Scanner *scanner = payload;
  if (scanner->mode == NONE) return 0;
  buffer[0] = (char)scanner->mode;
  buffer[1] = (char)scanner->count;
  unsigned length = scanner->mode == DOLLAR ? scanner->count : 0;
  memcpy(buffer + 2, scanner->tag, length);
  return 2 + length;
}

void SCANNER(deserialize)(void *payload, const char *buffer, unsigned length) {
  Scanner *scanner = payload;
  memset(scanner, 0, sizeof(Scanner));
  if (length < 2) return;
  scanner->mode = (uint8_t)buffer[0];
  scanner->count = (uint8_t)buffer[1];
  memcpy(scanner->tag, buffer + 2, length - 2 < TAG_MAX ? length - 2 : TAG_MAX);
}

static void advance(TSLexer *lexer) { lexer->advance(lexer, false); }

static bool finish(TSLexer *lexer, enum TokenType token) {
  lexer->result_symbol = token;
  return true;
}

/* A character of a tag's text into TAG->rest, white space squeezed to one space. */
static void keep(Tag *tag, int32_t c) {
  bool blank = iswspace(c);
  if (blank && (tag->length == 0 || tag->rest[tag->length - 1] == ' ')) return;
  if (tag->length + 1 >= REST_MAX) {
    tag->overflow = true;
    return;
  }
  tag->rest[tag->length++] = blank ? ' ' : (char)c;
}

/* On past a Jinja string that QUOTE opens, kept in TAG; a backslash escapes. */
static void read_string(TSLexer *lexer, Tag *tag, int32_t quote) {
  keep(tag, quote);
  advance(lexer);
  while (!lexer->eof(lexer) && lexer->lookahead != quote) {
    if (lexer->lookahead == '\\') {
      keep(tag, '\\');
      advance(lexer);
    }
    keep(tag, lexer->lookahead);
    advance(lexer);
  }
  if (!lexer->eof(lexer)) {
    keep(tag, quote);
    advance(lexer);
  }
}

/* After `{%`: the trim mark and white space skipped, the first word into TAG->word. */
static void read_word(TSLexer *lexer, Tag *tag) {
  if (lexer->lookahead == '-' || lexer->lookahead == '+') advance(lexer);
  while (iswspace(lexer->lookahead)) advance(lexer);
  size_t i = 0;
  while (i + 1 < WORD_MAX && (iswalpha(lexer->lookahead) || lexer->lookahead == '_')) {
    tag->word[i++] = (char)lexer->lookahead;
    advance(lexer);
  }
  tag->word[i] = '\0';
}

/* After the first word: the text up to `%}` into TAG->rest, its trim mark dropped, then past `%}`. */
static void read_rest(TSLexer *lexer, Tag *tag) {
  while (!lexer->eof(lexer)) {
    int32_t c = lexer->lookahead;
    if (c == '\'' || c == '"') {
      read_string(lexer, tag, c);
      continue;
    }
    advance(lexer);
    if (c == '%' && lexer->lookahead == '}') {
      advance(lexer);
      tag->closed = true;
      break;
    }
    keep(tag, c);
  }
  while (tag->length > 0 && strchr(" -+", tag->rest[tag->length - 1])) tag->length--;
  tag->rest[tag->length] = '\0';
}

/* After `{%`: the tag read whole into TAG. */
static void read_tag(TSLexer *lexer, Tag *tag) {
  memset(tag, 0, sizeof *tag);
  read_word(lexer, tag);
  read_rest(lexer, tag);
}

static bool opens(const char *word) { return !strcmp(word, "if") || !strcmp(word, "for"); }
static bool closes(const char *word) { return !strcmp(word, "endif") || !strcmp(word, "endfor"); }

/*
 * On past the end tag of the block now open, nested blocks counted, if END
 * is NULL; else past the next tag whose first word is END.
 */
static void skip_to(TSLexer *lexer, const char *end) {
  Tag tag;
  int depth = 0;
  while (!lexer->eof(lexer)) {
    if (lexer->lookahead != '{') {
      advance(lexer);
      continue;
    }
    advance(lexer);
    if (lexer->lookahead != '%') continue;
    advance(lexer);
    read_tag(lexer, &tag);
    if (end) {
      if (!strcmp(tag.word, end)) return;
    } else if (opens(tag.word)) {
      depth++;
    } else if (closes(tag.word) && depth-- == 0) {
      return;
    }
  }
}

static bool separator(const Tag *tag) {
  return !strcmp(tag->word, "if")
    && (!strcmp(tag->rest, "not loop.last") || !strcmp(tag->rest, "not loop.first"));
}

static bool branch(const Tag *tag) {
  return !strcmp(tag->word, "else") || !strcmp(tag->word, "elif") || separator(tag);
}

static bool boundary(const Tag *tag) {
  const char *word = tag->word;
  if (!strcmp(word, "macro") || !strcmp(word, "endmacro") || !strcmp(word, "endset")) return true;
  return !strcmp(word, "set") && !strchr(tag->rest, '=');
}

/* Past a name, `a`, or two, `a, b`, at TEXT and the space after; NULL if there is none. */
static const char *skip_names(const char *text) {
  for (int names = 0; names < 2; names++) {
    if (!(isalpha((unsigned char)*text) || *text == '_')) return NULL;
    while (isalnum((unsigned char)*text) || *text == '_') text++;
    while (*text == ' ') text++;
    if (*text != ',') return text;
    text++;
    while (*text == ' ') text++;
  }
  return NULL;
}

/* Past a Jinja string whose quote TEXT is at; at the text's end if unclosed. */
static const char *past_string(const char *text) {
  char quote = *text++;
  while (*text && *text != quote) text += (*text == '\\' && text[1]) ? 2 : 1;
  return *text ? text + 1 : text;
}

/* Whether VALUE starts with a dbt value and holds no `{` outside a string. */
static bool simple_value(const char *value) {
  if (!(isalnum((unsigned char)*value) || (*value && strchr("_'\"[(", *value)))) return false;
  while (*value) {
    if (*value == '\'' || *value == '"') value = past_string(value);
    else if (*value++ == '{') return false;
  }
  return true;
}

/* The value of a whitelisted head (decision 11), or NULL: `set a[, b] = V`, `for a[, b] in V`. */
static const char *head_value(const Tag *tag) {
  const char *text = tag->rest;
  if (!strcmp(tag->word, "if") || !strcmp(tag->word, "do")) return text;
  const char *after = skip_names(text);
  if (!after) return NULL;
  if (!strcmp(tag->word, "set") && *after == '=') return after[1] == ' ' ? after + 2 : after + 1;
  if (!strcmp(tag->word, "for") && !strncmp(after, "in ", 3)) return after + 3;
  return NULL;
}

/* The opener of the head TAG holds, where VALID allows it, or -1. */
static int opener(const Tag *tag, const bool *valid) {
  static const struct {
    const char *word;
    enum TokenType token;
  } OPENERS[] = {{"set", SET_OPEN}, {"if", IF_OPEN}, {"for", FOR_OPEN}, {"do", DO_OPEN}};
  if (tag->overflow || !tag->closed) return -1;
  for (size_t i = 0; i < sizeof OPENERS / sizeof OPENERS[0]; i++) {
    if (strcmp(tag->word, OPENERS[i].word) || !valid[OPENERS[i].token]) continue;
    const char *value = head_value(tag);
    return value && simple_value(value) ? (int)OPENERS[i].token : -1;
  }
  return -1;
}

/* The token of a tag that opens no head. */
static enum TokenType settled(const Tag *tag, const bool *valid) {
  if (valid[BLOCK_TAG] && boundary(tag)) return BLOCK_TAG;
  if (valid[SKIPPED_BRANCH] && branch(tag)) return SKIPPED_BRANCH;
  if (valid[RAW_BLOCK] && !strcmp(tag->word, "raw")) return RAW_BLOCK;
  return JINJA_TAG;
}

/*
 * At the `%` of `{%`: the tag read whole and classified, a branch, a
 * boundary or raw before a head. The end is marked after the first word,
 * where an opener ends, then again where the token ends otherwise. In error
 * recovery, a tag is opaque.
 */
static bool scan_tag(TSLexer *lexer, const bool *valid, bool recovering) {
  Tag tag;
  advance(lexer);
  memset(&tag, 0, sizeof tag);
  read_word(lexer, &tag);
  lexer->mark_end(lexer);
  read_rest(lexer, &tag);
  enum TokenType token = recovering ? JINJA_TAG : settled(&tag, valid);
  int head = !recovering && token == JINJA_TAG ? opener(&tag, valid) : -1;
  if (head >= 0) return finish(lexer, (enum TokenType)head);
  if (token == SKIPPED_BRANCH) skip_to(lexer, NULL);
  if (token == RAW_BLOCK) skip_to(lexer, "endraw");
  lexer->mark_end(lexer);
  return valid[token] && finish(lexer, token);
}

/*
 * At `{` in a text: its end marked before it, the `{` consumed; whether a
 * `{{` opens there. Not in a plain build.
 */
static bool expression_opens(TSLexer *lexer) {
  lexer->mark_end(lexer);
  advance(lexer);
  return lexer->lookahead == '{';
}

/* A line comment's text up to `{{` (MIDDLE) or its line's end (LAST), before trailing white space. */
static bool scan_line(Scanner *scanner, TSLexer *lexer, enum TokenType middle, enum TokenType last) {
  lexer->mark_end(lexer);
  while (!lexer->eof(lexer) && lexer->lookahead != '\n' && lexer->lookahead != '\r') {
    int32_t c = lexer->lookahead;
    if (JINJA && c == '{' && expression_opens(lexer)) {
      scanner->mode = LINE;
      return finish(lexer, middle);
    }
    if (c != '{' || !JINJA) advance(lexer);
    if (!iswspace(c)) lexer->mark_end(lexer);
  }
  scanner->mode = NONE;
  return finish(lexer, last);
}

/* One step of a block comment, its depth counted where comments nest; whether it ended. */
static bool block_step(Scanner *scanner, TSLexer *lexer) {
  int32_t c = lexer->lookahead;
  advance(lexer);
  if (c == '*' && lexer->lookahead == '/') {
    advance(lexer);
    return --scanner->count == 0;
  }
  if (NESTED_COMMENTS && c == '/' && lexer->lookahead == '*' && scanner->count < DEPTH_MAX) {
    advance(lexer);
    scanner->count++;
  }
  return false;
}

/* A block comment's text up to `{{` (MIDDLE) or past its last star-slash (LAST), or to the file's end. */
static bool scan_block(Scanner *scanner, TSLexer *lexer, enum TokenType middle, enum TokenType last) {
  if (scanner->count == 0) scanner->count = 1;
  while (!lexer->eof(lexer)) {
    if (JINJA && lexer->lookahead == '{') {
      if (expression_opens(lexer)) {
        scanner->mode = BLOCK;
        return finish(lexer, middle);
      }
      continue;
    }
    if (block_step(scanner, lexer)) break;
  }
  lexer->mark_end(lexer);
  scanner->mode = NONE;
  scanner->count = 0;
  return finish(lexer, last);
}

/* At `-` or `/`: a comment, or nothing. In error recovery, a whole comment. */
static bool scan_comment(Scanner *scanner, TSLexer *lexer, bool recovering) {
  int32_t first = lexer->lookahead;
  advance(lexer);
  enum TokenType head = recovering ? COMMENT : COMMENT_HEAD;
  bool dashes = first == '-' && lexer->lookahead == '-';
  if (dashes || (SNOWFLAKE && first == '/' && lexer->lookahead == '/')) {
    advance(lexer);
    return scan_line(scanner, lexer, head, COMMENT);
  }
  if (first != '/' || lexer->lookahead != '*') return false;
  advance(lexer);
  scanner->count = 1;
  return scan_block(scanner, lexer, head, COMMENT);
}

/* At `$` in a dollar string: whether its tag, of LENGTH bytes, closes here, all of it consumed. */
static bool tag_closes(TSLexer *lexer, const char *tag, size_t length) {
  advance(lexer);
  for (size_t i = 0; i < length; i++) {
    if (lexer->lookahead != tag[i]) return false;
    advance(lexer);
  }
  if (lexer->lookahead != '$') return false;
  advance(lexer);
  return true;
}

/* A dollar string's text up to `{{` (MIDDLE) or past its closing tag (LAST); nothing if unclosed. */
static bool scan_dollar_text(Scanner *scanner, TSLexer *lexer, enum TokenType middle, enum TokenType last) {
  while (!lexer->eof(lexer)) {
    if (JINJA && lexer->lookahead == '{') {
      if (expression_opens(lexer)) {
        scanner->mode = DOLLAR;
        return finish(lexer, middle);
      }
    } else if (lexer->lookahead != '$') {
      advance(lexer);
    } else if (tag_closes(lexer, scanner->tag, scanner->count)) {
      lexer->mark_end(lexer);
      scanner->mode = NONE;
      return finish(lexer, last);
    }
  }
  return false;
}

/* At `$`: a dollar string, `$$…$$` or `$tag$…$tag$`, or nothing: `$1`, `$name`, `${{ i }}`. */
static bool scan_dollar(Scanner *scanner, TSLexer *lexer, bool recovering) {
  advance(lexer);
  size_t length = 0;
  if (iswalpha(lexer->lookahead) || lexer->lookahead == '_') {
    while ((iswalnum(lexer->lookahead) || lexer->lookahead == '_') && length < TAG_MAX) {
      scanner->tag[length++] = (char)lexer->lookahead;
      advance(lexer);
    }
  }
  if (lexer->lookahead != '$') return false;
  advance(lexer);
  scanner->count = (uint8_t)length;
  return scan_dollar_text(scanner, lexer, recovering ? DOLLAR_STRING : DOLLAR_HEAD, DOLLAR_STRING);
}

/* How a string's text ended: as text, with none read, or at `{%`, its `{` consumed; or goes on. */
enum TextEnd { TEXT, NO_TEXT, AT_TAG, GOING };

/* At a `'` or `{` C of a string: its end marked before it, then past it; how the text goes on. */
static enum TextEnd string_stop(TSLexer *lexer, int32_t c, bool any) {
  lexer->mark_end(lexer);
  advance(lexer);
  int32_t next = lexer->lookahead;
  bool stops = c == '\'' ? next != '\'' : (next == '{' || next == '#' || next == '%');
  if (!stops) {
    if (c == '\'') advance(lexer); /* the second quote of `''` */
    return GOING;
  }
  if (any) return TEXT;
  return c == '{' && next == '%' ? AT_TAG : NO_TEXT;
}

/* A string's text, up to its quote, `{{`, `{%` or `{#`; `''` and, in Snowflake, `\` escape. */
static enum TextEnd scan_string_text(TSLexer *lexer) {
  bool any = false;
  while (!lexer->eof(lexer)) {
    int32_t c = lexer->lookahead;
    if (c == '\'' || (JINJA && c == '{')) {
      enum TextEnd end = string_stop(lexer, c, any);
      if (end != GOING) return end;
    } else {
      if (SNOWFLAKE && c == '\\') advance(lexer);
      if (!lexer->eof(lexer)) advance(lexer);
    }
    any = true;
  }
  lexer->mark_end(lexer);
  return any ? TEXT : NO_TEXT;
}

/* A token that only continues one begun: a comment's or a dollar string's text after a `}}`. */
static bool scan_continuation(Scanner *scanner, TSLexer *lexer, const bool *valid) {
  if (valid[COMMENT_MIDDLE] && scanner->mode == BLOCK) {
    return scan_block(scanner, lexer, COMMENT_MIDDLE, COMMENT_TAIL);
  }
  if (valid[COMMENT_MIDDLE]) return scan_line(scanner, lexer, COMMENT_MIDDLE, COMMENT_TAIL);
  return scan_dollar_text(scanner, lexer, DOLLAR_MIDDLE, DOLLAR_TAIL);
}

/* Inside a string: its text, or a tag in it, or nothing for the grammar to read. */
static bool scan_in_string(TSLexer *lexer, const bool *valid) {
  enum TextEnd end = scan_string_text(lexer);
  if (end == TEXT) return finish(lexer, STRING_TEXT);
  return end == AT_TAG && scan_tag(lexer, valid, false);
}

/* Before `}}`, `-}}` or `+}}`, where a call's `)` may stand: nothing, ending the call; at `--`, a comment. */
static bool scan_unclosed(Scanner *scanner, TSLexer *lexer, const bool *valid) {
  lexer->mark_end(lexer);
  int32_t sign = lexer->lookahead;
  if (sign == '-' || sign == '+') advance(lexer);
  if (sign == '-' && lexer->lookahead == '-' && valid[COMMENT]) {
    advance(lexer); /* `--` opens a comment, not a trim mark */
    return scan_line(scanner, lexer, COMMENT_HEAD, COMMENT);
  }
  if (lexer->lookahead != '}') return false;
  advance(lexer);
  return lexer->lookahead == '}' && finish(lexer, UNCLOSED);
}

/* In error recovery, every token is valid. */
static bool in_recovery(const bool *valid) {
  return valid[SKIPPED_BRANCH] && valid[COMMENT_TAIL] && valid[STRING_TEXT];
}

/* In a comment's or dollar string's continuation, or a string: its token; -1 elsewhere. */
static int scan_context(Scanner *scanner, TSLexer *lexer, const bool *valid) {
  if (valid[COMMENT_MIDDLE] || valid[DOLLAR_MIDDLE]) return scan_continuation(scanner, lexer, valid);
  if (valid[STRING_TEXT]) return scan_in_string(lexer, valid);
  return -1;
}

/* After white space: a tag, a comment or a dollar string that the next characters open. */
static bool scan_opening(Scanner *scanner, TSLexer *lexer, const bool *valid, bool recovering) {
  int32_t c = lexer->lookahead;
  if (JINJA && c == '{') {
    advance(lexer);
    return lexer->lookahead == '%' && scan_tag(lexer, valid, recovering);
  }
  if ((c == '-' || c == '/') && valid[COMMENT]) return scan_comment(scanner, lexer, recovering);
  return c == '$' && valid[DOLLAR_STRING] && scan_dollar(scanner, lexer, recovering);
}

bool SCANNER(scan)(void *payload, TSLexer *lexer, const bool *valid) {
  Scanner *scanner = payload;
  /* In error recovery: only what the first characters settle. */
  bool recovering = in_recovery(valid);
  if (!recovering) {
    int context = scan_context(scanner, lexer, valid);
    if (context >= 0) return context;
  }
  while (iswspace(lexer->lookahead)) lexer->advance(lexer, true);
  int32_t c = lexer->lookahead;
  if (!recovering && valid[UNCLOSED] && c && strchr("}-+", (char)c)) {
    return scan_unclosed(scanner, lexer, valid);
  }
  bool found = scan_opening(scanner, lexer, valid, recovering);
  /* A whole token in error recovery leaves nothing open. */
  if (recovering) scanner->mode = NONE;
  return found;
}
