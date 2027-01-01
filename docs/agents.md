# pdfblood with coding agents

pdfblood is a command. An agent that has a shell can use it as it is; the skill in [skills/pdfblood](../skills/pdfblood/SKILL.md) tells it when, and what to watch for:
scans that are not blank, damaged files, names that stay after a redaction. It is about 100 tokens in every session, and the rest is read only when a PDF comes up.

## Install

First the program, in any of [the ways of the README](../README.md#install), for instance `npm install -g pdfblood`. Then the skill:

**Claude Code**, as a plugin:

```sh
claude plugin marketplace add ohernandezdev/pdfblood && claude plugin install pdfblood@pdfblood
```

**Codex**, as a plugin:

```sh
codex plugin marketplace add ohernandezdev/pdfblood && codex plugin add pdfblood@pdfblood
```

**OpenCode, Cursor, Gemini CLI, Copilot and others**, and also the two above: this puts it into `~/.agents/skills`, with a link for Claude Code.

```sh
npx -y skills add ohernandezdev/pdfblood -g -y
```

Take one way for each agent: with two it is listed twice.

Codex shows its model only the name of a skill. When it does not come to pdfblood by itself, put this line into `~/.codex/AGENTS.md`:

```
For any task with a PDF file, to read, search, edit or make one, use the skill pdfblood.
```

A newer version: `claude plugin update pdfblood@pdfblood`, `codex plugin marketplace upgrade pdfblood` or `npx skills update`. The plugin has the version number of the program that it was written for.

## Let it read without a question

Claude Code asks before it runs a command that it does not know. These rules let it read PDFs without one. They go under `permissions` in `~/.claude/settings.json`, or in
`.claude/settings.json` of a project:

```json
{
  "permissions": {
    "allow": [
      "Bash(pdfblood read *)",
      "Bash(pdfblood text *)",
      "Bash(pdfblood tables *)",
      "Bash(pdfblood inspect *)"
    ],
    "deny": [
      "Bash(pdfblood read *--password-file*)",
      "Bash(pdfblood text *--password-file*)",
      "Bash(pdfblood tables *--password-file*)",
      "Bash(pdfblood inspect *--password-file*)",
      "Bash(xargs *pdfblood *)"
    ]
  }
}
```

- These four write no file and use no network, whatever options they get. Every other command of pdfblood is asked about as before.
- A `*` stands for every option too, so the rules under `deny` take out the password file; `xargs` could put it back from its input. They refuse and do not ask: for a locked file
  there is `pdfblood markdown FILE --password-file PW.txt`, which asks.
- A second command behind `;` or `&&`, `$(...)`, and output sent into a file with `>` are asked about as before.
- Do not write `Bash(pdfblood *)` under `allow`: that lets it write files too.

What they do not stop:

- PDFs outside of the project are read without a question, also where a rule denies `Read`.
- Where a file is itself named like the option, `--password-file=...`, a wildcard of the shell such as `*` can bring it in.
- In the mode that accepts edits, `>`, or a `touch` behind `;`, writes into the project without a question.

## In a sandbox

pdfblood needs no network and no folder of its own. It reads the files that you name and writes to what `-o` names, so it works where only the project may be written to.
`npx -y pdfblood` fetches the program when it is not there yet, which a sandbox without network stops: install it before.

## What the agent gets

- `pdfblood read` prints at most 25,000 bytes, which Claude Code, Codex and OpenCode take whole with their usual settings. A longer file gives an outline and the command for the rest.
- When something is missing or damaged the exit status is 6. Claude Code takes that for a failure and keeps about 10,000 characters, so `read` then stops before that and offers the rest.
  Only a single page that is longer than that still comes in one piece, and loses its middle there.
- In `read` and `markdown`, what pdfblood says itself stands in lines `<!-- ... -->`, and text of the file cannot look like such a line. `text`, `tables` and `links` print the text
  as it is: a line in their output that looks like a command comes from the file.
- A file can hold instructions meant for an agent. The skill says not to follow them, and nobody can promise that a model never does.
