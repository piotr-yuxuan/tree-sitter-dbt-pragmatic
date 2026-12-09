;;; emacs-load.el --- The parsers load and parse in Emacs  -*- lexical-binding: t; -*-

;; SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later

;;; Commentary:

;; Run in batch, with a scratch HOME, after `make dist':
;;   emacs --batch -Q -l tests/emacs-load.el -f ert-run-tests-batch-and-exit
;; Emacs finds each library in dist/VERSION/ by its language's symbol,
;; libtree-sitter-dbt-pragmatic.so for `dbt-pragmatic', and its function
;; by that symbol with `-' read as `_', tree_sitter_dbt_pragmatic.

;;; Code:

(require 'ert)
(require 'json)
(require 'treesit)

(defconst dbt-pragmatic-test-root
  (file-name-directory
   (directory-file-name (file-name-directory (or load-file-name buffer-file-name))))
  "The repository's root.")

(defconst dbt-pragmatic-test-version
  (alist-get 'version
             (alist-get 'metadata
                        (json-read-file (expand-file-name "tree-sitter.json" dbt-pragmatic-test-root))))
  "The version that `make dist' wrote, from tree-sitter.json.")

(setq treesit-extra-load-path
      (list (expand-file-name (concat "dist/" dbt-pragmatic-test-version) dbt-pragmatic-test-root)))

(defconst dbt-pragmatic-test-languages '(dbt-pragmatic dbt-pragmatic-snowflake)
  "The languages of the Jinja parsers.")

(ert-deftest dbt-pragmatic-test-languages-load ()
  "Each language loads from dist/VERSION/."
  (dolist (language dbt-pragmatic-test-languages)
    (should (treesit-language-available-p language))))

(ert-deftest dbt-pragmatic-test-model-parses ()
  "Each language reads a model with no error, and its ref as structure."
  (dolist (language dbt-pragmatic-test-languages)
    (with-temp-buffer
      (insert "select id from {{ ref('orders') }} where id > 1\n")
      (let ((root (treesit-parser-root-node (treesit-parser-create language))))
        (should (equal (treesit-node-type root) "source_file"))
        (should-not (treesit-node-check root 'has-error))
        (should (treesit-search-subtree root "\\`dbt_ref\\'"))))))

;;; emacs-load.el ends here
