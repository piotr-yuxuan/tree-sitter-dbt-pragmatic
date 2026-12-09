; Jinja's and dbt's nodes, by nvim-treesitter's capture names: the Jinja
; parsers read these after queries/sql/highlights.scm.

(jinja_expression ["{{" "}}"] @punctuation.special)
["{% set" "{% if" "{% for" "{% do"] @keyword.directive
"%}" @keyword.directive
(jinja_tag) @keyword.directive
(jinja_block_tag) @keyword.directive
(jinja_raw) @string.special

(jinja_comment) @comment
(templated_comment) @comment
(skipped_branch) @comment

(jinja_string) @string
"none" @constant.builtin

["ref" "source" "config" "var" "env_var" "is_incremental"] @function.builtin
(dbt_this) @variable.builtin
(macro_call function: (identifier) @function.macro)
(macro_call function: (jinja_attribute attribute: (identifier) @function.macro))
(jinja_filter name: (identifier) @function)
(jinja_test name: (identifier) @function)
(jinja_keyword_argument name: (identifier) @variable.parameter)
["~" "|" "**"] @operator
