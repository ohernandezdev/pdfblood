{
  description = "Read, edit and make PDFs: text, tables, Markdown, forms, HTML to PDF";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      # The programs of the newest release. scripts/after_release.py writes the version and the checksums.
      version = "0.6.1";
      archives = {
        x86_64-linux = {
          name = "pdfblood-linux-x64";
          sha256 = "64bbb50007f8e00a86797e1b7ed8beb80a0c49f5ae46c5310a29e1ecb512ee28";
        };
        aarch64-linux = {
          name = "pdfblood-linux-arm64";
          sha256 = "ea1022bddc765ae1933e831553d9ace955452877aa0a516821dcf168b2dea0e5";
        };
        aarch64-darwin = {
          name = "pdfblood-macos-arm64";
          sha256 = "fa458bb2afc2ca9c8ec4b58c1ebe1e80169df0b420b3a983128f1af4bf6775a3";
        };
      };
      package =
        system: archive:
        let
          pkgs = nixpkgs.legacyPackages.${system};
        in
        pkgs.stdenvNoCC.mkDerivation {
          pname = "pdfblood";
          inherit version;
          src = pkgs.fetchurl {
            url = "https://github.com/ohernandezdev/pdfblood/releases/download/v${version}/${archive.name}.tar.gz";
            inherit (archive) sha256;
          };
          nativeBuildInputs = [ pkgs.installShellFiles ];
          dontConfigure = true;
          dontBuild = true;
          # The program needs no library of Nix, and the one for macOS is signed as it is.
          dontFixup = true;
          installPhase = ''
            runHook preInstall
            install -D -m 755 pdfblood $out/bin/pdfblood
            install -D -m 644 -t $out/share/doc/pdfblood LICENSE THIRD_PARTY.md
            # versions up to 0.4.0 have none
            if $out/bin/pdfblood completions bash > /dev/null 2>&1; then
              for shell in bash zsh fish; do $out/bin/pdfblood completions $shell > pdfblood.$shell; done
              installShellCompletion pdfblood.{bash,zsh,fish}
            fi
            runHook postInstall
          '';
          doInstallCheck = true;
          installCheckPhase = ''
            [ "$($out/bin/pdfblood --version)" = "pdfblood ${version}" ]
          '';
          meta = {
            description = "Read, edit and make PDFs: text, tables, Markdown, forms, HTML to PDF";
            homepage = "https://pdfblood.com";
            license = pkgs.lib.licenses.mit;
            sourceProvenance = [ pkgs.lib.sourceTypes.binaryNativeCode ];
            platforms = builtins.attrNames archives;
            mainProgram = "pdfblood";
          };
        };
    in
    {
      packages = builtins.mapAttrs (system: archive: { default = package system archive; }) archives;
    };
}
