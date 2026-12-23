"""Run submitted code outside the verifier interpreter, with a filesystem allowlist."""
import ctypes
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import sys
import tempfile

CALL = """
import importlib.util, json, os, sys
sys.path.insert(0, os.getcwd())
spec = importlib.util.spec_from_file_location("sub_analyze", "analyze.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
result = module.compute(os.environ["DATA_DIR"])
with open("computed.json", "w") as f:
    json.dump(result, f)
"""


def restrict(work, data):
    if os.getuid() == 0:
        os.setgroups([])
        os.setgid(65534)
        os.setuid(65534)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (32 << 20, 32 << 20))
    resource.setrlimit(resource.RLIMIT_NPROC, (128, 128))
    # Landlock ABI 1 and later. No /proc, verifier, logs or other input trees.
    libc = ctypes.CDLL(None, use_errno=True)
    def checked(value):
        if value < 0:
            raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
        return value
    version = checked(libc.syscall(444, 0, 0, 1))
    rights = (1 << (13 if version == 1 else 14 if version == 2 else 15)) - 1
    mask = ctypes.c_uint64(rights)
    fd = checked(libc.syscall(444, ctypes.byref(mask), 8, 0))
    class Rule(ctypes.Structure):
        _pack_ = 1
        _fields_ = [('access', ctypes.c_uint64), ('parent', ctypes.c_int)]
    def allow(path, access):
        if not os.path.exists(path):
            return
        handle = os.open(path, os.O_PATH | os.O_CLOEXEC)
        rule = Rule(access, handle)
        checked(libc.syscall(445, fd, 1, ctypes.byref(rule), 0))
        os.close(handle)
    for path in ('/usr', '/lib', '/lib64', '/bin', '/opt', data):
        allow(path, 13)
    for path in ('/etc/ld.so.cache', '/etc/localtime', '/dev/urandom'):
        allow(path, 4)
    allow('/dev/null', 6)
    allow(work, rights)
    checked(libc.prctl(38, 1, 0, 0, 0))
    checked(libc.syscall(446, fd, 0))
    os.close(fd)


def regular(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError('Missing or unsafe file: ' + path.name)
    if path.stat().st_size > 32 << 20:
        raise ValueError('File too large: ' + path.name)
    return path


def execute(source, dataset, rerun=False):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        work = base / 'submission'
        data = base / 'data'
        work.mkdir()
        shutil.copytree(dataset, data)
        for path in source.rglob('*'):
            if path.is_symlink():
                raise ValueError('Symlink in submission')
            if path.is_dir() or path == source / 'report.json':
                continue
            dest = work / path.relative_to(source)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(regular(path), dest)
        if os.getuid() == 0:
            base.chmod(0o711)
            for path in [work, *work.rglob('*')]:
                os.chown(path, 65534, 65534)
            for path in [data, *data.rglob('*')]:
                path.chmod(0o755 if path.is_dir() else 0o644)
        env = dict(PATH=os.environ['PATH'], HOME=str(work), TMPDIR=str(work),
                   DATA_DIR=str(data), AUDIT_DIR=str(work), LANG='C.UTF-8',
                   OPENBLAS_NUM_THREADS='1', PYTHONDONTWRITEBYTECODE='1')
        command = ['bash', 'run.sh'] if rerun else [sys.executable, '-IB', '-c', CALL]
        with tempfile.TemporaryFile() as log:
            proc = subprocess.Popen(command, env=env, cwd=work, stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=log, start_new_session=True,
                                    preexec_fn=lambda: restrict(work, data))
            try:
                status = proc.wait(timeout=1200 if rerun else 240)
            finally:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            if status:
                log.seek(max(0, log.tell() - 2000))
                raise RuntimeError('exit %d: %s' % (status, log.read(2000).decode(errors='replace')))
        result = work / ('report.json' if rerun else 'computed.json')
        return json.loads(regular(result).read_text())
