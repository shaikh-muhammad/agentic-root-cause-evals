import pytest
from arc_sensor import __main__ as cli
from sensor_kit import piece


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
            "alert": None,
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
    assert [p.name for p in (sensor.store.disk / "files").iterdir()] == [
        "file-0001.part"
    ]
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
    written = {
        str(p.relative_to(tmp_path))
        for p in tmp_path.rglob("*")
        if p.is_file() and p.parent.name != "state"
    }
    assert written == {
        "traffic.jsonl",
        "sensor/data/disk/files/file-0001.bin",
        "sensor/data/disk/files/file-0002.bin",
        "sensor/data/disk/files/file-0003.bin",
    }


@pytest.mark.req("R9", "R10")
def test_same_traffic_in_two_fresh_sensors_prints_identical_output(
    new_sensor, monkeypatch, capsys
):
    monkeypatch.setenv("ARC_DISK_SIZE", "10000")
    monkeypatch.setenv("ARC_REAL_CAPACITY", "5")
    outputs = []
    for name in ("first", "second"):
        sensor = new_sensor(name)
        monkeypatch.setattr(cli, "DATA_DIR", sensor.data_dir)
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
