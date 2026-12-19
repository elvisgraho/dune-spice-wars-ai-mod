"""Local faction-scoped MCP server adapter (LLM-STEERING.md §6).

Pure Python stdlib JSON-RPC 2.0 MCP server over stdio (zero external dependencies).
Exposes ONLY the 11 faction-scoped operations from `steer.interface.FactionInterface`
with explicit input and output JSON schemas:
  readPair, quoteTrade, commitTrade, seekTruce, keepPeace, readCouncil,
  pledgeVote, readCommitments, reviseDecision, getResult, reply.

Security & control invariants:
- Binds `faction`, `match`, and `HostPermissions` outside the model; no tool can change
  host grants or switch factions.
- Single controller per seat (`SeatControllerLock`): replacing a controller immediately
  invalidates the prior controller token and rejects late replies with `controller_replaced`.
- Retrying the same `decisionId` with identical terms returns the existing receipt;
  reusing a `decisionId` with changed terms returns `changed_terms`.
- Cleanly separates validation/controller errors (`isError: true`) from valid reads
  reporting an opponent refusal (`isError: false`, `stage: "refused"`).
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

if __name__ == '__main__':
    _tools = str(Path(__file__).resolve().parents[1])
    if _tools not in sys.path:
        sys.path.insert(0, _tools)
    sys.path[:] = [p for p in sys.path if Path(p or '.').resolve() != Path(__file__).resolve().parent]

from steer.interface import FactionInterface, HostPermissions

PROTOCOL_VERSION = '2025-06-18'
SERVER_INFO = {'name': 'd4x-steer-mcp', 'version': '1.0.0'}

_LEG_SCHEMA = {
    'type': 'object',
    'properties': {
        'res': {'type': 'string', 'minLength': 1},
        'qty': {'type': 'integer', 'minimum': 1},
    },
    'required': ['res', 'qty'],
    'additionalProperties': False,
}

_COMMON_OUTPUT_SCHEMA = {
    'type': 'object',
    'properties': {
        'ok': {'type': 'boolean'},
        'stage': {'type': 'string'},
        'decisionId': {'type': 'integer'},
        'quoteId': {'type': 'string'},
        'reason': {'type': 'string'},
        'errorType': {'type': 'string'},
        'duplicate': {'type': 'boolean'},
    },
    'required': ['ok'],
}

TOOL_SPECS: tuple[dict, ...] = (
    {
        'name': 'readPair',
        'description': 'Read visible relationship status, pending offers, audience-filtered commitments, supported actions, remaining limits, and pair revision for one peer faction.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'peer': {'type': 'string', 'minLength': 1},
                'controllerToken': {'type': 'string'},
            },
            'required': ['peer'],
            'additionalProperties': False,
        },
        'outputSchema': _COMMON_OUTPUT_SCHEMA,
    },
    {
        'name': 'quoteTrade',
        'description': 'Evaluate a Normal resource trade read-only against live stock, shared budget, and host limits (zero mutation, zero reservation). Returns an immutable quoteId or concrete blocker.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'peer': {'type': 'string', 'minLength': 1},
                'give': {'type': 'array', 'items': _LEG_SCHEMA},
                'ask': {'type': 'array', 'items': _LEG_SCHEMA},
                'direction': {'type': 'string', 'enum': ['send', 'receive']},
                'style': {'type': 'string', 'enum': ['Normal']},
                'treaties': {'type': 'array', 'items': {'type': 'string'}},
                'controllerToken': {'type': 'string'},
            },
            'required': ['peer', 'give', 'ask', 'direction'],
            'additionalProperties': False,
        },
        'outputSchema': _COMMON_OUTPUT_SCHEMA,
    },
    {
        'name': 'commitTrade',
        'description': 'Commit a quoted trade (or quote+commit in one turn for a firm offer), reserving funds and publishing a v4 commitTrade command. Retrying the same decisionId with identical terms returns the existing receipt.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'quoteId': {'type': 'string', 'minLength': 1},
                'peer': {'type': 'string', 'minLength': 1},
                'give': {'type': 'array', 'items': _LEG_SCHEMA},
                'ask': {'type': 'array', 'items': _LEG_SCHEMA},
                'direction': {'type': 'string', 'enum': ['send', 'receive']},
                'style': {'type': 'string', 'enum': ['Normal']},
                'treaties': {'type': 'array', 'items': {'type': 'string'}},
                'maxAttempts': {'type': 'integer', 'minimum': 1},
                'decisionId': {'type': 'integer', 'minimum': 1},
                'audience': {'type': 'string'},
                'expectedRevision': {'type': 'integer', 'minimum': 0},
                'controllerToken': {'type': 'string'},
            },
            'additionalProperties': False,
        },
        'outputSchema': _COMMON_OUTPUT_SCHEMA,
    },
    {
        'name': 'seekTruce',
        'description': 'Authorize a Normal truce offer or matching acceptance with explicit known deadlines (by, keepUntil) and Influence cap. Rejects unknown/invented deadlines.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'peer': {'type': 'string', 'minLength': 1},
                'by': {'type': 'number', 'exclusiveMinimum': 0},
                'keepUntil': {'type': 'number', 'exclusiveMinimum': 0},
                'maxInfluence': {'type': 'integer', 'minimum': 0},
                'standDown': {'type': 'boolean'},
                'strict': {'type': 'boolean'},
                'decisionId': {'type': 'integer', 'minimum': 1},
                'audience': {'type': 'string'},
                'expectedRevision': {'type': 'integer', 'minimum': 0},
                'controllerToken': {'type': 'string'},
            },
            'required': ['peer', 'by', 'keepUntil', 'maxInfluence'],
            'additionalProperties': False,
        },
        'outputSchema': _COMMON_OUTPUT_SCHEMA,
    },
    {
        'name': 'keepPeace',
        'description': 'Record peace protection through an explicit known deadline (`until`) when peace already holds with `peer`.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'peer': {'type': 'string', 'minLength': 1},
                'until': {'type': 'number', 'exclusiveMinimum': 0},
                'standDown': {'type': 'boolean'},
                'decisionId': {'type': 'integer', 'minimum': 1},
                'audience': {'type': 'string'},
                'expectedRevision': {'type': 'integer', 'minimum': 0},
                'controllerToken': {'type': 'string'},
            },
            'required': ['peer', 'until'],
            'additionalProperties': False,
        },
        'outputSchema': _COMMON_OUTPUT_SCHEMA,
    },
    {
        'name': 'readCouncil',
        'description': 'Read visible Landsraad council phase, deadline, proposals (clearly marking pre-opening predicted charters and unknown slots), legal choices, budget, existing pledge, and revision.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'council': {'type': 'integer', 'minimum': 1},
                'controllerToken': {'type': 'string'},
            },
            'additionalProperties': False,
        },
        'outputSchema': _COMMON_OUTPUT_SCHEMA,
    },
    {
        'name': 'pledgeVote',
        'description': 'Reserve and enforce a conditional council ballot pledge against shared Influence budget and whole-ballot cap.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'council': {'type': 'integer', 'minimum': 1},
                'resolution': {'type': 'string', 'minLength': 1},
                'choice': {'type': 'object'},
                'votes': {'type': 'integer', 'minimum': 0},
                'maxInfluence': {'type': 'integer', 'minimum': 0},
                'decisionId': {'type': 'integer', 'minimum': 1},
                'audience': {'type': 'string'},
                'expectedRevision': {'type': 'integer', 'minimum': 0},
                'controllerToken': {'type': 'string'},
            },
            'required': ['council', 'resolution', 'choice', 'votes', 'maxInfluence'],
            'additionalProperties': False,
        },
        'outputSchema': _COMMON_OUTPUT_SCHEMA,
    },
    {
        'name': 'readCommitments',
        'description': 'List active obligations, remaining rolling limits, and deadlines, strictly filtered by audience when speaking to another player.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'audience': {'type': 'string'},
                'controllerToken': {'type': 'string'},
            },
            'additionalProperties': False,
        },
        'outputSchema': _COMMON_OUTPUT_SCHEMA,
    },
    {
        'name': 'reviseDecision',
        'description': 'Withdraw or replace a pending decision at expectedRevision. Accepted promises require release terms, explicit renegotiation, or host-authorized breach; sent offers and committed ballots are immutable.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'id': {'type': 'integer', 'minimum': 1},
                'expectedRevision': {'type': 'integer', 'minimum': 0},
                'replacement': {'type': ['object', 'null']},
                'renegotiated': {'type': 'boolean'},
                'authorizeBreach': {'type': 'boolean'},
                'breachCause': {'type': 'string'},
                'controllerToken': {'type': 'string'},
            },
            'required': ['id', 'expectedRevision', 'replacement'],
            'additionalProperties': False,
        },
        'outputSchema': _COMMON_OUTPUT_SCHEMA,
    },
    {
        'name': 'getResult',
        'description': 'Query the last verified stage, reason, and next legal opportunity for a decisionId or quoteId. A valid read showing opponent refusal is NOT a validation error.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'id': {'type': ['integer', 'string']},
                'controllerToken': {'type': 'string'},
            },
            'required': ['id'],
            'additionalProperties': False,
        },
        'outputSchema': _COMMON_OUTPUT_SCHEMA,
    },
    {
        'name': 'reply',
        'description': 'Render a grounded transactional or conversational reply. Transactional confirmations require a matching verified resultId.',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'thread': {'type': 'string', 'minLength': 1},
                'speechAct': {'type': 'string', 'minLength': 1},
                'resultId': {'type': ['integer', 'string', 'null']},
                'tone': {'type': 'string'},
                'freeText': {'type': 'string'},
                'controllerToken': {'type': 'string'},
            },
            'required': ['thread', 'speechAct'],
            'additionalProperties': False,
        },
        'outputSchema': _COMMON_OUTPUT_SCHEMA,
    },
)

TOOL_BY_NAME: dict[str, dict] = {spec['name']: spec for spec in TOOL_SPECS}
READ_ONLY_TOOLS = frozenset({'readPair', 'readCouncil', 'readCommitments', 'getResult'})


@dataclass(frozen=True)
class ControllerLease:
    faction: str
    controller_id: str
    token: str
    epoch: int


class SeatControllerLock:
    """Enforces a single active controller per delegated faction seat.

    Replacing a controller increments `epoch` and issues a fresh token; any late tool call
    carrying a replaced controller's token is rejected with `controller_replaced`.
    """

    def __init__(self, faction: str):
        self.faction = faction
        self._lock = threading.RLock()
        self._epoch = 0
        self._active: ControllerLease | None = None

    @property
    def active(self) -> ControllerLease | None:
        with self._lock:
            return self._active

    def acquire(self, controller_id: str) -> ControllerLease:
        if not isinstance(controller_id, str) or not controller_id:
            raise ValueError('controller_id must be a non-empty string')
        with self._lock:
            self._epoch += 1
            tok = f'ctrl-{self.faction}-{self._epoch}-{secrets.token_hex(6)}'
            lease = ControllerLease(self.faction, controller_id, tok, self._epoch)
            self._active = lease
            return lease

    def verify(self, token: str | None) -> tuple[bool, str]:
        with self._lock:
            if self._active is None:
                return True, ''
            if not token or token != self._active.token:
                return False, f'controller_replaced (active epoch={self._active.epoch}, holder={self._active.controller_id})'
            return True, ''


def _validate_arguments(spec: dict, args: dict) -> str | None:
    """Validate tool call arguments strictly against `spec['inputSchema']`."""
    if not isinstance(args, dict):
        return 'arguments must be a JSON object'
    schema = spec['inputSchema']
    props = schema.get('properties', {})
    required = schema.get('required', [])
    for req in required:
        if req not in args:
            return f'missing required argument {req!r}'
    if schema.get('additionalProperties') is False:
        extra = sorted(set(args) - set(props))
        if extra:
            return f'unexpected argument(s): {", ".join(extra)}'
    for k, val in args.items():
        pspec = props.get(k)
        if pspec is None:
            continue
        expected = pspec.get('type')
        if expected is None:
            continue
        types = expected if isinstance(expected, list) else [expected]
        if not _matches_json_type(val, types):
            return f'argument {k!r} must have type {expected}, got {type(val).__name__}'
        if 'enum' in pspec and val not in pspec['enum']:
            return f'argument {k!r} must be one of {pspec["enum"]}, got {val!r}'
        if 'minLength' in pspec and isinstance(val, str) and len(val) < pspec['minLength']:
            return f'argument {k!r} must be non-empty'
        if 'minimum' in pspec and isinstance(val, (int, float)) and not isinstance(val, bool) and val < pspec['minimum']:
            return f'argument {k!r} must be >= {pspec["minimum"]}, got {val!r}'
        if 'exclusiveMinimum' in pspec and isinstance(val, (int, float)) and not isinstance(val, bool) and val <= pspec['exclusiveMinimum']:
            return f'argument {k!r} must be > {pspec["exclusiveMinimum"]}, got {val!r}'
    return None


def _matches_json_type(val, types: list[str]) -> bool:
    for t in types:
        if t == 'null' and val is None:
            return True
        if t == 'boolean' and isinstance(val, bool):
            return True
        if t == 'integer' and isinstance(val, int) and not isinstance(val, bool):
            return True
        if t == 'number' and isinstance(val, (int, float)) and not isinstance(val, bool):
            return True
        if t == 'string' and isinstance(val, str):
            return True
        if t == 'array' and isinstance(val, list):
            return True
        if t == 'object' and isinstance(val, dict):
            return True
    return False


class MCPFactionServer:
    """JSON-RPC 2.0 MCP adapter wrapping one faction-scoped `FactionInterface`."""

    def __init__(self, iface: FactionInterface, *, seat_lock: SeatControllerLock | None = None,
                 controller_token: str | None = None):
        self.iface = iface
        self.seat_lock = seat_lock or SeatControllerLock(iface.faction)
        self.default_controller_token = controller_token
        self.initialized = False

    def handle_request(self, req: dict) -> dict | None:
        """Process one JSON-RPC 2.0 request dict. Returns response dict, or None for notifications."""
        if not isinstance(req, dict) or req.get('jsonrpc') != '2.0':
            return self._jsonrpc_error(req.get('id') if isinstance(req, dict) else None, -32600, 'Invalid Request')
        method = req.get('method')
        req_id = req.get('id')
        params = req.get('params') or {}
        is_notification = 'id' not in req

        if not isinstance(method, str):
            return self._jsonrpc_error(req_id, -32600, 'Invalid Request: missing method')

        if method == 'notifications/initialized':
            self.initialized = True
            return None if is_notification else self._jsonrpc_ok(req_id, {})

        if method == 'initialize':
            self.initialized = True
            return self._jsonrpc_ok(req_id, {
                'protocolVersion': PROTOCOL_VERSION,
                'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': SERVER_INFO,
                'faction': self.iface.faction,
            })

        if method == 'ping':
            return self._jsonrpc_ok(req_id, {})

        if method == 'tools/list':
            return self._jsonrpc_ok(req_id, {'tools': list(TOOL_SPECS)})

        if method == 'tools/call':
            if not isinstance(params, dict):
                return self._jsonrpc_error(req_id, -32602, 'Invalid params for tools/call')
            name = params.get('name')
            arguments = params.get('arguments')
            if arguments is None:
                arguments = {}
            tool_result = self.call_tool(name, arguments)
            return self._jsonrpc_ok(req_id, tool_result)

        if is_notification:
            return None
        return self._jsonrpc_error(req_id, -32601, f'Method not found: {method}')

    def call_tool(self, name: str, arguments: dict) -> dict:
        """Execute one faction-scoped MCP tool call and return MCP CallToolResult."""
        spec = TOOL_BY_NAME.get(name)
        if spec is None:
            return self._tool_error('validation_error', f'unknown tool {name!r}')

        val_err = _validate_arguments(spec, arguments)
        if val_err is not None:
            return self._tool_error('validation_error', val_err)

        args = dict(arguments)
        tok = args.pop('controllerToken', self.default_controller_token)
        # Single controller per seat check: reject late replies from any replaced controller!
        ok_lock, lock_reason = self.seat_lock.verify(tok)
        if not ok_lock:
            return self._tool_error('controller_replaced', lock_reason, code='controller_replaced')

        fn = getattr(self.iface, name)
        try:
            res = fn(**args)
        except (TypeError, ValueError) as exc:
            return self._tool_error('validation_error', str(exc))

        # Cleanly separate valid reads showing opponent refusal from validation/controller errors!
        if name in READ_ONLY_TOOLS:
            if not res.get('ok'):
                return self._tool_error('validation_error', res.get('reason', 'read failed'), extra=res)
            return self._tool_ok(res)

        if not res.get('ok'):
            err_code = res.get('error') or res.get('blocker') or 'action_refused'
            if err_code == 'changed_terms':
                err_type = 'changed_terms'
            elif err_code in ('not_delegated', 'spectator_readonly', 'human_takeover', 'gifts_not_permitted',
                              'trade_disallowed', 'truce_disallowed', 'vote_pledge_disallowed', 'host_betrayal_ban'):
                err_type = 'permission_denied'
            elif err_code in ('unknown_deadline', 'invalid_terms', 'invalid_pledge', 'invalid_action',
                              'invalid_direction', 'unsupported_style', 'unverified_claim', 'invalid_thread',
                              'invalid_speech_act', 'unknown_speech_act', 'missing_quote_or_terms'):
                err_type = 'validation_error'
            else:
                err_type = 'action_refused'
            return self._tool_error(err_type, res.get('reason', err_code), code=err_code, extra=res)

        return self._tool_ok(res)

    @staticmethod
    def _tool_ok(payload: dict) -> dict:
        return {
            'content': [{'type': 'text', 'text': json.dumps(payload, separators=(',', ':'), sort_keys=True)}],
            'structuredContent': payload,
            'isError': False,
        }

    @staticmethod
    def _tool_error(error_type: str, reason: str, *, code: str | None = None, extra: dict | None = None) -> dict:
        payload = {
            **(extra or {}),
            'ok': False,
            'errorType': error_type,
            'error': code or error_type,
            'reason': reason,
        }
        return {
            'content': [{'type': 'text', 'text': json.dumps(payload, separators=(',', ':'), sort_keys=True)}],
            'structuredContent': payload,
            'isError': True,
        }

    @staticmethod
    def _jsonrpc_ok(req_id, result: dict) -> dict:
        return {'jsonrpc': '2.0', 'id': req_id, 'result': result}

    @staticmethod
    def _jsonrpc_error(req_id, code: int, message: str) -> dict:
        return {'jsonrpc': '2.0', 'id': req_id, 'error': {'code': code, 'message': message}}


def serve_stdio(server: MCPFactionServer, stdin=None, stdout=None):
    """Serve JSON-RPC 2.0 MCP messages over stdio (supports newline JSON and Content-Length framing)."""
    inp = stdin if stdin is not None else sys.stdin.buffer
    out = stdout if stdout is not None else sys.stdout.buffer

    while True:
        line = inp.readline()
        if not line:
            break
        if isinstance(line, str):
            line_b = line.encode('utf-8')
        else:
            line_b = line
        stripped = line_b.strip()
        if not stripped:
            continue

        framed = False
        if stripped.lower().startswith(b'content-length:'):
            framed = True
            try:
                length = int(stripped.split(b':', 1)[1].strip())
            except ValueError:
                continue
            # Drain remaining headers until blank line.
            while True:
                hdr = inp.readline()
                if not hdr or hdr.strip() == b'':
                    break
            body = inp.read(length)
            if isinstance(body, str):
                body = body.encode('utf-8')
        else:
            body = stripped

        try:
            req = json.loads(body.decode('utf-8'))
        except (UnicodeDecodeError, ValueError):
            resp = server._jsonrpc_error(None, -32700, 'Parse error')
        else:
            resp = server.handle_request(req)

        if resp is None:
            continue
        encoded = json.dumps(resp, separators=(',', ':'), sort_keys=True).encode('utf-8')
        if framed:
            frame = f'Content-Length: {len(encoded)}\r\n\r\n'.encode('ascii') + encoded
            out.write(frame)
        else:
            out.write(encoded + b'\n')
        out.flush()


def main(argv=None):
    tools_dir = Path(__file__).resolve().parents[1]
    if str(tools_dir) not in sys.path:
        sys.path.insert(0, str(tools_dir))
    p = argparse.ArgumentParser(prog='steer-mcp', description='Local faction-scoped MCP server (stdio JSON-RPC 2.0)')
    p.add_argument('--faction', required=True, help='delegated faction seat (e.g. Harkonnen)')
    p.add_argument('--match', default=None, help='active match session token')
    p.add_argument('--spectator', action='store_true', help='read-only spectator mode')
    p.add_argument('--controller-id', default='stdio-controller', help='seat controller identifier')
    a = p.parse_args(argv)

    perms = HostPermissions(delegated=True, spectator_only=bool(a.spectator))
    iface = FactionInterface(a.faction, match=a.match, permissions=perms)
    lock = SeatControllerLock(a.faction)
    lease = lock.acquire(a.controller_id)
    server = MCPFactionServer(iface, seat_lock=lock, controller_token=lease.token)
    serve_stdio(server)


if __name__ == '__main__':
    main()
