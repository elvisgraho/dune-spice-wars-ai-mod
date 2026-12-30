"""Trade, delegated trade command, and assassination race state keys.

Split from `rules/bkstate.py` by domain (re-exported there for backwards compatibility).
The map names are the strings stored in global ObjectMaps."""

# ---- trade state (rules/trade.py): every map is faction -> value unless noted
T_NEED = 'tneed'    # the published Spice need, a dyn object {amt, dl, cq, own, t}: amount (conservative gap), deadline (game s), consequence
                    # ('tax'), owner ('trade'), publish time; dead once older than TR_TTL
T_REM = 'trem'      # s to the next Spice tax, as the last `aimod_tgap` read it
T_COST = 'tcst'     # its cost
T_STOCK = 'tstk'    # Spice stock then
T_PROD = 'tprd'     # Spice harvest per game second then
T_BUSY = 'tbusy'    # time a trade attempt of the faction was marked in progress (before the engine call)
T_OT = 'tot'        # the offer id (trade.time) of its last sent offer
T_SETTLE = 'tstl'   # String: settled | refused | pending (the last sent offer's outcome at the send)
T_BASE = 'tpb'      # its ask resource stock before the send; T_PEER the partner (`tpx`); T_ASK the quantity (`tpq`)
T_PEER, T_ASK = 'tpx', 'tpq'
T_ROW = 'tpw'       # the ask resource's sheet row of that offer (the pending follow-up reads the stock of the resource asked, not Spice's)
T_WRATIO = 'tws'    # receive weight / send weight of its last draft (the engine's recalcWeights)
T_PREM = 'tpm'      # learned give-weight premium
T_TRIES = 'tcn'     # offers sent for the current tax; T_TAXKEY (`tcd`) the tax they belong to
T_TAXKEY = 'tcd'
T_ATT = 'tat'       # pair map: partner -> time of the last offer; T_REFUSED (`trf`) partner -> refusals counted
T_REFUSED = 'trf'
T_LOGGED = 'tlr'    # the tax whose need row was written; T_DKEY (`tdk`) the last decision row's key; T_CAND (`tcl`) the tax whose candidates were listed
T_DKEY, T_CAND = 'tdk', 'tcl'
T_PAYN = 'tph'      # length of the contract's pay history at the last pass
T_NEEDS = 'tnds'    # the other published needs, a dyn object {res, amt, dl, cq, own, alt, t} per faction (the goods pass; dead after TR_TTL)
T_SETTLED = 'tsc'   # pair map: partner -> offers of ours it accepted (acceptance estimate, with T_REFUSED)
T_CTR = 'tcr'       # pair map: sender -> {ot, t} of the incoming offer we refused (a fresh proposal to it links back, TR_CTR_TTL)
T_CTRO = 'tco'      # pair map: sender -> the refused offer's id (trade.time, a dyn), read with T_CTR's time
T_GDKEY = 'tgk'     # the goods pass's last decision row key per faction
T_NEEDAT = 'tna'    # faction -> dyn object {<resource>: time of the goods pass's last offer for that need} (a need offered for waits TR_RETRY)
T_FIN = 'tfn'       # faction -> String settled | refused: how the last pending offer ended (the adviser executor reports it)
T_ANS, T_ANSF = 'tans', 'tansf'  # sender -> 'accepted' / 'declined' (the receiver's answer, posted by the `dans` wrapper) and the receiver

# ---- delegated trade commands & directed-pair receipts (rules/tradepledge.py, docs/LLM-STEERING.md §3)
TR_QUOTES = 'trqts'     # actor -> StringMap(qid -> short-lived read-only quote dynobj)
TR_DID = 'trdid'        # actor -> StringMap(Std.string(did) -> decision record dynobj: idempotency & conflict ledger)
TR_RESV = 'trrsv'       # actor -> StringMap(resName -> f64 active reserved give amount across commitments)
TR_SEND = 'trsnd'       # pair map: actor -> (peer -> queued delegated send commitment dynobj)
TR_PRE = 'trpre'        # pair map: actor -> (peer -> active single-use incoming preapproval dynobj)
TR_RCPT = 'trrcp'       # pair map: sender -> (recipient -> active directed-pair settlement receipt dynobj)
TR_AUTH = 'trath'       # pair map: actor -> (peer -> one-shot exact final-veto auth dynobj for dipobs)
TR_SEND_CTX = 'trctx'   # actor -> active delegated send context dynobj during aimod_texec call
TR_SEQ = 'trseq'        # actor -> i32 monotonic local attempt ID counter

# ---- assassination race state (rules/opsbrain/asnrace.py)
ASN_TARGET = 'asnt'    # faction -> the racer it took as its assassination target (rules/opsbrain/asnrace.py; read by agents.py steering and loadouts.py scores; removed when dropped)
ASN_BLOCK = 'asnx'     # faction -> the racer whose assassination it stopped because its own progress rate fell short (rules/opsbrain/asnrace.py; no restart, no Cells / Assassination purchase on it while it stays a racer of our decision)
