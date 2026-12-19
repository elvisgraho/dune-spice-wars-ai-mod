r"""python tools/steer ... | mod.cmd steer ...   (docs/TESTBED.md "Steered match")

  mod.cmd steer --faction Atreides --provider random --replay work\logs\X.log [--lines 5000]   dry run, writes nothing
  mod.cmd steer --faction Atreides --provider claude --live                                   follows game.log, writes goals
  mod.cmd steer --faction Atreides --provider scripted --plan PLAN.json --live                the timed rule-edit plan

One steered faction per run; the others are the control. `--live` is the only mode that writes work/goals.json."""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]


def main(argv=None):
    if str(TOOLS) not in sys.path:  # run as a script, sys.path[0] is tools/steer: its modules would shadow others
        sys.path.insert(0, str(TOOLS))
    sys.path[:] = [p for p in sys.path if Path(p or '.').resolve() != Path(__file__).resolve().parent]
    from steer import menus, providers, sidecar
    from steer.model import Limits

    p = argparse.ArgumentParser(prog='steer', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--faction', required=True, help='the one steered faction (kind name as in the log, e.g. Atreides)')
    p.add_argument('--provider', choices=('none', 'random', 'scripted', 'claude'), required=True)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--replay', type=Path, help='dry run over an archived log: nothing is written to goals.json')
    mode.add_argument('--live', action='store_true', help='follow game.log and write capture goals via goalfeed')
    p.add_argument('--lines', type=int, help='replay: stop after this many log lines')
    p.add_argument('--seed', type=int, default=0, help='random provider seed')
    p.add_argument('--plan', type=Path, help='scripted provider: the JSON plan of timed rule edits (steer/providers.py)')
    p.add_argument('--model', help=f'claude provider model (default {providers.ClaudeProvider.MODEL})')
    p.add_argument('--ledger', type=Path, help='decision ledger JSONL (live default: work/steer/...)')
    p.add_argument('--digest-log', type=Path, help='append each call\'s digest and events here (JSONL)')
    p.add_argument('--sim-latency', type=float, default=30.0, help='replay: game s a provider answer takes')
    p.add_argument('--log', type=Path, default=sidecar.GAME_LOG, help='live: the log to follow (default game.log)')
    p.add_argument('--from-start', action='store_true', help='live: read game.log from its start, not its end')
    p.add_argument('--max-real-s', type=float, help='live: stop after this many real seconds')
    p.add_argument('--idle-exit', type=float, default=600.0, help='live: stop after this many real s without rows')
    for name in ('dwell', 'window', 'stale_s'):
        p.add_argument(f'--{name.replace("_", "-")}', type=float, help=f'override Limits.{name}')
    p.add_argument('--budget-goal', type=int, help='override Limits.budget_goal')
    p.add_argument('--budget-rule', type=int, help='override Limits.budget_rule (changed rules per window)')
    p.add_argument('--heartbeat', type=float, help='override Limits.heartbeat (game s between idle calls)')
    p.add_argument('--no-rules', action='store_true', help='no adviser rule menu: every rule edit is refused')
    p.add_argument('--no-requests', action='store_true', help='no request menu: every request edit is refused')
    p.add_argument('--no-ballot-menu', action='store_true', help='no `allocateBallot` entries in the request menu')
    p.add_argument('--probe-menu', action='store_true',
                   help="scripted provider only: offer the `probe` request, the live check of the v3 request path")
    p.add_argument('--chat-port', type=int, default=None,
                   help='live: serve the private localhost (127.0.0.1) skirmish chat panel on this port (default: off)')
    p.add_argument('--local-faction', default='Fremen',
                   help='chat panel: local human faction seat (default: Fremen)')
    p.add_argument('--persona', choices=('honorable', 'opportunist', 'pragmatic', 'ruthless'),
                   help='chat panel: host-selected persona override for the delegated faction')
    p.add_argument('--spectator', action='store_true',
                   help='chat panel: open in strict read-only spectator mode (disables all deal actions)')
    a = p.parse_args(argv)
    if (a.provider == 'scripted') != (a.plan is not None):
        p.error('--plan goes with --provider scripted, and only with it')
    if a.probe_menu and a.provider != 'scripted':
        p.error('--probe-menu is for the scripted provider: a model is never offered the probe')

    over = {k: v for k, v in (('dwell', a.dwell), ('window', a.window), ('stale_s', a.stale_s),
                              ('budget_goal', a.budget_goal), ('budget_rule', a.budget_rule),
                              ('heartbeat', a.heartbeat), ('rules_on', False if a.no_rules else None),
                              ('req_on', False if a.no_requests else None)) if v is not None}
    lim = Limits(**over)
    ledger = a.ledger
    if ledger is None and a.live:
        ledger = sidecar.WORK / 'steer' / f"{a.faction}-{a.provider}-{datetime.now():%Y%m%d-%H%M%S}.ledger.jsonl"
    if a.digest_log:
        a.digest_log.parent.mkdir(parents=True, exist_ok=True)
        a.digest_log.write_text('', encoding='utf-8')
    prov = providers.make(a.provider, a.seed, a.model, a.plan)
    publish = sidecar.live_publish() if a.live and prov.makes_calls else None
    feed = sidecar.live_feed() if a.live and prov.makes_calls else None
    menu = [sidecar.ProbeMenu()] if a.probe_menu else []
    if not a.no_requests and a.provider != 'none':
        menu.append(sidecar.QuoteMenu(a.faction))  # `tquote` rows become `proposeTrade` entries (the book still needs the build's gcap)
    if not a.no_requests and not a.no_ballot_menu:
        menu.append(menus.BallotMenu(a.faction))  # `allocateBallot` entries, offered only while the build advertises the kind (gcap)
    sc = sidecar.Sidecar(a.faction, prov, lim, publish, ledger, a.digest_log, a.sim_latency, feed=feed, menu_sources=menu)
    panel = None
    if a.chat_port is not None:
        from steer.chat_panel import ChatPanelServer
        from steer.dialogue import DialogueCoordinator
        from steer.interface import FactionInterface, HostPermissions
        perms = HostPermissions(delegated=True, spectator_only=bool(a.spectator))
        iface = FactionInterface(a.faction, permissions=perms,
                                 publish=sc.publish_command if a.live else None, sidecar=sc)
        dprov = providers.make_dialogue('claude' if a.provider == 'claude' else 'rule_persona', model=a.model)
        coord = DialogueCoordinator(iface, dprov, persona=a.persona, sidecar=sc)
        sc.register_observer(coord.on_game_row)
        panel = ChatPanelServer({a.faction: coord}, local_human_faction=a.local_faction,
                                port=a.chat_port, spectator=bool(a.spectator))
        url = panel.start()
        print(f'chat panel listening on {url}', file=sys.stderr)
    if a.live:
        try:
            why = sidecar.follow(sc, a.log, a.from_start, max_real_s=a.max_real_s, idle_exit=a.idle_exit)
        except KeyboardInterrupt:
            why = 'interrupted'
        finally:
            if panel is not None:
                panel.stop()
        print(f'stopped: {why}', file=sys.stderr)
    else:
        try:
            sidecar.replay(sc, a.replay, a.lines)
        finally:
            if panel is not None:
                panel.stop()
    print(json.dumps(sidecar.report(sc), indent=1, sort_keys=True))


if __name__ == '__main__':
    main()
