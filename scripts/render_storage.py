"""Protect available disk space while staging a local render."""

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


MIB = 1024 ** 2
DEFAULT_RESERVE_MIB = 1024


def check_workspace_space(workspace, reserve_mib):
    """Check the destination filesystem before creating nested workspace folders."""
    folder = next(path for path in (workspace, *workspace.parents) if path.exists())
    RenderStorage(folder, reserve_mib).check()


@dataclass(frozen=True)
class RenderStorage:
    folder: Path
    reserve_mib: int

    def __post_init__(self):
        if type(self.reserve_mib) is not int or self.reserve_mib <= 0:
            raise ValueError("The render storage reserve must be a positive number of MiB.")

    def check(self, extra_bytes=0):
        available = shutil.disk_usage(self.folder).free
        if available < self.reserve_mib * MIB + extra_bytes:
            needed = (extra_bytes + MIB - 1) // MIB
            raise ValueError(
                f"Render stopped to protect disk space. "
                f"{available // MIB} MiB free, {self.reserve_mib} MiB reserved, "
                f"and {needed} MiB needed for this stage."
            )

    def run(self, command):
        self.check()
        with subprocess.Popen([str(argument) for argument in command],
                              stdin=subprocess.DEVNULL) as process:
            try:
                while True:
                    try:
                        status = process.wait(timeout=0.25)
                        break
                    except subprocess.TimeoutExpired:
                        self.check()
            except BaseException:
                process.kill()
                process.wait()
                raise
        if status:
            raise subprocess.CalledProcessError(status, command)
        self.check()
