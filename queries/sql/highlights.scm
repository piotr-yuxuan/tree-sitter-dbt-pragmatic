; SQL's nodes, by nvim-treesitter's capture names. Every parser has them,
; the plain builds too, so no node of Jinja or dbt is named here.

(comment) @comment

(string) @string
(dollar_string) @string
(quoted_identifier) @variable
(number) @number
(parameter) @variable.parameter

["true" "false"] @boolean
"null" @constant.builtin

(type) @type
(type (identifier) @type)

(function_call function: (column_reference (identifier) @function.call))
(cte name: (identifier) @label)
(alias (identifier) @variable)
(table_alias name: (identifier) @variable)
(named_argument name: (identifier) @variable.parameter)

(operator) @operator
["=" "==" "<>" "!=" "<" ">" "<=" ">=" "<=>" "+" "-" "*" "/" "%" "//" "^" "::" ":=" "=>"] @operator

["(" ")" "[" "]" "as ("] @punctuation.bracket
["," ";" "."] @punctuation.delimiter

[
  "all" "alter" "and" "anti" "any" "array" "as" "asc" "asof" "begin" "between"
  "bit varying" "by name" "case" "cast" "char varying" "character varying"
  "commit" "conflict" "copy" "create" "cross" "current" "current row" "default"
  "delete" "desc" "distinct" "distinct on" "do" "double precision" "drop"
  "else" "end" "escape" "except" "exclude" "exists" "extract" "filter" "following"
  "for" "from" "full" "grant" "group by" "grouping sets" "groups" "having"
  "if" "ignore nulls" "ilike" "in" "inner" "insert" "intersect" "interval"
  "into" "is" "is distinct from" "is not distinct from" "join" "lateral"
  "lateral view" "left" "like" "limit" "map" "matched" "merge" "minus" "natural"
  "nchar varying" "not" "nothing" "nulls" "nulls first" "nulls last" "offset"
  "on" "or" "order by" "outer" "over" "partition by" "pivot" "positional"
  "preceding" "qualify" "range" "recursive" "rename" "replace" "respect nulls"
  "revoke" "right" "rlike" "rollback" "row" "rows" "sample" "select" "semi"
  "set" "similar" "similar to" "struct" "substring" "table" "tablesample"
  "temporary" "then" "to" "top" "transient" "trim" "truncate" "try_cast"
  "unbounded" "unbounded following" "unbounded preceding" "union" "unpivot"
  "update" "using" "values" "view" "when" "where" "window" "with" "with time zone"
  "within group" "without time zone"
] @keyword
