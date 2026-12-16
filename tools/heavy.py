"""Run one RAM-heavy command (build, test, bcheck, match) at a time on this machine.

    python tools/heavy.py "<bash command>"
    python tools/heavy.py -f script.sh

Use -f for anything with backslashes or drive paths: Git Bash rewrites such argument strings before heavy.py sees
them (it once turned a command into `C;C:\\Program Files\\Git\\...`, exit 127 after a long lock wait).

The lock is an OS byte-range lock on `<HEAVY_LOCK>.lk` (HEAVY_LOCK default C:/ct/w/heavy.lock), so it is released
the moment this process dies, however it dies. There is no stale-lock logic and no pid check. The command runs in a
Windows Job Object with KILL_ON_JOB_CLOSE, so killing heavy.py also kills the command and its children: a held lock
always means the heavy job is really running. The old directory lock `<HEAVY_LOCK>` (owner.json) is still honoured
while its owner process is alive, and is never deleted here. Each run appends one line to heavy.log next to the
lock: who, waited s, ran s, exit code.
"""
import ctypes
import json
import msvcrt
import os
import re
import shutil
import subprocess
import sys
import time
from ctypes import wintypes

LEGACY_DIR = os.environ.get('HEAVY_LOCK', 'C:/ct/w/heavy.lock')
LOCK_FILE = LEGACY_DIR + '.lk'
LOG = os.path.join(os.path.dirname(LEGACY_DIR), 'heavy.log')
POLL_S = 5
OWNER_AT = 16  # byte 0 is the locked byte; owner info lives after it so readers are not blocked
GIT_BASH = 'C:/Program Files/Git/bin/bash.exe'
MANGLED = re.compile(r'^\s*[A-Za-z];[A-Za-z]:')

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
k32.OpenProcess.restype = wintypes.HANDLE
k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
k32.CloseHandle.argtypes = [wintypes.HANDLE]
k32.CreateJobObjectW.restype = wintypes.HANDLE
k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]


class _Basic(ctypes.Structure):
    _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD),
                ('SchedulingClass', wintypes.DWORD)]


class _Extended(ctypes.Structure):
    _fields_ = [('Basic', _Basic), ('IoInfo', ctypes.c_uint64 * 6), ('ProcessMemoryLimit', ctypes.c_size_t),
                ('JobMemoryLimit', ctypes.c_size_t), ('PeakProcessMemoryUsed', ctypes.c_size_t),
                ('PeakJobMemoryUsed', ctypes.c_size_t)]


def _alive(pid):
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = wintypes.DWORD()
    ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
    k32.CloseHandle(h)
    return bool(ok) and code.value == 259  # STILL_ACTIVE


def _legacy_owner():
    """The owner dict of a live old-style directory lock, else None. Read only: never removes the directory."""
    try:
        with open(os.path.join(LEGACY_DIR, 'owner.json'), encoding='utf-8') as f:
            o = json.load(f)
    except (OSError, ValueError):
        return None
    return o if _alive(o.get('pid', 0)) else None


def _file_owner():
    try:
        with open(LOCK_FILE, 'rb') as f:
            f.seek(OWNER_AT)
            return json.loads(f.read().split(b'\0')[0].decode('utf-8'))
    except (OSError, ValueError):
        return None


def _try_lock(fd):
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except OSError:
        return False
    return True


def acquire(cmd):
    """Block until this process holds the machine-wide heavy lock. Returns (fd, seconds waited)."""
    os.makedirs(os.path.dirname(LOCK_FILE), exist_ok=True)
    fd = os.open(LOCK_FILE, os.O_RDWR | os.O_CREAT | os.O_BINARY)
    t0 = time.time()
    said = 0.0
    while True:
        legacy = _legacy_owner()
        if legacy is None and _try_lock(fd):
            legacy = _legacy_owner()  # an old-style holder may have started between the two checks
            if legacy is None:
                break
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        if time.time() - said > 60:
            print(f'heavy: waiting {time.time() - t0:.0f}s for {legacy or _file_owner()}', file=sys.stderr, flush=True)
            said = time.time()
        time.sleep(POLL_S)
    info = json.dumps({'pid': os.getpid(), 'cmd': cmd[:300], 'start': time.strftime('%H:%M:%S')}).encode('utf-8')
    os.lseek(fd, OWNER_AT, os.SEEK_SET)
    os.write(fd, info + b'\0')
    return fd, time.time() - t0


def release(fd):
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    except OSError:
        pass
    os.close(fd)


def _kill_on_close_job():
    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    info = _Extended()
    info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):  # ExtendedLimitInformation
        raise ctypes.WinError(ctypes.get_last_error())
    return job


def run_in_job(argv):
    """Run argv in a kill-on-close job. The job handle dies with this process, taking the whole tree with it."""
    job = _kill_on_close_job()
    p = subprocess.Popen(argv)
    if not k32.AssignProcessToJobObject(job, int(p._handle)):
        p.kill()
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return p.wait()
    finally:
        k32.CloseHandle(job)  # kills any survivors of the command


def _bash():
    return GIT_BASH if os.path.exists(GIT_BASH) else (shutil.which('bash') or 'bash')


def main(argv):
    if len(argv) == 2 and argv[0] == '-f':
        script = os.path.abspath(argv[1]).replace('\\', '/')
        if not os.path.isfile(script):
            print(f'heavy: no such script {script}', file=sys.stderr)
            return 2
        argv_bash, label = [_bash(), script], f'-f {script}'
    elif len(argv) == 1:
        if MANGLED.match(argv[0]):
            print(f'heavy: command was mangled by Git Bash path conversion ({argv[0][:60]!r}); use -f script.sh',
                  file=sys.stderr)
            return 2
        argv_bash, label = [_bash(), '-c', argv[0]], argv[0]
    else:
        print(__doc__, file=sys.stderr)
        return 2
    fd, waited = acquire(label)
    t1 = time.time()
    rc = 1
    try:
        rc = run_in_job(argv_bash)
    finally:
        ran = time.time() - t1
        release(fd)
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(f'{time.strftime("%m-%d %H:%M:%S")} waited {waited:.0f}s ran {ran:.0f}s exit {rc} | {label[:200]}\n')
        print(f'heavy: waited {waited:.0f}s, ran {ran:.0f}s, exit {rc}', file=sys.stderr, flush=True)
    return rc


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
