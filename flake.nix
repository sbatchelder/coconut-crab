{
  description = "COCO inspection and comparison tools";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs = { self, nixpkgs, flake-utils }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = nixpkgs.legacyPackages.${system};
        python = pkgs.python311;
      in {
        devShells.default = pkgs.mkShell {
          packages = [
            python
            pkgs.stdenv.cc.cc.lib
            pkgs.zlib
          ];

          # Compiled pip wheels (pycocotools) need libstdc++ and zlib at runtime.
          LD_LIBRARY_PATH = pkgs.lib.makeLibraryPath [
            pkgs.stdenv.cc.cc.lib
            pkgs.zlib
          ];

          shellHook = ''
            if [ ! -d .venv ]; then
              echo "Creating virtual environment..."
              ${python}/bin/python -m venv .venv
            fi
            source .venv/bin/activate
            if ! python -c "import coconut_crab" 2>/dev/null; then
              echo "Installing coconut-crab[dev]..."
              pip install -e '.[dev]' --quiet
            fi
            echo "coconut-crab dev shell (Python $(python --version 2>&1 | cut -d' ' -f2))"
          '';
        };
      }
    );
}
