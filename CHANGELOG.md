# Changelog

All notable changes are documented here. This project follows semantic
versioning.

## Unreleased

### Added

- `inspect` command: deterministic JSON report of DBC nodes, messages,
  signals, routing notes, and exact conversion blockers
- `scaffold` command: reviewable SWC-model JSON and mapping YAML generated
  from exact DBC sender/receiver routing, never overwriting existing files

### Fixed

- DBC files without a `BU_` node line (`database.nodes` is `None`) no longer
  crash validation, conversion, or reporting with a raw `TypeError`
- Messages with adjacent big-endian (Motorola, `@0`) signals no longer fail
  with a false ARXML009 overlap error. The DBC start bit of a `@0` signal
  (MSB position, little-endian sawtooth bit counting) is the same number
  AUTOSAR requires in `START-POSITION` for
  `PACKING-BYTE-ORDER = MOST-SIGNIFICANT-BYTE-FIRST`, so it is still emitted
  unchanged; the rejection came from an over-approximating big-endian bitmap
  in autosar-data-abstraction 0.11.1 (`SignalMappingValidator`: first-byte
  mask off by one bit, trailing-byte mask covering `8 - end_bits` instead of
  `end_bits` bits). The converter now proves signal placements disjoint
  itself using exact Motorola sawtooth semantics and, when the upstream
  validator still rejects a proven-disjoint placement, creates the identical
  `I-SIGNAL-TO-I-PDU-MAPPING` through the raw element API. Genuine overlaps
  and out-of-PDU placements keep failing closed with ARXML009. Output for
  every previously convertible DBC is byte-identical.

## 0.1.0 - 2026-07-10

### Added

- Strict explicit Signal-to-SWC mapping validation
- Deterministic DBC-to-ARXML conversion
- Atomic ARXML and assumptions output
- Generic system and output naming
- Configurable governed-ECU and expected-count profiles
- Exact normalized coverage and parity reporting
- Strict ARXML validation
- Synthetic examples and end-to-end repeatability tests
