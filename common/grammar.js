/**
 * @file The grammar of dbt's SQL and Jinja, shared by every parser.
 * @license EUPL-1.2 OR GPL-3.0-or-later
 *
 * SQL woven with Jinja: tags, `{% … %}`, and comments, `{# … #}`, are
 * extras, and the external scanner skips every `{% else %}` or `{% elif %}`
 * branch, so that the SQL parser reads the first branch of each block. The
 * inside of `{{ … }}` is dbt's vocabulary as structure (`ref`, `source`,
 * `config`, `var`, `env_var`, `this`, `is_incremental`, and any macro called
 * with literal arguments); the rest of Jinja is accepted unparsed, as an
 * opaque `jinja_rest`, never an error.
 *
 * Each parser's folder calls this function with its options:
 * - family: 'standard' or 'snowflake', which differ in lexical clashes
 *   only (backslash escapes, `//` comments);
 * - jinja: false for the plain builds, where `{{`, `{%` and `{#` are SQL;
 * - heads: the heads of `{% set %}`, `{% if %}`, `{% for %}` and `{% do %}`
 *   parsed where the scanner's whitelist reads them; still extras.
 *
 * The external scanner, common/scanner.h, owns what regular expressions
 * cannot hold: tags read whole and classified, `{% raw %}`, comments and
 * `$tag$` strings with the `{{ }}` they hold, a string's text.
 */

/** The grammar of the parser that OPTIONS describe. */
module.exports = function dbtPragmatic({ family, jinja, heads }) {
  const valid = ['standard', 'snowflake'].includes(family) && typeof jinja === 'boolean'
    && typeof heads === 'boolean';
  if (!valid) {
    throw new Error(`dbt_pragmatic: bad options ${JSON.stringify({ family, jinja, heads })}`);
  }
  const SNOWFLAKE = family === 'snowflake';
  const HEADS = jinja && heads;
  /** RULES on a switch; spread into a choice. */
  const IF = (on, ...rules) => (on ? rules : []);
  /**
   * The rules of Jinja that RULES returns, none in a plain build, where
   * they do not exist; spread into a choice.
   */
  const J = (rules) => (jinja ? rules() : []);

  const ci = (word) =>
    word.replace(/[a-z]/g, (c) => `[${c}${c.toUpperCase()}]`).replace(/ /g, '\\s+');
  const kw = (word) => alias(new RegExp(ci(word)), word);
  const commaSep1 = (rule) => seq(rule, repeat(seq(',', rule)));

  // SQL's order, PostgreSQL's: any other operator binds between comparison and sum.
  const SQL = {
    or: 1, and: 2, not: 3, is: 4, compare: 5, other: 6,
    add: 7, mul: 8, exp: 9, unary: 10, postfix: 11, call: 12,
  };

  // Jinja's order inside `{{ }}`, below the postfix forms of dbt's values
  // (an attribute, a call, a subscript: 2).
  const JINJA = {
    conditional: -9, or: -8, and: -7, not: -6, compare: -5,
    add: -4, concat: -3, mul: -2, pow: -1, filter: 0, unary: 1,
  };

  // The keywords of the loose items, after a command's keyword or `union`.
  const LOOSE_KEYWORDS = [
    'all', 'and', 'any', 'as', 'asc', 'between', 'case', 'conflict', 'current',
    'default', 'desc', 'distinct', 'do', 'else', 'end', 'escape', 'exclude',
    'exists', 'false', 'filter', 'following', 'for', 'if', 'ilike', 'in',
    'interval', 'into', 'is', 'lateral', 'like', 'matched', 'not', 'nothing',
    'null', 'nulls', 'on', 'or', 'over', 'pivot', 'preceding', 'range',
    'recursive', 'rename', 'replace', 'row', 'rows', 'sample', 'set', 'similar',
    'table', 'tablesample', 'temporary', 'then', 'to', 'transient', 'true',
    'unbounded', 'unpivot', 'using', 'view', 'when', 'within group',
    'with time zone', 'without time zone', 'is distinct from', 'is not distinct from',
    'natural', 'asof', 'left', 'right', 'full', 'outer', 'inner', 'cross', 'anti', 'semi', 'positional',
    // The keywords a fragment's item begins with, so that loose text may
    // still hold them where the fragment ends early.
    'cast', 'try_cast', 'extract',
  ];

  const CLAUSE_WORDS = [
    'with', 'select', 'from', 'join', 'where', 'group by', 'having', 'qualify', 'window',
    'order by', 'partition by', 'limit', 'offset', 'union', 'intersect', 'except', 'minus', 'values',
  ];

  const COMMANDS = [
    'insert', 'merge', 'update', 'delete', 'create', 'alter', 'drop', 'truncate',
    'grant', 'revoke', 'begin', 'commit', 'rollback', 'copy', 'set',
  ];

  const JOIN = () => seq(
    optional(choice(kw('natural'), kw('asof'))),
    optional(choice(
      seq(choice(kw('left'), kw('right'), kw('full')), optional(choice(kw('outer'), kw('anti'), kw('semi')))),
      kw('inner'), kw('cross'), kw('anti'), kw('semi'), kw('positional'),
    )),
    kw('join'),
  );

  const AS_PAREN = new RegExp(
    `${ci('as')}(\\s+(${ci('not')}\\s+)?${ci('materialized')})?\\s*\\(`,
  );

  const OPERATORS = ['=', '==', '<>', '!=', '<', '>', '<=', '>=', '<=>', '+', '-', '*', '/', '%', '//', '^', '~', '::', ':', '=>', ':='];

  // Jinja's strings, inside which `}}` closes nothing.
  const JSTRING = String.raw`'([^'\\]|\\[\s\S])*'|"([^"\\]|\\[\s\S])*"`;
  // A run of SOLID atoms, and of white space between them: it starts and ends
  // on a SOLID one, never on white space, which stays an extra (decision 17
  // of plan 019: a token that may start on white space takes the space before
  // the next token into that token).
  const solid = (atom) => String.raw`(${atom})(\s*(${atom}))*`;
  // The opaque rest of an expression: anything up to `}}`.
  const REST = new RegExp(solid(String.raw`[^\s}'"]|\}[^\s}]|\}\s+[^\s}]|${JSTRING}`));
  // The opaque rest of an argument: up to a comma or a closing bracket of the
  // list, brackets nested four deep at most.
  const ATOM = String.raw`[^,()\[\]{}'"]|${JSTRING}`;
  const group = (inner) => String.raw`\((${inner})*\)|\[(${inner})*\]|\{(${inner})*\}`;
  const GROUP1 = group(String.raw`${ATOM}|,`);
  const GROUP2 = group(String.raw`${ATOM}|,|${GROUP1}`);
  const GROUP3 = group(String.raw`${ATOM}|,|${GROUP2}`);
  const GROUP4 = group(String.raw`${ATOM}|,|${GROUP3}`);
  const ARGUMENT_REST = new RegExp(solid(String.raw`[^\s,()\[\]{}'"]|${JSTRING}|${GROUP4}`));
  const EXPR_OPEN = /\{\{[-+]?/;
  const TAG_CLOSE = alias(/[-+]?%\}/, '%}');
  // The opaque rest of a tag: anything up to `%}`.
  const TAG_REST = new RegExp(solid(String.raw`[^\s%'"]|%[^\s}]|%\s+[^\s}]|${JSTRING}`));
  const EXPR_CLOSE = alias(/[-+]?\}\}/, '}}');
  // Jinja's own constants, in either case: plain strings, since tree-sitter
  // takes a regexp valid only inside Jinja for no keyword at all.
  const jkw = (word) => alias(choice(word, word[0].toUpperCase() + word.slice(1)), word);

  /**
   * A list of ITEM apart by commas. A comma may lead or trail the list, and two
   * may follow each other, since a tag that held them is out of sight:
   * `{{ c }}{% if not loop.last %},{% endif %}`.
   */
  const list = (name, item) => ({
    [`_${name}`]: $ => seq(
      optional($[`_${name}_sep`]), item($), repeat(seq($[`_${name}_sep`], item($))), optional($[`_${name}_sep`]),
    ),
    [`_${name}_sep`]: _ => repeat1(','),
  });

  const clause = (lead, structure) => prec.right(seq(lead, structure));

  /**
   * dbt's WORD called, `ref(…)`, or a package's or `builtins`' that
   * resolves to it, `NAME.ref(…)`. The qualified form outranks an
   * attribute's call by dynamic precedence: a static one would shift the
   * `.` after every name, and `{{ name.attr }}` would be lost.
   */
  const qualified = ($, word) => choice(
    seq(word, $.jinja_arguments),
    prec.dynamic(1, seq(field('object', $.identifier), '.', word, $.jinja_arguments)),
  );

  return grammar({
    name: `dbt_pragmatic${SNOWFLAKE ? '_snowflake' : ''}${jinja ? '' : '_plain'}`,

    word: $ => $.identifier,

    // In the order of common/scanner.h's TokenType.
    externals: $ => [
      $.skipped_branch, $.jinja_block_tag, $.jinja_tag,
      $._set_open, $._if_open, $._for_open, $._do_open, $.jinja_raw,
      $.comment, $._comment_head, $._comment_middle, $._comment_tail,
      $._dollar_string, $._dollar_head, $._dollar_middle, $._dollar_tail,
      $._string_text, $._unclosed,
    ],

    extras: $ => [
      /\s/, $.comment,
      ...J(() => [$.templated_comment, $.jinja_tag, ...IF(HEADS, $.jinja_set_tag, $.jinja_if_tag, $.jinja_for_tag, $.jinja_do_tag),
        $.jinja_comment, $.skipped_branch]),
    ],

    // Declared by hand, each for a reason (decision 18 of plan 019).
    conflicts: $ => [
      // Units follow each other with no separator: `select 1 {{ m() }} select 2`.
      [$._unit],
      // `left join` and `left(…)`: a join's keyword or a loose term.
      [$.join_clause, $._token_term],
      // `{{ m() }}` standing for a clause, or a term of loose text.
      ...J(() => [[$._jinja_unit, $._token_term]]),
      // `x from y` inside a call: `trim(both from x)`, `extract`-like.
      [$._argument],
      [$.set_operation, $._token_term],
      // Lists whose commas a hidden tag may hold: leading, trailing, doubled.
      ...J(() => [[$._cte_list], [$._select_list], [$._relation_list], [$._expression_list], [$._order_list]]),
      // A `{{ }}` in a with list: an item alone, or before a CTE, which the
      // token after the `{{ }}`s decides.
      ...J(() => [[$._cte_list, $._cte_item]]),
      // `pkg.ref(…)`: dbt's ref, or a call of an attribute; the qualified
      // form's dynamic precedence decides.
      ...J(() => [[$._dbt_value, $.dbt_ref, $.dbt_source]]),
      // A command's keyword, or a loose word: `set` after Snowflake's scripting.
      [$.command, $._token_term],
      // `case x {{ cases }} end`: the case's value, or a `{{ }}` among its whens.
      ...J(() => [[$._operand, $.case_expression]]),
      [$._flat_group, $._token_term],
      // A block's body read as a select list's fragment or as loose text:
      // the same tokens begin both, and the parser keeps both readings until
      // one fails (plan 019, the else view of macros).
      ...J(() => [
        [$._fragment], [$._bare, $._fragment],
        // An item's value, or a term of loose text.
        [$._fragment_value, $._token_term], [$._fragment_value, $._operand, $._token_term],
        [$._operand, $._token_term], [$._plain_primary, $._token_term],
        [$._simple_name, $._token_term], [$._name_part, $._token_term],
        [$._cast_call, $._token_term], [$.extract_expression, $._token_term],
        [$.case_expression, $._token_term], [$.exists_expression, $._token_term],
        [$.interval_expression, $._token_term], [$.named_argument, $._token_term],
        [$.struct_entry, $._token_term],
        // A value, or the expression it begins.
        [$._fragment_value, $._expression], [$._fragment_value, $._operand],
        // A bracket: a call's or a list's, a group of loose text, a subquery.
        [$._bare, $._expression_list], [$._unit, $.subquery],
        [$.list_literal, $.group], [$.struct_literal, $.group],
        // A `{{ }}` after an item: a unit, a value, or a loose term.
        [$._jinja_unit, $._operand, $._token_term], [$._jinja_unit, $._name_part, $._token_term],
        [$._jinja_unit, $.struct_literal, $._token_term],
        // A block's body read as a list of CTEs too: a leading comma,
        [$._bare, $._cte_fragment, $._fragment],
        // a name before `(`, a CTE's with its columns, a call's or a loose term's,
        [$._alias_name, $._simple_name, $._token_term],
        // a name before `as (`, a CTE's or a loose term's before a group,
        [$._alias_name, $._token_term],
        // a `{{ }}` before a name, before a CTE, a select item's `{{ x }} a`
        // or loose terms,
        [$._cte_fragment, $.templated_expression, $._token_term],
        // and before another `{{ }}`, an operand too,
        [$._cte_fragment, $.templated_expression, $._operand, $._token_term],
        // and a comma that ends the list or goes before an item.
        [$._cte_fragment],
      ]),
    ],

    rules: {
      source_file: $ => optional($._content),

      _content: $ => choice(seq(alias($._bare, $.loose), repeat($._unit)), repeat1($._unit)),
      _unit: $ => choice(
        $._clause,
        seq(jinja ? choice(';', $._jinja_unit) : ';', optional(alias($._bare, $.loose))),
        // A macro's or a set block's body may be a select list's fragment,
        // or a list of CTEs.
        ...J(() => [seq($.jinja_block_tag, optional($._outside))]),
      ),
      // A `{{ macro() }}` that stands for a clause or a statement.
      // `{% raw %}…{% endraw %}` renders its text as it stands: a unit too, and
      // a string's part; elsewhere `{% raw %}` is an opaque tag, the text after
      // it read as SQL and Jinja (codegen's tests render `{{ source() }}`).
      // Tree-sitter compares the dynamic precedence of versions as they go,
      // before loose text has paid its own: a `{{ }}` in loose text pays
      // what a unit does, or a run of units would be dropped for loose text.
      ...(jinja ? { _jinja_unit: $ => prec.dynamic(-1, choice($.jinja_expression, $.jinja_raw)) } : {}),
      _bare: $ => prec.dynamic(-3, prec.right(repeat1(choice($._term, ',')))),
      ...(jinja ? {
        // What a block tag's body may begin with: a select list's fragment,
        // as a macro renders one, `cast(null as text) as a, b`, a list of
        // CTEs for a `with` elsewhere, else loose text. Only there: elsewhere
        // the readings they add cost files.
        _outside: $ => choice(
          alias($._bare, $.loose), alias($._fragment, $.select_fragment), alias($._cte_fragment, $.cte_fragment),
        ),
        // Each item holds a CTE, so that a `{{ }}` alone stays a unit. The
        // `{{ }}`s before it, `{{ 'WITH ' -}} a as (…)`, rank as a select
        // fragment's `{{ x }} a` does: lower, the CTE would lose silently.
        ...list('cte_fragment', $ => seq(repeat(prec(SQL.other, $.jinja_expression)), $.cte)),
        _fragment: $ => seq(
          optional($._select_list_sep), $._fragment_item,
          repeat(seq($._select_list_sep, $._fragment_item)), optional($._select_list_sep),
        ),
        // A fragment's item, a select item whose value is not a `{{ }}`: a
        // `{{ }}` alone is a unit, and `{{ config(…) }}` at a file's top stays one.
        _fragment_item: $ => alias($._fragment_select_item, $.select_item),
        _fragment_select_item: $ => prec.right(seq(
          field('value', $._fragment_value), repeat($.star_modifier), optional(field('alias', $.alias)),
        )),
        // An expression's forms, but none that starts with a `{{ }}`: a `{{ }}`
        // alone, `{{ a }} {{ b }}` and `{{ f() }} over (…)`; those are units.
        _fragment_value: $ => choice(
          $.binary_expression, $.unary_expression, $.is_expression,
          $.between_expression, $.in_expression, $.like_expression,
          $.cast_expression, $.subscript_expression, $.json_access, $.field_access,
          ...J(() => [alias($._templated_parameter, $.parameter)]),
          alias($._cast_call, $.cast_expression), $.column_reference, $.number, $.string,
          $.dollar_string, kw('true'), kw('false'), kw('null'), $.parameter, $.function_call,
          $.extract_expression, $.case_expression, $.parenthesized_expression, $.subquery,
          $.exists_expression, $.list_literal, $.struct_literal, $.interval_expression,
          $.typed_literal,
        ),
      } : {}),

      // Clauses

      _clause: $ => choice(
        $.with_clause, $.select_clause, $.from_clause, $.join_clause,
        $.where_clause, $.group_by_clause, $.having_clause, $.qualify_clause,
        $.window_clause, $.order_by_clause, $.limit_clause, $.offset_clause,
        $.set_operation, $.values_clause, $.command, $.lateral_view_clause,
      ),
      with_clause: $ => clause(kw('with'), seq(optional(kw('recursive')), $._cte_list)),
      select_clause: $ => clause(kw('select'), seq(
        // T-SQL's `top 10`, one token: `top` alone stays a column's name.
        optional(alias(token(prec(1, /[tT][oO][pP]\s+\d+/)), 'top')),
        optional(choice(kw('distinct'), kw('all'), seq(kw('distinct on'), $.parenthesized_expression))),
        $._select_list,
      )),
      from_clause: $ => clause(kw('from'), seq($._relation_list, optional(seq(kw('using'), $._relation_list)))),
      join_clause: $ => clause(JOIN(), seq($.relation, optional($.join_condition))),
      // Spark's and Hive's `lateral view explode(x) t as c`, after a relation.
      lateral_view_clause: $ => clause(kw('lateral view'), seq(
        optional(kw('outer')), $.function_call, optional(field('table', $.identifier)),
        optional(seq(kw('as'), commaSep1(field('column', $.identifier)))),
      )),
      where_clause: $ => clause(kw('where'), $._expression),
      group_by_clause: $ => clause(kw('group by'), choice(
        kw('all'), $._expression_list,
        seq(kw('grouping sets'), '(', commaSep1(choice($.parenthesized_expression, seq('(', ')'))), ')'),
      )),
      having_clause: $ => clause(kw('having'), $._expression),
      qualify_clause: $ => clause(kw('qualify'), $._expression),
      window_clause: $ => clause(kw('window'), commaSep1($.window_definition)),
      order_by_clause: $ => clause(kw('order by'), choice(kw('all'), $._order_list)),
      partition_by_clause: $ => clause(kw('partition by'), $._expression_list),
      limit_clause: $ => clause(kw('limit'), choice(kw('all'), $._expression)),
      offset_clause: $ => clause(kw('offset'), seq($._expression, optional(choice(kw('row'), kw('rows'))))),
      set_operation: $ => prec.right(seq(
        choice(kw('union'), kw('intersect'), kw('except'), kw('minus')),
        optional(choice(kw('all'), kw('distinct'))), optional(kw('by name')),
        optional($.loose),
      )),
      values_clause: $ => clause(kw('values'), $._expression_list),
      command: $ => prec.right(seq(choice(...COMMANDS.map(kw)), optional($.loose))),

      cte: $ => seq(
        field('name', $._alias_name),
        optional(field('columns', $.column_list)),
        alias(token(AS_PAREN), 'as ('),
        optional($._content),
        ')',
      ),
      select_item: $ => prec.right(seq(
        field('value', $._expression),
        repeat($.star_modifier),
        optional(field('alias', $.alias)),
      )),
      star_modifier: $ => prec.right(seq(
        choice(kw('exclude'), kw('replace'), kw('rename')),
        choice($.column_reference, seq('(', $._select_list, ')')),
      )),
      alias: $ => prec.right(seq(optional(kw('as')), $._alias_name)),
      _alias_name: $ => choice($.identifier, $.quoted_identifier, ...J(() => [$.jinja_expression, $.templated_name])),
      relation: $ => prec.right(seq(
        optional(kw('lateral')),
        choice(
          field('table', choice($.table_reference, alias($._table_function, $.function_call), alias($._derived_table, $.subquery))),
          seq(field('table', $.string), optional(field('options', $.options))),
        ),
        optional(field('alias', $.table_alias)),
      )),
      _derived_table: $ => seq('(', optional($._content), ')'),
      options: $ => seq('(', commaSep1(seq($.identifier, optional($._expression))), ')'),
      _table_function: $ => seq(
        field('function', $.table_reference), '(', optional(field('arguments', $.arguments)), ')',
      ),
      table_reference: $ => seq($._name_part, repeat(seq('.', $._name_part))),
      table_alias: $ => prec.right(seq(optional(kw('as')), field('name', $._alias_name), optional(field('columns', $.column_list)))),
      column_list: $ => seq('(', commaSep1($._alias_name), ')'),
      join_condition: $ => choice(
        seq(kw('on'), $._expression),
        seq(kw('using'), $.column_list),
      ),
      order_item: $ => prec.right(seq(
        field('value', $._expression),
        optional(choice(kw('asc'), kw('desc'))),
        optional(choice(kw('nulls first'), kw('nulls last'))),
      )),
      window_definition: $ => seq(field('name', $.identifier), alias(token(AS_PAREN), 'as ('), $._window_body, ')'),

      // A star, then an item with no comma between: a block that renders the
      // star in one case and a loop of items in the other, both read, the
      // loop's separator skipped (dbt_utils' union.sql).
      ...list('select_list', $ => choice($.select_item, seq(alias($._star_item, $.select_item), $.select_item))),
      // Lower than a star alone: where an alias or a modifier may follow the
      // star, it is the star's.
      _star_item: $ => prec(-1, field('value', alias('*', $.column_reference))),
      ...list('cte_list', $ => choice($._cte_item, ...J(() => [$.jinja_expression]))),
      // A CTE after `{{ }}`s with no comma, `{{ log(…) }} b as (…)`: the
      // `{{ }}`s are the list's, and the CTE's name is the next token's.
      _cte_item: $ => seq(...J(() => [repeat($.jinja_expression)]), $.cte),
      ...list('relation_list', $ => $.relation),
      ...list('expression_list', $ => $._argument),
      ...list('order_list', $ => $.order_item),

      // Expressions

      _expression: $ => choice(
        $.binary_expression, $.unary_expression, $.is_expression,
        $.between_expression, $.in_expression, $.like_expression,
        $.cast_expression, $.subscript_expression, $.json_access,
        ...J(() => [$.templated_expression]), $._primary, $.field_access,
      ),
      // Jinja beside an operand, where it renders an operator, a comma or a
      // parenthesis: `{{ col }} > {{ "=" if inclusive }} {{ min }}`.
      ...(jinja ? {
        templated_expression: $ => prec.dynamic(-1, choice(
          prec.left(SQL.other, seq(field('left', $._expression), field('right', $.jinja_expression))),
          prec.left(SQL.other + 1, seq(field('left', $._expression), field('operator', $.jinja_expression), field('right', $._operand))),
          prec.left(SQL.other, seq(field('left', $.jinja_expression), field('right', $._operand))),
        )),
      } : {}),
      binary_expression: $ => choice(...[
        [SQL.or, kw('or')],
        [SQL.and, kw('and')],
        [SQL.compare, choice('=', '==', '<>', '!=', '<', '>', '<=', '>=', '<=>')],
        [SQL.other, $.operator],
        [SQL.add, choice('+', '-')],
        [SQL.mul, choice('*', '/', '%', '//')],
        [SQL.exp, '^'],
      ].map(([p, operator]) => prec.left(p, seq(
        field('left', $._expression), field('operator', operator), field('right', $._expression),
      )))),
      unary_expression: $ => choice(
        prec(SQL.not, seq(kw('not'), field('operand', $._expression))),
        prec(SQL.unary, seq(choice('-', '+', '~'), field('operand', $._expression))),
      ),
      is_expression: $ => prec.left(SQL.is, seq(field('left', $._expression), choice(
        seq(kw('is'), optional(kw('not')), choice(kw('null'), kw('true'), kw('false'))),
        seq(choice(kw('is distinct from'), kw('is not distinct from')), field('right', $._expression)),
      ))),
      between_expression: $ => prec.left(SQL.compare, seq(
        field('value', $._expression), optional(kw('not')), kw('between'),
        field('low', $._expression), kw('and'), field('high', $._expression),
      )),
      in_expression: $ => prec.left(SQL.compare, seq(
        field('value', $._expression), optional(kw('not')), kw('in'),
        field('list', choice($.parenthesized_expression, $.subquery, ...J(() => [$.jinja_expression]))),
      )),
      like_expression: $ => prec.left(SQL.compare, seq(
        field('value', $._expression), optional(kw('not')),
        choice(kw('like'), kw('ilike'), kw('rlike'), kw('similar to')),
        optional(choice(kw('any'), kw('all'))),
        field('pattern', $._expression),
        optional(seq(kw('escape'), $._expression)),
      )),
      cast_expression: $ => prec.left(SQL.postfix, seq(field('value', $._expression), '::', field('type', $.type))),
      _cast_call: $ => seq(choice(kw('cast'), kw('try_cast')), '(', field('value', $._expression), kw('as'), field('type', $.type), ')'),
      subscript_expression: $ => prec(SQL.postfix, seq(field('value', $._expression), '[', field('index', $._expression), ']')),
      // `v[0].name`, Snowflake's and Databricks' path after a subscript.
      field_access: $ => prec.left(SQL.postfix, seq(field('value', $.subscript_expression), '.', field('field', $._path_part))),
      json_access: $ => prec.left(SQL.postfix, seq(
        field('value', $._expression), ':',
        field('path', seq($._path_part, repeat(seq('.', $._path_part)))),
      )),
      _path_part: $ => choice($.identifier, $.quoted_identifier),

      type: $ => prec.right(seq(
        field('name', choice(
          kw('double precision'), kw('character varying'), kw('char varying'),
          kw('nchar varying'), kw('bit varying'),
          seq($._name_part, repeat(seq('.', $._name_part))),
          // Spark's and Databricks' types of elements, permissive:
          // `array<string>`, `struct<a int, b array<string>>`, `map<k, v>`;
          // Snowflake's `array` and `map(varchar, variant)` alone.
          seq(choice(kw('array'), kw('struct'), kw('map')), optional(seq('<',
            commaSep1(choice($.type, seq($.identifier, optional(':'), $.type))), '>'))),
        )),
        optional(seq('(', commaSep1(choice($.number, $.identifier)), ')')),
        repeat(choice(seq('[', optional($.number), ']'), kw('with time zone'), kw('without time zone'))),
      )),

      _primary: $ => $._plain_primary,
      // `select *`, and an operand of anything else: `{{ v }} * 4` is a product.
      _plain_primary: $ => choice($._operand, alias('*', $.column_reference)),
      _operand: $ => choice(
        alias($._cast_call, $.cast_expression), $.column_reference, $.number, $.string, $.dollar_string, kw('true'),
        kw('false'), kw('null'), $.parameter, $.function_call, $.extract_expression,
        $.case_expression, $.parenthesized_expression, $.subquery,
        $.exists_expression, $.list_literal, $.struct_literal,
        $.interval_expression, $.typed_literal,
        // `{{ f() }} over (…)`, a window over what Jinja renders; `${{ i }}`.
        ...J(() => [$.jinja_expression, alias($._jinja_window, $.function_call), alias($._templated_parameter, $.parameter)]),
      ),
      column_reference: $ => choice(
        $._simple_name,
        seq($._name_part, repeat1(seq('.', choice($._name_part, '*')))),
      ),
      _name_part: $ => choice($._simple_name, ...J(() => [$.jinja_expression])),
      _simple_name: $ => choice($.identifier, $.quoted_identifier, ...J(() => [$.templated_name])),
      // A name that Jinja completes, with no space between: `col_{{ i }}`.
      // Words and expressions alternate: tree-sitter takes a token right after
      // a tag, an extra, as immediate, and `x {% if %}union` is no name.
      ...(jinja ? {
        templated_name: $ => {
          const expression = alias($._immediate_expression, $.jinja_expression);
          const word = alias(token.immediate(prec(1, /[\p{L}\p{N}_$]+/)), $.identifier);
          return choice(
            seq($.identifier, repeat1(seq(expression, optional(word)))),
            seq($.jinja_expression, repeat1(seq(word, optional(expression)))),
          );
        },
      } : {}),

      function_call: $ => prec.right(SQL.call, seq(
        field('function', choice($.column_reference, kw('replace'), kw('if'), kw('filter'),
          kw('trim'), kw('substring'))),
        '(', optional(field('arguments', $.arguments)), ')',
        optional(seq(kw('within group'), '(', $.order_by_clause, ')')),
        optional(seq(kw('filter'), '(', $.where_clause, ')')),
        optional(choice(kw('ignore nulls'), kw('respect nulls'))),
        optional(field('window', $.over_clause)),
      )),
      arguments: $ => seq(
        optional(choice(kw('distinct'), kw('all'))),
        $._expression_list,
        optional($.order_by_clause),
        optional(seq(kw('limit'), $._expression)),
        optional(choice(kw('ignore nulls'), kw('respect nulls'))),
      ),
      _argument: $ => choice(
        $._expression,
        $.named_argument,
        // A field named in a call, as BigQuery's struct(1 as a) and
        // safe_cast(x as int64) have it.
        $.aliased_argument,
        seq($._expression, kw('from'), $._expression, optional(seq(kw('for'), $._expression))),
      ),
      aliased_argument: $ => seq(field('value', $._expression), kw('as'), field('alias', $._alias_name)),
      named_argument: $ => seq(field('name', $.identifier), choice('=>', ':='), field('value', $._expression)),
      extract_expression: $ => seq(kw('extract'), '(', field('field', $.identifier), kw('from'), field('value', $._expression), ')'),
      over_clause: $ => seq(kw('over'), choice($.identifier, seq('(', optional($._window_body), ')'))),
      _window_body: $ => choice(
        seq(field('base', choice($.identifier, ...J(() => [$.jinja_expression]))), optional($.partition_by_clause), optional($.order_by_clause), optional($.window_frame)),
        seq($.partition_by_clause, optional($.order_by_clause), optional($.window_frame)),
        seq($.order_by_clause, optional($.window_frame)),
        $.window_frame,
      ),
      window_frame: $ => seq(
        choice(kw('rows'), kw('range'), kw('groups')),
        choice(seq(kw('between'), $.frame_bound, kw('and'), $.frame_bound), $.frame_bound),
      ),
      frame_bound: $ => choice(
        kw('unbounded preceding'), kw('unbounded following'), kw('current row'),
        seq($._expression, choice(kw('preceding'), kw('following'))),
      ),

      case_expression: $ => seq(
        kw('case'), optional(field('value', $._expression)),
        repeat1(choice($.when_clause, ...J(() => [$.jinja_expression]))),
        optional(seq(kw('else'), field('else', $._expression))),
        kw('end'),
      ),
      when_clause: $ => seq(kw('when'), field('condition', $._expression), kw('then'), field('result', $._expression)),

      parenthesized_expression: $ => seq('(', $._expression_list, ')'),
      subquery: $ => seq('(', $._clause, repeat($._unit), ')'),
      exists_expression: $ => seq(kw('exists'), $.subquery),
      list_literal: $ => seq('[', optional($._expression_list), ']'),
      struct_literal: $ => choice(
        seq('{', optional(seq(commaSep1($.struct_entry), optional(','))), '}'),
        ...J(() => [seq('{', $.jinja_expression, '}')]),
      ),
      ...(jinja ? {
        _jinja_window: $ => prec(SQL.call, seq(field('function', $.jinja_expression), field('window', $.over_clause))),
        _templated_parameter: $ => seq('$', alias($._immediate_expression, $.jinja_expression)),
      } : {}),
      struct_entry: $ => seq(field('key', choice($.identifier, $.string)), ':', field('value', $._expression)),
      interval_expression: $ => prec.right(seq(
        kw('interval'), choice($.string, $.number, ...J(() => [$.jinja_expression])),
        // `day`, or a range of units, `day to minute`.
        optional(seq(field('unit', $.identifier), optional(seq(kw('to'), field('unit', $.identifier))))),
      )),
      typed_literal: $ => prec(SQL.call, seq(field('type', $.identifier), field('value', $.string))),

      // Loose items, after a command's keyword or `union`, and outside clauses.

      loose: $ => prec.dynamic(-3, prec.right(repeat1(choice($._flat_term, ',')))),
      _flat_term: $ => choice($._token_term, alias($._flat_group, $.group)),
      _flat_group: $ => choice(
        seq('(', optional($._loose_inner), ')'),
        seq(alias(token(AS_PAREN), 'as ('), optional($._loose_inner), ')'),
        seq('[', optional($._loose_inner), ']'),
        seq('{', optional($._loose_inner), '}'),
      ),
      _loose_inner: $ => repeat1(choice($._flat_term, ',', ';', ...CLAUSE_WORDS.map(kw), ...COMMANDS.map(kw))),
      _term: $ => choice($._token_term, $.group),
      _token_term: $ => choice(
        $.identifier, $.quoted_identifier, $.parameter, $.string,
        $.dollar_string, $.number, $.operator, ...OPERATORS, '.',
        ...LOOSE_KEYWORDS.map(kw), alias($._keyword_call, $.function_call),
        ...J(() => [prec.dynamic(-1, $.jinja_expression), $.templated_name, alias($._templated_parameter, $.parameter)]),
      ),
      // The calls whose arguments hold `from`, a call in loose text too, where
      // `(… from …)` would otherwise read as a from clause:
      // `trim('"' from split(x, '.')[1])` in a macro's body.
      _keyword_call: $ => seq(
        field('function', choice(kw('trim'), kw('substring'))),
        '(', optional(field('arguments', $.arguments)), ')',
      ),
      group: $ => choice(
        seq('(', optional($._content), ')'),
        seq(alias(token(AS_PAREN), 'as ('), optional($._content), ')'),
        seq('[', optional($._content), ']'),
        seq('{', optional($._content), '}'),
      ),

      // Tokens

      identifier: _ => /[\p{L}_][\p{L}\p{N}_$]*/,
      quoted_identifier: $ => choice(
        seq('"', repeat(choice($._quoted_text, '{', ...J(() => [$.jinja_expression]))), '"'),
        seq('`', repeat(choice($._backticked_text, '{', ...J(() => [$.jinja_expression]))), '`'),
      ),
      _quoted_text: _ => token.immediate(/([^"{]|"")+/),
      _backticked_text: _ => token.immediate(/([^`{]|``)+/),
      string: $ => seq("'", repeat(choice($._string_text, ...J(() => [$.jinja_expression, $.jinja_raw]))), "'"),
      // `$$…$$` or `$tag$…$tag$`, and the `{{ }}` it holds.
      dollar_string: $ => choice($._dollar_string, ...J(() => [seq(
        $._dollar_head, $.jinja_expression, repeat(seq($._dollar_middle, $.jinja_expression)), $._dollar_tail,
      )])),
      parameter: _ => /\$[\p{L}\p{N}_]+/,
      number: _ => /\d[\d_]*(\.\d*)?([eE][-+]?\d+)?|\.\d+([eE][-+]?\d+)?/,
      operator: _ => /[-+*\/%<>=!~^&|#@?:]+/,
      // `-- depends_on: {{ ref('x') }}`: dbt reads the `{{ }}` of a comment.
      // A comment is the scanner's token: `--`, a block, Snowflake's `//`.
      // One that holds a `{{ }}`, `-- depends_on: {{ ref('x') }}`, is a
      // `templated_comment`, its `{{ }}` parsed: an extra of its own, since a
      // rule's extra that may be one token, a comment, misleads error
      // recovery (plan 019, step 7).
      ...(jinja ? {
        templated_comment: $ => seq(
          $._comment_head, $.jinja_expression, repeat(seq($._comment_middle, $.jinja_expression)), $._comment_tail,
        ),
      } : {}),

      // Jinja: tags and comments, extras; expressions, dbt's grammar.

      ...(jinja ? {
        jinja_comment: _ => /\{#([^#]|#+[^#}])*#+\}/,
        jinja_expression: $ => seq(alias(EXPR_OPEN, '{{'), $._dbt_body, EXPR_CLOSE),
        _immediate_expression: $ => seq(alias(token.immediate(prec(1, EXPR_OPEN)), '{{'), $._dbt_body, EXPR_CLOSE),
        _dbt_body: $ => choice(seq($._jinja_value, optional($.jinja_rest)), $.jinja_rest),
        jinja_rest: _ => token(prec(-1, REST)),

        // dbt's vocabulary.
        _dbt_value: $ => choice(
          $.dbt_ref, $.dbt_source, $.dbt_config, $.dbt_var, $.dbt_env_var,
          $.dbt_is_incremental, $.dbt_this, $.macro_call, $.jinja_attribute,
          $.identifier, $.jinja_string, $.number, $.jinja_list, $.jinja_dict,
          $.jinja_subscript, $.jinja_parenthesized,
          jkw('true'), jkw('false'), jkw('none'),
          // dbt's names are variables too, in macros: `{{ source }}`, `config.get(…)`.
          ...['ref', 'source', 'config', 'var', 'env_var', 'is_incremental'].map((name) => alias(name, $.identifier)),
        ),
        dbt_ref: $ => qualified($, 'ref'),
        dbt_source: $ => qualified($, 'source'),
        dbt_config: $ => seq('config', $.jinja_arguments),
        dbt_var: $ => seq('var', $.jinja_arguments),
        dbt_env_var: $ => seq('env_var', $.jinja_arguments),
        dbt_is_incremental: _ => seq('is_incremental', '(', ')'),
        dbt_this: _ => 'this',
        // `cents_to_dollars('amount')`, `dbt_utils.star(…)`, `adapter.dispatch(…)(…)`.
        macro_call: $ => prec(2, seq(
          field('function', choice($.identifier, $.jinja_attribute, $.macro_call)),
          $.jinja_arguments,
        )),
        // `{{ node.ref }}`: an attribute may be named `ref` or `source`.
        jinja_attribute: $ => prec(2, seq(field('object', $._dbt_value), '.', field('attribute', choice(
          $.identifier, alias('ref', $.identifier), alias('source', $.identifier),
        )))),
        jinja_subscript: $ => prec(2, seq(field('object', $._dbt_value), '[', field('index', $._jinja_item), ']')),
        // A parenthesized value, or a tuple.
        jinja_parenthesized: $ => seq('(', commaSep1($._jinja_item), optional(','), ')'),

        // Jinja's expressions over dbt's values: `a ~ b`, `x | lower`,
        // `'y' if c else 'n'`, `x is not none`. What they do not read stays
        // an opaque rest after the last value read.
        _jinja_value: $ => choice(
          $._dbt_value, $.jinja_binary_expression, $.jinja_unary_expression,
          $.jinja_filter, $.jinja_test, $.jinja_conditional,
        ),
        jinja_binary_expression: $ => choice(...[
          [JINJA.or, 'or'],
          [JINJA.and, 'and'],
          [JINJA.compare, choice('==', '!=', '<', '>', '<=', '>=', 'in', seq('not', 'in'))],
          [JINJA.add, choice('+', '-')],
          [JINJA.concat, '~'],
          [JINJA.mul, choice('*', '/', '//', '%')],
          [JINJA.pow, '**'],
        ].map(([p, operator]) => prec.left(p, seq(
          field('left', $._jinja_value), field('operator', operator), field('right', $._jinja_value),
        )))),
        jinja_unary_expression: $ => choice(
          prec(JINJA.not, seq('not', field('operand', $._jinja_value))),
          prec(JINJA.unary, seq(choice('-', '+'), field('operand', $._jinja_value))),
        ),
        jinja_filter: $ => prec.left(JINJA.filter, seq(
          field('value', $._jinja_value), '|', field('name', $.identifier), optional($.jinja_arguments),
        )),
        // `x is defined`, `x is not none`, `x is sameas true`, `x is divisibleby(3)`.
        jinja_test: $ => prec.left(JINJA.filter, seq(
          field('value', $._jinja_value), 'is', optional('not'),
          field('name', choice($.identifier, jkw('none'), jkw('true'), jkw('false'))),
          optional(choice($.jinja_arguments, field('argument', choice(
            $.identifier, $.jinja_string, $.number, jkw('true'), jkw('false'), jkw('none'),
          )))),
        )),
        jinja_conditional: $ => prec.right(JINJA.conditional, seq(
          field('consequence', $._jinja_value), 'if', field('condition', $._jinja_value),
          optional(seq('else', field('alternative', $._jinja_value))),
        )),

        // A half-typed call, `{{ f( }}`, ends at the `}}`: the scanner's
        // `_unclosed`, of no width, stands for its `)`.
        jinja_arguments: $ => seq('(', optional(seq(commaSep1($._jinja_argument), optional(','))), choice(')', $._unclosed)),
        _jinja_argument: $ => choice($._jinja_item, $.jinja_keyword_argument),
        jinja_keyword_argument: $ => seq(field('name', $.identifier), '=', field('value', $._jinja_item)),
        // A value, or what follows it unparsed: `a | lower`, `"x" ~ y`.
        _jinja_item: $ => choice(seq($._jinja_value, optional($._argument_rest)), $._argument_rest),
        _argument_rest: $ => alias(token(prec(-1, ARGUMENT_REST)), $.jinja_rest),
        jinja_list: $ => seq('[', optional(seq(commaSep1($._jinja_item), optional(','))), ']'),
        jinja_dict: $ => seq('{', optional(seq(commaSep1($.jinja_pair), optional(','))), '}'),
        jinja_pair: $ => seq(field('key', choice($.jinja_string, $.identifier, $.number)), ':', field('value', $._jinja_item)),
        jinja_string: _ => token(new RegExp(JSTRING)),
      } : {}),

      ...(HEADS ? {
        // The heads of four tags, with the expressions of `{{ }}`, where the
        // scanner's whitelist (decision 11 of plan 019) opens them; any other
        // tag is an opaque `jinja_tag`. All are extras.
        jinja_set_tag: $ => seq(alias($._set_open, '{% set'), commaSep1($.identifier),
          '=', $._tag_value, TAG_CLOSE),
        jinja_if_tag: $ => seq(alias($._if_open, '{% if'), $._tag_value, TAG_CLOSE),
        jinja_for_tag: $ => seq(alias($._for_open, '{% for'), commaSep1($.identifier), 'in', $._tag_value, TAG_CLOSE),
        jinja_do_tag: $ => seq(alias($._do_open, '{% do'), $._tag_value, TAG_CLOSE),
        _tag_value: $ => choice(seq($._jinja_value, optional($._tag_rest)), $._tag_rest),
        _tag_rest: $ => alias(token(prec(-1, TAG_REST)), $.jinja_rest),
      } : {}),
    },
  });
};
