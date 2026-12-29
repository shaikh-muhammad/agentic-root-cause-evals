# Results

Saved attempts of the repair agent. `agent/record.py` writes them. Nobody edits, replaces
or deletes one, and an INVALID attempt stays here too.

`practice/` has attempts at the practice cases. They are not part of any score. Each has
a folder with the name of the case, the condition and a number:

| File | What it holds |
| --- | --- |
| `log.jsonl` | Every call, as the tool server logged it, with the exact text that the agent got |
| `stream.jsonl` | What Claude Code printed |
| `attempt.json` | The same attempt in the format that the console plays. `round` is always 1, because practice has no rounds |
| `details.json` | How it ended, the model, the versions, the date, checksums, time, turns and tokens |

An attempt ends as `finished` (its report was accepted), `no report` or `INVALID`. An
INVALID one also has a reason, such as a usage limit, and is made again.

The repository is public. Session IDs, account details and home paths are removed before
anything is saved. `details.json` lists the name of every message type and field that
`stream.jsonl` leaves out.

## Runs without AI

`baseline/` has runs of `agent/baseline.py`, a script with fixed rules and no AI. They show
what a checklist alone can do, to compare the agent with. They are never counted as
attempts of the agent. `make baseline CASE=practice-01` adds one.

They use the same cases, fresh sensors, tools, limits and format as the agent's attempts,
always without the runbook. `source` and `model` are `scripted`. There is no
`stream.jsonl`, and turns and tokens are null. `checksums` also has `baseline`, the SHA-256
of the script, because its rules can change. The script says when and why they did.

## Checksums

In `details.json`, `prompt`, `runbook` and `case` are the plain SHA-256 of one file:

```
sha256sum agent/prompt.md RUNBOOK.md cases/practice/practice-01/case.json
```

`tools` covers all the Python files directly in `agent/tools/`. It is the SHA-256 of a
list with one line for each file, sorted by name: the name, a space, the file's own
SHA-256.

```
(cd agent/tools && export LC_ALL=C && for file in *.py; do
  echo "$file $(sha256sum "$file" | cut -d " " -f 1)"
done | sha256sum)
```

They match while the files are as they were at the attempt. `commit` in `details.json`
says which version that was, if `uncommitted_changes` is false.

To repeat the saved attempts on a fresh sensor, without AI: `make replay CASE=practice-01`
