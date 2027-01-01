# Releasing

One version goes out in six places, all made from one commit: GitHub, npm, PyPI, Homebrew, Scoop and winget.

## Each time

1. **Set the version** in `src/cli.blood`, `package.blood`, `npm/package.json`, `python/pdfblood/__init__.py`, `skills/.claude-plugin/plugin.json`, `plugin.json` and the README. The scripts
   stop when they do not agree, and so does `tools/skill_test.py`, which every check runs. Merge to `main` and push.
2. **On a Mac** with Apple silicon, from that commit: `PDFBLOOD_WASM=FILE scripts/package_mac.sh`, where FILE is the `build/pdfblood.wasm` that
   `scripts/wasm.sh` makes on Linux. It builds the program, and installs and tries it in every
   way. **For Windows:** `scripts/windows.sh` builds `pdfblood.exe` and `probes.exe` from that commit, and `tools/windows_all.py` tries them on Windows
   ([development.md](development.md)). Keep the programs for the Mac and for Windows here, each with its `.commit` file.
3. **On Linux:**

   ```sh
   export PDFBLOOD_DARWIN_ARM64=FILE PDFBLOOD_WINDOWS_X64=FILE CHROMIUM=FILE FIREFOX=FILE   # the two programs, and two browsers; BUN, DENO and WORKERD too, where they are
   scripts/check.sh --packages            # makes build/release, and installs and tries it
   scripts/publish.sh --dry-run --trusted # checks the release and the accounts, and says what would go out
   scripts/publish.sh --trusted           # GitHub, Homebrew and Scoop; it ends with a link and checksums
   ```

   `--packages` tries the module in real pages (`check_wasm.sh --given`), as Node.js does not show what a browser refuses there, runs `package.sh`, and then beside each other `package_test.sh` for Ubuntu, Debian, Alpine and Fedora on both processors, `package_test_places.sh` for each place,
   `package_test_brew.sh`, `package_test_windows.sh` and `package_test_trusted.sh`. Each can be called by itself too. It needs Docker, the emulation of arm64 and the network. At the end it says what it
   could not try, with `note`. The images stay for the next time: `docker rmi` of `pdfblood-test-*` removes them. `scripts/check.sh --release` is this and `--full` as one run.

4. **npm and PyPI:** start the workflow on the tag, and wait for it:

   ```sh
   gh workflow run release.yml --ref vVERSION                     # first without publishing: everything is checked, nothing goes out
   gh workflow run release.yml --ref vVERSION -f publish=true     # publishes at once, and asks nobody again
   gh run watch "$(gh run list --workflow release.yml --limit 1 --json databaseId --jq '.[0].databaseId')" --exit-status
   scripts/publish.sh --dry-run --trusted                         # now has to say 0 of 5 for both: it compares what is out with the files here
   ```

   The summary of the run shows the checksum that `publish.sh` printed.
5. **winget:** a pull request to `microsoft/winget-pkgs` that puts the three files of `build/release/winget` in
   `manifests/o/ohernandezdev/pdfblood/VERSION/`, with the title `Update: ohernandezdev.pdfblood to VERSION`; or `wingetcreate submit
   build/release/winget` on Windows. Microsoft tests and merges it, usually within days. Look at their
   [template](https://github.com/microsoft/winget-pkgs/blob/master/.github/PULL_REQUEST_TEMPLATE.md) first: when it asks for a newer schema, change the number in `packaging/winget`.
6. **Nix and Arch Linux**, once the release is on GitHub, as their files name its checksums:

   ```sh
   python3 scripts/after_release.py VERSION   # writes flake.nix and packaging/aur
   scripts/package_test_nix.sh                # nix run and nix profile install, in the container of Nix
   scripts/package_test_aur.sh                # makepkg, namcap and pacman, in a clean Arch Linux
   ```

   Commit what changed as `build: VERSION for Nix and Arch Linux`, and merge it to `main`: from then on Nix has the new version. For Arch Linux put it into the AUR as well:

   ```sh
   git clone ssh://aur@aur.archlinux.org/pdfblood-bin.git build/aur
   cp packaging/aur/PKGBUILD packaging/aur/.SRCINFO build/aur/
   git -C build/aur add PKGBUILD .SRCINFO && git -C build/aur commit -m VERSION && git -C build/aur push origin HEAD:master
   ```
7. **The notes:** `publish.sh` has GitHub write them; `gh release edit vVERSION --notes-file FILE` puts others in their place.

### What the workflow does

`.github/workflows/release.yml` runs `scripts/trusted.sh`. It builds nothing and holds no secret: npm and PyPI trust the workflow
itself. It starts by hand only, from the tag of a release.

| Job | What it does | What it may do |
|---|---|---|
| check | downloads the release, compares it with `SHA256SUMS`, with the commit of the tag and with what npm and PyPI have; the commit has to be on `main`, the release immutable, and the environment `release` open to the tags `v*` and to nothing else | read the repository |
| npm | publishes what npm does not have: the four packages with the programs, and `pdfblood`, which asks for them, once npm shows all four. npm takes some minutes for that; after 20 the job stops and says so | read the repository; show npm which workflow it is |
| pypi | uploads what PyPI does not have | read the repository; show PyPI which workflow it is |

- **What the check proves:** that the packages are what the commit makes of the programs in the archives, file by file, with nothing added.
  It cannot prove that the programs were built from that commit. `publish.sh` ties them to the files that you tested: it compares each one on GitHub with the one here, and from then on GitHub lets nobody change them.
- **After a stop:** press *Re-run failed jobs*, or start it again. It sends only what is missing.
  When npm refuses a package, nothing after it goes out, so `npm install pdfblood` gives the last version until all five are there.
- **No provenance on npm:** npm would show the workflow as the place where the packages were built, and they were built elsewhere. PyPI's
  attestations stay on: they say only that this workflow uploaded the files.
- **Everything it runs is fixed by its content:** the one action by its commit, Node and PyPI's uploader by their checksums. To renew
  them, change them in the workflow and in `scripts/trusted.sh`.
- **To try a change of it:** `scripts/package_test_trusted.sh` runs its steps here against stand-ins for GitHub, npm and PyPI. Then
  `actionlint` and `zizmor --persona auditor .github/workflows/release.yml`.
- **Cost:** nothing, as GitHub's standard runners are free for public repositories. The jobs stop after ten minutes at most, that of npm after thirty.

### What `publish.sh` does

It is also the second way, for when the workflow cannot be used: without `--trusted` it publishes on npm and PyPI from here as well.

| Step | What goes out | What it asks | When it stops there |
|---|---|---|---|
| Checks | nothing | the version, typed once | nothing has happened |
| GitHub | the tag and the release, with all files; a draft until every checksum on GitHub is right | nothing | at most a draft, which nobody else sees |
| npm (not with `--trusted`) | the four packages with the programs, then `pdfblood` | the second factor, up to five times; npm's page offers not to ask again for some minutes | `npm install pdfblood` still gives the last version |
| PyPI (not with `--trusted`) | four wheels, then the source package | the API token | `pip` gives the new version where its wheel is out, and the last one elsewhere |
| Homebrew | the formula, as a commit in the tap | nothing | `brew` still gives the last version |

Without a terminal it takes the version from standard input, and ends at once when none comes. It also ends at once, before it asks GitHub
or anybody else for anything, when it gets an option that it does not know, `--version` and `--help` among them, or a folder without a release.

Run it again after a stop: it compares what is out with the files of the release, sends what is missing, and asks for no token when
nothing is. It never replaces anything, and it stops when somebody else's file is out under one of our names. A version that is out
on npm or PyPI cannot be replaced or used again, only followed by another.

The PyPI token is typed or pasted at twine's own prompt, which does not show it. It is in no file, argument, variable or log, and twine is
told to look into no settings and no keyring. Do not put it into a command or an environment variable instead.

`pdfblood-wasm.tar.gz` holds the WebAssembly module as it was built. The check makes that part of the package `pdfblood` from it, as it makes the others from the programs.

## Once

| Place | What the owner has to do |
|---|---|
| GitHub | `gh` logged in, and the settings below |
| npm and PyPI | the trust in the workflow, below. The package for Windows is in the owner's scope, because npm refused `pdfblood-win32-x64` as spam |
| Homebrew | nothing: the tap `ohernandezdev/homebrew-tap` exists |
| Scoop | nothing: the bucket `ohernandezdev/scoop-bucket` exists |
| AUR | an account on [aur.archlinux.org](https://aur.archlinux.org/register) with the public key of SSH in it. The first push makes the package; look first that nobody has [`pdfblood-bin`](https://aur.archlinux.org/packages/pdfblood-bin) |
| winget | a GitHub account, and Microsoft's contributor agreement, which a bot asks for in the first pull request |

### The trust in the workflow

First merge the workflow to `main`. Do the part of GitHub at any time before the release, and the parts of npm and PyPI **on the day of a release**:
npm forgets a new trust that has not published within two days. One that has published stays.

**1. GitHub**, in the settings of the repository:

1. [Environments](https://github.com/ohernandezdev/pdfblood/settings/environments), *New environment*, name `release`, *Configure environment*.
   - Leave *Required reviewers* off: the workflow asks nobody. [Who can publish](#who-can-publish) says what that means.
   - Untick *Allow administrators to bypass configured protection rules*. Press *Save protection rules*.
   - *Deployment branches and tags*: *Selected branches and tags*, *Add deployment branch or tag rule*, ref type *Tag*, pattern `v*`, and no other rule.
2. [General](https://github.com/ohernandezdev/pdfblood/settings), section *Releases*: tick *Enable release immutability*. From then on
   nobody can change the files or the tag of a new release, and GitHub signs which files it had. `publish.sh --trusted` and the workflow insist on it:
   the workflow runs what the tag holds, so a tag that can be moved could bring other steps.
3. [Actions, General](https://github.com/ohernandezdev/pdfblood/settings/actions): *Allow ohernandezdev, and select non-ohernandezdev, actions
   and reusable workflows*, tick *Allow actions created by GitHub* and *Require actions to be pinned to a full-length commit SHA*. *Save*.

**2. npm**, once for the five packages, with npm 11.15 or later. The first asks for the second factor in the browser; let npm's page skip it for five minutes, and
the others follow by themselves:

```sh
npm login
for name in pdfblood-{linux-x64,linux-arm64,darwin-arm64} @ohernandezdev/pdfblood-win32-x64 pdfblood; do
  npm trust github "$name" --repo ohernandezdev/pdfblood --file release.yml --env release --allow-publish --yes
  sleep 2
done
npm trust list pdfblood        # and the others: repository, file, environment, and the permission "publish"
```

npm does not check what was typed; a mistake shows when the workflow runs. A trust cannot be changed, only taken away (`npm trust revoke NAME --id ID`) and made again.
In the browser the same is under *Settings*, *Trusted publishing*, *GitHub Actions* of each package: `ohernandezdev`, `pdfblood`, `release.yml`, `release`, and `npm publish` ticked.

**3. PyPI:** open [your projects](https://pypi.org/manage/projects/), *Manage* beside pdfblood, *Publishing*, *GitHub*, and type owner
`ohernandezdev`, repository name `pdfblood`, workflow name `release.yml`, environment name `release`. Press *Add*.

**4. After the first release that went out this way:**

1. On npm, for each package: *Settings*, *Publishing access*, *Require two-factor authentication and disallow tokens*. The workflow uses none, and `publish.sh` still works.
2. On PyPI, delete the [API tokens](https://pypi.org/manage/account/token/). The second way then needs a new one.

### Who can publish

**Whoever holds the owner's login to GitHub can publish on npm and PyPI.** That is the price of a release that asks for no second factor. The login that `gh auth login`
leaves on a computer is enough: with it somebody can push to `main`, make a release and start the workflow. The same holds for a session in a browser. Nobody is asked before a version is
out, and a version cannot be taken back, only followed by another or, on npm within three days, removed.

What still stands in the way of everybody else, and of mistakes:

- npm and PyPI trust no other file, repository or environment, and only tags `v*` get into this one. A pull request, a fork or a branch cannot publish.
- The workflow starts by hand only, and only as `ohernandezdev`. The commit of the tag has to be on `main`, and every package is made again from that commit and compared, file by file.
  So what goes out can be read on `main`; what is inside a program cannot.
- The files and the tag of a release cannot be changed once it is out.
- There is no token to steal: not in the repository, not at GitHub, and none for npm or PyPI on the owner's computer once step 4 above is done.

The second of these does not stop somebody who may push to the repository: a tag brings its own copy of the workflow and of its checks. Nobody but the owner may push.

To give up less: add `ohernandezdev` under *Required reviewers* of the environment. The workflow then waits for one press of a button, and works as before. Against somebody with the login that
helps only when `gh` has a fine-grained token without *Deployments* and *Administration*, and the owner presses the button in a browser on another device. Or have npm stage the packages
(`npm stage publish`), which the owner approves on npmjs.com with the second factor; `scripts/trusted.sh` at v0.4.0 does that.

## Tests that need Windows

`scripts/package_test_windows.sh` tests with a stand-in what can be tested on Linux. With the real program, on a clean Windows 10
or 11 without administrator rights:

1. `scripts/package_test_inside.ps1` against `scripts/package_server.py` (its first lines say how), in Windows PowerShell 5.1 and
   in PowerShell 7: installs, updates, refuses changed archives, removes. Then once more while a `pdfblood` is running: the
   update has to fail with a message and leave the old one.
2. `pdfblood --version` in a new terminal after `install.ps1`, and the line that it prints to remove pdfblood.
3. `pip install pdfblood` from the same server, then `python python\tests\test_pdfblood.py`, `python -m pdfblood --version`, and
   `pip uninstall`; `uvx pdfblood --version`.
4. `npm install -g pdfblood` from the same server, in cmd and in PowerShell: a file name with blanks and accents, the exit
   status of a file that does not exist (3), Ctrl+C during a long run, and `npm uninstall -g pdfblood`.
   Then in a project, `npm install pdfblood`, with `npm\tests\test.mjs` and `files.mjs` beside its `package.json`:
   `$env:PDFBLOOD_MODULE = "pdfblood"; $env:PDFBLOOD_CASES = "...\tests\cases"; node test.mjs`. The same on a Mac.
5. Once the release is out, `scoop install .\pdfblood.json`, `winget validate` and `winget install --manifest build\release\winget`, then `winget uninstall pdfblood`. On the
   desktop, not over ssh, where Windows does not follow the links of Scoop. An administrator has to allow manifests from files first: `winget settings --enable LocalManifestFiles`,
   or for another user the policy `EnableLocalManifestFiles`.
6. What SmartScreen and Defender say of a program that is not signed, downloaded with a browser and with `install.ps1`; and a double click on it: the help stays until Enter.
7. All of it on Windows 10 too.
