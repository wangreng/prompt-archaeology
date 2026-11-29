from pa.privacy import write_private
from pathlib import Path


def test_private_report_is_private_before_publication(tmp_path,monkeypatch):
    original=Path.replace
    checked=[]
    def replace(self,target):
        checked.append(self.stat().st_mode & 0o777)
        assert self.stat().st_mode & 0o777==0o600
        return original(self,target)
    monkeypatch.setattr(Path,'replace',replace)
    target=tmp_path/'insights.md'
    write_private(target,'Private example')
    assert checked==[0o600]
    assert target.read_text()=='Private example'
    assert target.stat().st_mode & 0o777==0o600


def test_examples_exclude_unchanged_endpoints_and_quote_real_text():
    import importlib.util
    script=Path(__file__).resolve().parents[1]/'scripts/private_insights.py'
    spec=importlib.util.spec_from_file_location('insights',script)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    rows=[]
    for i in range(6):
        base={'id':str(i)+'a','cluster':str(i),'task':'task '+str(i),'model':'unknown','model_era':'example era',
              'turns':3,'corrections':1,'patterns':['one-liner'],'embedding':[1.,0.],'prompt':'A private excerpt'}
        rows.extend([base,{**base,'id':str(i)+'b','turns':3 if i==0 else 1,'corrections':1 if i==0 else 0}])
    chosen=module.choose_examples(rows)
    assert len(chosen)==5
    assert all(a['cluster']!='0' for _,a,_,_,_,_ in chosen)
    assert module.excerpt('``` secret text',8).startswith("''' secr")
