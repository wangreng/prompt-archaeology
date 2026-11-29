from pathlib import Path
import tempfile


def write_private(path, text):
    path=Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False,encoding='utf-8') as handle:
            temp=Path(handle.name)
            handle.write(text)
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
