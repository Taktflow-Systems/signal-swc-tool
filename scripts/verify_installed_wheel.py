"""Install a wheel outside the source tree and exercise all CLI commands."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run(argv: list[str], *, cwd: Path) -> None:
    subprocess.run(argv, cwd=cwd, check=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("wheel", type=Path)
    args = parser.parse_args()
    wheel = args.wheel.resolve()
    if not wheel.is_file():
        parser.error("wheel does not exist")

    with tempfile.TemporaryDirectory(prefix="signal-swc-wheel-") as temporary:
        temp = Path(temporary)
        environment = temp / "venv"
        external = temp / "external"
        examples = external / "examples"
        shutil.copytree(ROOT / "examples", examples)
        venv.EnvBuilder(with_pip=True).create(environment)
        scripts = environment / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        run([str(python), "-m", "pip", "install", str(wheel)], cwd=external)
        run(
            [
                str(python),
                "-c",
                (
                    "from importlib.metadata import entry_points; "
                    "assert any(e.name == 'signal-swc' for e in "
                    "entry_points(group='console_scripts'))"
                ),
            ],
            cwd=external,
        )
        cli = [str(python), "-m", "signal_swc_tool"]

        inputs = [
            "--dbc",
            str(examples / "demo.dbc"),
            "--model",
            str(examples / "swc_model.json"),
            "--mapping",
            str(examples / "mapping.yaml"),
            "--profile",
            str(examples / "strict-profile.json"),
        ]
        run([*cli, "validate", *inputs], cwd=external)

        converted = external / "converted"
        arxml = converted / "DemoSystem.arxml"
        run(
            [
                *cli,
                "convert",
                *inputs,
                "--system-name",
                "DemoSystem",
                "--output-name",
                arxml.name,
                "--output-dir",
                str(converted),
            ],
            cwd=external,
        )
        run([*cli, "validate-arxml", "--arxml", str(arxml)], cwd=external)
        run(
            [
                *cli,
                "report",
                *inputs,
                "--arxml",
                str(arxml),
                "--golden",
                str(examples / "strict-parity.golden.json"),
                "--output",
                str(converted / "report.json"),
            ],
            cwd=external,
        )

        run_outputs = [external / "run-one", external / "run-two"]
        for output in run_outputs:
            run(
                [
                    *cli,
                    "run",
                    *inputs,
                    "--system-name",
                    "DemoSystem",
                    "--output-name",
                    arxml.name,
                    "--golden",
                    str(examples / "strict-parity.golden.json"),
                    "--output-dir",
                    str(output),
                ],
                cwd=external,
            )
        for name in (
            arxml.name,
            f"{arxml.name}.assumptions.md",
            "strict_parity.json",
        ):
            if (run_outputs[0] / name).read_bytes() != (run_outputs[1] / name).read_bytes():
                raise RuntimeError(f"installed-wheel repeatability mismatch: {name}")
    print("Installed-wheel verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
