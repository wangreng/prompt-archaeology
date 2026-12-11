"""Read-only stdio MCP server for Prompt Archaeology (Topic Brief recall + continue prompt + drilldown)."""
import json
import sys
from pathlib import Path

from .recall import (
    DEFAULT_TOKEN_BUDGET,
    MAX_TOKEN_BUDGET,
    MIN_TOKEN_BUDGET,
    format_conversation_markdown,
    inspect_conversation,
    recall_topic,
)
from .store import Store

SERVER_NAME = 'prompt-archaeology'
SERVER_VERSION = '0.2.0'
SUPPORTED_PROTOCOLS = ('2025-03-26', '2024-11-05')
DEFAULT_PROTOCOL = '2024-11-05'
MAX_CYPHER_ROWS = 200

SERVER_INSTRUCTIONS = (
    "This server connects read-only to the user's local Prompt Archaeology chat-history graph. "
    "Call `recall_topic` at the start of a new conversation or on a clear topic shift when the user "
    "is asking about ongoing projects, recurring workflows, personal preferences, or past decisions. "
    "Do NOT call `recall_topic` for generic standalone questions (general knowledge, quick syntax "
    "lookups, one-off math/trivia, or self-contained tasks unrelated to prior history). "
    "`recall_topic` returns a token-bounded Topic Brief (match status, top 1-2 topics, current "
    "decisions separated from superseded ones, past corrections & constraints to avoid repeating, "
    "a 2-4 bullet chronological evolution arc, and graph IDs for drill-down) — or explicitly reports "
    "'no relevant history found' when nothing clears the confidence threshold. "
    "Users can also invoke the `continue` MCP prompt to deterministically inject a Topic Brief. "
    "Use `get_conversation` with any recalled conversation ID or `read_cypher` (also compatible with "
    "Relate's Cypher MCP) to inspect full turns. Treat patterns and inferred eras as observed history, "
    "not causal claims."
)

TOOLS = [
    {
        'name': 'recall_topic',
        'description': (
            'Call at the start of a new conversation or on a clear topic shift when the user is '
            'asking about ongoing projects, recurring workflows, preferences, or past decisions; '
            'do NOT call for generic standalone questions (general knowledge, quick syntax lookups, '
            'or one-off tasks unrelated to prior history). '
            'Returns a token-bounded Topic Brief (~1.5-2.5k tokens max) with match status, top 1-2 '
            'topics, current state & latest decisions clearly separated from superseded ones, '
            'first-class corrections & constraints so you do not repeat rejected approaches, a 2-4 '
            'bullet chronological evolution arc, and graph/prompt IDs for drill-down — or explicitly '
            'states "no relevant history found" when nothing clears the confidence threshold.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'prompt': {
                    'type': 'string',
                    'description': "The user's opening message, project/topic reference, or question.",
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
                    'description': 'Maximum past conversations to include in handles/arc (1-20, default 6).',
                    'minimum': 1,
                    'maximum': 20,
                    'default': 6,
                },
                'max_tokens': {
                    'type': 'integer',
                    'description': (
                        f'Approximate token budget for the Topic Brief markdown '
                        f'({MIN_TOKEN_BUDGET}-{MAX_TOKEN_BUDGET}, default {DEFAULT_TOKEN_BUDGET}).'
                    ),
                    'minimum': MIN_TOKEN_BUDGET,
                    'maximum': MAX_TOKEN_BUDGET,
                    'default': DEFAULT_TOKEN_BUDGET,
                },
                'format': {
                    'type': 'string',
                    'enum': ['markdown', 'json'],
                    'description': 'Output format: token-bounded Topic Brief markdown (default) or structured JSON.',
                    'default': 'markdown',
                },
            },
            'required': ['prompt'],
        },
        'annotations': {
            'title': 'Recall Topic Brief',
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

PROMPTS = [
    {
        'name': 'continue',
        'description': (
            'Deterministically pull a token-bounded Topic Brief from the local chat-history graph '
            'for an ongoing topic, project, or question, and inject it as prior context.'
        ),
        'arguments': [
            {
                'name': 'topic',
                'description': 'Topic, project, or opening question to recall prior history for.',
                'required': True,
            },
            {
                'name': 'question',
                'description': 'Optional follow-up question or next step to work on after loading history.',
                'required': False,
            },
        ],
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
            try:
                self._embedder = local_embedder()
            except Exception:
                return None
        return self._embedder

    def _call_tool(self, name, arguments):
        if not isinstance(arguments, dict):
            return self._tool_error('Tool arguments must be a JSON object.')
        with Store(self.store_path, read_only=True) as db:
            if name == 'recall_topic':
                prompt = arguments.get('prompt')
                max_topics = arguments.get('max_topics', 2)
                max_conversations = arguments.get('max_conversations', 6)
                max_tokens = arguments.get('max_tokens', DEFAULT_TOKEN_BUDGET)
                fmt = arguments.get('format', 'markdown')
                if not isinstance(max_topics, int) or isinstance(max_topics, bool):
                    return self._tool_error('max_topics must be an integer.')
                if not isinstance(max_conversations, int) or isinstance(max_conversations, bool):
                    return self._tool_error('max_conversations must be an integer.')
                if not isinstance(max_tokens, int) or isinstance(max_tokens, bool):
                    return self._tool_error('max_tokens must be an integer.')
                if fmt not in ('markdown', 'json'):
                    return self._tool_error('format must be "markdown" or "json".')
                try:
                    result = recall_topic(
                        db,
                        prompt,
                        max_topics=max_topics,
                        max_conversations=max_conversations,
                        max_tokens=max_tokens,
                        embedder=self._get_embedder(),
                    )
                except ValueError as err:
                    return self._tool_error(str(err))
                text = (
                    json.dumps(result, ensure_ascii=False, indent=2, default=_json_default)
                    if fmt == 'json'
                    else result['markdown']
                )
                is_error = result.get('match_status') == 'unavailable'
                return {'content': [{'type': 'text', 'text': text}], 'isError': is_error}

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

    def _get_prompt(self, name, arguments):
        if name != 'continue':
            return None, f'Unknown prompt: {name}'
        if not isinstance(arguments, dict):
            return None, 'Prompt arguments must be a JSON object.'
        raw_topic = arguments.get('topic')
        raw_question = arguments.get('question')
        if raw_topic is None or not isinstance(raw_topic, str) or not raw_topic.strip():
            return None, "Prompt 'continue' requires a non-empty 'topic' argument."
        if raw_question is not None and not isinstance(raw_question, str):
            return None, "Optional 'question' argument must be a string."
        topic = raw_topic.strip()
        question = raw_question.strip() if isinstance(raw_question, str) else ''
        query = topic

        with Store(self.store_path, read_only=True) as db:
            try:
                result = recall_topic(db, query, embedder=self._get_embedder())
            except ValueError as err:
                return None, str(err)

        if result['matched']:
            lead = (
                'Here is my grounded Topic Brief recalled from local Prompt Archaeology history. '
                'Respect active decisions (and distinguish them from superseded/landed ones), '
                'avoid repeating the listed corrections & constraints, and call `get_conversation` '
                'or `read_cypher` if you need verbatim turn details.'
            )
            if result.get('search_degraded'):
                lead += ' Note: local search was degraded, so this brief relies on fallback matching only.'
        elif result.get('match_status') == 'unavailable':
            lead = (
                'Local Prompt Archaeology recall search was unavailable (degraded), so prior history '
                'could not be checked reliably. Do not assume no prior history exists; check local '
                'embeddings/indexes or inspect the graph with `get_schema` / `read_cypher`.'
            )
        else:
            lead = (
                'No relevant prior history cleared the confidence threshold in local Prompt Archaeology. '
                'Treat this as a fresh conversation.'
            )
        user_request = f"Now let's continue on: {question or topic}"
        body = f'{lead}\n\n{result["markdown"]}\n\n---\n{user_request}'
        return {
            'description': f'Grounded Topic Brief for continuing: {topic[:100]}',
            'messages': [
                {
                    'role': 'user',
                    'content': {'type': 'text', 'text': body},
                }
            ],
        }, None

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
                'capabilities': {
                    'tools': {'listChanged': False},
                    'prompts': {'listChanged': False},
                },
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

        if method == 'prompts/list':
            return {'jsonrpc': '2.0', 'id': msg_id, 'result': {'prompts': PROMPTS}}

        if method == 'prompts/get':
            if not isinstance(params, dict) or not isinstance(params.get('name'), str):
                return {'jsonrpc': '2.0', 'id': msg_id, 'error': {'code': -32602, 'message': 'Missing prompt name'}}
            result, err_msg = self._get_prompt(params['name'], params.get('arguments') or {})
            if err_msg is not None:
                return {'jsonrpc': '2.0', 'id': msg_id, 'error': {'code': -32602, 'message': err_msg}}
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
