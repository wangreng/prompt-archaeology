import json, os, subprocess, base64, stat
from pathlib import Path

def test_final_outcome():
    root = Path(os.environ.get('PA_BENCH_ROOT', '/app'))
    expected = json.loads(Path(__file__).with_name('expected.json').read_text())
    assert expected, 'No outcome assertions'
    for name, content in expected.items():
        path = root / name
        if content is None:
            assert not path.exists(), name
        else:
            assert path.is_file() and path.read_bytes() == base64.b64decode(content['data']), name
            assert bool(path.stat().st_mode & 0o111) == content['executable'], name

def test_recorded_commands():
    root = Path(os.environ.get('PA_BENCH_ROOT', '/app'))
    commands = json.loads(Path(__file__).with_name('commands.json').read_text())
    for argv in commands:
        subprocess.run(argv, cwd=root, check=True, timeout=120)

if __name__ == '__main__':
    test_final_outcome()
    test_recorded_commands()
