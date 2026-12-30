{
  description = "Read, edit and make PDFs: text, tables, Markdown, forms, HTML to PDF";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      # The programs of the newest release. scripts/after_release.py writes the version and the checksums.
      version = "0.5.3";
      archives = {
        x86_64-linux = {
          name = "pdfblood-linux-x64";
          sha256 = "ec985256cdd35f8305644cb8c0aeff33e9203fe15615f2e06d8b396a5c7a9e55";
        };
        aarch64-linux = {
          name = "pdfblood-linux-arm64";
          sha256 = "bf7867c923680328e838c5c16ff9c47c1d4667975911774469a0a23dc9a1e530";
        };
        aarch64-darwin = {
          name = "pdfblood-macos-arm64";
          sha256 = "a990810244e725624e0db49f41f0da2eedb6eda29b0654fb1e72042c71f8415a";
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
