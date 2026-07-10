# Architecture

The tool separates validation, construction, publication, and reporting.

1. `mapping.py` parses a schema-versioned mapping and validates it against the
   exact DBC and SWC-model inventories.
2. `profile.py` optionally constrains governed ECUs and normalized counts.
3. `converter.py` constructs ARXML only after validation succeeds.
4. `validation.py` strictly loads the serialized temporary ARXML.
5. `assumptions.py` publishes deterministic decisions and diagnostics.
6. `report.py` compares generated objects with the explicit mapping using exact
   identities, then publishes coverage and parity.
7. `cli.py` provides one strict command surface and path containment.

The mapping model is never merged with a compatibility model. Missing mapping
data is an error, not a request to infer ownership.
