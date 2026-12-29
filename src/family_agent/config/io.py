import os
from collections import OrderedDict
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock

import yaml

config_lock = RLock()


def atomic_write(path: Path, text: str):
    """Readers see either the old file or the entire new one."""
    with config_lock:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as tmp:
            try:
                tmp.write(text)
                tmp.flush()
                os.replace(tmp.name, path)
            finally:
                Path(tmp.name).unlink(missing_ok=True)


# Keep the last complete text across partial saves by external editors. Parse on
# every read so consumers can mutate their copy and environment changes apply.

_previous = OrderedDict()
_invalid = set()


def invalid(path):
    with config_lock:
        return path in _invalid


def read_config(path, parse, default=None):
    with config_lock:
        try:
            raw = path.read_text(encoding="utf-8")
            value = parse(raw)
        except FileNotFoundError:
            _previous.pop(path, None)
            _invalid.discard(path)
            return default
        except (ValueError, KeyError, TypeError, AttributeError, yaml.YAMLError, RecursionError):
            _invalid.add(path)
            return parse(_previous[path]) if path in _previous else default
        _invalid.discard(path)
        if len(raw) <= 256_000:
            _previous[path] = raw
            _previous.move_to_end(path)
            if len(_previous) > 256:
                _previous.popitem(last=False)
        return value
