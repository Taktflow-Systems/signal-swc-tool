# Signal-to-SWC Tool

[![CI](https://github.com/Taktflow-Systems/signal-swc-tool/actions/workflows/ci.yml/badge.svg)](https://github.com/Taktflow-Systems/signal-swc-tool/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

Signal-to-SWC Tool is a strict, fail-closed DBC-to-ARXML converter. It replaces
name-derived ownership with an explicit mapping between exact `(message,
signal)` identities, software components, ports, and runnables.

The tool never searches for project-relative defaults. Every DBC, SWC-model,
mapping, profile, ARXML, output, and golden path is supplied explicitly.

```mermaid
flowchart LR
    D["DBC communication model"] --> V["Strict mapping validation"]
    M["SWC-model JSON"] --> V
    Y["Explicit mapping YAML"] --> V
    P["Optional strict profile"] --> V
    V -->|valid| A["ARXML + assumptions"]
    V -->|invalid| X["No output replacement"]
    A --> R["Coverage + parity report"]
    A --> S["Strict ARXML validation"]
```

## Capabilities

- Exact DBC message and signal identity validation
- Sender and receiver routing validation
- Complete mapped-or-explicitly-unmapped coverage
- SWC, runnable, port, interface, sharing, and write-owner validation
- Strict ARXML generation with deterministic assumptions reporting
- Normalized coverage and parity reporting
- Optional project profiles for governed ECUs and expected counts
- Atomic output replacement after successful validation
- Deterministic output across repeated runs

There are no compatibility modes and no fallback to signal-name, SWC-prefix,
interface-prefix, or suffix matching.

## Installation

Python 3.11 or newer is required.

```bash
python -m pip install .
```

To install a release artifact:

```bash
python -m pip install signal_swc_tool-0.1.0-py3-none-any.whl
```

## Quick start

The `examples/` directory is synthetic and safe to reuse.

```bash
signal-swc run \
  --dbc examples/demo.dbc \
  --model examples/swc_model.json \
  --mapping examples/mapping.yaml \
  --profile examples/strict-profile.json \
  --system-name DemoSystem \
  --output-name DemoSystem.arxml \
  --golden examples/strict-parity.golden.json \
  --output-dir output
```

Successful output contains:

- `DemoSystem.arxml`
- `DemoSystem.arxml.assumptions.md`
- `strict_parity.json`

## Commands

### Inspect a DBC

```bash
signal-swc inspect --dbc FILE [--output FILE]
```

Emits a deterministic JSON report of nodes, messages, signals, routing,
non-blocking notes, and the exact conversion blockers the strict pipeline
would reject (`DBC002`, `DBC003`, `DBC007`, `SWCMAP009`). Blockers are data;
the command exits non-zero only when the DBC cannot be loaded.

### Scaffold a starting model and mapping

```bash
signal-swc scaffold --dbc FILE --model-output FILE --mapping-output FILE
```

Generates a reviewable SWC-model JSON and mapping YAML derived from exact
DBC sender/receiver routing: one ECU per node, one SWC with init and
periodic runnables per ECU, provided and required ports per routed signal.
Identities that cannot receive ports (duplicate signal names sharing one
generated interface, mixed-direction routing) become explicit
`unmapped_signals` entries. Safety-sensitive unmapped entries are emitted
without a fabricated `safety_approval_ref`; validation fails closed until a
reviewable reference is supplied. Existing output files are never
overwritten.

### Validate the explicit mapping

```bash
signal-swc validate --dbc FILE --model FILE --mapping FILE [--profile FILE]
```

Validates schema, references, routing, exact coverage, uniqueness, sharing,
safety approval fields, and runnable ownership without creating ARXML.

### Convert to strict ARXML

```bash
signal-swc convert \
  --dbc FILE --model FILE --mapping FILE \
  --system-name System --output-name System.arxml --output-dir DIR
```

Validation completes before converter construction. A failed conversion does
not replace an existing ARXML or assumptions report.

### Produce a parity report

```bash
signal-swc report \
  --dbc FILE --model FILE --mapping FILE --arxml FILE \
  [--profile FILE] [--golden FILE] [--output FILE]
```

The report compares generated SWCs, ports, interfaces, runnables, and events
against the explicit mapping. No ownership is inferred from generated names.

### Run the complete pipeline

```bash
signal-swc run \
  --dbc FILE --model FILE --mapping FILE --output-dir DIR \
  [--profile FILE] [--golden FILE] \
  [--system-name System] [--output-name System.arxml]
```

Runs mapping validation, conversion, strict ARXML validation, coverage, parity,
and optional golden/profile checks.

### Validate existing ARXML

```bash
signal-swc validate-arxml --arxml FILE
```

## Working with an unknown DBC

```bash
signal-swc inspect --dbc unknown.dbc
signal-swc scaffold --dbc unknown.dbc \
  --model-output swc_model.json --mapping-output mapping.yaml
# review and edit swc_model.json and mapping.yaml
signal-swc validate --dbc unknown.dbc --model swc_model.json --mapping mapping.yaml
signal-swc run --dbc unknown.dbc --model swc_model.json --mapping mapping.yaml \
  --output-dir output
```

`inspect` shows what is inside the DBC and which exact conditions block
conversion. `scaffold` writes a starting point that the user must review;
it is derived only from exact DBC routing and never invents ownership
beyond that. Validation and conversion remain fail-closed: multiplexing,
name collisions, and missing safety approvals are rejected exactly as
before.

## Input contracts

- **DBC:** messages, signals, senders, receivers, bit layout, and optional
  structured safety attributes.
- **SWC-model JSON:** explicit ECU, SWC, and discovered runnable inventory.
- **Mapping YAML:** exact SWC ownership, ARXML names, ports, interfaces,
  runnables, sharing groups, write owners, and intentional omissions.
- **Strict profile JSON:** optional governed ECU list and expected normalized
  counts. See `examples/strict-profile.json`.
- **Golden JSON:** optional previously reviewed parity report.

Pattern, wildcard, prefix, suffix, substring, and insertion-order semantics are
not permitted in mapping identities.

## Failure behavior

Mapping and profile validation occur before output construction. ARXML is
serialized to a temporary file, strictly validated, and atomically replaced.
Invalid inputs do not replace ARXML, assumptions, or parity output.

Diagnostics are stable, object-addressed, and path-scrubbed.

## Limitations

- The tool never infers ownership at conversion time. `scaffold` output is a
  reviewable starting point derived from exact DBC routing, not an approved
  architecture.
- It does not extract the SWC-model JSON from source code.
- It does not generate firmware C configuration.
- Multiplexed DBC messages are rejected because multiplexing is not represented
  by the emitted ARXML model.
- Interface names are generated deterministically from unique DBC signal names;
  sanitized-name collisions are rejected.
- The tool provides a CLI, not a graphical editor.

## Development

```bash
python -m pip install -e .
python -m pytest
python -m build
python -m twine check dist/*
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and
[CHANGELOG.md](CHANGELOG.md).

## License

Apache-2.0. See [LICENSE](LICENSE).
