"""Windows AppContainer launcher for the fixed, reviewed symbolic receiver only."""

import ctypes as c
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from contextlib import contextmanager
from pathlib import Path


class Unavailable(RuntimeError):
    pass


@contextmanager
def isolated(*, generalize=False):
    if os.name != "nt":
        raise Unavailable("Windows AppContainer unavailable on this host")
    import msvcrt
    from ctypes import wintypes as w

    ptr, size = c.c_void_p, c.c_size_t
    kernel = c.WinDLL("kernel32", use_last_error=True)
    env = c.WinDLL("userenv", use_last_error=True)
    adv = c.WinDLL("advapi32", use_last_error=True)

    def check(ok):
        if not ok:
            raise c.WinError(c.get_last_error())

    class Capabilities(c.Structure):
        _fields_ = [("sid", ptr), ("cap", ptr), ("count", w.DWORD), ("reserved", w.DWORD)]

    class Startup(c.Structure):
        _fields_ = [
            ("cb", w.DWORD),
            ("reserved", ptr),
            ("desktop", ptr),
            ("title", ptr),
            ("geometry", w.DWORD * 7),
            ("flags", w.DWORD),
            ("show", w.WORD),
            ("n", w.WORD),
            ("extra", ptr),
            ("stdin", ptr),
            ("stdout", ptr),
            ("stderr", ptr),
            ("attributes", ptr),
        ]

    class Process(c.Structure):
        _fields_ = [("process", ptr), ("thread", ptr), ("pid", w.DWORD), ("tid", w.DWORD)]

    sid = ptr()
    profile = "KTB." + uuid.uuid4().hex
    if env.CreateAppContainerProfile(profile, profile, profile, None, 0, c.byref(sid)):
        raise Unavailable("Cannot derive an ephemeral AppContainer SID")
    caps = Capabilities(sid, None, 0, 0)
    sid_text = w.LPWSTR()
    check(adv.ConvertSidToStringSidW(sid, c.byref(sid_text)))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        try:
            # Grant access only to a disposable interpreter and the public receiver.
            runtime = Path(sys.base_prefix)
            name = f"python{sys.version_info.major}{sys.version_info.minor}"
            for pattern in ("python.exe", name + ".dll", "vcruntime*.dll"):
                for binary in runtime.glob(pattern):
                    shutil.copyfile(binary, root / binary.name)
            with zipfile.ZipFile(root / (name + ".zip"), "w") as archive:
                lib = runtime / "Lib"
                for part in (
                    lib,
                    lib / "encodings",
                    lib / "collections",
                    lib / "json",
                    lib / "re",
                    lib / "importlib",
                ):
                    for path in part.glob("*.py"):
                        archive.write(path, path.relative_to(lib).as_posix())
                for module in ("model", "exchange", "partial", "reader", "receiver"):
                    archive.write(Path(__file__).with_name(module + ".py"), "ktb/" + module + ".py")
                if generalize:
                    for module in ("sparse_reader", "rank_reader"):
                        archive.write(Path(__file__).with_name(module + ".py"), "ktb/" + module + ".py")
                archive.writestr("ktb/__init__.py", "")
            subprocess.run(
                ["icacls", tmp, "/grant", f"*{sid_text.value}:(OI)(CI)RX", "/T"],
                capture_output=True,
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

            def dispatch(code, frame):
                # Only two pipe endpoints are inheritable. No working tree, arguments
                # carrying data, network capabilities, or user environment.
                import threading

                with pipes() as (rd, wr, output, reply):
                    handles = (ptr * 2)(*(msvcrt.get_osfhandle(f.fileno()) for f in (rd, reply)))
                    for h in handles:
                        os.set_handle_inheritable(h, True)
                    needed = size()
                    kernel.InitializeProcThreadAttributeList(None, 2, 0, c.byref(needed))
                    buf = c.create_string_buffer(needed.value)
                    check(kernel.InitializeProcThreadAttributeList(buf, 2, 0, c.byref(needed)))
                    pi = Process()
                    try:
                        for field, value in ((0x20009, caps), (0x20002, handles)):
                            check(
                                kernel.UpdateProcThreadAttribute(
                                    buf, 0, field, c.byref(value), c.sizeof(value), None, None
                                )
                            )
                        si = Startup(
                            cb=c.sizeof(Startup),
                            flags=0x100,
                            stdin=handles[0],
                            stdout=handles[1],
                            stderr=handles[1],
                            attributes=c.addressof(buf),
                        )
                        exe = str(root / "python.exe")
                        cmd = c.create_unicode_buffer(
                            subprocess.list2cmdline([exe, "-I", "-B", "-S", "-c", code])
                        )
                        block = c.create_unicode_buffer(
                            "".join(
                                k + "=" + os.environ[k] + "\0"
                                for k in (
                                    "APPDATA",
                                    "LOCALAPPDATA",
                                    "SystemRoot",
                                    "TEMP",
                                    "TMP",
                                    "USERPROFILE",
                                    "windir",
                                )
                            )
                            + "\0"
                        )
                        check(
                            kernel.CreateProcessW(
                                exe,
                                cmd,
                                None,
                                None,
                                True,
                                0x08080400,
                                block,
                                tmp,
                                c.byref(si),
                                c.byref(pi),
                            )
                        )
                    finally:
                        kernel.DeleteProcThreadAttributeList(buf)
                    rd.close()
                    reply.close()
                    kernel.CloseHandle(ptr(pi.thread))
                    handle = ptr(pi.process)
                    parts = []

                    def read():
                        parts.append(output.read(65536))

                    thread = threading.Thread(target=read)
                    thread.start()
                    try:
                        token = ptr()
                        check(adv.OpenProcessToken(handle, 8, c.byref(token)))
                        try:
                            # TokenIsAppContainer and TokenCapabilities.GroupCount
                            for field, expected in ((29, 1), (30, 0)):
                                data = (w.DWORD * 512)()
                                count = w.DWORD()
                                check(
                                    adv.GetTokenInformation(
                                        token, field, data, c.sizeof(data), c.byref(count)
                                    )
                                )
                                if data[0] != expected:
                                    raise Unavailable("Unexpected receiver token")
                        finally:
                            kernel.CloseHandle(token)
                        wr.write(frame)
                        wr.close()
                        if kernel.WaitForSingleObject(handle, 10000) != 0:
                            kernel.TerminateProcess(handle, 1)
                            raise ValueError("Receiver timeout")
                        thread.join()
                        status = w.DWORD()
                        check(kernel.GetExitCodeProcess(handle, c.byref(status)))
                        if status.value:
                            raise ValueError(f"Receiver exited {status.value}")
                        return parts[0]
                    finally:
                        kernel.CloseHandle(handle)

            # Probe with a separate process before admitting any observations.
            canary = Path(__file__).resolve()
            probe = f"""import sys,os
from ktb import receiver
assert 'PATH' not in os.environ
for p,mode in [({str(canary)!r},'rb'),('write-test','wb')]:
    try: open(p,mode)
    except PermissionError: pass
    else: raise RuntimeError('unexpected access')
sys.stdout.buffer.write(sys.stdin.buffer.read())"""
            if dispatch(probe, b"probe") != b"probe":
                raise Unavailable("AppContainer file or pipe checks failed")

            allowed = (
                ("stock", "sparse", "constant", "latest_scoped", "native_rank", "safe")
                if generalize
                else ("stock", "query_only", "legacy_safe")
            )

            def restricted(policy, frame):
                if policy not in allowed:
                    raise ValueError("unapproved receiver")
                return dispatch("from ktb.receiver import main; main(" + repr(policy) + ")", frame)

            yield restricted
        finally:
            kernel.LocalFree(sid_text)
            adv.FreeSid(sid)
            if env.DeleteAppContainerProfile(profile):
                raise Unavailable("Temporary container cleanup failed")


@contextmanager
def pipes():
    r, w = os.pipe()
    a, b = os.pipe()
    with (
        os.fdopen(r, "rb") as rd,
        os.fdopen(w, "wb") as wr,
        os.fdopen(a, "rb") as out,
        os.fdopen(b, "wb") as reply,
    ):
        yield rd, wr, out, reply
