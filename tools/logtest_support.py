"""Temporary workspace for log and match-review tests."""
import contextlib
import os
from pathlib import Path
import tempfile
import uuid


@contextlib.contextmanager
def folder():
    # Inherit the Windows temp directory ACL. TemporaryDirectory's owner-only ACL
    # prevents the restricted test process from opening its own new directory.
    path = Path(tempfile.gettempdir()) / f'aimod-log-test-{uuid.uuid4().hex}'
    path.mkdir(mode=0o777 if os.name == 'nt' else 0o700)
    try:
        yield path
    finally:
        for child in path.iterdir():
            child.unlink()
        path.rmdir()
