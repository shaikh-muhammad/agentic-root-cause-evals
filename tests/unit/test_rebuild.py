import base64
import json

import pytest
from arc_sensor import __main__ as cli
from arc_sensor.replay import replay


def piece(number, total, data, *, file_id="f1", source="10.0.0.1", name="notes.txt"):
    return {
        "source": source,
        "file_id": file_id,
        "name": name,
        "type": "text/plain",
        "piece": number,
        "pieces": total,
        "data": base64.b64encode(data).decode(),
    }


class Sensor:
    def __init__(self, folder):
        self.traffic_file = folder / "traffic.jsonl"
        self.data_dir = folder / "sensor" / "data"

    def replay(self, *pieces):
        lines = [
            json.dumps({"time": f"2026-12-25T09:00:{second:02d}Z", **p})
            for second, p in enumerate(pieces)
        ]
        self.traffic_file.write_text("\n".join(lines) + "\n")
        replay(self.traffic_file, self.data_dir)

    @property
    def files(self):
        return json.loads((self.data_dir / "files.json").read_text())

    @property
    def warnings(self):
        lines = (self.data_dir / "sensor.log").read_text().splitlines()
        return [line for line in lines if " WARNING " in line]

    def content(self, file_id):
        return (self.data_dir / "files" / f"{file_id}.bin").read_bytes()


@pytest.fixture
def sensor(tmp_path):
    return Sensor(tmp_path)


@pytest.mark.req("R9")
@pytest.mark.parametrize("order", [(1, 2, 3), (3, 1, 2)], ids=["in", "out of"])
def test_file_is_rebuilt_from_pieces_in_and_out_of_order(sensor, order):
    data = {1: b"aa", 2: b"bb", 3: b"c"}

    sensor.replay(*(piece(n, 3, data[n]) for n in order))

    assert sensor.content("file-0001") == b"aabbc"
    assert sensor.files == [
        {
            "id": "file-0001",
            "name": "notes.txt",
            "type": "text/plain",
            "size": 5,
            "complete": True,
            "entropy": 1.52,
        }
    ]
    assert sensor.warnings == []


@pytest.mark.req("R9")
def test_mixed_files_are_kept_apart_and_numbered_by_first_appearance(sensor):
    sensor.replay(
        piece(2, 2, b"B2", file_id="b"),
        piece(1, 2, b"A1", file_id="a"),
        piece(1, 2, b"B1", file_id="b"),
        piece(2, 2, b"A2", file_id="a"),
    )

    assert [f["id"] for f in sensor.files] == ["file-0001", "file-0002"]
    assert sensor.content("file-0001") == b"B1B2"
    assert sensor.content("file-0002") == b"A1A2"


@pytest.mark.req("R9")
def test_same_file_id_from_two_sources_is_two_files(sensor):
    sensor.replay(
        piece(1, 1, b"one", source="10.0.0.1"),
        piece(1, 1, b"two", source="10.0.0.2"),
    )

    assert sensor.content("file-0001") == b"one"
    assert sensor.content("file-0002") == b"two"


@pytest.mark.req("R9")
def test_empty_file_is_complete(sensor):
    sensor.replay(piece(1, 1, b""))

    [file] = sensor.files
    assert (file["size"], file["complete"], file["entropy"]) == (0, True, 0.0)


@pytest.mark.req("R9")
def test_identical_duplicate_is_ignored(sensor):
    sensor.replay(piece(1, 2, b"aa"), piece(1, 2, b"aa"), piece(2, 2, b"bb"))

    assert sensor.content("file-0001") == b"aabb"
    assert sensor.files[0]["size"] == 4
    assert sensor.warnings == []


@pytest.mark.req("R9")
def test_identical_duplicate_does_not_stand_in_for_a_missing_piece(sensor):
    sensor.replay(piece(1, 2, b"aa"), piece(1, 2, b"aa"))

    assert sensor.files[0]["complete"] is False


@pytest.mark.req("R9")
@pytest.mark.parametrize("position", [1, 2], ids=["before", "after"])
def test_conflicting_duplicate_keeps_the_first_and_warns(sensor, position):
    """The duplicate arrives before or after the file is complete."""
    pieces = [piece(1, 2, b"aa"), piece(2, 2, b"bb")]
    pieces.insert(position, piece(1, 2, b"XX"))

    sensor.replay(*pieces)

    assert sensor.content("file-0001") == b"aabb"
    [warning] = sensor.warnings
    assert "file-0001 piece 1 arrived again with different data" in warning


@pytest.mark.req("R9")
@pytest.mark.parametrize("missing", [1, 2, 3], ids=["first", "middle", "last"])
def test_missing_piece_makes_the_file_incomplete_without_entropy(sensor, missing):
    sensor.replay(*(piece(n, 3, b"ab") for n in (1, 2, 3) if n != missing))

    [file] = sensor.files
    assert file["complete"] is False
    assert file["entropy"] is None
    assert file["size"] == 4
    assert list((sensor.data_dir / "files").iterdir()) == []
    [warning] = sensor.warnings
    assert "file-0001 incomplete: 2 of 3 pieces received" in warning


@pytest.mark.req("R9")
@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(piece(2, 2, b"bb", name="other.txt"), id="different name"),
        pytest.param(piece(2, 3, b"bb"), id="different total"),
        pytest.param(piece(0, 2, b"bb"), id="number too low"),
        pytest.param(piece(3, 2, b"bb"), id="number too high"),
    ],
)
def test_piece_that_does_not_fit_is_ignored_with_a_warning(sensor, bad):
    sensor.replay(piece(1, 2, b"aa"), bad)

    assert sensor.files[0]["complete"] is False
    assert sensor.files[0]["size"] == 2
    assert "ignored" in sensor.warnings[0]


@pytest.mark.req("R9")
def test_hostile_file_name_is_kept_as_text_and_never_used_as_a_path(sensor, tmp_path):
    names = ["../../etc/passwd", "../../../escaped.txt", str(tmp_path / "escaped.txt")]

    sensor.replay(
        *(piece(1, 1, b"x", file_id=str(i), name=n) for i, n in enumerate(names))
    )

    assert [f["name"] for f in sensor.files] == names
    written = {str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*") if p.is_file()}
    assert written == {
        "traffic.jsonl",
        "sensor/data/files.json",
        "sensor/data/sensor.log",
        "sensor/data/files/file-0001.bin",
        "sensor/data/files/file-0002.bin",
        "sensor/data/files/file-0003.bin",
    }


@pytest.mark.req("R9", "R10")
def test_same_traffic_replayed_twice_prints_identical_output(
    sensor, monkeypatch, capsys
):
    monkeypatch.setattr(cli, "DATA_DIR", sensor.data_dir)
    outputs = []
    for _ in range(2):
        sensor.replay(
            piece(2, 2, b"bb", file_id="b"),
            piece(1, 3, b"aa", file_id="a"),
            piece(1, 2, b"cc", file_id="b"),
            piece(1, 2, b"XX", file_id="b"),
        )
        cli.main(["files"])
        cli.main(["logs"])
        outputs.append(capsys.readouterr().out)

    assert outputs[0] == outputs[1]
    log_ids = [
        line.split()[0] for line in outputs[0].splitlines() if line.startswith("log-")
    ]
    assert log_ids == [f"log-{n:04d}" for n in range(1, len(log_ids) + 1)]
    assert "log-0001 2026-12-25T09:00:00Z INFO file-0001 started" in outputs[0]
