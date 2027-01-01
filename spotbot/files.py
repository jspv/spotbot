"""Save config files without risking the ones we have."""
import os
import shutil
from pathlib import Path

from ruamel.yaml import YAML


def save_yaml(path, data) -> None:
    """Replace the file in one step, keeping the previous version as .bak."""
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    try:
        with open(temporary, "w") as fd:
            YAML().dump(data, fd)
            fd.flush()
            os.fsync(fd.fileno())
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + ".bak"))
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
