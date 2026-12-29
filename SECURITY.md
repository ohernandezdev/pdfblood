# Security

pdfblood opens files that strangers made, so faults of this kind matter to us:

- a file that crashes it, makes it hang, or takes memory beyond `--max-memory`
- reading or writing outside the files that were named
- text from a file that reaches a shell, or passes for a message of pdfblood
- content that an edit says it left out and that is still in the new file

**Please report them in private:** [Report a vulnerability](https://github.com/ohernandezdev/pdfblood/security/advisories/new). Do not open an issue for it. Send the smallest file that shows it, the command, and the output of `pdfblood --version`. No personal data in the file, please.

One person looks after this project. You get an answer as soon as possible, and your name in the release notes if you like.

Mended is the newest version; older ones get no updates. What happens with damaged and hostile files, and how that is tested, is in [docs/robustness.md](docs/robustness.md).
