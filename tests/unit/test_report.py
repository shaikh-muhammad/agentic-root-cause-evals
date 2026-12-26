"""The sensor's side of reporting. None of the requirements covers it directly."""

import base64
import json
import urllib.error

import pytest
from arc_sensor import report
from arc_sensor.replay import replay


@pytest.fixture
def data_dir(tmp_path):
    piece = {
        "source": "10.0.0.1",
        "name": "notes.txt",
        "type": "text/plain",
        "piece": 1,
        "pieces": 1,
        "data": base64.b64encode(b"private words").decode(),
    }
    lines = [
        json.dumps({"time": f"2026-12-25T09:00:{n:02d}Z", "file_id": str(n), **piece})
        for n in range(40)
    ]
    (tmp_path / "traffic.jsonl").write_text("\n".join(lines))
    replay(tmp_path / "traffic.jsonl", tmp_path / "data")
    return tmp_path / "data"


def test_report_holds_the_files_and_the_last_log_lines_but_no_contents(data_dir):
    sent = report.build_report("sensor-01", "Wing Factory", data_dir)

    assert set(sent) == {"id", "name", "version", "files", "logs"}
    assert sent["files"] == json.loads((data_dir / "files.json").read_text())
    # 40 files started, 40 complete, and one line at the end.
    assert [log["id"] for log in sent["logs"]] == [
        f"log-{n:04d}" for n in range(32, 82)
    ]
    assert sent["logs"][-1] == {
        "id": "log-0081",
        "time": "2026-12-25T09:00:39Z",
        "level": "INFO",
        "message": "replay finished: 40 files",
    }
    assert "private words" not in json.dumps(sent)
    assert base64.b64encode(b"private words").decode() not in json.dumps(sent)


def test_sensor_keeps_reporting_while_the_api_is_down(data_dir, monkeypatch, capsys):
    class Stop(Exception):
        pass

    outcomes = [
        None,
        urllib.error.URLError("refused"),
        TimeoutError("timed out"),
        None,
        Stop,
    ]
    sent = []

    def send(url, body):
        sent.append(body)
        outcome = outcomes[len(sent) - 1]
        if outcome is not None:
            raise outcome

    monkeypatch.setattr(report, "send", send)
    monkeypatch.setattr(report.time, "sleep", lambda seconds: None)

    with pytest.raises(Stop):
        report.keep_reporting("http://api:8001", "sensor-01", "Wing Factory", data_dir)

    assert len(sent) == 5
    assert all(body == sent[0] for body in sent)
    printed = capsys.readouterr().out.splitlines()
    assert [line.split(",")[0] for line in printed] == [
        "reporting works",
        "reporting failed",
        "reporting works",
    ]
