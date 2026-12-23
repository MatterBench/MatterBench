"""Single-use Linux worker. No submitted code runs before both filters load."""
import ctypes as c
import os
import resource
import runpy
import sys

def isolate():
    if os.geteuid() == 0:
        os.setgroups([])
        os.setgid(65534)
        os.setuid(65534)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (2**31, 2**31))
    resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
    resource.setrlimit(resource.RLIMIT_NPROC, (256, 256))
    libc = c.CDLL(None, use_errno=True)
    sc = c.CDLL("libseccomp.so.2")
    def checked(ret):
        if ret < 0:
            raise OSError(c.get_errno(), "sandbox setup failed")
        return ret
    checked(libc.prctl(38, 1, 0, 0, 0))  # no_new_privs
    abi = checked(libc.syscall(444, 0, 0, 1))
    rights = c.c_uint64((1 << (15 if abi >= 3 else 14 if abi >= 2 else 13)) - 1)
    rules = checked(libc.syscall(444, c.byref(rights), 8, 0))
    # Landlock grants only read-file/read-directory access, never execute or write.
    for path in {'.', sys.prefix, sys.base_prefix, '/usr/lib', '/lib', '/lib64',
                 '/etc/ld.so.cache', '/dev/urandom', '/dev/null'}:
        if path == '/' or not os.path.exists(path):
            continue
        fd = os.open(path, os.O_PATH)
        rule = (c.c_uint64 * 2)(12 if os.path.isdir(path) else 4, fd)
        checked(libc.syscall(445, rules, 1, c.byref(rule), 0))
        os.close(fd)
    checked(libc.syscall(446, rules, 0))
    os.close(rules)
    sc.seccomp_init.restype = c.c_void_p
    ctx = c.c_void_p(sc.seccomp_init(0x50001))  # EPERM by default
    if not ctx:
        raise RuntimeError('seccomp_init')
    resolve = sc.seccomp_syscall_resolve_name
    allow = 0x7fff0000
    for name in b"""read write readv writev pread64 close lseek fstat stat lstat
        newfstatat statx statfs fstatfs access faccessat faccessat2
        getdents getdents64 readlink readlinkat getcwd chdir fchdir fcntl dup dup2
        dup3 mmap munmap mprotect mremap madvise brk futex futex_waitv
        set_tid_address set_robust_list rseq rt_sigaction rt_sigprocmask
        rt_sigreturn sigaltstack rt_sigtimedwait rt_sigpending restart_syscall
        getpid getppid gettid getuid geteuid getgid getegid getgroups
        getrandom uname sysinfo getrusage getrlimit times sched_getaffinity
        sched_yield sched_getparam sched_getscheduler clock_gettime clock_getres
        clock_nanosleep nanosleep gettimeofday time poll ppoll select pselect6
        arch_prctl getcpu exit exit_group""".split():
        n = resolve(name)
        if n >= 0:
            checked(sc.seccomp_rule_add(ctx, allow, n, 0))
    # libc retries with clone when clone3 returns ENOSYS. Only threads may clone.
    if resolve(b'clone3') >= 0:
        checked(sc.seccomp_rule_add(ctx, 0x50026, resolve(b'clone3'), 0))
    class Comparison(c.Structure):
        _fields_ = [('arg', c.c_uint), ('op', c.c_uint), ('mask', c.c_uint64), ('value', c.c_uint64)]
    # Older Landlock ABIs do not mediate O_TRUNC. Permit read-only opens.
    for name, arg in [(b'open', 1), (b'openat', 2)]:
        if resolve(name) >= 0:
            readonly = Comparison(arg, 7, os.O_ACCMODE | os.O_TRUNC | os.O_CREAT, 0)
            checked(sc.seccomp_rule_add_array(ctx, allow, resolve(name), 1, c.byref(readonly)))
    thread = Comparison(0, 7, 0x10000, 0x10000)
    checked(sc.seccomp_rule_add_array(ctx, allow, resolve(b'clone'), 1, c.byref(thread)))
    checked(sc.seccomp_load(ctx))

isolate()
os.write(1, b'\x00')
sys.path.insert(0, os.getcwd())
runpy.run_path('solve.py', run_name='__main__')
