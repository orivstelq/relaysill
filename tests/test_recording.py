import json
from pathlib import Path

from relaysill.risk import Observation, Snapshot
from relaysill.scenarios import compare


def test_public_recording_agrees_with_engine():
    raw = Path("docs/demo/recording.json").read_text()
    assert all(
        word not in raw
        for word in ('"finance"', '"support"', "INV-58313", "Dock crew", "password", "credential")
    )
    fixture = json.loads(raw)
    assert fixture["failure"]["status"] == "Failed"
    for frame in ("earlier", "current"):
        data = fixture[frame]
        entities = {}
        for row in data["records"]:
            item = Observation(**{k: row[k] for k in Observation.__annotations__})
            records = entities.setdefault(item.kind, {})
            if item.entity not in records or records[item.entity].effective <= item.effective:
                records[item.entity] = item
        view = Snapshot(data["effective"], data["known"], entities)
        for variant in data["variants"]:
            assert compare(view, variant["baseline"]["pool"], variant["change"]) == variant
    assert Path("docs/desk.css").read_bytes() == Path("src/relaysill/static/desk.css").read_bytes()
