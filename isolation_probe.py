"""Windows x64 isolation experiment. Only a disposable synthetic fixture."""
import ctypes as c
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import uuid

K = c.WinDLL("kernel32", use_last_error=True)
P = c.c_void_p
U = c.c_uint32


class Capabilities(c.Structure):
    _fields_ = [("sid", P), ("caps", P), ("count", U), ("reserved", U)]


class Startup(c.Structure):
    _fields_ = [("size", U), ("padding", c.c_byte * 100), ("attributes", P)]


class Process(c.Structure):
    _fields_ = [("process", P), ("thread", P), ("pid", U), ("tid", U)]


def checked(ok):
    if not ok:
        raise c.WinError(c.get_last_error())


def launch(directory, sid, command):
    if c.sizeof(P) != 8:
        raise RuntimeError("Windows x64 required")
    size = c.c_size_t()
    K.InitializeProcThreadAttributeList(None, 1, 0, c.byref(size))
    storage = c.create_string_buffer(size.value)
    checked(K.InitializeProcThreadAttributeList(storage, 1, 0, c.byref(size)))
    try:
        caps = Capabilities(sid, None, 0, 0)
        checked(K.UpdateProcThreadAttribute(storage, 0, 0x20009, c.byref(caps),
                                            c.sizeof(caps), None, None))
        start = Startup(size=c.sizeof(Startup), attributes=c.addressof(storage))
        info = Process()
        args = c.create_unicode_buffer(subprocess.list2cmdline(command))
        variables = {key: str(directory) for key in
                     ("USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP")}
        variables.update(SystemRoot=os.environ["SystemRoot"], WINDIR=os.environ["SystemRoot"],
                         SystemDrive=os.environ["SystemDrive"],
                         PATH=os.environ["SystemRoot"] + r"\System32")
        block = "".join(f"{key}={value}\0" for key, value in
                        sorted(variables.items(), key=lambda pair: pair[0].upper()))
        env = c.create_unicode_buffer(block)
        checked(K.CreateProcessW(command[0], args, None, None, False, 0x08080400,
                                 env, str(directory), c.byref(start), c.byref(info)))
        proc = P(info.process)
        K.CloseHandle(P(info.thread))
        try:
            if K.WaitForSingleObject(proc, 35000) != 0:
                checked(K.TerminateProcess(proc, 1))
                K.WaitForSingleObject(proc, 3000)
                raise TimeoutError("Fixture did not exit")
            code = U()
            checked(K.GetExitCodeProcess(proc, c.byref(code)))
            if code.value:
                raise RuntimeError(f"Fixture exit {code.value:#x}")
        finally:
            K.CloseHandle(proc)
    finally:
        K.DeleteProcThreadAttributeList(storage)


FIXTURE = """
import sys
def report(kind, error, trace):
    with open("error.txt", "w") as f:
        f.write(kind.__name__ + " " + str(getattr(error, "name", "")) + " " + str(getattr(error, "winerror", "")))
sys.excepthook = report
import json, socket
from pathlib import Path
def probe(operation):
    try:
        operation()
        return 0
    except OSError as exc:
        return [type(exc).__name__, exc.errno, exc.winerror]

marker = Path("allowed.txt")
marker.write_text("ok")
result = [marker.read_text(), probe(Path(sys.argv[1]).read_bytes),
          probe(lambda: socket.create_connection(("127.0.0.1", int(sys.argv[2])), 26).close())]
Path("result.json").write_text(json.dumps(result))
"""


SERVER = """
import socket
from pathlib import Path
with socket.socket() as server:
    server.bind(("127.0.0.1", 0))
    server.listen()
    server.settimeout(10)
    Path("port.tmp").write_text(str(server.getsockname()[1]))
    Path("port.tmp").rename("port.txt")
    with server.accept()[0] as peer:
        peer.settimeout(3)
        if peer.recv(1) == b"Q":
            peer.sendall(b"A")
"""

CLIENT = """
import socket, sys
with socket.create_connection(("127.0.0.1", int(sys.argv[1])), 5) as peer:
    peer.sendall(b"Q")
    if peer.recv(1) != b"A":
        sys.exit(2)
"""


def check_internal_transport(work, sid, interpreter):
    from concurrent.futures import ThreadPoolExecutor
    import time

    prefix = [interpreter, "-I", "-B", "-c"]
    with ThreadPoolExecutor(max_workers=1) as pool:
        server = pool.submit(launch, work, sid, prefix + [SERVER])
        port = work / "port.txt"
        deadline = time.monotonic() + 6
        while not port.exists() and not server.done() and time.monotonic() < deadline:
            time.sleep(0.05)
        if not port.exists():
            server.result()
            raise RuntimeError("Internal listener missing")
        number = int(port.read_text())
        if not 1 <= number <= 65535:
            raise ValueError("Invalid fixture port")
        launch(work, sid, prefix + [CLIENT, str(number)])
        server.result()
    print("Two children in the same AppContainer exchanged a loopback request and response.")


READINESS = r"""
import os, socket, subprocess, sys, time
from pathlib import Path
with socket.socket() as reservation:
    reservation.bind(("127.0.0.1", 0))
    address = reservation.getsockname()
env = dict(os.environ, OLLAMA_HOST="127.0.0.1:" + str(address[1]),
           OLLAMA_NO_CLOUD="1", OLLAMA_MODELS=str(Path.cwd() / "empty-models"),
           HOME=str(Path.cwd()))
proc = subprocess.Popen([sys.argv[1], "serve"], env=env, stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(50):
        time.sleep(.15)
        if proc.poll() is not None:
            sys.exit(21)
        try:
            with socket.create_connection(address, timeout=1) as client:
                client.sendall(b"GET /api/version HTTP/1.0\r\nHost: localhost\r\n\r\n")
                data = client.makefile("rb").read(4096)
            if b"200 OK" in data and b"0.40.26" in data and proc.poll() is None:
                break
            sys.exit(22)
        except ConnectionRefusedError:
            continue
    else:
        sys.exit(23)
finally:
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=3)
"""


def wait_for_memory(seconds):
    import native
    import time
    if not 0 <= seconds <= 7200:
        raise ValueError("Wait must be between 0 and 7200 seconds")
    end = time.monotonic() + seconds
    while native.free_mb() < 2048:
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise MemoryError("Memory window expired before launch")
        time.sleep(min(5, remaining))


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--native-smoke", action="store_true")
    parser.add_argument("--wait", type=int)
    options = parser.parse_args()
    if options.wait is not None:
        wait_for_memory(options.wait)
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as listener:
        root = Path(tmp)
        sibling = root / "protected.txt"
        sibling.write_text("synthetic")
        work = root / "profile"
        work.mkdir()
        runtime = root / "runtime"
        runtime.mkdir()
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(3)
        args = [sys.executable, "-I", "-B", "-c", FIXTURE, str(sibling),
                str(listener.getsockname()[1])]
        subprocess.run(args, cwd=root, check=True, timeout=10,
                       env={"SystemRoot": os.environ["SystemRoot"]})
        listener.accept()[0].close()
        control = json.loads((root / "result.json").read_text())
        print("Host control", control)
        if control != ["ok", 0, 0]:
            raise RuntimeError("Invalid baseline")
        sid = P()
        name = "CenterStage.Test." + uuid.uuid4().hex
        hr = c.windll.userenv.CreateAppContainerProfile(name, name, name, None, 0, c.byref(sid))
        if hr:
            raise OSError(f"Profile creation failed: {hr:#x}")
        try:
            text = c.c_wchar_p()
            checked(c.windll.advapi32.ConvertSidToStringSidW(sid, c.byref(text)))
            try:
                for directory, rights in ((work, "M"), (runtime, "RX")):
                    grant = "*" + text.value + ":(OI)(CI)" + rights
                    subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32/icacls.exe"),
                                    str(directory), "/grant", grant], check=True,
                                   stdout=subprocess.DEVNULL, timeout=10)
            finally:
                K.LocalFree(text)
            # Stage an isolated interpreter for this test only.
            import shutil
            import zipfile
            base = Path(sys.base_prefix)
            for file in ("python.exe", "python313.dll", "vcruntime140.dll",
                         "vcruntime140_1.dll", "DLLs/unicodedata.pyd", "DLLs/_socket.pyd", "DLLs/select.pyd",
                         "DLLs/_overlapped.pyd", "DLLs/_queue.pyd"):
                if (base / file).is_file():
                    shutil.copyfile(base / file, runtime / Path(file).name)
            with zipfile.ZipFile(runtime / "python313.zip", "w") as archive:
                for file in (base / "Lib").rglob("*.py"):
                    relative = file.relative_to(base / "Lib")
                    if relative.parts[0] not in ("site-packages", "test", "idlelib"):
                        archive.write(file, relative.as_posix())
            args[0] = str(runtime / "python.exe")
            if options.native_smoke:
                import hashlib
                import native
                native.check()
                native.fence()
                for source in (native.OC, native.OLLAMA):
                    target = runtime / source.name
                    shutil.copyfile(source, target)
                    with target.open("rb") as binary:
                        if hashlib.file_digest(binary, "sha256").hexdigest() != native.PINS[source]:
                            raise ValueError("Staged file mismatch")
                    print("Testing", target.name, flush=True)
                    launch(work, sid, [str(target), "--version"])
                    print("Version command exited successfully", flush=True)
                launch(work, sid, [args[0], "-I", "-B", "-c", READINESS,
                                   str(runtime / native.OLLAMA.name)])
                print("Ollama version endpoint responded inside AppContainer.", flush=True)
            try:
                launch(work, sid, args)
            finally:
                if (work / "error.txt").exists():
                    print((work / "error.txt").read_text()[:120])
            result = json.loads((work / "result.json").read_text())
            print("AppContainer control", result)
            import select
            if select.select([listener], [], [], 0.5)[0]:
                raise RuntimeError("Unexpected inbound connection from test child")
            with socket.create_connection(listener.getsockname(), timeout=3) as client:
                with listener.accept()[0] as peer:
                    if peer.getpeername() != client.getsockname():
                        raise RuntimeError("Unexpected inbound peer")
                    peer.settimeout(3)
                    client.sendall(b"after")
                    if peer.makefile("rb").read(5) != b"after":
                        raise RuntimeError("Host post-check failed")
            print("No child connection observed. Same listener accepted host post-check.")
            allowed, sibling_error, net_error = result
            if allowed != "ok" or sibling_error != ["PermissionError", 13, None]:
                raise RuntimeError("File control failed")
            check_internal_transport(work, sid, args[0])
            if net_error == ["TimeoutError", 10060, 10060]:
                print("Network non-delivery observed. Policy attribution inconclusive.")
                return 2
            if net_error != ["PermissionError", 13, 10013]:
                raise RuntimeError("Unrecognized network result")
            return 0
        finally:
            c.windll.advapi32.FreeSid(sid)
            if c.windll.userenv.DeleteAppContainerProfile(name):
                raise OSError('Temporary profile cleanup failed')


if __name__ == "__main__":
    sys.exit(main())
