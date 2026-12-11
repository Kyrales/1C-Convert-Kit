"""Machine-wide admission and lifetime of external conversion tools."""

import contextvars
import os
import signal
import stat
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path


class ConversionBusy(RuntimeError):
    def __init__(self):
        super().__init__("Уже выполняется конвертация")


_active = contextvars.ContextVar("conversion_lease", default=None)


def has_conversion_lock():
    return _active.get() is not None


def check_conversion_cancelled():
    active = _active.get()
    if active is not None and active[1] is not None and active[1].is_set():
        raise RuntimeError("Конвертация остановлена")


def _windows_jobs():
    import ctypes
    from ctypes import wintypes

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    for name, result, arguments in (
        ("CreateJobObjectW", wintypes.HANDLE, [ctypes.c_void_p, wintypes.LPCWSTR]),
        ("AssignProcessToJobObject", wintypes.BOOL, [wintypes.HANDLE, wintypes.HANDLE]),
        ("GetCurrentProcess", wintypes.HANDLE, []),
        ("CloseHandle", wintypes.BOOL, [wintypes.HANDLE]),
        ("TerminateJobObject", wintypes.BOOL, [wintypes.HANDLE, wintypes.UINT]),
        ("QueryInformationJobObject", wintypes.BOOL, [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
        ]),
    ):
        method = getattr(api, name)
        method.restype = result
        method.argtypes = arguments
    return api, ctypes


@contextmanager
def conversion_lock(cancelled=None):
    """Keep admission closed until the last process using this lease exits."""
    if os.name == "nt":
        api, ctypes = _windows_jobs()
        handle = api.CreateJobObjectW(None, r"Global\1CConvertKit.Conversion")
        error = ctypes.get_last_error()
        if not handle:
            if error == 5:  # Existing job may belong to another account.
                raise ConversionBusy()
            raise ctypes.WinError(error)
        if error == 183:
            api.CloseHandle(handle)
            raise ConversionBusy()
        release = api.CloseHandle
    else:
        import fcntl

        path = "/tmp/1c-convert-kit-conversion.lock"
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        try:
            handle = os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            handle = os.open(path, flags)
        else:
            try:
                os.fchmod(handle, 0o644)
            except BaseException:
                os.close(handle)
                raise
        try:
            if not stat.S_ISREG(os.fstat(handle).st_mode):
                raise OSError("Путь блокировки конвертации занят специальным файлом")
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(handle)
            raise ConversionBusy() from None
        except BaseException:
            os.close(handle)
            raise
        release = os.close
    token = _active.set((handle, cancelled))
    try:
        yield
    finally:
        _active.reset(token)
        release(handle)


def run_tool(command, *, respect_cancel=True, **kwargs):
    active = _active.get()
    if active is None:
        return subprocess.run(command, **kwargs)

    lease, cancelled = active
    if respect_cancel:
        check_conversion_cancelled()
    else:
        cancelled = None
    shell = kwargs.pop("shell", False)
    timeout = kwargs.pop("timeout", None)
    deadline = None if timeout is None else time.monotonic() + timeout
    # Windows venv launchers can keep a private job alive between calls.
    # The lease shim needs only stdlib; run it with the base interpreter.
    interpreter = sys.executable
    if os.name == 'nt' and not getattr(sys, 'frozen', False):
        interpreter = getattr(sys, '_base_executable', None) or interpreter
    argv = [
        interpreter, str(Path(__file__).resolve()), str(lease),
        str(int(shell)), *map(str, command),
    ]
    if os.name == "nt":
        # The inheritable flag is needed only during CreateProcess.
        with _spawn_lock:
            os.set_handle_inheritable(lease, True)
            try:
                process = subprocess.Popen(
                    argv, startupinfo=subprocess.STARTUPINFO(lpAttributeList={"handle_list": [lease]}),
                    stdin=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
                    **_popen_options(kwargs),
                )
            finally:
                os.set_handle_inheritable(lease, False)
    else:
        process = subprocess.Popen(argv, pass_fds=(lease,), start_new_session=True, **_popen_options(kwargs))
    try:
        while True:
            try:
                wait = None if cancelled is None and deadline is None else 0.1
                stdout, stderr = process.communicate(timeout=wait)
                break
            except subprocess.TimeoutExpired:
                if cancelled is not None and cancelled.is_set():
                    raise RuntimeError("Конвертация остановлена")
                if deadline is not None and time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(command, timeout)
    except KeyboardInterrupt:
        if respect_cancel:
            _stop_tool_tree(process, lease)
        else:
            process.communicate()
        raise
    except (RuntimeError, subprocess.TimeoutExpired):
        _stop_tool_tree(process, lease)
        raise
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def _popen_options(kwargs):
    if kwargs.pop("capture_output", False):
        kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return kwargs


def _active_processes(api, ctypes, job):
    # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION: four LARGE_INTEGERs, then
    # four DWORDs. ActiveProcesses is the third DWORD.
    info = (ctypes.c_uint64 * 6)()
    if not api.QueryInformationJobObject(job, 1, info, ctypes.sizeof(info), None):
        raise ctypes.WinError(ctypes.get_last_error())
    return info[5] & 0xFFFFFFFF


def _stop_tool_tree(process, lease):
    if os.name == "nt":
        api, ctypes = _windows_jobs()
        if not api.TerminateJobObject(lease, 1):
            raise ctypes.WinError(ctypes.get_last_error())
        # If the shim has not joined the job yet, terminate it directly.
        process.kill()
        while _active_processes(api, ctypes, lease):
            time.sleep(0.05)
    elif process.poll() is None:
        process.terminate()
    process.communicate()


def _tool_main():
    lease, shell, *command = sys.argv[1:]
    if os.name == "nt":
        api, ctypes = _windows_jobs()
        job = int(lease)
        if not api.AssignProcessToJobObject(job, api.GetCurrentProcess()):
            raise ctypes.WinError(ctypes.get_last_error())
        result = subprocess.call(command, shell=bool(int(shell)), stdin=subprocess.DEVNULL)
        while _active_processes(api, ctypes, job) > 1:
            time.sleep(0.05)
        api.CloseHandle(job)
        return result

    cancelled = False
    linux = sys.platform.startswith("linux")
    if linux:
        import ctypes

        # Adopt orphaned descendants, including tools that start a new session.
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(36, 1, 0, 0, 0):  # PR_SET_CHILD_SUBREAPER
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))

    def request_stop(signum, frame):
        nonlocal cancelled
        cancelled = True

    signal.signal(signal.SIGTERM, request_stop)
    with subprocess.Popen(
        command, shell=bool(int(shell)), start_new_session=True,
        pass_fds=(int(lease),), stdin=subprocess.DEVNULL,
    ) as tool:
        while tool.poll() is None:
            if cancelled:
                _kill_group(tool.pid)
            time.sleep(0.05)
        result = tool.returncode
    if linux:
        children = Path(f"/proc/self/task/{os.getpid()}/children")
        while True:
            if cancelled:
                for pid in children.read_text().split():
                    try:
                        os.kill(int(pid), signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            try:
                pid, _ = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                return result
            if not pid:
                time.sleep(0.05)

    while True:
        try:
            if cancelled:
                _kill_group(tool.pid)
            os.killpg(tool.pid, 0)
        except ProcessLookupError:
            return result
        time.sleep(0.05)


def _kill_group(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


_spawn_lock = threading.Lock()


if __name__ == "__main__":
    sys.exit(_tool_main())
