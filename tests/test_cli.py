from __future__ import annotations

import json
from pathlib import Path

from signal_swc_tool.cli import main


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
DBC = EXAMPLES / "demo.dbc"
MODEL = EXAMPLES / "swc_model.json"
MAPPING = EXAMPLES / "mapping.yaml"
PROFILE = EXAMPLES / "strict-profile.json"


def _inputs() -> list[str]:
    return [
        "--dbc",
        str(DBC),
        "--model",
        str(MODEL),
        "--mapping",
        str(MAPPING),
        "--profile",
        str(PROFILE),
    ]


def test_validate_reports_synthetic_mapping(capsys):
    assert main(["validate", *_inputs()]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["ecus"] == ["ecu_alpha", "ecu_beta"]
    assert result["summary"] == {
        "ecus": 2,
        "swcs": 2,
        "ports": 4,
        "mapped_signal_identities": 4,
        "mapped_runnables": 4,
        "unmapped_signals": 0,
        "unmapped_runnables": 0,
        "unmapped_signal_sets": 0,
    }


def test_complete_pipeline_is_repeatable(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    common = [
        *_inputs(),
        "--system-name",
        "DemoSystem",
        "--output-name",
        "DemoSystem.arxml",
    ]
    assert main(["run", *common, "--output-dir", str(first)]) == 0
    assert main(["run", *common, "--output-dir", str(second)]) == 0

    names = (
        "DemoSystem.arxml",
        "DemoSystem.arxml.assumptions.md",
        "strict_parity.json",
    )
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes()
    report = json.loads((first / "strict_parity.json").read_text(encoding="utf-8"))
    assert report["summary"]["differences"] == 0
    assert "<SHORT-NAME>DemoSystem</SHORT-NAME>" in (
        first / "DemoSystem.arxml"
    ).read_text(encoding="utf-8")


def test_individual_convert_report_and_validate_arxml_commands(tmp_path):
    output = tmp_path / "output"
    arxml = output / "DemoSystem.arxml"
    report = output / "report.json"
    assert main(
        [
            "convert",
            *_inputs(),
            "--system-name",
            "DemoSystem",
            "--output-name",
            arxml.name,
            "--output-dir",
            str(output),
        ]
    ) == 0
    assert main(["validate-arxml", "--arxml", str(arxml)]) == 0
    assert main(
        ["report", *_inputs(), "--arxml", str(arxml), "--output", str(report)]
    ) == 0
    assert json.loads(report.read_text(encoding="utf-8"))["differences"] == []


def test_invalid_mapping_preserves_existing_outputs(tmp_path, capsys):
    mapping = tmp_path / "invalid.yaml"
    mapping.write_text(
        MAPPING.read_text(encoding="utf-8").replace(
            "signal: Measurement", "signal: UnknownSignal", 1
        ),
        encoding="utf-8",
    )
    output = tmp_path / "output"
    output.mkdir()
    arxml = output / "System.arxml"
    assumptions = output / "System.arxml.assumptions.md"
    report = output / "strict_parity.json"
    arxml.write_bytes(b"existing-arxml\n")
    assumptions.write_bytes(b"existing-assumptions\n")
    report.write_bytes(b"existing-report\n")

    args = _inputs()
    args[args.index(str(MAPPING))] = str(mapping)
    assert main(["run", *args, "--output-dir", str(output)]) == 1
    assert "SWCMAP008" in capsys.readouterr().err
    assert arxml.read_bytes() == b"existing-arxml\n"
    assert assumptions.read_bytes() == b"existing-assumptions\n"
    assert report.read_bytes() == b"existing-report\n"


def test_output_names_cannot_escape_output_directory(tmp_path, capsys):
    assert main(
        [
            "convert",
            *_inputs(),
            "--output-dir",
            str(tmp_path),
            "--output-name",
            "../escaped.arxml",
        ]
    ) == 1
    assert "leaf filename" in capsys.readouterr().err
    assert not (tmp_path.parent / "escaped.arxml").exists()


def test_profile_count_drift_fails_before_output(tmp_path, capsys):
    profile = tmp_path / "wrong-profile.json"
    raw = json.loads(PROFILE.read_text(encoding="utf-8"))
    raw["expected_summary"]["ports"] = 5
    profile.write_text(json.dumps(raw), encoding="utf-8")
    output = tmp_path / "output"
    args = _inputs()
    args[args.index(str(PROFILE))] = str(profile)

    assert main(["run", *args, "--output-dir", str(output)]) == 1
    assert "expected summary.ports=5" in capsys.readouterr().err
    assert not output.exists()
