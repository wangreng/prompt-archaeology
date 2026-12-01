import importlib.util
import json
import subprocess
import sys
from pathlib import Path
import pytest
from pa.store import Store

SCRIPT=Path(__file__).resolve().parents[1]/'scripts/privacy_check.py'
spec=importlib.util.spec_from_file_location('privacy_check',SCRIPT)
privacy=importlib.util.module_from_spec(spec);spec.loader.exec_module(privacy)


def scan(path,*args):
    subprocess.run(['git','init','-q'],cwd=path,check=True)
    return subprocess.run([sys.executable,str(SCRIPT),*args],cwd=path,capture_output=True,text=True)


@pytest.mark.parametrize('text', [
    'alex'+'@'+'example.test', '138'+'00138000', '+1 (415) '+'555-0123',
    '+44 '+'20 7946 0958', 'sk'+'-'+'x'*24, 'gho'+'_'+'x'*36,
    'AKIA'+'A'*16, 'api_key = '+'a1'*24, 'secret: '+'QWxhZGRpbjpPcGVuU2VzYW1l'*2,
    '身份证：'+'110101'+'19900101'+'123X', '4111'+'111111111111',
    '4111 '+'1111 1111 1111', 'https://example.test'+'/users/alex/settings',
    'https://example.test'+'/u/alex', 'https://example.test'+'/@alex',
    'https://example.test'+'/%75sers/alex',
])
def test_generic_sensitive_patterns(text):
    assert privacy.flagged(text)


@pytest.mark.parametrize('text', [
    '不对，请保留标题。重新写一次。', '这是普通中文说明，不包含个人信息。',
    'https://files.pythonhosted.org/fl'+'ask-3.1.3.whl',
    'https://example.test/docs/install', '123456789012'+'3456',
    '0'*16, '2025-01-01T12:30:00+00:00', 'a1'*32,
    'The API key is configured separately.', 'a short token example',
])
def test_ordinary_text_and_nonsecrets_pass(text):
    assert not privacy.flagged(text)


def test_dependency_name_is_not_a_credential(tmp_path):
    (tmp_path/'uv.lock').write_text('https://files.pythonhosted.org/fl'+'ask-3.1.3.whl')
    assert scan(tmp_path).returncode==0


def test_scan_decoded_graph_content(tmp_path):
    with Store(tmp_path/'demo/store') as db:
        db.execute('CREATE (:Turn {text:$text})',{'text':'alex'+'@'+'example.test'})
    result=scan(tmp_path)
    assert result.returncode!=0
    assert 'demo/store' in result.stdout+result.stderr
    assert 'alex'+'@'+'example.test' not in result.stdout+result.stderr


def test_chinese_graph_and_source_pass(tmp_path):
    (tmp_path/'text.md').write_text('这是普通中文说明。')
    with Store(tmp_path/'demo/store') as db:
        db.execute('CREATE (:Turn {text:$text})',{'text':'不对，重新写一次。'})
    assert scan(tmp_path).returncode==0


def test_explicit_export_decodes_escaped_identifiers(tmp_path):
    export=tmp_path/'export.json'
    export.write_text('["alex\\u0040example.test"]')
    result=scan(tmp_path,'--source',str(export))
    assert result.returncode!=0 and 'export.json' in result.stderr


def test_local_denylist_is_optional_and_literal(tmp_path,monkeypatch):
    deny=tmp_path/'local.txt';deny.write_text('# one literal per line\nFictional Employer\n示例姓名\nhandle.zz\n')
    source=tmp_path/'export.json';source.write_text(json.dumps(['示例姓名'],ensure_ascii=True))
    assert privacy.flagged('Ordinary Chinese: 示例姓名') is False
    monkeypatch.setenv('PA_PRIVACY_DENYLIST',str(deny))
    result=scan(tmp_path,'--source',str(source))
    assert result.returncode!=0
    assert '示例姓名' not in result.stdout+result.stderr
    assert privacy.flagged('work at fictional employer',privacy.load_denylist(deny))
    assert not privacy.flagged('handleXzz',privacy.load_denylist(deny))


def test_explicit_missing_denylist_fails_closed(tmp_path):
    result=scan(tmp_path,'--denylist',str(tmp_path/'missing'))
    assert result.returncode!=0


@pytest.mark.parametrize('text', ['3114.'+'9339755711408', 'https://example.test/status/'+'2126971486451941444'])
def test_decimal_statistics_and_public_status_ids_are_not_cards(text):
    assert not privacy.flagged(text)


@pytest.mark.parametrize('text', [
    '联系alex'+'@'+'example.test获取帮助',
    'SERVICE_API_KEY='+'a1'*32, 'client_secret: '+'b2'*32,
    '138-'+'0013-8000', 'Card: '+'4111'+'111111111111.',
    '2221'+'000000000009',
])
def test_context_and_format_variants(text):
    assert privacy.flagged(text)


def test_explicit_store_keeps_default_graph_decoding(tmp_path):
    for location in ('demo/store','other-store'):
        with Store(tmp_path/location) as db:db.execute('CREATE(:Turn {text:"Ordinary text"})')
    result=scan(tmp_path,'--store',str(tmp_path/'other-store'))
    assert result.returncode==0,result.stderr


def test_source_directory_ignores_git_metadata(tmp_path):
    (tmp_path/'hello.txt').write_text('Ordinary source')
    result=scan(tmp_path,'--source',str(tmp_path))
    assert result.returncode==0,result.stderr


@pytest.mark.parametrize('kind', ['mobile','denylist'])
@pytest.mark.parametrize('location', ['export','graph'])
def test_decoded_newlines_cannot_hide_identifiers(tmp_path,kind,location):
    text='For assistance:\n'+('138'+'00138000' if kind=='mobile' else 'Sample Person')
    deny=tmp_path/'local.txt';deny.write_text('Sample Person\n')
    export=tmp_path/'input.json'
    export.write_text(json.dumps({'message':text}) if location=='export' else '[]')
    args=['--source',str(export),'--denylist',str(deny)]
    if location=='graph':
        with Store(tmp_path/'graph') as db:db.execute('CREATE(:Turn {text:$text})',{'text':text})
        args+=['--store',str(tmp_path/'graph')]
    assert scan(tmp_path,*args).returncode!=0


def test_decoded_property_name_still_detects_secrets(tmp_path):
    export=tmp_path/'input.json';export.write_text(json.dumps({'service_api_key':'a1'*32}))
    assert scan(tmp_path,'--source',str(export)).returncode!=0


def test_scientific_notation_phone_in_export(tmp_path):
    raw='{"phone":1.3800138e10}'
    assert not privacy.flagged(raw)
    export=tmp_path/'input.json';export.write_text(raw)
    assert scan(tmp_path,'--source',str(export)).returncode!=0


def test_scientific_notation_phone_in_graph(tmp_path):
    export=tmp_path/'input.json';export.write_text('[]')
    with Store(tmp_path/'graph') as db:db.execute('CREATE(:Contact {phone:$phone})',{'phone':1.3800138e10})
    assert scan(tmp_path,'--source',str(export),'--store',str(tmp_path/'graph')).returncode!=0


def test_fractional_numeric_statistics_are_not_identifiers():
    assert not privacy.flagged_value({'measurement':0.13800138000},[])


def test_fractional_digits_are_not_mobile_numbers():
    assert not privacy.flagged('measurement=0.'+'138'+'00138000')


def test_numbered_contact_list_is_not_a_decimal_fraction():
    assert privacy.flagged('1.'+'138-'+'0013-8000')


def test_json_decimal_is_not_rounded_into_a_card():
    assert not privacy.flagged_source('{"measurement":'+'4111'+'111111111111.25}',[])


def test_extreme_json_exponents_do_not_expand():
    assert not privacy.flagged_source('{"measurement":1e100000000}',[])


@pytest.mark.parametrize('exponent', ['-10000000000000000000', '10000000000000000000'])
@pytest.mark.parametrize('sensitive', [False, True])
def test_unrepresentable_json_exponent_keeps_scanning(tmp_path,exponent,sensitive):
    raw='{"measurement":0e'+exponent+',"text":"'+('alex\\u0040example.test' if sensitive else 'ordinary')+'"}'
    export=tmp_path/'input.json';export.write_text(raw)
    assert privacy.flagged_source(raw,[]) is sensitive
    result=scan(tmp_path,'--source',str(export))
    assert (result.returncode!=0) is sensitive
    assert 'Traceback' not in result.stderr
    if sensitive:
        assert 'input.json' in result.stderr


@pytest.mark.parametrize('separator', [' ', '-'])
def test_decimal_table_columns_are_not_mobile_numbers(tmp_path,separator):
    raw='0.'+'1381234'+separator+'5678'
    source=tmp_path/'table.txt';source.write_text(raw)
    assert not privacy.flagged(raw)
    assert scan(tmp_path,'--source',str(source)).returncode==0


def test_integral_graph_float_uses_stored_digits_for_card_check(tmp_path):
    # Exactly representable binary float; its shortest decimal repr ends in 1200.
    digits='400000000'+'000001216'
    number=float(digits)
    assert int(number)==int(digits)
    export=tmp_path/'input.json';export.write_text('[]')
    with Store(tmp_path/'graph') as db:
        db.execute('CREATE(:Record {number:$number})',{'number':number})
    result=scan(tmp_path,'--source',str(export),'--store',str(tmp_path/'graph'))
    assert result.returncode!=0
    assert 'decoded graph properties' in result.stderr
    assert digits not in result.stderr


@pytest.mark.parametrize('prefix', ['> 1.', 'Contacts: 1.', '>> 2.'])
def test_inline_quoted_phone_lists(prefix):
    assert privacy.flagged_source(json.dumps({'text':prefix+'138-'+'0013-8000'}),[])


@pytest.mark.parametrize('card', ['4111'+'111111111111', '4111 '+'1111 1111 1111'])
def test_card_followed_by_expiry(card):
    assert privacy.flagged(card+' 12/29')


def test_bom_export_decodes_escaped_identifiers(tmp_path):
    source=tmp_path/'export.json'
    source.write_text('\ufeff["alex\\u0040example.test"]')
    assert scan(tmp_path,'--source',str(source)).returncode!=0


def test_bom_denylist_first_term(tmp_path):
    deny=tmp_path/'local.txt';deny.write_text('\ufeffSample Person\n')
    assert privacy.flagged('Sample Person',privacy.load_denylist(deny))


def test_directory_scan_excludes_configured_private_denylist(tmp_path):
    deny=tmp_path/'local.txt';deny.write_text('Sample Person\n')
    source=tmp_path/'export.json';source.write_text('["ordinary"]')
    assert scan(tmp_path,'--source',str(tmp_path),'--denylist',str(deny)).returncode==0
    source.write_text('["Sample Person"]')
    assert scan(tmp_path,'--source',str(tmp_path),'--denylist',str(deny)).returncode!=0


def test_explicit_store_still_checks_sensitive_default_graph(tmp_path):
    with Store(tmp_path/'demo/store') as db:
        db.execute('CREATE(:Turn {text:$text})',{'text':'alex'+'@'+'example.test'})
    with Store(tmp_path/'other-store') as db:
        db.execute('CREATE(:Turn {text:"ordinary"})')
    result=scan(tmp_path,'--store',str(tmp_path/'other-store'))
    assert result.returncode!=0 and 'decoded graph properties' in result.stderr


def test_card_final_group_is_not_lost_as_expiry():
    assert privacy.flagged('Card: '+'6212 3456 '+'7890 0001 '+'01/2029')


def test_card_followed_by_unpadded_expiry():
    assert privacy.flagged('4111'+'111111111111'+' 9/29')


def test_bundled_persona_graph_is_decoded_by_default(tmp_path):
    with Store(tmp_path/'demo/persona/store') as db:
        db.execute('CREATE(:Turn {text:$text})',{'text':'alex'+'@'+'example.test'})
    result=scan(tmp_path)
    assert result.returncode!=0 and 'decoded graph properties' in result.stderr
    assert 'unexpected binary' not in result.stderr


def test_explicit_source_keeps_default_bundled_graph_checks(tmp_path):
    source=tmp_path/'safe.json';source.write_text('[]')
    with Store(tmp_path/'demo/store') as db:
        db.execute('CREATE(:Turn {text:$text})',{'text':'alex'+'@'+'example.test'})
    result=scan(tmp_path,'--source',str(source))
    assert result.returncode!=0 and 'decoded graph properties' in result.stderr
