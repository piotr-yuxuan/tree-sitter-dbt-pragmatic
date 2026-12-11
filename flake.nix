# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
{
  description = "Development shell of tree-sitter-dbt-pragmatic";

  # nixpkgs-unstable at the commit below: tree-sitter 0.27.1, ABI 15,
  # the CLI the spikes measured with.
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/9166c1c574e359658c018c4a8a852ded7e553a18";
  };

  outputs = { nixpkgs, ... }:
    let
      shell = pkgs: pkgs.mkShell {
        packages = [
          pkgs.tree-sitter
          pkgs.nodejs
          pkgs.gcc
          pkgs.gnumake
          # The bench scripts read trees through py-tree-sitter; conform/
          # reads Jinja through Jinja2.
          (pkgs.python3.withPackages (ps: [ ps.tree-sitter ps.lizard ps.jinja2 ]))
          pkgs.ast-grep
          pkgs.emacs-nox
          pkgs.git
          # make lint checks the workflows; actionlint runs shellcheck on
          # each of their scripts.
          pkgs.actionlint
          pkgs.shellcheck
        ];
      };
    in
    {
      devShells.x86_64-linux.default = shell nixpkgs.legacyPackages.x86_64-linux;
      devShells.aarch64-darwin.default = shell nixpkgs.legacyPackages.aarch64-darwin;
    };
}
