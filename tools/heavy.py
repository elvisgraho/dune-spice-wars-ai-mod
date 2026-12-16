"""Run one RAM-heavy command (build, test, bcheck, match) at a time on this machine.

    python tools/heavy.py "<bash command>"

The lock is a directory (HEAVY_LOCK, default C:/ct/w/heavy.lock) holding owner.json (pid, command, start). A
waiter takes over a lock whose owner process is gone, so a holder killed by a tool timeout no longer blocks every
later run. Each run appends one line to heavy.log next to the lock: who, waited s, ran s, exit code.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time

LOCK = os.environ.get('HEAVY_LOCK', 'C:/ct/w/heavy.lock')
OWNER = os.path.join(LOCK, 'owner.json')
LOG = os.path.join(os.path.dirname(LOCK), 'heavy.log')
ORPHAN_S = 120  # a lock dir with no owner.json this old was left by the old mkdir/rmdir protocol
POLL_S = 5


def _alive(pid):
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
    k32.CloseHandle(h)
    return bool(ok) and code.value == 259  # STILL_ACTIVE


def _owner():
    try:
        with open(OWNER, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _stale():
    o = _owner()
    if o is not None:
        return not _alive(o['pid']), o
    try:
        age = time.time() - os.path.getmtime(LOCK)
    except OSError:
        return False, None
    return age > ORPHAN_S, {'pid': None, 'cmd': '(no owner file)', 'age': round(age)}


def acquire(cmd):
    t0 = time.time()
    said = 0.0
    while True:
        try:
            os.mkdir(LOCK)
        except FileExistsError:
            stale, o = _stale()
            if stale:
                print(f'heavy: breaking stale lock {o}', file=sys.stderr, flush=True)
                shutil.rmtree(LOCK, ignore_errors=True)
                continue
            if time.time() - said > 60:
                print(f'heavy: waiting {time.time() - t0:.0f}s for {o}', file=sys.stderr, flush=True)
                said = time.time()
            time.sleep(POLL_S)
            continue
        with open(OWNER, 'w', encoding='utf-8') as f:
            json.dump({'pid': os.getpid(), 'cmd': cmd[:300], 'start': time.strftime('%H:%M:%S')}, f)
        return time.time() - t0


def release():
    o = _owner()
    if o is None or o['pid'] == os.getpid():
        shutil.rmtree(LOCK, ignore_errors=True)


def main(argv):
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    cmd = argv[0]
    waited = acquire(cmd)
    t1 = time.time()
    rc = 1
    try:
        rc = subprocess.call([shutil.which('bash') or 'bash', '-c', cmd])
    finally:
        ran = time.time() - t1
        release()
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(f'{time.strftime("%m-%d %H:%M:%S")} waited {waited:.0f}s ran {ran:.0f}s exit {rc} | {cmd[:200]}\n')
        print(f'heavy: waited {waited:.0f}s, ran {ran:.0f}s, exit {rc}', file=sys.stderr, flush=True)
    return rc


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
