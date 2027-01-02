# Install and run

Everything runs in containers on your own computer. **You need no AI account.** Only the
recording of new tries needs one, and it is not part of this page.

## What you need

- Git, Make, and Docker with Compose
- 64-bit Linux on an ARM processor: see [what was tested](#what-was-tested)
- the free ports 3000 and 8000
- 10 GB of free disk, and 3 GB of free memory for all the tests. The app alone needs much less

Use only one copy of the project at a time. Two copies would share the same containers.

## 1. Get the project

```sh
git clone https://github.com/shaikh-muhammad/agentic-root-cause-evals.git
cd agentic-root-cause-evals
```

Downloads the project with its whole history. The search for secrets in step 5 needs all of it.

## 2. Check your computer

```sh
make doctor
```

Looks at Docker, the two ports, the memory and the disk. Every line should say `OK`. `WARN` means
that it can still work, and `FAIL` that it can't. Run it before you start the app, because the app
itself uses the two ports.

## 3. Download and build

```sh
make setup
```

Downloads and builds everything, once. Only the check for known problems in packages uses
the internet later, and only if you ask for it.

## 4. Start it and look around

```sh
make start
```

Starts two simulated sensors and the console. Open http://127.0.0.1:3000 and sign in as
`engineer` with the password `engineer-demo`. The sign-in page shows both demo users.

```sh
make break FAULT=entropy
```

Breaks the first sensor. All its checks stay OK, but on its files page `rotor-assembly.enc`
gets a score that is too low, and no alert. `FAULT` can also be `disk`, `traffic`, `connection`,
`certificate` or `upgrade`.

```sh
make clean
```

Removes the sensors and their data, so that the next step starts with healthy ones.

## 5. Run the tests

```sh
make test-smoke
```

The shortest test: the app starts, a user signs in, and one file has the right score.

```sh
make check
```

Almost all tests, and a check that the results in `README.md` are right. It ends without an error
if everything passed. It also writes the time of the run into two files in `report/`, so Git shows
them as changed. [report/test-summary.md](report/test-summary.md) lists every test type.

## 6. Check the AI's work

```sh
make replay CASE=case-22
```

Repeats the saved tries at case 22 on fresh sensors, without AI, and grades them again. It
fails if a result differs from the saved one. Any case from `case-01` to `case-45` works.

```sh
make test-results
```

Calculates every published result again from the saved files, and fails if one differs.

```sh
make gate
```

Compares the saved tries with the release limits. It says `BLOCKED`, and then Make reports
an error. That is right: the AI missed the limits.

## 7. Stop and clean up

```sh
make stop
```

Stops the app and keeps its data. `make start` goes on from there.

```sh
make clean
```

Removes the containers, the sensors and their data. The images stay, and so do all saved results.

```sh
docker image rm $(docker image ls -q 'agentic-root-cause-evals-*')
```

Removes the images of this project, and no others. Then you can delete the folder. Docker also
keeps a build cache, which all your projects share, so this page does not touch it.

## What it needs

| | Measured |
| --- | --- |
| `make setup` | 1 minute 10 seconds on a new machine at GitHub. With a slower connection, it takes longer |
| Disk | about 6.7 GB for the images, and the build cache of Docker on top. The project itself needs 35 MB |
| Memory of the running app | about 240 MB |
| Memory of the tests | `make check` used up to 2 GB more than before it started |
| `make start` | 9 seconds |
| `make test-smoke` | 10 seconds |
| `make replay CASE=case-22` | 1 minute 40 seconds |
| `make check` | 18 minutes on the computer below, and 12 to 15 minutes at GitHub |

## What was tested

On 2 January 2027, with every command of this page except the one that removes the images:

- Ubuntu 26.04 on ARM (`aarch64`), a virtual machine with 4 processor cores and 7.2 GB of memory,
  Docker 29.10.2 and Compose 5.8.1. Docker had the parts of the images already.

GitHub runs `make setup` and `make check` for every pull request, on a new machine with Ubuntu 24.04
on ARM.

It was not tested on Windows, on macOS or on an Intel or AMD processor.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| `FAIL  port 3000 is in use`, or 8000 | Is the app running already? Then `make stop`. Otherwise stop the other program: `ss -ltnp "sport = :3000"` shows which one it is |
| `FAIL  Docker is installed, but the daemon cannot be reached` | Start Docker. If it runs, your user may not be allowed to use it: see [Docker's instructions](https://docs.docker.com/engine/install/linux-postinstall/) |
| `WARN` at the memory, or a test that stops without a reason | Close other programs. The tests need more memory than the app |
| `uname -m` says `x86_64`, and not `aarch64` | This is an Intel or AMD processor. The setup has the files for it, but nobody has tested it. The comparison of pictures is skipped there |
