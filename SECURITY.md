# Security Policy

## Supported versions

Security fixes are applied to the latest released minor version.

## Reporting a vulnerability

Use the repository's private security-advisory feature. Do not open a public
issue for a suspected vulnerability or include sensitive inputs in test cases.

Reports should include the affected command, a minimal synthetic reproducer,
the expected fail-closed behavior, and the observed result.

## Security boundaries

The tool treats DBC, JSON, YAML, ARXML, profiles, and goldens as untrusted
inputs. Output filenames are restricted to leaf names, mapping validation
precedes construction, and published outputs use atomic replacement.
