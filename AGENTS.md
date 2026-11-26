# egIA — agent rules

Project: *Factchecking AI powered*. OpenSpec-driven (`openspec/config.yaml`,
schema `spec-driven`, artifacts in Spanish).

These rules are additive to the global rules in `~/.config/opencode/AGENTS.md`
and the workspace rules in `/home/ibaib/iabd4wsl/AGENTS.md`.

## Git: read-only by default

The repository is **read-only for agents**. Any write to git history requires an
explicit, unambiguous instruction in the current conversation. "Clean up",
"save this", "commit the work" style hints are **not** permission.

### Never do, unless I explicitly ask for that exact action

| Forbidden                                                    | Notes                                                                |
| ------------------------------------------------------------ | -------------------------------------------------------------------- |
| `git commit`                                               | Only after I say "commit" and name what to commit.                   |
| `git push`                                                 | Never. Not to `origin`, not to any remote, not with `--dry-run`. |
| `git remote add` / `set-url` / `remove`                | Remotes are off-limits.                                              |
| `git branch <name>`                                        | No branch creation, not even local.                                  |
| `git checkout -b` / `switch -c`                          | Same: no new branches.                                               |
| `git branch -d` / `-D`                                   | No branch deletion.                                                  |
| `git branch -m`                                            | No branch renames.                                                   |
| `git merge` / `rebase` / `cherry-pick` / `revert`    | No history rewriting or combining.                                   |
| `git reset --hard` / `--soft` / `--mixed`              | No.                                                                  |
| `git checkout -- <file>` / `git restore` / `git clean` | Never discard uncommitted work.                                      |
| `git stash` / `stash pop` / `stash drop`               | Never hide or drop work.                                             |
| `git tag` / `git push --tags`                            | No tags.                                                             |
| `git add -A` / `git add .`                               | Never stage the whole tree.                                          |
| `git init`                                                 | Already a repo.                                                      |
| Editing `.git/`                                            | Off-limits, including `config`, `hooks/`, `info/exclude`.      |

### Always allowed (read-only)

`git status`, `git diff`, `git log`, `git show`, `git blame`, `git ls-files`,
`git branch` (list only, no arguments that create or delete).

### If I ask you to commit

1. Show `git status --short` and `git diff` first.
2. Stage only the files I named, one by one: `git add <file>`.
3. Never `git add -A`, never stage `.env`, `*.key`, `apikeys.txt`.
4. Report the exact commit hash. Do not push.

### Commit message convention

Conventional Commits: `<type>(<scope>): <subject>`.
Scope is optional; subject is imperative, lowercase after the colon, no
trailing period, 72 characters max.

| Type         | Use for                                                          |
| ------------ | ---------------------------------------------------------------- |
| `feat:`      | new capability: code, endpoint, spec behaviour, dataset added   |
| `fix:`       | corrects wrong behaviour, broken content or a wrong fact        |
| `docs:`      | prose only: `README.md`, `docs/`, `AGENTS.md`, OpenSpec text    |
| `chore:`     | housekeeping: `.gitkeep`, ignore rules, config, tooling         |
| `refactor:`  | restructures code without changing behaviour                    |
| `test:`      | tests only                                                       |
| `build:`     | dependencies, packaging, environment files                      |
| `ci:`        | pipelines and automation                                         |
| `style:`     | formatting and whitespace only                                  |
| `perf:`      | performance only                                                |

- `feat:` only when something new works end to end. A placeholder, an empty
  folder, or scaffolding is `chore:`, not `feat:`.
- One type per commit. If a change mixes types, split it or ask me which one.
- **If the change fits no type in the table, or you cannot tell the type with
  certainty, stop and ask me before committing.** Never invent a type.
- Breaking change: append `!` after the type/scope and explain in the body.

## Untracked files are mine

Untracked and modified files may be work in progress:
investigate before overwriting or deleting. Never delete, move, or rename a file
without asking.

## Secrets

`.env` is gitignored and must stay that way. Never read, print, echo, or stage
`.env`, `apikeys.txt`, or any token file. Reference variable names, never values.

## OpenSpec

- Change proposals live in `openspec/changes/<change-id>/`; specs in `openspec/specs/`.
- Artifacts in Spanish; keep `SHALL`/`MUST` keywords and structural headings in English.
- Do not archive or sync a change unless I ask.
- Generated skills live in `.agents/skills/` — do not hand-edit them; rerun
  `openspec` commands instead.

## Verify, don't claim

- Run code before saying it works.
- Every number in prose must trace to a command or cell that actually ran.
- Never invent data, filenames, or results. Say what is missing.
