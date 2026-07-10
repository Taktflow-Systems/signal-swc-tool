from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from signal_swc_tool.cli import main

AR = "{http://autosar.org/schema/r4.0}"

# Three adjacent big-endian (Motorola, '@0') signals modeled on the layout of
# cantools' motohawk.dbc ExampleMessage.  Before the fix, mapping the second
# signal raised ARXML009 ("overlapping position in the pdu") although the
# layout is valid and non-overlapping.
BE_ADJACENT_DBC = """VERSION ""

NS_ :

BS_:

BU_: PCM1 FOO

BO_ 496 ExampleMessage: 8 PCM1
 SG_ Temperature : 0|12@0- (0.01,250) [229.52|270.47] "degK"  FOO
 SG_ AverageRadius : 6|6@0+ (0.1,0) [0|5] "m"  FOO
 SG_ Enable : 7|1@0+ (1,0) [0|0] "-"  FOO
"""


def test_adjacent_big_endian_signals_convert_with_dbc_start_bits(tmp_path):
    dbc = tmp_path / "be_adjacent.dbc"
    dbc.write_text(BE_ADJACENT_DBC, encoding="utf-8")
    model = tmp_path / "model.json"
    mapping = tmp_path / "mapping.yaml"
    assert (
        main(
            [
                "scaffold",
                "--dbc",
                str(dbc),
                "--model-output",
                str(model),
                "--mapping-output",
                str(mapping),
            ]
        )
        == 0
    )

    outdir = tmp_path / "out"
    assert (
        main(
            [
                "run",
                "--dbc",
                str(dbc),
                "--model",
                str(model),
                "--mapping",
                str(mapping),
                "--system-name",
                "BeSystem",
                "--output-name",
                "BeSystem.arxml",
                "--output-dir",
                str(outdir),
            ]
        )
        == 0
    )

    root = ET.parse(outdir / "BeSystem.arxml").getroot()
    mappings = {}
    for element in root.iter(AR + "I-SIGNAL-TO-I-PDU-MAPPING"):
        name = element.find(AR + "SHORT-NAME").text
        mappings[name] = (
            int(element.find(AR + "START-POSITION").text),
            element.find(AR + "PACKING-BYTE-ORDER").text,
        )

    # AUTOSAR START-POSITION for MOST-SIGNIFICANT-BYTE-FIRST is the MSB
    # position in little-endian-sawtooth bit counting -- the same number the
    # SG_ line carries before the '|':
    #   SG_ Enable        : 7|1@0+  -> START-POSITION 7 (occupies bit 7)
    #   SG_ AverageRadius : 6|6@0+  -> START-POSITION 6 (occupies bits 6..1)
    #   SG_ Temperature   : 0|12@0- -> START-POSITION 0 (occupies bit 0, then
    #                                  byte 1 bits 15..8, then bits 23..21)
    assert mappings == {
        "Enable": (7, "MOST-SIGNIFICANT-BYTE-FIRST"),
        "AverageRadius": (6, "MOST-SIGNIFICANT-BYTE-FIRST"),
        "Temperature": (0, "MOST-SIGNIFICANT-BYTE-FIRST"),
    }
