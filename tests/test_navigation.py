from __future__ import annotations

import json
from pathlib import Path

from signal_swc_tool.cli import main


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
DBC = EXAMPLES / "demo.dbc"

MULTIPLEXED_DBC = """VERSION ""

NS_ :

BS_:

BU_: NODE_A NODE_B

BO_ 200 Mux_Message: 8 NODE_A
 SG_ Mux_Selector M : 0|8@1+ (1,0) [0|255] "" NODE_B
 SG_ Mux_Value m0 : 8|16@1+ (1,0) [0|65535] "" NODE_B
"""

NO_NODES_DBC = """VERSION ""

BO_ 300 Orphan_Message: 8 Vector__XXX
 SG_ Orphan_Signal : 0|8@1+ (1,0) [0|255] "" Vector__XXX
"""


def _scaffold(dbc: Path, directory: Path) -> tuple[Path, Path]:
    model = directory / "scaffold_model.json"
    mapping = directory / "scaffold_mapping.yaml"
    assert main(
        [
            "scaffold",
            "--dbc",
            str(dbc),
            "--model-output",
            str(model),
            "--mapping-output",
            str(mapping),
        ]
    ) == 0
    return model, mapping


def test_inspect_reports_demo_contents(capsys):
    assert main(["inspect", "--dbc", str(DBC)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["schema"] == "signal-swc-inspection-v1"
    assert result["dbc"] == "demo.dbc"
    assert result["summary"] == {
        "blockers": 0,
        "convertible": True,
        "messages": 2,
        "nodes": 2,
        "signals": 2,
    }
    assert [node["name"] for node in result["nodes"]] == ["ECU_ALPHA", "ECU_BETA"]
    assert result["nodes"][0] == {
        "name": "ECU_ALPHA",
        "rx_signals": 1,
        "tx_messages": 1,
    }
    sensor = result["messages"][1]
    assert sensor["name"] == "Sensor_Data"
    assert sensor["frame_id"] == "0x64"
    assert sensor["extended"] is False
    assert sensor["fd"] is False
    assert sensor["length"] == 8
    assert sensor["senders"] == ["ECU_ALPHA"]
    assert sensor["cycle_time_ms"] is None
    assert sensor["send_type"] is None
    assert sensor["multiplexed"] is False
    measurement = sensor["signals"][0]
    assert measurement["name"] == "Measurement"
    assert measurement["receivers"] == ["ECU_BETA"]
    assert measurement["start"] == 0
    assert measurement["length"] == 16
    assert measurement["scale"] == 0.1
    assert result["blockers"] == []


def test_inspect_flags_multiplexed_messages(tmp_path, capsys):
    dbc = tmp_path / "multiplexed.dbc"
    dbc.write_text(MULTIPLEXED_DBC, encoding="utf-8")
    assert main(["inspect", "--dbc", str(dbc)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["summary"]["convertible"] is False
    codes = {blocker["code"] for blocker in result["blockers"]}
    assert "DBC007" in codes
    assert result["messages"][0]["multiplexed"] is True


def test_inspect_rejects_unloadable_input(tmp_path, capsys):
    bogus = tmp_path / "not_a_database.dbc"
    bogus.write_text("this is not a DBC file\n", encoding="utf-8")
    assert main(["inspect", "--dbc", str(bogus)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "DBC input could not be loaded" in captured.err
    assert "Traceback" not in captured.err
    assert str(tmp_path) not in captured.err


def test_scaffold_output_passes_validate_and_run(tmp_path):
    model, mapping = _scaffold(DBC, tmp_path)
    args = ["--dbc", str(DBC), "--model", str(model), "--mapping", str(mapping)]
    assert main(["validate", *args]) == 0
    output = tmp_path / "output"
    assert main(["run", *args, "--output-dir", str(output)]) == 0
    assert (output / "System.arxml").is_file()


def test_scaffold_refuses_to_overwrite_outputs(tmp_path, capsys):
    model = tmp_path / "scaffold_model.json"
    mapping = tmp_path / "scaffold_mapping.yaml"
    mapping.write_bytes(b"hand-edited mapping\n")
    assert main(
        [
            "scaffold",
            "--dbc",
            str(DBC),
            "--model-output",
            str(model),
            "--mapping-output",
            str(mapping),
        ]
    ) == 1
    assert "already exists" in capsys.readouterr().err
    assert mapping.read_bytes() == b"hand-edited mapping\n"
    assert not model.exists()


def test_navigation_survives_dbc_without_nodes(tmp_path, capsys):
    dbc = tmp_path / "no_nodes.dbc"
    dbc.write_text(NO_NODES_DBC, encoding="utf-8")
    assert main(["inspect", "--dbc", str(dbc)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["nodes"] == []
    assert result["summary"]["nodes"] == 0
    assert "DBC has no nodes" in result["notes"]

    model, mapping = _scaffold(dbc, tmp_path)
    exit_code = main(
        [
            "validate",
            "--dbc",
            str(dbc),
            "--model",
            str(model),
            "--mapping",
            str(mapping),
        ]
    )
    captured = capsys.readouterr()
    assert exit_code in (0, 1)
    assert "Traceback" not in captured.err
    assert "TypeError" not in captured.err


def test_navigation_outputs_are_deterministic(tmp_path, capsys):
    assert main(["inspect", "--dbc", str(DBC)]) == 0
    first_report = capsys.readouterr().out
    assert main(["inspect", "--dbc", str(DBC)]) == 0
    assert capsys.readouterr().out == first_report

    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()
    first_model, first_mapping = _scaffold(DBC, first_dir)
    second_model, second_mapping = _scaffold(DBC, second_dir)
    assert first_model.read_bytes() == second_model.read_bytes()
    assert first_mapping.read_bytes() == second_mapping.read_bytes()
