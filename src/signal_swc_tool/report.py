"""Deterministic strict coverage and parity reporting."""

from __future__ import annotations

import json
import os
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable

from .mapping import (
    ExplicitSwcMapping,
    PortMapping,
    load_swc_mapping,
    validate_swc_mapping,
)


class InventoryError(Exception):
    """A stable, path-scrubbed report failure."""


def _short_name(element: ET.Element, ns: dict[str, str]) -> str:
    return element.findtext("a:SHORT-NAME", default="", namespaces=ns)


def _ref_name(element: ET.Element, tag: str, ns: dict[str, str]) -> str:
    value = element.findtext(f"a:{tag}", default="", namespaces=ns)
    return value.rsplit("/", 1)[-1]


def _swc_key(ecu_name: str, swc_name: str) -> str:
    return f"{ecu_name.lower()}/{swc_name}"


def _port_key(ecu_name: str, swc_name: str, port: PortMapping) -> str:
    return "/".join(
        (
            _swc_key(ecu_name, swc_name),
            port.direction,
            port.identity.message,
            port.identity.signal,
        )
    )


def _explicit_snapshot(mapping: ExplicitSwcMapping) -> dict[str, dict[str, Any]]:
    snapshot: dict[str, dict[str, Any]] = {
        name: {} for name in ("swcs", "ports", "interfaces", "runnables", "events")
    }
    for ecu in mapping.ecus:
        for swc in ecu.swcs:
            swc_key = _swc_key(ecu.name, swc.name)
            snapshot["swcs"][swc_key] = swc.arxml_short_name
            for port in swc.ports:
                key = _port_key(ecu.name, swc.name, port)
                snapshot["ports"][key] = port.name
                snapshot["interfaces"][key] = port.interface
            for runnable in swc.runnables:
                key = f"{swc_key}/{runnable.function}"
                snapshot["runnables"][key] = runnable.function
                if runnable.trigger == "init":
                    event = {"name": f"IE_{runnable.function}", "type": "init"}
                elif runnable.trigger == "periodic":
                    event = {
                        "name": f"TE_{runnable.function}_{runnable.period_ms}ms",
                        "period_seconds": str(runnable.period_ms / 1000.0),
                        "type": "timing",
                    }
                else:
                    event = {
                        "name": f"DE_{runnable.function}",
                        "type": "data-received",
                    }
                snapshot["events"][key] = event
    return snapshot


def _actual_snapshot(
    mapping: ExplicitSwcMapping,
    arxml_path: Path,
) -> tuple[dict[str, dict[str, Any]], int]:
    root = ET.parse(arxml_path).getroot()
    namespace = root.tag.split("}", 1)[0].removeprefix("{")
    ns = {"a": namespace}
    snapshot: dict[str, dict[str, Any]] = {
        name: {} for name in ("swcs", "ports", "interfaces", "runnables", "events")
    }

    mapped_swcs = {
        swc.arxml_short_name: (ecu.name, swc)
        for ecu in mapping.ecus
        for swc in ecu.swcs
    }
    for swc_element in root.findall(".//a:APPLICATION-SW-COMPONENT-TYPE", ns):
        arxml_name = _short_name(swc_element, ns)
        mapped = mapped_swcs.get(arxml_name)
        if mapped is None:
            swc_key = f"unexpected/{arxml_name}"
            port_lookup: dict[tuple[str, str], PortMapping] = {}
        else:
            ecu_name, swc = mapped
            swc_key = _swc_key(ecu_name, swc.name)
            port_lookup = {
                (port.direction, port.name): port for port in swc.ports
            }
        snapshot["swcs"][swc_key] = arxml_name

        for direction, tag, ref_tag in (
            ("provided", "P-PORT-PROTOTYPE", "PROVIDED-INTERFACE-TREF"),
            ("required", "R-PORT-PROTOTYPE", "REQUIRED-INTERFACE-TREF"),
        ):
            for port_element in swc_element.findall(f"a:PORTS/a:{tag}", ns):
                port_name = _short_name(port_element, ns)
                interface = _ref_name(port_element, ref_tag, ns)
                port = port_lookup.get((direction, port_name))
                if port is None or mapped is None:
                    key = f"{swc_key}/{direction}/unexpected-port/{port_name}"
                else:
                    key = _port_key(mapped[0], mapped[1].name, port)
                snapshot["ports"][key] = port_name
                snapshot["interfaces"][key] = interface

        for runnable in swc_element.findall(".//a:RUNNABLE-ENTITY", ns):
            name = _short_name(runnable, ns)
            snapshot["runnables"][f"{swc_key}/{name}"] = name

        for kind, tag in (("init", "INIT-EVENT"), ("timing", "TIMING-EVENT")):
            for event in swc_element.findall(f".//a:{tag}", ns):
                runnable = _ref_name(event, "START-ON-EVENT-REF", ns)
                row = {
                    "name": _short_name(event, ns),
                    "type": kind,
                }
                if kind == "timing":
                    row["period_seconds"] = event.findtext(
                        "a:PERIOD", default="", namespaces=ns
                    )
                snapshot["events"][f"{swc_key}/{runnable}"] = row

    interface_count = len(
        root.findall(".//a:SENDER-RECEIVER-INTERFACE", ns)
    )
    return snapshot, interface_count


def compare_parity_snapshots(
    actual: dict[str, dict[str, Any]],
    explicit: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], ...]:
    """Return one stable difference per normalized semantic object."""

    singular = {
        "events": "event",
        "interfaces": "interface",
        "ports": "port",
        "runnables": "runnable",
        "swcs": "swc",
    }
    differences: list[dict[str, Any]] = []
    for category in sorted(singular):
        actual_rows = actual.get(category, {})
        explicit_rows = explicit.get(category, {})
        for key in sorted(set(actual_rows) | set(explicit_rows)):
            actual_value = actual_rows.get(key)
            explicit_value = explicit_rows.get(key)
            if actual_value != explicit_value:
                differences.append(
                    {
                        "category": singular[category],
                        "object": key,
                        "actual": actual_value,
                        "explicit": explicit_value,
                    }
                )
    return tuple(differences)


def build_mapping_report(
    dbc_path: Path,
    model_path: Path,
    mapping_path: Path,
    arxml_path: Path,
    *,
    governed_ecus: Iterable[str] | None = None,
) -> dict[str, Any]:
    mapping = load_swc_mapping(mapping_path)
    scope = tuple(governed_ecus or (ecu.name for ecu in mapping.ecus))
    result = validate_swc_mapping(
        mapping,
        dbc_path,
        model_path,
        governed_ecus=scope,
    )
    if result.expanded_unmapped_signals:
        raise InventoryError(
            "SWCMAP016 strict parity forbids migration-only unmapped signal sets"
        )

    actual, interface_count = _actual_snapshot(mapping, arxml_path)
    explicit = _explicit_snapshot(mapping)
    differences = compare_parity_snapshots(actual, explicit)
    coverage: list[dict[str, Any]] = []
    unmapped_signals: list[dict[str, Any]] = []
    for ecu in mapping.ecus:
        mapped = {
            (port.direction, port.identity)
            for swc in ecu.swcs
            for port in swc.ports
        }
        coverage.append(
            {
                "ecu": ecu.name,
                "swcs": len(ecu.swcs),
                "port_bindings": sum(len(swc.ports) for swc in ecu.swcs),
                "mapped_provided_signals": sum(
                    direction == "provided" for direction, _ in mapped
                ),
                "mapped_required_signals": sum(
                    direction == "required" for direction, _ in mapped
                ),
                "unmapped_provided_signals": sum(
                    item.direction == "provided" for item in ecu.unmapped_signals
                ),
                "unmapped_required_signals": sum(
                    item.direction == "required" for item in ecu.unmapped_signals
                ),
                "mapped_runnables": sum(len(swc.runnables) for swc in ecu.swcs),
                "unmapped_runnables": len(ecu.unmapped_runnables),
            }
        )
        for item in ecu.unmapped_signals:
            row = {
                "ecu": ecu.name,
                "direction": item.direction,
                "message": item.identity.message,
                "signal": item.identity.signal,
                "disposition": item.disposition,
            }
            if item.safety_approval_ref is not None:
                row["safety_approval_ref"] = item.safety_approval_ref
            unmapped_signals.append(row)

    return {
        "schema": "signal-swc-strict-parity-v1",
        "mode": "strict",
        "inputs": {
            "dbc": dbc_path.name,
            "swc_model": model_path.name,
            "swc_mapping": mapping_path.name,
            "arxml": arxml_path.name,
        },
        "summary": {
            "ecus": len(mapping.ecus),
            "swcs": len(actual["swcs"]),
            "ports": len(actual["ports"]),
            "interfaces": interface_count,
            "runnables": len(actual["runnables"]),
            "events": len(actual["events"]),
            "mapped_signal_identities": sum(
                row["mapped_provided_signals"] + row["mapped_required_signals"]
                for row in coverage
            ),
            "unmapped_signals": len(unmapped_signals),
            "unmapped_runnables": sum(row["unmapped_runnables"] for row in coverage),
            "differences": len(differences),
        },
        "coverage": coverage,
        "unmapped_signals": unmapped_signals,
        "differences": list(differences),
    }


def render_inventory(inventory: dict[str, Any]) -> bytes:
    return (json.dumps(inventory, indent=2, ensure_ascii=True) + "\n").encode("utf-8")


def _write_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
