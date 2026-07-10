# Contributing

Contributions are welcome when they preserve explicit identity, deterministic
output, and fail-closed behavior.

## Development setup

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e .
.venv/Scripts/python -m pytest
```

Use the platform-specific activation command when working outside Windows.

## Change requirements

- Add or update tests before changing behavior.
- Use only synthetic, redistributable fixtures.
- Keep every input and output path explicit.
- Do not add ownership inference based on names, prefixes, suffixes, patterns,
  or YAML insertion order.
- Do not weaken atomic output or strict validation behavior.
- Do not update a golden to conceal an unexplained semantic difference.
- Keep diagnostics deterministic and free of host paths or private identity.
- Run the complete test, build, repeatability, and privacy gates.

Use conventional commit messages and keep generated artifacts separate from
handwritten changes when both are necessary.
