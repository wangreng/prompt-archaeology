"""Tests for the read-only stdio MCP server (pa mcp): tools + continue prompt on synthetic fixtures."""
import io
import json
import subprocess
import sys

from pa.mcp_server import MCPServer, serve_stdio
from test_recall import FixedEmbedder, _vec, seed_rich_graph


def _run_session(store_path, requests, embedder=None):
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    stderr = io.StringIO()
    serve_stdio(store_path, stdin=stdin, stdout=stdout, stderr=stderr, embedder=embedder)
    lines = [line for line in stdout.getvalue().splitlines() if line.strip()]
    return [json.loads(line) for line in lines], stderr.getvalue()


def test_mcp_stdio_handshake_tools_and_continue_prompt(tmp_path):
    store_path = tmp_path / 'store'
    seed_rich_graph(store_path)
    embedder = FixedEmbedder(mapping={'checkout': _vec(1.0, 0.0, 0.0)}, default=_vec(0.0, 1.0, 0.0))

    responses, err = _run_session(
        store_path,
        [
            {
                'jsonrpc': '2.0',
                'id': 1,
                'method': 'initialize',
                'params': {'protocolVersion': '2024-11-05', 'capabilities': {}, 'clientInfo': {'name': 'pytest', 'version': '1.0'}},
            },
            {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
            {'jsonrpc': '2.0', 'id': 2, 'method': 'ping', 'params': {}},
            {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/list', 'params': {}},
            {'jsonrpc': '2.0', 'id': 4, 'method': 'prompts/list', 'params': {}},
            {
                'jsonrpc': '2.0',
                'id': 5,
                'method': 'tools/call',
                'params': {'name': 'recall_topic', 'arguments': {'prompt': 'checkout API 502 errors'}},
            },
            {
                'jsonrpc': '2.0',
                'id': 6,
                'method': 'tools/call',
                'params': {'name': 'recall_topic', 'arguments': {'prompt': 'checkout API 502 errors', 'format': 'json'}},
            },
            {
                'jsonrpc': '2.0',
                'id': 7,
                'method': 'prompts/get',
                'params': {'name': 'continue', 'arguments': {'topic': 'checkout API 502 errors', 'question': 'What timeout order should we enforce?'}},
            },
            {
                'jsonrpc': '2.0',
                'id': 8,
                'method': 'tools/call',
                'params': {'name': 'get_conversation', 'arguments': {'conversation_id': 'c1'}},
            },
            {
                'jsonrpc': '2.0',
                'id': 9,
                'method': 'tools/call',
                'params': {'name': 'get_schema', 'arguments': {}},
            },
            {
                'jsonrpc': '2.0',
                'id': 10,
                'method': 'tools/call',
                'params': {'name': 'read_cypher', 'arguments': {'statement': 'MATCH (t:Topic) RETURN t.id AS id ORDER BY id'}},
            },
            {
                'jsonrpc': '2.0',
                'id': 11,
                'method': 'tools/call',
                'params': {'name': 'read_cypher', 'arguments': {'statement': 'CREATE (:Forbidden {id:"x"})'}},
            },
        ],
        embedder=embedder,
    )

    assert 'read-only on stdio' in err
    by_id = {r['id']: r for r in responses}
    # Notifications produce no response
    assert len(responses) == 11

    init = by_id[1]['result']
    assert init['protocolVersion'] == '2024-11-05'
    assert init['serverInfo']['name'] == 'prompt-archaeology'
    assert 'tools' in init['capabilities']
    assert 'prompts' in init['capabilities']
    assert 'recall_topic' in init['instructions']
    assert 'generic standalone' in init['instructions'].lower()
    assert 'continue' in init['instructions'].lower()

    assert by_id[2]['result'] == {}

    tools = {t['name']: t for t in by_id[3]['result']['tools']}
    assert {'recall_topic', 'get_conversation', 'read_cypher', 'get_schema'} == set(tools)
    assert all(t['annotations']['readOnlyHint'] is True for t in tools.values())
    desc_low = tools['recall_topic']['description'].lower()
    assert 'ongoing projects' in desc_low
    assert 'not call for generic standalone' in desc_low
    assert 'no relevant history found' in desc_low

    prompts = {p['name']: p for p in by_id[4]['result']['prompts']}
    assert 'continue' in prompts
    arg_names = [a['name'] for a in prompts['continue']['arguments']]
    assert arg_names == ['topic', 'question']

    md_res = by_id[5]['result']
    assert md_res['isError'] is False
    text = md_res['content'][0]['text']
    assert '# Topic Brief: Checkout API errors' in text
    assert 'Current state & decisions' in text
    assert 'Superseded / landed earlier' in text
    assert 'Corrections & constraints' in text
    assert 'Evolution arc' in text
    assert 'Drill-down handles' in text
    assert 'keepalive ordering' in text
    assert '## Subgraph' not in text

    json_res = by_id[6]['result']
    assert json_res['isError'] is False
    parsed = json.loads(json_res['content'][0]['text'])
    assert parsed['matched'] is True
    assert parsed['brief']['topics'][0]['id'] == 'topic-api'
    assert parsed['approx_tokens'] <= parsed['token_budget']

    prompt_res = by_id[7]['result']
    assert len(prompt_res['messages']) == 1
    assert prompt_res['messages'][0]['role'] == 'user'
    prompt_text = prompt_res['messages'][0]['content']['text']
    assert '# Topic Brief: Checkout API errors' in prompt_text
    assert 'What timeout order should we enforce?' in prompt_text
    assert 'keepalive ordering' in prompt_text

    conv_res = by_id[8]['result']
    assert conv_res['isError'] is False
    assert '[correction]' in conv_res['content'][0]['text']

    schema_res = by_id[9]['result']
    assert schema_res['isError'] is False
    schema = json.loads(schema_res['content'][0]['text'])
    assert any('Topic' in row['labels'] for row in schema['labels'])

    cypher_res = by_id[10]['result']
    assert cypher_res['isError'] is False
    cypher_data = json.loads(cypher_res['content'][0]['text'])
    assert [r['id'] for r in cypher_data['rows']] == ['topic-api', 'topic-garden', 'topic-gw']

    write_res = by_id[11]['result']
    assert write_res['isError'] is True
    assert 'Error:' in write_res['content'][0]['text']


def test_mcp_error_handling_and_prompt_validation(tmp_path):
    store_path = tmp_path / 'store'
    seed_rich_graph(store_path)
    orthogonal = [0.0] * 384
    orthogonal[9] = 1.0
    server = MCPServer(store_path, embedder=FixedEmbedder(default=orthogonal))

    bad_method = server.handle_message({'jsonrpc': '2.0', 'id': 1, 'method': 'unknown/op'})
    assert bad_method['error']['code'] == -32601

    bad_tool = server.handle_message({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {'name': 'nope', 'arguments': {}}})
    assert bad_tool['result']['isError'] is True

    bad_args = server.handle_message({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'recall_topic', 'arguments': {'prompt': ''}}})
    assert bad_args['result']['isError'] is True

    bad_prompt_name = server.handle_message({'jsonrpc': '2.0', 'id': 4, 'method': 'prompts/get', 'params': {'name': 'unknown', 'arguments': {'topic': 'x'}}})
    assert bad_prompt_name['error']['code'] == -32602

    missing_topic = server.handle_message({'jsonrpc': '2.0', 'id': 5, 'method': 'prompts/get', 'params': {'name': 'continue', 'arguments': {}}})
    assert missing_topic['error']['code'] == -32602

    # Unmatched continue prompt still succeeds cleanly with explicit no relevant history found.
    miss_prompt = server.handle_message({'jsonrpc': '2.0', 'id': 6, 'method': 'prompts/get', 'params': {'name': 'continue', 'arguments': {'topic': 'What is the capital of France?'}}})
    assert 'result' in miss_prompt
    assert 'no relevant history found' in miss_prompt['result']['messages'][0]['content']['text'].lower()

    # Malformed JSON over stdio yields JSON-RPC parse error -32700 without crashing
    stdin = io.StringIO('not-json\n')
    stdout = io.StringIO()
    stderr = io.StringIO()
    serve_stdio(store_path, stdin=stdin, stdout=stdout, stderr=stderr, embedder=FixedEmbedder())
    err_resp = json.loads(stdout.getvalue().strip())
    assert err_resp['error']['code'] == -32700


def test_mcp_cli_subprocess_handshake_on_synthetic_store(tmp_path):
    store_path = tmp_path / 'store'
    seed_rich_graph(store_path)
    payload = '\n'.join([
        json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-03-26', 'capabilities': {}, 'clientInfo': {'name': 'subproc-test', 'version': '0.1'}}}),
        json.dumps({'jsonrpc': '2.0', 'method': 'notifications/initialized'}),
        json.dumps({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}}),
        json.dumps({'jsonrpc': '2.0', 'id': 3, 'method': 'prompts/list', 'params': {}}),
        json.dumps({'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': {'name': 'get_schema', 'arguments': {}}}),
        json.dumps({'jsonrpc': '2.0', 'id': 5, 'method': 'tools/call', 'params': {'name': 'get_conversation', 'arguments': {'conversation_id': 'c1'}}}),
    ]) + '\n'
    proc = subprocess.run(
        [sys.executable, '-m', 'pa.cli', 'mcp', '--store', str(store_path)],
        input=payload,
        text=True,
        capture_output=True,
        timeout=30,
        check=True,
    )
    msgs = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert len(msgs) == 5
    assert msgs[0]['result']['protocolVersion'] == '2025-03-26'
    assert 'recall_topic' in [t['name'] for t in msgs[1]['result']['tools']]
    assert 'continue' in [p['name'] for p in msgs[2]['result']['prompts']]
    assert msgs[3]['result']['isError'] is False
    assert 'Diagnose checkout 502' in msgs[4]['result']['content'][0]['text']


def test_mcp_continue_prompt_searches_by_topic_only(tmp_path):
    store_path = tmp_path / 'store'
    seed_rich_graph(store_path)
    embedder = FixedEmbedder(
        mapping={'basil': _vec(0.0, 0.0, 1.0), 'checkout': _vec(1.0, 0.0, 0.0)},
        default=_vec(0.0, 1.0, 0.0),
    )
    server = MCPServer(store_path, embedder=embedder)
    # Follow-up question strongly references another topic (indoor basil / garden herbs),
    # but `continue` must recall the requested `topic` only without drifting.
    resp = server.handle_message({
        'jsonrpc': '2.0',
        'id': 1,
        'method': 'prompts/get',
        'params': {
            'name': 'continue',
            'arguments': {
                'topic': 'checkout API',
                'question': 'Compare this with indoor basil garden herbs soil watering schedule',
            },
        },
    })
    text = resp['result']['messages'][0]['content']['text']
    assert '# Topic Brief: Checkout API errors' in text
    assert 'Garden herbs' not in text
    assert 'Compare this with indoor basil garden herbs soil watering schedule' in text


def test_mcp_reports_degraded_search_as_error_not_no_match(tmp_path):
    class BrokenEmbedder:
        def embed(self, texts):
            raise RuntimeError('embedding weights unavailable')

    store_path = tmp_path / 'store'
    seed_rich_graph(store_path)
    server = MCPServer(store_path, embedder=BrokenEmbedder())

    tool_resp = server.handle_message({
        'jsonrpc': '2.0',
        'id': 1,
        'method': 'tools/call',
        'params': {'name': 'recall_topic', 'arguments': {'prompt': 'quantum flux calibration'}},
    })
    assert tool_resp['result']['isError'] is True
    tool_text = tool_resp['result']['content'][0]['text']
    assert 'unavailable' in tool_text.lower()
    assert 'no relevant history found' not in tool_text.lower()

    prompt_resp = server.handle_message({
        'jsonrpc': '2.0',
        'id': 2,
        'method': 'prompts/get',
        'params': {'name': 'continue', 'arguments': {'topic': 'quantum flux calibration'}},
    })
    prompt_text = prompt_resp['result']['messages'][0]['content']['text']
    assert 'unavailable' in prompt_text.lower()
    assert 'treat this as a fresh conversation' not in prompt_text.lower()
