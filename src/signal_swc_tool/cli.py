"""Unified command line interface for strict Signal-to-SWC conversion."""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable

import cantools

from . import __version__
from .converter import Dbc2Arxml
from .diagnostics import PipelineDiagnosticError, portable_path
from .mapping import (
    ExplicitSwcMapping,
    SwcMappingError,
    SwcMappingValidationError,
    load_swc_mapping,
    validate_swc_mapping,
)
from .navigation import (
    NavigationError,
    build_dbc_inspection,
    build_scaffold,
    render_mapping_yaml,
)
from .report import (
    InventoryError,
    _write_atomic,
    build_mapping_report,
    render_inventory,
)
from .profile import ProfileError, StrictProfile, load_profile
from .validation import StrictArxmlValidationError, validate_arxml_strict


class CliError(ValueError):
    """A stable user-facing standalone CLI error."""


def _input_file(value: str | Path, label: str) -> Path:
    path = Path(value)
    if not path.is_file():
        raise CliError(f"{label} not found: {path.name}")
    return path


def _leaf_name(value: str, label: str, suffix: str) -> str:
    path = Path(value)
    if path.name != value or path.is_absolute() or not value.endswith(suffix):
        raise CliError(f"{label} must be a leaf filename ending in '{suffix}'")
    return value


def _validated_mapping(
    dbc_path: Path,
    model_path: Path,
    mapping_path: Path,
    profile: StrictProfile | None,
) -> ExplicitSwcMapping:
    mapping = load_swc_mapping(mapping_path)
    governed_ecus = (
        profile.governed_ecus
        if profile is not None
        else tuple(ecu.name for ecu in mapping.ecus)
    )
    result = validate_swc_mapping(
        mapping,
        dbc_path,
        model_path,
        governed_ecus=governed_ecus,
    )
    if result.expanded_unmapped_signals:
        raise CliError(
            "SWCMAP016 strict mode forbids migration-only unmapped signal sets"
        )
    return mapping


def _mapping_summary(mapping: ExplicitSwcMapping) -> dict[str, object]:
    mapped_identities = {
        (ecu.name, port.direction, port.identity.message, port.identity.signal)
        for ecu in mapping.ecus
        for swc in ecu.swcs
        for port in swc.ports
    }
    return {
        "schema": "signal-swc-validation-v1",
        "ecus": [ecu.name for ecu in mapping.ecus],
        "summary": {
            "ecus": len(mapping.ecus),
            "swcs": sum(len(ecu.swcs) for ecu in mapping.ecus),
            "ports": sum(
                len(swc.ports) for ecu in mapping.ecus for swc in ecu.swcs
            ),
            "mapped_signal_identities": len(mapped_identities),
            "mapped_runnables": sum(
                len(swc.runnables) for ecu in mapping.ecus for swc in ecu.swcs
            ),
            "unmapped_signals": sum(
                len(ecu.unmapped_signals) for ecu in mapping.ecus
            ),
            "unmapped_runnables": sum(
                len(ecu.unmapped_runnables) for ecu in mapping.ecus
            ),
            "unmapped_signal_sets": sum(
                len(ecu.unmapped_signal_sets) for ecu in mapping.ecus
            ),
        },
    }


def _render_json(value: object) -> bytes:
    return (json.dumps(value, indent=2, ensure_ascii=True) + "\n").encode("utf-8")


def _publish_or_print(content: bytes, output: str | None) -> None:
    if output is None:
        sys.stdout.buffer.write(content)
    else:
        _write_atomic(Path(output), content)


def _convert(
    dbc_path: Path,
    model_path: Path,
    mapping_path: Path,
    output_dir: Path,
    output_name: str,
    system_name: str,
    profile: StrictProfile | None,
) -> Path:
    mapping = _validated_mapping(dbc_path, model_path, mapping_path, profile)
    if profile is not None:
        profile.check(_mapping_summary(mapping)["summary"])
    converter = Dbc2Arxml(
        str(dbc_path),
        str(model_path),
        swc_mapping=mapping,
        system_name=system_name,
    )
    converter.convert()
    converter.report()
    converter.write(str(output_dir), output_name=output_name)
    return output_dir / output_name


def _report(
    dbc_path: Path,
    model_path: Path,
    mapping_path: Path,
    arxml_path: Path,
    profile: StrictProfile | None,
) -> bytes:
    report = build_mapping_report(
        dbc_path,
        model_path,
        mapping_path,
        arxml_path,
        governed_ecus=(profile.governed_ecus if profile is not None else None),
    )
    return render_inventory(report)


def _check_golden(content: bytes, golden: str | None) -> None:
    if golden is None:
        return
    golden_path = _input_file(golden, "golden report")
    expected = golden_path.read_bytes().replace(b"\r\n", b"\n")
    actual = content.replace(b"\r\n", b"\n")
    if actual != expected:
        raise CliError(
            f"strict parity report differs from golden '{golden_path.name}'"
        )


def _add_mapping_inputs(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dbc", required=True, help="input DBC file")
    parser.add_argument("--model", required=True, help="extracted SWC-model JSON")
    parser.add_argument("--mapping", required=True, help="explicit mapping sidecar YAML")
    parser.add_argument(
        "--profile",
        help="optional explicit strict-profile JSON with governed ECUs and counts",
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="signal-swc",
        description=(
            "Strict DBC-to-ARXML conversion driven only by an explicit "
            "Signal-to-SWC mapping"
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    inspect = commands.add_parser(
        "inspect", help="report DBC contents, routing, and conversion blockers"
    )
    inspect.add_argument("--dbc", required=True, help="input DBC file")
    inspect.add_argument("--output", help="optional JSON output path")

    scaffold = commands.add_parser(
        "scaffold", help="generate a reviewable SWC model and mapping from a DBC"
    )
    scaffold.add_argument("--dbc", required=True, help="input DBC file")
    scaffold.add_argument(
        "--model-output", required=True, help="SWC-model JSON output path"
    )
    scaffold.add_argument(
        "--mapping-output", required=True, help="mapping YAML output path"
    )

    validate = commands.add_parser(
        "validate", help="validate mapping schema, identities, routing, and coverage"
    )
    _add_mapping_inputs(validate)
    validate.add_argument("--output", help="optional JSON output path")

    convert = commands.add_parser(
        "convert", help="validate first, then generate strict ARXML and assumptions"
    )
    _add_mapping_inputs(convert)
    convert.add_argument("--output-dir", required=True)
    convert.add_argument("--output-name", default="System.arxml")
    convert.add_argument("--system-name", default="System")

    report = commands.add_parser(
        "report", help="generate normalized strict coverage and parity JSON"
    )
    _add_mapping_inputs(report)
    report.add_argument("--arxml", required=True)
    report.add_argument("--output", help="optional JSON output path")
    report.add_argument("--golden", help="optional golden report to check")

    run = commands.add_parser(
        "run", help="run validation, conversion, strict ARXML validation, and parity"
    )
    _add_mapping_inputs(run)
    run.add_argument("--output-dir", required=True)
    run.add_argument("--output-name", default="System.arxml")
    run.add_argument("--system-name", default="System")
    run.add_argument("--report-name", default="strict_parity.json")
    run.add_argument("--golden", help="optional golden report to check")

    arxml = commands.add_parser(
        "validate-arxml", help="strictly validate a generated ARXML file"
    )
    arxml.add_argument("--arxml", required=True)
    return parser


def _paths(args: argparse.Namespace) -> tuple[Path, Path, Path]:
    return (
        _input_file(args.dbc, "DBC input"),
        _input_file(args.model, "SWC-model input"),
        _input_file(args.mapping, "mapping input"),
    )


def _scaffold_command(args: argparse.Namespace) -> int:
    dbc_path = _input_file(args.dbc, "DBC input")
    model_output = Path(args.model_output)
    mapping_output = Path(args.mapping_output)
    for label, path in (
        ("scaffold model output", model_output),
        ("scaffold mapping output", mapping_output),
    ):
        if path.exists():
            raise CliError(f"{label} already exists: {path.name}")
    model, mapping, summary = build_scaffold(dbc_path)
    _write_atomic(model_output, _render_json(model))
    _write_atomic(mapping_output, render_mapping_yaml(mapping))
    blockers = str(summary["blockers"])
    if summary["blocker_codes"]:
        blockers += " (%s)" % ", ".join(summary["blocker_codes"])
    print(
        "Scaffold written: "
        f"ecus={summary['ecus']}, "
        f"swcs={summary['swcs']}, "
        f"ports_provided={summary['ports_provided']}, "
        f"ports_required={summary['ports_required']}, "
        f"unmapped_signals={summary['unmapped_signals']}, "
        f"safety_approvals_needed={summary['safety_approvals_needed']}, "
        f"conversion_blockers={blockers}."
    )
    if summary["safety_approvals_needed"]:
        print(
            f"{summary['safety_approvals_needed']} unmapped entries need a "
            "reviewable safety_approval_ref before validation passes."
        )
    print(
        "Edit the mapping, then run: signal-swc validate "
        f"--dbc {portable_path(dbc_path)} "
        f"--model {portable_path(model_output)} "
        f"--mapping {portable_path(mapping_output)}"
    )
    return 0


def _run_command(args: argparse.Namespace) -> int:
    profile = load_profile(getattr(args, "profile", None))
    if args.command == "inspect":
        dbc_path = _input_file(args.dbc, "DBC input")
        _publish_or_print(_render_json(build_dbc_inspection(dbc_path)), args.output)
        return 0

    if args.command == "scaffold":
        return _scaffold_command(args)

    if args.command == "validate":
        dbc_path, model_path, mapping_path = _paths(args)
        mapping = _validated_mapping(dbc_path, model_path, mapping_path, profile)
        result = _mapping_summary(mapping)
        if profile is not None:
            profile.check(result["summary"])
        _publish_or_print(_render_json(result), args.output)
        return 0

    if args.command == "convert":
        dbc_path, model_path, mapping_path = _paths(args)
        output_name = _leaf_name(args.output_name, "output name", ".arxml")
        arxml_path = _convert(
            dbc_path,
            model_path,
            mapping_path,
            Path(args.output_dir),
            output_name,
            args.system_name,
            profile,
        )
        print(f"Strict conversion passed: {portable_path(arxml_path)}")
        return 0

    if args.command == "report":
        dbc_path, model_path, mapping_path = _paths(args)
        arxml_path = _input_file(args.arxml, "ARXML input")
        content = _report(dbc_path, model_path, mapping_path, arxml_path, profile)
        if profile is not None:
            profile.check(json.loads(content)["summary"])
        _check_golden(content, args.golden)
        _publish_or_print(content, args.output)
        return 0

    if args.command == "run":
        dbc_path, model_path, mapping_path = _paths(args)
        output_name = _leaf_name(args.output_name, "output name", ".arxml")
        report_name = _leaf_name(args.report_name, "report name", ".json")
        output_dir = Path(args.output_dir)
        arxml_path = _convert(
            dbc_path,
            model_path,
            mapping_path,
            output_dir,
            output_name,
            args.system_name,
            profile,
        )
        validation = validate_arxml_strict(arxml_path)
        content = _report(dbc_path, model_path, mapping_path, arxml_path, profile)
        _check_golden(content, args.golden)
        report_path = output_dir / report_name
        _write_atomic(report_path, content)
        summary = json.loads(content)["summary"]
        if profile is not None:
            profile.check(summary)
        print(
            "Standalone strict pipeline passed: "
            f"warnings={validation.warning_count}, "
            f"identifiable={validation.identifiable_count}, "
            f"differences={summary['differences']}."
        )
        return 0

    if args.command == "validate-arxml":
        arxml_path = _input_file(args.arxml, "ARXML input")
        result = validate_arxml_strict(arxml_path)
        print(
            "Strict ARXML validation passed: "
            f"warnings={result.warning_count}, identifiable={result.identifiable_count}."
        )
        return 0

    raise CliError(f"unsupported command: {args.command}")


def _scrub(message: str, values: Iterable[object]) -> str:
    result = message
    for value in values:
        if value is None:
            continue
        raw = str(value)
        if not raw:
            continue
        result = result.replace(raw, Path(raw).name)
        result = result.replace(raw.replace("\\", "/"), Path(raw).name)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return _run_command(args)
    except (
        CliError,
        NavigationError,
        ProfileError,
        InventoryError,
        SwcMappingError,
        SwcMappingValidationError,
        PipelineDiagnosticError,
        StrictArxmlValidationError,
        OSError,
        ET.ParseError,
        json.JSONDecodeError,
        cantools.Error,
    ) as exc:
        print(_scrub(str(exc), vars(args).values()), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
