import subprocess
import sys
from pathlib import Path
from pa.store import Store

SCRIPT=Path(__file__).resolve().parents[1]/'scripts/privacy_check.py'


def scan(path):
    subprocess.run(['git','init','-q'],cwd=path,check=True)
    return subprocess.run([sys.executable,str(SCRIPT)],cwd=path,capture_output=True,text=True)


def test_dependency_name_is_not_a_credential(tmp_path):
    (tmp_path/'uv.lock').write_text('https://files.pythonhosted.org/fl'+'ask-3.1.3.whl')
    assert scan(tmp_path).returncode==0


def test_scan_decoded_graph_content(tmp_path):
    with Store(tmp_path/'demo/store') as db:
        db.execute('CREATE (:Turn {text:$text})',{'text':'\u738b'})
    result=scan(tmp_path)
    assert result.returncode!=0
    assert 'demo/store' in result.stdout+result.stderr
