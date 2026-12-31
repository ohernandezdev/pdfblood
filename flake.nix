{
  description = "Read, edit and make PDFs: text, tables, Markdown, forms, HTML to PDF";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      # The programs of the newest release. scripts/after_release.py writes the version and the checksums.
      version = "0.7.1";
      archives = {
        x86_64-linux = {
          name = "pdfblood-linux-x64";
          sha256 = "f6f937ff531811c7e3f6a184b000cbdcd5b8b3730d9f89934b1a3fe9d526e8eb";
        };
        aarch64-linux = {
          name = "pdfblood-linux-arm64";
          sha256 = "e1779705a07f8fe9a691426290c207a74c3741f6e93dafa614d8e27a4933abdc";
        };
        aarch64-darwin = {
          name = "pdfblood-macos-arm64";
          sha256 = "f33496958cc936ea655306e13b054083eaebfc7a03efad55b5abcda5dd17ab88";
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
