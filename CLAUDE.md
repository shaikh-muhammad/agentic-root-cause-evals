# Working rules

Read REQUIREMENTS.md and DECISIONS.md first. Where they differ, DECISIONS.md
wins.

- Work on one task at a time. Show a short plan and wait for approval before
  changing files.
- Never edit anything covered by a freeze tag. If something must change, stop
  and ask.
- Never weaken an acceptance check to make a repair pass. Report the mismatch.
- Never import the sensor's entropy code into the acceptance suite.
- Never delete, overwrite or hand-edit a file in `results/`.
- Never commit or push unless I say so. Never create, print or commit a key.
- Record the model name, version and date with every attempt.
- Work only inside this project folder.
- Keep changes to the files named in the prompt.
- Report the exact commands you ran, with their raw output.
- Stop and ask if something is unclear.

# Shipping

When I write "ship: <message>", I approve one commit and one push to the
current day branch. Do these steps in order and show the raw output:

1. Run `make clean`, then `make check`. Stop if either fails.
2. Run `git status --short -uall`. Stop if it lists a file that this task did
   not create or change.
3. Commit everything with that message.
4. Run the secret scan. Stop if it finds anything:
   `docker run --rm -v "$PWD":/repo:ro ghcr.io/gitleaks/gitleaks:v8.30.1 git --redact --no-banner /repo`
5. Push the branch, then run `gh pr checks --watch`.

Never ship to main. Never merge, amend or force-push.
