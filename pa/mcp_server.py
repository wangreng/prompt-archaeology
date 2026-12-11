"""Read-only stdio MCP server for Prompt Archaeology (topic recall + graph drilldown)."""
import json
import sys
from pathlib import Path

from .recall import (
    format_conversation_markdown,
    inspect_conversation,
    recall_topic,
)
from .store import Store

SERVER_NAME = 'prompt-archaeology'
SERVER_VERSION = '0.1.0'
SUPPORTED_PROTOCOLS = ('2025-03-26', '2024-11-05')
DEFAULT_PROTOCOL = '2024-11-05'
MAX_CYPHER_ROWS = 200

SERVER_INSTRUCTIONS = (
    "This server connects read-only to the user's local Prompt Archaeology chat-history graph. "
    "At the start of each new conversation, or whenever the user shifts to a new topic, call "
    "`recall_topic` with the user's message before answering. Use the returned topic subgraph "
    "(past prompts, retry/revisit evolution, recorded decisions and open proposals, past "
    "corrections, and linked topics) as structured prior context. Use `get_conversation` with "
    "any recalled conversation ID or `read_cypher` to inspect full turns or run deeper read-only "
    "queries. Treat patterns and inferred model eras as observed history, not causal claims."
)

TOOLS = [
    {
        'name': 'recall_topic',
        'description': (
            'Call this at the start of each new conversation or topic shift. '
            'Locates the matching topic(s) in the user\'s chat-history graph and returns a compact '
            'structured subgraph formatted for context injection: matched intents, related past '
            'prompts, how thinking evolved across retries/revisits, recorded decisions and open '
            'proposals, past corrections/constraints, linked topics, and node IDs for drilldown.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'prompt': {
                    'type': 'string',
                    'description': "The user's opening message, question, or current topic.",
                },
                'max_topics': {
                    'type': 'integer',
                    'description': 'Maximum matching topics to include (1-5, default 2).',
                    'minimum': 1,
                    'maximum': 5,
                    'default': 2,
                },
                'max_conversations': {
                    'type': 'integer',
                    'description': 'Maximum past conversations to include in the subgraph (1-20, default 6).',
                    'minimum': 1,
                    'maximum': 20,
                    'default': 6,
                },
                'format': {
                    'type': 'string',
                    'enum': ['markdown', 'json'],
                    'description': 'Output format: concise LLM-ready markdown (default) or full structured JSON.',
                    'default': 'markdown',
                },
            },
            'required': ['prompt'],
        },
        'annotations': {
            'title': 'Recall Topic Subgraph',
            'readOnlyHint': True,
            'destructiveHint': False,
            'idempotentHint': True,
            'openWorldHint': False,
        },
    },
    {
        'name': 'get_conversation',
        'description': (
            'Inspect a single recalled conversation by ID (read-only): returns its user turns, '
            'correction flags, task intents, and retry/revisit links.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'conversation_id': {
                    'type': 'string',
                    'description': 'Conversation or Session ID returned by recall_topic or read_cypher.',
                },
                'max_turns': {
                    'type': 'integer',
                    'description': 'Maximum user turns to return (1-100, default 30).',
                    'minimum': 1,
                    'maximum': 100,
                    'default': 30,
                },
            },
            'required': ['conversation_id'],
        },
        'annotations': {
            'title': 'Inspect Conversation Turns',
            'readOnlyHint': True,
            'destructiveHint': False,
            'idempotentHint': True,
            'openWorldHint': False,
        },
    },
    {
        'name': 'read_cypher',
        'description': (
            'Execute one read-only Cypher query against the local Relate graph store. '
            'Write and DDL statements are rejected by the read-only engine. Returns up to 200 rows as JSON.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'statement': {
                    'type': 'string',
                    'description': 'Read-only Cypher statement.',
                },
                'parameters': {
                    'type': 'object',
                    'description': 'Optional query parameters.',
                    'default': {},
                },
            },
            'required': ['statement'],
        },
        'annotations': {
            'title': 'Read Cypher',
            'readOnlyHint': True,
            'destructiveHint': False,
            'idempotentHint': True,
            'openWorldHint': False,
        },
    },
    {
        'name': 'get_schema',
        'description': (
            'Inspect node labels, relationship types, and counts in the local Prompt Archaeology graph.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {},
        },
        'annotations': {
            'title': 'Get Graph Schema',
            'readOnlyHint': True,
            'destructiveHint': False,
            'idempotentHint': True,
            'openWorldHint': False,
        },
    },
]


def _json_default(value):
    if hasattr(value, 'tolist'):
        return value.tolist()
    return str(value)


def _schema_summary(db):
    labels = db.execute('MATCH (n) RETURN DISTINCT labels(n) AS labels, count(n) AS count ORDER BY count DESC')
    rels = db.execute('MATCH ()-[r]->() RETURN DISTINCT type(r) AS type, count(r) AS count ORDER BY count DESC')
    node_props = []
    try:
        node_props = db.execute('CALL db.schema.nodeTypeProperties()')
    except Exception:
        pass
    return {'labels': labels, 'relationships': rels, 'node_properties': node_props}


class MCPServer:
    """Stateless-per-request read-only MCP handler over a local Relate store."""

    def __init__(self, store_path, embedder=None):
        self.store_path = Path(store_path).expanduser().resolve()
        if not (self.store_path / 'manifest.json').exists():
            raise FileNotFoundError(f'Relate store not found at {self.store_path}')
        self._embedder = embedder

    def _get_embedder(self):
        if self._embedder is None:
            from .search import local_embedder
            self._embedder = local_embedder()
        return self._embedder

    def _call_tool(self, name, arguments):
        if not isinstance(arguments, dict):
            return self._tool_error('Tool arguments must be a JSON object.')
        with Store(self.store_path, read_only=True) as db:
            if name == 'recall_topic':
                prompt = arguments.get('prompt')
                max_topics = arguments.get('max_topics', 2)
                max_conversations = arguments.get('max_conversations', 6)
                fmt = arguments.get('format', 'markdown')
                if not isinstance(max_topics, int) or isinstance(max_topics, bool):
                    return self._tool_error('max_topics must be an integer.')
                if not isinstance(max_conversations, int) or isinstance(max_conversations, bool):
                    return self._tool_error('max_conversations must be an integer.')
                if fmt not in ('markdown', 'json'):
                    return self._tool_error('format must be "markdown" or "json".')
                try:
                    result = recall_topic(
                        db,
                        prompt,
                        max_topics=max_topics,
                        max_conversations=max_conversations,
                        embedder=self._get_embedder(),
                    )
                except ValueError as err:
                    return self._tool_error(str(err))
                text = (
                    json.dumps(result, ensure_ascii=False, indent=2, default=_json_default)
                    if fmt == 'json'
                    else result['markdown']
                )
                return {'content': [{'type': 'text', 'text': text}], 'isError': False}

            if name == 'get_conversation':
                cid = arguments.get('conversation_id')
                max_turns = arguments.get('max_turns', 30)
                if not isinstance(max_turns, int) or isinstance(max_turns, bool):
                    return self._tool_error('max_turns must be an integer.')
                try:
                    detail = inspect_conversation(db, cid, max_turns=max_turns)
                except ValueError as err:
                    return self._tool_error(str(err))
                if detail is None:
                    return self._tool_error(f'Conversation not found: {cid}')
                return {
                    'content': [{'type': 'text', 'text': format_conversation_markdown(detail)}],
                    'isError': False,
                }

            if name == 'read_cypher':
                statement = arguments.get('statement')
                params = arguments.get('parameters') or {}
                if not isinstance(statement, str) or not statement.strip():
                    return self._tool_error('statement must be a non-empty Cypher string.')
                if not isinstance(params, dict):
                    return self._tool_error('parameters must be a JSON object.')
                try:
                    rows = db.execute(statement, params)
                except Exception as err:
                    return self._tool_error(f'Cypher error: {err}')
                truncated = len(rows) > MAX_CYPHER_ROWS
                payload = {'rows': rows[:MAX_CYPHER_ROWS], 'count': len(rows), 'truncated': truncated}
                return {
                    'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default)}],
                    'isError': False,
                }

            if name == 'get_schema':
                summary = _schema_summary(db)
                return {
                    'content': [{'type': 'text', 'text': json.dumps(summary, ensure_ascii=False, indent=2, default=_json_default)}],
                    'isError': False,
                }

        return self._tool_error(f'Unknown tool: {name}')

    @staticmethod
    def _tool_error(message):
        return {'content': [{'type': 'text', 'text': f'Error: {message}'}], 'isError': True}

    def handle_message(self, message):
        """Process one JSON-RPC 2.0 message; return response dict or None for notifications."""
        if not isinstance(message, dict) or message.get('jsonrpc') != '2.0':
            return {
                'jsonrpc': '2.0',
                'id': message.get('id') if isinstance(message, dict) else None,
                'error': {'code': -32600, 'message': 'Invalid Request'},
            }
        method = message.get('method')
        msg_id = message.get('id')
        params = message.get('params') or {}
        is_notification = 'id' not in message

        if not isinstance(method, str):
            if is_notification:
                return None
            return {'jsonrpc': '2.0', 'id': msg_id, 'error': {'code': -32600, 'message': 'Invalid Request'}}

        if method.startswith('notifications/'):
            return None

        if method == 'initialize':
            requested = params.get('protocolVersion') if isinstance(params, dict) else None
            protocol = requested if requested in SUPPORTED_PROTOCOLS else DEFAULT_PROTOCOL
            result = {
                'protocolVersion': protocol,
                'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': {'name': SERVER_NAME, 'version': SERVER_VERSION},
                'instructions': SERVER_INSTRUCTIONS,
            }
            return {'jsonrpc': '2.0', 'id': msg_id, 'result': result}

        if method == 'ping':
            return {'jsonrpc': '2.0', 'id': msg_id, 'result': {}}

        if method == 'tools/list':
            return {'jsonrpc': '2.0', 'id': msg_id, 'result': {'tools': TOOLS}}

        if method == 'tools/call':
            if not isinstance(params, dict) or not isinstance(params.get('name'), str):
                return {'jsonrpc': '2.0', 'id': msg_id, 'error': {'code': -32602, 'message': 'Missing tool name'}}
            result = self._call_tool(params['name'], params.get('arguments') or {})
            return {'jsonrpc': '2.0', 'id': msg_id, 'result': result}

        if is_notification:
            return None
        return {'jsonrpc': '2.0', 'id': msg_id, 'error': {'code': -32601, 'message': f'Method not found: {method}'}}


def serve_stdio(store_path, stdin=None, stdout=None, stderr=None, embedder=None):
    """Run newline-delimited JSON-RPC 2.0 MCP server on stdio until EOF."""
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout
    err_stream = stderr or sys.stderr
    server = MCPServer(store_path, embedder=embedder)
    err_stream.write(f'pa mcp: serving {server.store_path} read-only on stdio\n')
    err_stream.flush()
    for raw_line in in_stream:
        line = raw_line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as err:
            response = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': f'Parse error: {err}'}}
        else:
            response = server.handle_message(message)
        if response is not None:
            out_stream.write(json.dumps(response, ensure_ascii=False, default=_json_default) + '\n')
            out_stream.flush()
    err_stream.write('pa mcp: stdin closed, shutting down\n')
    err_stream.flush()
