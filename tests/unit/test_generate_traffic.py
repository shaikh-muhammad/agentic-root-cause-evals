import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from arc_sensor.replay import replay
from arc_sensor.store import Hardware, Store

GENERATOR = Path(__file__).parents[2] / "cases" / "generate_traffic.py"


def generate(out, seed=1):
    # A separate process in isolated mode, which cannot import arc_sensor.
    subprocess.run(
        [sys.executable, "-I", GENERATOR, "--seed", str(seed), "--out", out], check=True
    )
    return {
        str(p.relative_to(out)): p.read_bytes() for p in out.rglob("*") if p.is_file()
    }


@pytest.mark.req("R9")
def test_same_seed_gives_the_same_bytes(tmp_path):
    first = generate(tmp_path / "first")

    assert generate(tmp_path / "second") == first
    assert generate(tmp_path / "other", seed=2) != first


@pytest.mark.req("R9", "R10")
def test_demo_files_are_rebuilt_exactly_except_the_one_with_a_missing_piece(tmp_path):
    generate(tmp_path)
    with Store(tmp_path / "data", Hardware(10 * 1024 * 1024, 50)) as store:
        replay(store, tmp_path / "traffic" / "traffic.jsonl")
        by_name = {file["name"]: file for file in store.files()}

    assert set(by_name) == {p.name for p in (tmp_path / "originals").iterdir()}

    incomplete = by_name.pop("pump-readings.csv")
    assert (incomplete["complete"], incomplete["entropy"]) == (False, None)
    for name, file in by_name.items():
        rebuilt = tmp_path / "data" / "disk" / "files" / f"{file['id']}.bin"
        assert file["complete"] is True
        assert rebuilt.read_bytes() == (tmp_path / "originals" / name).read_bytes()
    assert by_name["impeller-design.enc"]["entropy"] == 8.00


@pytest.mark.parametrize(
    ("seed", "sha256"),
    [
        (1, "8e7c5019a2d083ba8b2bf1ae1035f1875d09f11e4185197328f3d0b1d243fad1"),
        (2, "f514ab9a5383564e1d512d6fb09e72729d656e97817c395561f3708d69ef9e68"),
    ],
)
def test_the_traffic_never_changes_and_every_source_in_it_is_listed(
    tmp_path, seed, sha256
):
    files = generate(tmp_path, seed)

    traffic = files["traffic/traffic.jsonl"]
    assert hashlib.sha256(traffic).hexdigest() == sha256
    sources = json.loads(files["traffic/sources.json"])
    assert {json.loads(line)["source"] for line in traffic.splitlines()} <= set(sources)
    for about in sources.values():
        assert about.keys() == {"name", "usual_per_second"}
