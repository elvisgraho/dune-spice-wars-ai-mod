"""Private local skirmish conversation panel (LLM-STEERING.md §5).

Lightweight localhost-only (`127.0.0.1`) HTTP+JSON + single-page HTML panel built purely
with Python stdlib `http.server` (zero external dependencies):
- Faction selector for delegated AI seats.
- Private transcript per delegated faction (HTML-escaped server-side and client-side).
- Live relationship status, council status, active offers & commitments with verified stages.
- Persona badge and host permission state.
- Message input strictly bound server-side to `local_human_faction`; read-only/disabled for
  spectators or on human takeover (POST /api/message returns 403 with zero mutation).
"""
from __future__ import annotations

import html
import json
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from steer.dialogue import DialogueCoordinator, escape_display_text

MAX_POST_BYTES = 16_384


class ChatPanelApp:
    """Thread-safe controller backing the localhost HTTP chat panel."""

    def __init__(self, coordinators: dict[str, DialogueCoordinator], *,
                 local_human_faction: str = 'Fremen', spectator: bool = False):
        if not coordinators:
            raise ValueError('ChatPanelApp requires at least one delegated faction coordinator')
        self.coordinators: dict[str, DialogueCoordinator] = dict(coordinators)
        self.local_human_faction = local_human_faction
        self.spectator = bool(spectator)
        self.lock = threading.RLock()

    def faction_names(self) -> list[str]:
        return sorted(self.coordinators.keys())

    def default_faction(self) -> str:
        return self.faction_names()[0]

    def get_state(self, faction: str | None = None) -> dict:
        with self.lock:
            target = faction if faction in self.coordinators else self.default_faction()
            coord = self.coordinators[target]
            iface = coord.iface
            can_deal, perm_blocker = iface.permissions.can_deal()
            read_only = self.spectator or not can_deal
            blocker = 'spectator_readonly' if self.spectator else perm_blocker
            pair = iface.readPair(self.local_human_faction)
            council = iface.readCouncil()
            commitments = iface.readCommitments(audience=self.local_human_faction)
            transcript = coord.memory.transcript_for(self.local_human_faction)
            offers = [
                {
                    'decisionId': rec.decision_id,
                    'kind': rec.kind,
                    'peer': rec.peer,
                    'stage': rec.stage,
                    'reason': escape_display_text(rec.reason),
                    'revision': rec.revision,
                    'deadline': rec.deadline_g,
                }
                for rec in iface.decisions.values()
                if rec.audience in (None, self.local_human_faction) or rec.peer == self.local_human_faction
            ]
            return {
                'ok': True,
                'factions': self.faction_names(),
                'selectedFaction': target,
                'localHumanFaction': self.local_human_faction,
                'match': iface.match,
                'g': round(iface.now, 2),
                'persona': coord.persona.prompt_view(),
                'spectator': self.spectator,
                'humanTakeover': iface.permissions.actor_human_takeover,
                'delegated': iface.permissions.delegated,
                'canDeal': not read_only,
                'readOnly': read_only,
                'blocker': blocker,
                'pair': pair,
                'council': council,
                'commitments': commitments.get('commitments', []),
                'offers': offers,
                'transcript': transcript,
            }

    def post_message(self, payload: dict) -> tuple[int, dict]:
        if not isinstance(payload, dict):
            return HTTPStatus.BAD_REQUEST, {'ok': False, 'error': 'invalid_json', 'reason': 'expected JSON object'}
        faction = payload.get('faction') or self.default_faction()
        text = payload.get('text')
        if faction not in self.coordinators:
            return HTTPStatus.NOT_FOUND, {'ok': False, 'error': 'unknown_faction', 'reason': f'unknown faction {faction!r}'}
        if not isinstance(text, str) or not text.strip():
            return HTTPStatus.BAD_REQUEST, {'ok': False, 'error': 'empty_message', 'reason': 'message text must be non-empty'}
        if len(text) > 2000:
            return HTTPStatus.BAD_REQUEST, {'ok': False, 'error': 'message_too_long', 'reason': 'message exceeds 2000 chars'}

        with self.lock:
            coord = self.coordinators[faction]
            iface = coord.iface
            can_deal, perm_blocker = iface.permissions.can_deal()
            if self.spectator or not can_deal:
                blocker = 'spectator_readonly' if self.spectator else perm_blocker
                return HTTPStatus.FORBIDDEN, {
                    'ok': False,
                    'error': 'read_only',
                    'blocker': blocker,
                    'reason': f'chat deal actions disabled ({blocker})',
                }

            # Strictly bind speaker from server-side `local_human_faction` — NEVER trust client payload!
            msg = coord.make_message(
                speaker=self.local_human_faction,
                text=text.strip(),
                channel='private_panel',
                message_id=payload.get('message_id') if isinstance(payload.get('message_id'), str) else None,
                opted_in=True,
                is_echo=False,
                is_spectator=False,
            )
            result = coord.handle_message(msg)
            status = HTTPStatus.OK if result.get('ok') else HTTPStatus.CONFLICT
            return status, {
                'ok': bool(result.get('ok')),
                'result': {
                    'messageId': msg.message_id,
                    'speaker': msg.speaker,
                    'escapedText': msg.escaped_text,
                    'reply': result.get('reply'),
                    'actions': result.get('actions', []),
                    'reason': result.get('reason', ''),
                    'dropped': result.get('dropped', False),
                },
                'state': self.get_state(faction),
            }

    def render_html(self, faction: str | None = None) -> str:
        st = self.get_state(faction)
        sel = html.escape(str(st['selectedFaction']), quote=True)
        local_f = html.escape(str(st['localHumanFaction']), quote=True)
        persona_name = html.escape(str(st['persona']['name']), quote=True)
        persona_summary = html.escape(str(st['persona'].get('summary', '')), quote=True)
        pair_status = html.escape(str(st['pair'].get('status', 'Unknown')), quote=True)
        council_num = html.escape(str(st['council'].get('council', '-')), quote=True)
        council_phase = html.escape(str(st['council'].get('phase', 'unknown')), quote=True)
        readonly = bool(st['readOnly'])
        blocker = html.escape(str(st.get('blocker') or ''), quote=True)

        options_html = ''.join(
            f'<option value="{html.escape(f, quote=True)}"{" selected" if f == st["selectedFaction"] else ""}>'
            f'{html.escape(f)}</option>'
            for f in st['factions']
        )

        transcript_rows = []
        for m in st['transcript']:
            role = html.escape(str(m.get('role', 'user')), quote=True)
            sp = html.escape(str(m.get('speaker', '')), quote=True)
            txt = escape_display_text(m.get('text', ''))
            stage = html.escape(str(m.get('stage', '')), quote=True)
            stage_badge = f' <span class="badge stage">{stage}</span>' if stage else ''
            transcript_rows.append(
                f'<div class="msg {role}"><strong>{sp}</strong>{stage_badge}: <span>{txt}</span></div>'
            )
        transcript_html = '\n'.join(transcript_rows) or '<div class="empty">No messages yet.</div>'

        comm_rows = []
        for c in st['commitments']:
            kind = html.escape(str(c.get('kind', '')), quote=True)
            stage = html.escape(str(c.get('stage', '')), quote=True)
            did = html.escape(str(c.get('decisionId', '')), quote=True)
            comm_rows.append(f'<li>#{did} {kind} <span class="badge">{stage}</span></li>')
        comm_html = ''.join(comm_rows) or '<li class="empty">No active commitments</li>'

        disabled_attr = ' disabled' if readonly else ''
        ro_banner = (
            f'<div class="banner readonly">Read-only mode ({blocker}): deal actions disabled.</div>'
            if readonly else ''
        )

        return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>D4X Private Diplomacy Panel - {sel}</title>
<style>
body {{ font-family: system-ui, sans-serif; background: #141210; color: #ece6dc; margin: 0; padding: 16px; }}
.wrap {{ max-width: 920px; margin: 0 auto; display: grid; gap: 12px; }}
header {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between;
          background: #1f1b16; padding: 12px 16px; border: 1px solid #3c3226; border-radius: 8px; }}
.badge {{ background: #3b2f1e; color: #f0c97a; padding: 2px 8px; border-radius: 999px; font-size: 12px; }}
.badge.stage {{ background: #1f3627; color: #8be0a6; }}
.grid {{ display: grid; grid-template-columns: 2fr 1fr; gap: 12px; }}
.card {{ background: #1c1814; border: 1px solid #352c22; border-radius: 8px; padding: 12px; }}
.transcript {{ min-height: 260px; max-height: 420px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; }}
.msg {{ padding: 8px 10px; border-radius: 6px; background: #26201a; }}
.msg.assistant {{ background: #222831; }}
.banner.readonly {{ background: #4a2323; color: #ffd4d4; padding: 8px 12px; border-radius: 6px; }}
form {{ display: flex; gap: 8px; margin-top: 10px; }}
input[type=text] {{ flex: 1; padding: 8px 10px; background: #12100e; color: #ece6dc; border: 1px solid #4a3d2d; border-radius: 6px; }}
button {{ padding: 8px 14px; background: #b8863b; color: #12100e; font-weight: 600; border: 0; border-radius: 6px; cursor: pointer; }}
button:disabled, input:disabled {{ opacity: 0.45; cursor: not-allowed; }}
.empty {{ color: #8c8275; font-style: italic; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <strong>Private Skirmish Diplomacy</strong>
      <span>Seat: {local_f}</span>
    </div>
    <div>
      <label for="factionSel">Delegated Faction:</label>
      <select id="factionSel">{options_html}</select>
      <span class="badge" id="personaBadge">Persona: {persona_name}</span>
    </div>
  </header>
  {ro_banner}
  <div class="grid">
    <section class="card">
      <h3>Conversation with {sel}</h3>
      <div id="transcript" class="transcript">{transcript_html}</div>
      <form id="chatForm">
        <input id="msgInput" type="text" placeholder="Propose trade, truce, or council votes..."{disabled_attr}>
        <button id="sendBtn" type="submit"{disabled_attr}>Send</button>
      </form>
    </section>
    <aside class="card">
      <h3>Live Status</h3>
      <p><strong>Relationship:</strong> <span id="pairStatus">{pair_status}</span></p>
      <p><strong>Council #{council_num}:</strong> <span id="councilPhase">{council_phase}</span></p>
      <p><strong>Persona Note:</strong> {persona_summary}</p>
      <h4>Active Commitments</h4>
      <ul id="commitList">{comm_html}</ul>
    </aside>
  </div>
</div>
<script>
const sel = document.getElementById('factionSel');
const form = document.getElementById('chatForm');
const input = document.getElementById('msgInput');
const transcriptEl = document.getElementById('transcript');
const commitEl = document.getElementById('commitList');

function renderState(st) {{
  document.getElementById('personaBadge').textContent = 'Persona: ' + st.persona.name;
  document.getElementById('pairStatus').textContent = st.pair.status || 'Unknown';
  document.getElementById('councilPhase').textContent = st.council.phase || 'unknown';
  input.disabled = !!st.readOnly;
  document.getElementById('sendBtn').disabled = !!st.readOnly;
  transcriptEl.textContent = '';
  for (const m of st.transcript || []) {{
    const div = document.createElement('div');
    div.className = 'msg ' + (m.role || 'user');
    const strong = document.createElement('strong');
    strong.textContent = m.speaker || '';
    div.appendChild(strong);
    if (m.stage) {{
      const b = document.createElement('span');
      b.className = 'badge stage';
      b.textContent = ' ' + m.stage;
      div.appendChild(b);
    }}
    div.appendChild(document.createTextNode(': ' + (m.text || '')));
    transcriptEl.appendChild(div);
  }}
  commitEl.textContent = '';
  for (const c of st.commitments || []) {{
    const li = document.createElement('li');
    li.textContent = '#' + c.decisionId + ' ' + c.kind + ' [' + c.stage + ']';
    commitEl.appendChild(li);
  }}
}}

async function refresh() {{
  const res = await fetch('/api/state?faction=' + encodeURIComponent(sel.value));
  if (res.ok) renderState(await res.json());
}}
sel.addEventListener('change', refresh);
form.addEventListener('submit', async (ev) => {{
  ev.preventDefault();
  const text = input.value.trim();
  if (!text) return;
  input.value = '';
  const res = await fetch('/api/message', {{
    method: 'POST',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{faction: sel.value, text}})
  }});
  const data = await res.json();
  if (data.state) renderState(data.state);
}});
</script>
</body>
</html>"""


class _QuietHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return  # keep sidecar stdout/stderr clean

    def _send_bytes(self, status: int, content_type: str, body: bytes):
        self.send_response(int(status))
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, obj: dict):
        data = json.dumps(obj, separators=(',', ':'), sort_keys=True).encode('utf-8')
        self._send_bytes(status, 'application/json; charset=utf-8', data)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        faction = qs.get('faction', [None])[0]
        app: ChatPanelApp = self.server.app  # type: ignore[attr-defined]
        if parsed.path in ('/', '/index.html'):
            body = app.render_html(faction).encode('utf-8')
            self._send_bytes(HTTPStatus.OK, 'text/html; charset=utf-8', body)
            return
        if parsed.path == '/api/state':
            self._send_json(HTTPStatus.OK, app.get_state(faction))
            return
        self._send_json(HTTPStatus.NOT_FOUND, {'ok': False, 'error': 'not_found'})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        app: ChatPanelApp = self.server.app  # type: ignore[attr-defined]
        if parsed.path != '/api/message':
            self._send_json(HTTPStatus.NOT_FOUND, {'ok': False, 'error': 'not_found'})
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {'ok': False, 'error': 'invalid_content_length'})
            return
        if length < 0 or length > MAX_POST_BYTES:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {'ok': False, 'error': 'payload_too_large'})
            return
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode('utf-8'))
        except (UnicodeDecodeError, ValueError):
            self._send_json(HTTPStatus.BAD_REQUEST, {'ok': False, 'error': 'invalid_json'})
            return
        status, resp = app.post_message(payload)
        self._send_json(status, resp)


class ChatPanelServer:
    """Localhost-only HTTP server wrapper with clean thread startup and shutdown."""

    def __init__(self, coordinators: dict[str, DialogueCoordinator], *,
                 local_human_faction: str = 'Fremen', port: int = 0, spectator: bool = False):
        self.app = ChatPanelApp(coordinators, local_human_faction=local_human_faction, spectator=spectator)
        # Strictly bind to 127.0.0.1 (localhost only).
        self.httpd = ThreadingHTTPServer(('127.0.0.1', int(port)), _QuietHandler)
        self.httpd.app = self.app  # type: ignore[attr-defined]
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return int(self.httpd.server_address[1])

    @property
    def url(self) -> str:
        return f'http://127.0.0.1:{self.port}/'

    def start(self) -> str:
        if self._thread is None:
            self._thread = threading.Thread(target=self.httpd.serve_forever, kwargs={'poll_interval': 0.1}, daemon=True)
            self._thread.start()
        return self.url

    def stop(self):
        try:
            self.httpd.shutdown()
        finally:
            self.httpd.server_close()
            if self._thread is not None:
                self._thread.join(timeout=3.0)
                self._thread = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.stop()
        return False
