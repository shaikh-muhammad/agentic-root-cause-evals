import json
import subprocess
import sys
from pathlib import Path

import pytest
from arc_sensor.replay import replay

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
    replay(tmp_path / "traffic" / "traffic.jsonl", tmp_path / "data")

    files = json.loads((tmp_path / "data" / "files.json").read_text())
    by_name = {file["name"]: file for file in files}
    assert set(by_name) == {p.name for p in (tmp_path / "originals").iterdir()}

    incomplete = by_name.pop("pump-readings.csv")
    assert (incomplete["complete"], incomplete["entropy"]) == (False, None)
    for name, file in by_name.items():
        rebuilt = tmp_path / "data" / "files" / f"{file['id']}.bin"
        assert file["complete"] is True
        assert rebuilt.read_bytes() == (tmp_path / "originals" / name).read_bytes()
    assert by_name["impeller-design.enc"]["entropy"] == 8.00
