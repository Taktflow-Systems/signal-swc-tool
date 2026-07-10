"""Deterministic DBC navigation: inspection reports and mapping scaffolds.

Navigation is read-only guidance for users approaching an unknown DBC.  It
mirrors the exact rejection conditions of the strict pipeline without
activating them; validate and convert remain the only authorities on what
is accepted.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import re
from typing import Any

import cantools
import yaml

from .converter import SUPPORTED_SEND_TYPES, get_msg_attr_value, safe_name
from .mapping import (
    SignalIdentity,
    SwcMappingError,
    _identity,
    _safe_identity_name,
    _structured_safety_identities,
)


INSPECTION_SCHEMA = "signal-swc-inspection-v1"
_LEADING_LETTER = re.compile(r"[A-Za-z]")
_SHORT_NAME_LIMIT = 128
_TOKEN_LIMIT = 120
_SCAFFOLD_DISPOSITION = "not_generated"
_DUPLICATE_RATIONALE = (
    "scaffold: the converter generates one interface per unique signal name; "
    "this duplicate or sanitized-colliding identity is left unmapped for review"
)
_MIXED_DIRECTION_RATIONALE = (
    "scaffold: the ECU is routed as both sender and receiver of this signal; "
    "only the provided side is mapped to avoid a mixed-direction binding"
)


class NavigationError(ValueError):
    """A stable, path-scrubbed navigation failure."""


def _load_database(dbc_path: str | Path) -> Any:
    try:
        return cantools.database.load_file(str(dbc_path))
    except Exception as exc:
        raise NavigationError(
            f"DBC input could not be loaded: {Path(dbc_path).name}"
        ) from exc


def _nodes(database: Any) -> list[Any]:
    return list(getattr(database, "nodes", None) or [])


def _node_name(node: Any) -> str:
    return node.name if hasattr(node, "name") else str(node)


def _blocker(code: str, object_name: str, detail: str) -> dict[str, str]:
    return {"code": code, "detail": detail, "object": object_name}


def _guarded_attribute(
    message: Any, name: str, blockers: list[dict[str, str]] | None = None
) -> Any:
    try:
        return get_msg_attr_value(message, name)
    except (AttributeError, TypeError):
        if blockers is not None:
            blockers.append(
                _blocker(
                    "DBC001",
                    "DBC message '%s' attribute '%s'" % (message.name, name),
                    "cannot read value from a malformed attribute container",
                )
            )
        return None


def _converter_blockers(database: Any) -> list[dict[str, str]]:
    """Mirror the exact rejection conditions of converter DBC validation."""

    blockers: list[dict[str, str]] = []
    normalized_messages: dict[str, str] = {}
    normalized_signals: dict[str, str] = {}
    for message in database.messages:
        normalized = safe_name(message.name)
        previous = normalized_messages.get(normalized)
        if previous is not None and previous != message.name:
            names = sorted((previous, message.name))
            blockers.append(
                _blocker(
                    "DBC002",
                    "DBC messages '%s', '%s'" % tuple(names),
                    "normalize to the same SHORT-NAME '%s'" % normalized,
                )
            )
        else:
            normalized_messages[normalized] = message.name

        for signal in message.signals:
            if getattr(signal, "is_multiplexer", False) or getattr(
                signal, "multiplexer_ids", None
            ):
                blockers.append(
                    _blocker(
                        "DBC007",
                        "DBC message '%s' signal '%s'" % (message.name, signal.name),
                        "multiplexing requires a MULTIPLEXED-I-PDU representation",
                    )
                )
            signal_name = safe_name(signal.name)
            previous_signal = normalized_signals.get(signal_name)
            if previous_signal is not None and previous_signal != signal.name:
                names = sorted((previous_signal, signal.name))
                blockers.append(
                    _blocker(
                        "DBC002",
                        "DBC signals '%s', '%s'" % tuple(names),
                        "normalize to the same SHORT-NAME '%s'" % signal_name,
                    )
                )
            else:
                normalized_signals[signal_name] = signal.name

        send_type = _guarded_attribute(message, "GenMsgSendType", blockers)
        if send_type is not None:
            normalized_send_type = str(send_type).strip().lower()
            if normalized_send_type not in SUPPORTED_SEND_TYPES:
                blockers.append(
                    _blocker(
                        "DBC003",
                        "DBC message '%s' attribute 'GenMsgSendType'" % message.name,
                        "unsupported value '%s'" % send_type,
                    )
                )
    return blockers


def _sanitized_identity_blockers(database: Any) -> list[dict[str, str]]:
    """Mirror the exact SWCMAP009 sanitized-collision check of validation."""

    blockers: list[dict[str, str]] = []
    sanitized: dict[str, SignalIdentity] = {}
    for message in sorted(database.messages, key=lambda item: item.name):
        for signal in sorted(message.signals, key=lambda item: item.name):
            identity = SignalIdentity(message.name, signal.name)
            sanitized_name = _safe_identity_name(identity)
            previous = sanitized.get(sanitized_name)
            if previous is not None and previous != identity:
                blockers.append(
                    _blocker(
                        "SWCMAP009",
                        f"dbc.{identity.message}.{identity.signal}",
                        "sanitized identity collides with another exact DBC signal",
                    )
                )
            else:
                sanitized[sanitized_name] = identity
    return blockers


def _collect_blockers(database: Any) -> list[dict[str, str]]:
    blockers = _converter_blockers(database) + _sanitized_identity_blockers(database)
    return sorted(
        blockers, key=lambda item: (item["code"], item["object"], item["detail"])
    )


def _signal_report(signal: Any) -> dict[str, Any]:
    return {
        "byte_order": str(signal.byte_order),
        "choices": len(signal.choices or {}),
        "is_multiplexer": bool(getattr(signal, "is_multiplexer", False)),
        "length": signal.length,
        "multiplexed": bool(getattr(signal, "multiplexer_ids", None)),
        "name": signal.name,
        "offset": float(signal.offset),
        "receivers": sorted(str(receiver) for receiver in (signal.receivers or [])),
        "scale": float(signal.scale),
        "signed": bool(signal.is_signed),
        "start": signal.start,
        "unit": signal.unit,
    }


def _message_report(message: Any) -> dict[str, Any]:
    cycle_raw = _guarded_attribute(message, "GenMsgCycleTime")
    try:
        cycle_time_ms = int(cycle_raw) if cycle_raw is not None else None
    except (TypeError, ValueError):
        cycle_time_ms = None
    send_raw = _guarded_attribute(message, "GenMsgSendType")
    return {
        "cycle_time_ms": cycle_time_ms,
        "extended": bool(getattr(message, "is_extended_frame", False)),
        "fd": bool(getattr(message, "is_fd", False)),
        "frame_id": f"0x{message.frame_id:x}",
        "length": message.length,
        "multiplexed": any(
            getattr(signal, "is_multiplexer", False)
            or getattr(signal, "multiplexer_ids", None)
            for signal in message.signals
        ),
        "name": message.name,
        "send_type": str(send_raw) if send_raw is not None else None,
        "senders": sorted(str(sender) for sender in (message.senders or [])),
        "signals": [
            _signal_report(signal)
            for signal in sorted(message.signals, key=lambda item: item.name)
        ],
    }


def build_dbc_inspection(dbc_path: str | Path) -> dict[str, Any]:
    """Build one deterministic, JSON-able navigation report for a DBC."""

    database = _load_database(dbc_path)
    nodes = _nodes(database)
    blockers = _collect_blockers(database)
    notes: set[str] = set()

    if not nodes:
        notes.add("DBC has no nodes")
    for name, count in Counter(
        message.name for message in database.messages
    ).items():
        if count > 1:
            notes.add(f"duplicate raw message name '{name}' appears {count} times")

    node_reports: list[dict[str, Any]] = []
    for node in sorted(nodes, key=_node_name):
        name = _node_name(node)
        node_reports.append(
            {
                "name": name,
                "rx_signals": sum(
                    1
                    for message in database.messages
                    for signal in message.signals
                    if name in (signal.receivers or [])
                ),
                "tx_messages": sum(
                    1
                    for message in database.messages
                    if name in (message.senders or [])
                ),
            }
        )

    message_reports: list[dict[str, Any]] = []
    signal_count = 0
    for message in sorted(database.messages, key=lambda item: item.name):
        signal_count += len(message.signals)
        if not message.senders:
            notes.add(f"message '{message.name}' has no sender")
        for signal in message.signals:
            if not signal.receivers:
                notes.add(f"signal '{message.name}.{signal.name}' has no receivers")
        message_reports.append(_message_report(message))

    return {
        "schema": INSPECTION_SCHEMA,
        "dbc": Path(dbc_path).name,
        "summary": {
            "blockers": len(blockers),
            "convertible": not blockers,
            "messages": len(database.messages),
            "nodes": len(nodes),
            "signals": signal_count,
        },
        "nodes": node_reports,
        "messages": message_reports,
        "blockers": blockers,
        "notes": sorted(notes),
    }


def _component_token(name: str) -> str:
    token = re.sub(r"[^A-Za-z0-9_]", "_", name)[:_TOKEN_LIMIT]
    if not token or not _LEADING_LETTER.match(token[0]):
        token = f"N{token}"
    return token


def _unique_short_name(base: str, used: set[str]) -> str:
    candidate = base[:_SHORT_NAME_LIMIT]
    index = 0
    while candidate in used:
        index += 1
        suffix = f"_{index}"
        candidate = base[: _SHORT_NAME_LIMIT - len(suffix)] + suffix
    used.add(candidate)
    return candidate


def _routes(database: Any) -> dict[str, dict[str, set[SignalIdentity]]]:
    """Mirror the exact routing semantics of mapping validation."""

    routes: dict[str, dict[str, set[SignalIdentity]]] = defaultdict(
        lambda: {"provided": set(), "required": set()}
    )
    for message in sorted(database.messages, key=lambda item: item.name):
        senders = {str(sender).lower() for sender in message.senders}
        for signal in sorted(message.signals, key=lambda item: item.name):
            identity = SignalIdentity(message.name, signal.name)
            for sender in senders:
                routes[sender]["provided"].add(identity)
            for receiver in signal.receivers:
                routes[str(receiver).lower()]["required"].add(identity)
    return routes


def _port_identities(database: Any) -> set[SignalIdentity]:
    """Select the one identity that may own each generated interface name.

    The converter materializes exactly one SenderReceiverInterface per unique
    signal name and validation binds each interface to exactly one identity,
    so only the first identity in sorted order for each interface name (and
    for each sanitized identity name) receives ports.
    """

    identities = sorted(
        {
            SignalIdentity(message.name, signal.name)
            for message in database.messages
            for signal in message.signals
        }
    )
    owner_by_interface: dict[str, SignalIdentity] = {}
    owner_by_sanitized: dict[str, SignalIdentity] = {}
    selected: set[SignalIdentity] = set()
    for identity in identities:
        interface_owner = owner_by_interface.setdefault(
            safe_name(identity.signal), identity
        )
        sanitized_owner = owner_by_sanitized.setdefault(
            _safe_identity_name(identity), identity
        )
        if interface_owner == identity and sanitized_owner == identity:
            selected.add(identity)
    return selected


def _port_entry(
    direction: str, identity: SignalIdentity, used_names: set[str]
) -> dict[str, Any]:
    prefix = "P_" if direction == "provided" else "R_"
    entry: dict[str, Any] = {
        "direction": direction,
        "interface": f"SRI_{safe_name(identity.signal)}",
        "message": identity.message,
        "name": _unique_short_name(
            f"{prefix}{_safe_identity_name(identity)}", used_names
        ),
        "signal": identity.signal,
    }
    if direction == "provided":
        entry["write_owner"] = True
    return entry


def _unmapped_entry(
    direction: str, identity: SignalIdentity, rationale: str
) -> dict[str, str]:
    return {
        "direction": direction,
        "disposition": _SCAFFOLD_DISPOSITION,
        "message": identity.message,
        "rationale": rationale,
        "signal": identity.signal,
    }


def build_scaffold(
    dbc_path: str | Path,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Build a starting SWC model, mapping, and summary for one exact DBC."""

    database = _load_database(dbc_path)
    blockers = _collect_blockers(database)
    routes = _routes(database)
    port_identities = _port_identities(database)
    safety_identities = _structured_safety_identities(database)

    model_ecus: dict[str, Any] = {}
    mapping_ecus: dict[str, Any] = {}
    ports_provided = 0
    ports_required = 0
    unmapped_count = 0
    approvals_needed = 0

    for node in sorted(_nodes(database), key=_node_name):
        name = _node_name(node)
        try:
            _identity(name, f"ecus.{name}")
        except SwcMappingError as exc:
            raise NavigationError(
                f"DBC node '{name}' cannot be used as a mapping ECU key: "
                f"{exc.detail}"
            ) from exc
        token = _component_token(name)
        swc_name = f"Swc_{token}"
        functions = [f"{token}_Init", f"{token}_Main"]
        model_ecus[name] = {"swcs": [{"functions": functions, "name": swc_name}]}

        provided = routes[name.lower()]["provided"]
        required = routes[name.lower()]["required"]
        used_port_names: set[str] = set()
        ports: list[dict[str, Any]] = []
        unmapped: list[dict[str, str]] = []
        for identity in sorted(provided):
            if identity in port_identities:
                ports.append(_port_entry("provided", identity, used_port_names))
            else:
                unmapped.append(
                    _unmapped_entry("provided", identity, _DUPLICATE_RATIONALE)
                )
        for identity in sorted(required):
            if identity in provided:
                rationale = (
                    _MIXED_DIRECTION_RATIONALE
                    if identity in port_identities
                    else _DUPLICATE_RATIONALE
                )
                unmapped.append(_unmapped_entry("required", identity, rationale))
            elif identity in port_identities:
                ports.append(_port_entry("required", identity, used_port_names))
            else:
                unmapped.append(
                    _unmapped_entry("required", identity, _DUPLICATE_RATIONALE)
                )

        ports.sort(
            key=lambda port: (
                port["direction"],
                port["message"],
                port["signal"],
                port["name"],
            )
        )
        unmapped.sort(
            key=lambda item: (item["direction"], item["message"], item["signal"])
        )
        ports_provided += sum(port["direction"] == "provided" for port in ports)
        ports_required += sum(port["direction"] == "required" for port in ports)
        unmapped_count += len(unmapped)
        approvals_needed += sum(
            SignalIdentity(item["message"], item["signal"]) in safety_identities
            for item in unmapped
        )

        ecu_entry: dict[str, Any] = {
            "swcs": {
                swc_name: {
                    "arxml_short_name": swc_name,
                    "ports": ports,
                    "runnables": [
                        {"function": functions[0], "trigger": "init"},
                        {
                            "function": functions[1],
                            "period_ms": 10,
                            "trigger": "periodic",
                        },
                    ],
                }
            },
        }
        if unmapped:
            ecu_entry["unmapped_signals"] = unmapped
        mapping_ecus[name] = ecu_entry

    model = {"ecus": model_ecus}
    mapping = {
        "swc_signal_mapping": {
            "ecus": mapping_ecus,
            "policy": {"unmapped_runnable": "error", "unmapped_signal": "error"},
            "schema_version": 1,
        }
    }
    summary = {
        "blocker_codes": sorted({item["code"] for item in blockers}),
        "blockers": len(blockers),
        "ecus": len(model_ecus),
        "ports_provided": ports_provided,
        "ports_required": ports_required,
        "safety_approvals_needed": approvals_needed,
        "swcs": len(model_ecus),
        "unmapped_signals": unmapped_count,
    }
    return model, mapping, summary


def render_mapping_yaml(mapping: dict[str, Any]) -> bytes:
    """Render one scaffolded mapping as deterministic UTF-8 YAML bytes."""

    text = yaml.safe_dump(
        mapping, default_flow_style=False, sort_keys=True, width=4096
    )
    if not text.endswith("\n"):
        text += "\n"
    return text.encode("utf-8")


__all__ = [
    "INSPECTION_SCHEMA",
    "NavigationError",
    "build_dbc_inspection",
    "build_scaffold",
    "render_mapping_yaml",
]
