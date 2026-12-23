"""Trusted bootstrap. Only this fresh, restricted process ever loads solve.py."""
import ctypes as c
import os
import io
from pathlib import Path
import resource
import runpy
import sys

libc = c.CDLL(None, use_errno=True)
sec = c.CDLL("libseccomp.so.2", use_errno=True)
SYS_CREATE, SYS_ADD, SYS_ENTER = 444, 445, 446  # Linux x86_64 and aarch64
READ, LIST, WRITE = 4, 8, 2
CREATE_FILES = 16 | 32 | 128 | 256 | (1 << 13) | (1 << 14)


def checked(n):
    if n < 0:
        err = c.get_errno()
        raise OSError(err, os.strerror(err))
    return n


class Rule(c.Structure):
    _pack_ = 1
    _fields_ = [("rights", c.c_uint64), ("fd", c.c_int32)]


def restrict_files(source, public, blind, output, packages):
    # Deny file reads outside the named trees and writes everywhere except OUTPUT_DIR.
    abi = libc.syscall(SYS_CREATE, 0, 0, 1)
    if abi < 3:
        return False
    mask = c.c_uint64((1 << 15) - 1)
    rules = checked(libc.syscall(SYS_CREATE, c.byref(mask), c.sizeof(mask), 0))

    def grant(path, extra=0, listing=False):
        path = Path(path)
        if not path.exists():
            return
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        try:
            rule = Rule(LIST if listing else READ | (LIST if path.is_dir() else 0) | extra, fd)
            checked(libc.syscall(SYS_ADD, rules, 1, c.byref(rule), 0))
        finally:
            os.close(fd)

    try:
        for path in (source, public, blind, "/usr/lib", "/lib", "/lib64",
                     "/etc/ld.so.cache", "/dev/urandom", "/dev/null",
                     packages / "numpy", packages / "numpy.libs"):
            grant(path)
        # Avoid granting the whole base interpreter's third-party package tree.
        stdlib = Path(os.__file__).resolve().parent
        grant(stdlib, listing=True)
        grant(packages, listing=True)
        for entry in stdlib.iterdir():
            if entry.name not in ("site-packages", "dist-packages") and not entry.is_symlink():
                grant(entry)
        for path in stdlib.parent.glob("*.so*"):
            grant(path)
        grant(output, WRITE | CREATE_FILES)
        checked(libc.syscall(SYS_ENTER, rules, 0))
    finally:
        os.close(rules)
    return True


def restrict_calls(*, portable=False):
    # Allow only local I/O, computation, memory management and interpreter housekeeping.
    # Even native code cannot create children, new threads, sockets or change affinity.
    allow, kill, denied = 0x7fff0000, 0x80000000, 0x00050001
    sec.seccomp_init.restype = c.c_void_p
    sec.seccomp_init.argtypes = [c.c_uint32]
    sec.seccomp_rule_add.argtypes = [c.c_void_p, c.c_uint32, c.c_int, c.c_uint]
    sec.seccomp_syscall_resolve_name.argtypes = [c.c_char_p]
    sec.seccomp_attr_set.argtypes = [c.c_void_p, c.c_int, c.c_uint32]
    sec.seccomp_load.argtypes = [c.c_void_p]
    sec.seccomp_release.argtypes = [c.c_void_p]
    ctx = sec.seccomp_init(denied)
    if not ctx:
        raise RuntimeError("seccomp_init failed")
    normal = """
        read write readv writev pread64 pwrite64 preadv pwritev lseek close open openat
        access faccessat faccessat2 stat lstat fstat newfstatat statx statfs fstatfs
        getdents64 getdents readlink readlinkat getcwd chdir fchdir fcntl dup dup2 dup3
        mkdir mkdirat rename renameat renameat2 rmdir unlink unlinkat ftruncate truncate
        fsync fdatasync flock utime utimes utimensat copy_file_range sendfile
        brk mmap mprotect munmap mremap madvise msync mincore arch_prctl
        rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack rt_sigpending restart_syscall
        getitimer setitimer pause alarm poll ppoll select pselect6 futex futex_waitv
        clock_gettime clock_getres clock_nanosleep gettimeofday times time nanosleep
        getpid gettid getppid getuid getgid geteuid getegid getgroups getresuid getresgid
        getrandom uname sysinfo getrusage getrlimit getcpu sched_getaffinity sched_yield
        sched_getscheduler sched_getparam getpriority umask rseq set_robust_list exit exit_group
    """
    if portable:
        # After loading only trusted libraries, disallow all real file name operations.
        # The only usable real descriptors are stdio, the bootstrap pipe and write-only sinks.
        normal = """
            read write readv writev pread64 pwrite64 lseek close fstat
            brk mmap mprotect munmap mremap madvise msync mincore arch_prctl
            rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack rt_sigpending restart_syscall
            getitimer setitimer pause alarm poll ppoll select pselect6 futex futex_waitv
            clock_gettime clock_getres clock_nanosleep gettimeofday times time nanosleep
            getpid gettid getppid getuid getgid geteuid getegid getgroups getresuid getresgid
            getrandom uname sysinfo getrusage getrlimit getcpu sched_getaffinity sched_yield
            sched_getscheduler sched_getparam getpriority umask rseq set_robust_list exit exit_group
        """
    forbidden = """
        clone clone3 fork vfork execve execveat socket socketpair connect accept accept4
        sendto sendmsg sendmmsg bind listen ptrace process_vm_readv process_vm_writev
        mount unshare setns bpf sched_setaffinity io_uring_setup kill tkill tgkill
    """
    try:
        for action, names in ((allow, normal), (kill, forbidden)):
            for name in names.split():
                num = sec.seccomp_syscall_resolve_name(name.encode("ascii"))
                if num >= 0:
                    checked(sec.seccomp_rule_add(ctx, action, num, 0))
        if portable:
            # SCMP_FLTATR_CTL_TSYNC also confines any passive numerical runtime threads.
            checked(sec.seccomp_attr_set(ctx, 4, 1))
        checked(sec.seccomp_load(ctx))
    finally:
        sec.seccomp_release(ctx)


def main():
    source, public, blind, output, packages = map(Path, sys.argv[1:6])
    notify = int(sys.argv[6])
    if os.uname().machine not in ("x86_64", "aarch64"):
        raise RuntimeError("Unsupported architecture")
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    for limit, cap in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_AS, 1 << 30),
                       (resource.RLIMIT_CPU, 5), (resource.RLIMIT_FSIZE, 64 << 20),
                       (resource.RLIMIT_NOFILE, 128)):
        hard = resource.getrlimit(limit)[1]
        cap = cap if hard == resource.RLIM_INFINITY else min(cap, hard)
        resource.setrlimit(limit, (cap, cap))
    checked(libc.prctl(38, 1, 0, 0, 0))  # PR_SET_NO_NEW_PRIVS
    strategy = sys.argv[7]
    if strategy not in ("auto", "memory", "landlock"):
        raise RuntimeError("Invalid isolation backend")
    # No untrusted imports until after a complete confinement handshake.
    ready = io.FileIO(notify, "wb", closefd=True)
    native = False
    if strategy != "memory":
        try:
            native = restrict_files(source, public, blind, output, packages)
        except OSError:
            if strategy == "landlock":
                raise
    if not native:
        if strategy == "landlock":
            raise RuntimeError("Landlock unavailable")
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from memory_io import prepare
        sys.path.pop(0)
        run = prepare(source, public, blind, output, packages, restrict_calls)
        with ready:
            ready.write(b"memory")
        run()
        return
    os.chdir(source)
    restrict_calls()
    sys.path.append(str(packages))
    with ready:
        ready.write(b"landlock")
    sys.path.insert(0, str(source))
    sys.argv[:] = ["solve.py", str(public), str(blind), str(output)]
    runpy.run_path("solve.py", run_name="__main__")


if __name__ == "__main__":
    main()
