"""Only the reviewed Windows local route. Never inherit provider credentials."""
import ctypes as ct
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import time
import urllib.request
import socket
from engine import Result
from contextlib import contextmanager

LOCAL = Path.home() / "AppData/Local"
OC = LOCAL / "Sidequest/OpenCode/opencode.exe"
OLLAMA = LOCAL / "Programs/Ollama/ollama.exe"
MODELS = Path.home() / ".ollama/models"
MODEL = "qwen2.5:1.5b"
ROUTE = "ollama/" + MODEL
HOST = "127.0.0.1:11449"
PINS = {
    OC: "4731e1ebaa0bd111c0bc746c0e1336606f438a83a06d9ab727b8402810793ef7",
    OLLAMA: "7d8d05b2dad1811fe0b4a7a5b9372e78f8775e74233d99c635ebd0586bba625e",
    MODELS / "manifests/registry.ollama.ai/library/qwen2.5/1.5b":
        "f2b0a490f661d58f20c4b98e5797ecf55e6e96293a88b71e96e7cc389f658f7e",
}

def check():
    runner = OLLAMA.parent / "lib/ollama/llama-server.exe"
    if not runner.is_file():
        raise FileNotFoundError("Missing lib/ollama/llama-server.exe. Extract the full Ollama 0.40.26 archive.")
    for path, expected in PINS.items():
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                raise ValueError(f"Unreviewed version of {path.name}. See README.")

def free_mb():
    buf = (ct.c_ulonglong * 8)()
    buf[0] = 64
    if not ct.windll.kernel32.GlobalMemoryStatusEx(buf):
        raise OSError("Memory probe failed")
    return buf[2] >> 20

def profile(root):
    root.mkdir(parents=True, exist_ok=True)
    env = dict.fromkeys("HOME USERPROFILE APPDATA LOCALAPPDATA TEMP TMP".split(), str(root))
    env.update(SystemRoot=os.environ["SystemRoot"], PATH=os.environ["SystemRoot"] + r"\System32",
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
               NO_PROXY="127.0.0.1,localhost", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true",
               OPENCODE_CONFIG=str(root / "opencode.json"))
    for key in "AUTOUPDATE DEFAULT_PLUGINS MODELS_FETCH PROJECT_CONFIG LSP_DOWNLOAD CLAUDE_CODE SKILLS FILEWATCHER".split():
        env["OPENCODE_DISABLE_" + key] = "true"
    cfg = dict(enabled_providers=["ollama"], model=ROUTE, small_model=ROUTE,
               permission={"*":"deny"}, share="disabled", snapshot=False,
               provider={"ollama":dict(npm="@ai-sdk/openai-compatible", name="Ollama",
                   options={"baseURL":f"http://{HOST}/v1"},
                   models={MODEL:dict(name=MODEL, limit=dict(context=8192, output=256))})})
    (root / "opencode.json").write_text(json.dumps(cfg), encoding="utf8")
    return env

def api(path, body=None):
    req = urllib.request.Request("http://" + HOST + "/api/" + path,
        None if body is None else json.dumps(body).encode(), {"Content-Type":"application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=2) as r:
        return json.loads(r.read(65536))


def fence():
    """Dedicated CLI process owns the only job handle. Children inherit membership."""
    k = ct.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = ct.c_void_p
    handle = ct.c_void_p(k.CreateJobObjectW(None, None))
    limits = (ct.c_uint32 * 36)()  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION, x64
    limits[4] = 0x2000  # KILL_ON_JOB_CLOSE
    if (ct.sizeof(ct.c_void_p) != 8 or not handle or
        not k.SetInformationJobObject(handle, 9, ct.byref(limits), 144) or
        not k.AssignProcessToJobObject(handle, ct.c_void_p(-1))):
        raise ct.WinError(ct.get_last_error())

@contextmanager
def child(args, cwd, env, stdout=sp.DEVNULL):
    p = sp.Popen(args, env=env, cwd=cwd, stdin=sp.DEVNULL, stdout=stdout,
                 stderr=sp.DEVNULL, creationflags=sp.CREATE_NO_WINDOW)
    try:
        yield p
    finally:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=5)
        if p.stdout:
            p.stdout.close()

def owns_listener(pid):
    # MIB_TCPTABLE_OWNER_PID IPv4 listeners, Windows IP Helper API.
    size = ct.c_ulong()
    table = ct.windll.iphlpapi.GetExtendedTcpTable
    if table(None, ct.byref(size), False, socket.AF_INET, 3, 0) != 122:
        return False
    buf = (ct.c_uint32 * ((size.value + 3)//4))()
    if table(buf, ct.byref(size), False, socket.AF_INET, 3, 0):
        return False
    listeners = [(buf[i+1],buf[i+5]) for i in range(1,1+6*buf[0],6)
                 if socket.ntohs(buf[i+2] & 65535) == 11449]
    return listeners == [(0x0100007f,pid)]

@contextmanager
def server(root):
    env = profile(root)
    env.update(OLLAMA_HOST=HOST, OLLAMA_MODELS=str(MODELS), OLLAMA_NO_CLOUD="1",
               OLLAMA_NUM_PARALLEL="1", OLLAMA_MAX_LOADED_MODELS="1",
               OLLAMA_CONTEXT_LENGTH="4096", OLLAMA_KEEP_ALIVE="15s")
    with child([OLLAMA, "serve"], root, env) as p:
        for _ in range(50):
            time.sleep(.15)
            if p.poll() is not None:
                raise RuntimeError("Ollama failed to start. Check port 11449.")
            if not owns_listener(p.pid):
                continue
            try:
                tags = api("tags")
            except OSError:
                continue
            if not any(m["name"] == MODEL for m in tags["models"]):
                raise RuntimeError("Local Qwen model missing")
            break
        else:
            raise TimeoutError("Ollama startup")
        try:
            yield p
        finally:
            if p.poll() is None and owns_listener(p.pid):
                try:
                    api("generate", dict(model=MODEL, keep_alive=0))
                except (OSError, ValueError):
                    pass



def capture(args, root, cancelled, limit=65536, seconds=120):
    import threading
    data = bytearray()
    def drain():
        while len(data) <= limit:
            block = proc.stdout.read1(4096)
            if not block:
                return
            data.extend(block)

    with child([OC, "--standalone", *args], root, profile(root), sp.PIPE) as proc:
        thread = threading.Thread(target=drain, daemon=True)
        thread.start()
        end = time.monotonic() + seconds
        while proc.poll() is None:
            if cancelled():
                raise InterruptedError()
            if time.monotonic() >= end or len(data) > limit:
                raise TimeoutError("Execution or output limit")
            time.sleep(.15)
        thread.join(2)
        if thread.is_alive() or len(data) > limit:
            raise ValueError("Output limit")
        return proc.returncode, bytes(data)

def evidence(code, data, seen):
    events = [json.loads(line) for line in data.splitlines()]
    if code or any(e["type"] == "error" for e in events):
        raise RuntimeError(f"Native failure (exit {code})")
    if [e["type"] for e in events] != ["step_start", "text", "step_finish"]:
        raise ValueError("Unexpected event sequence")
    sid = events[0]["sessionID"]
    if not re.fullmatch(r"ses_[A-Za-z0-9]{10,64}", sid):
        raise ValueError("Invalid session")
    mid = events[0]["part"]["messageID"]
    for e in events:
        part = e["part"]
        if e["sessionID"] != sid or part["sessionID"] != sid or part["messageID"] != mid:
            raise ValueError("Mixed sessions or messages")
    seen(sid)
    answer = events[1]["part"]["text"].strip()
    if not answer or events[2]["part"]["reason"] != "stop":
        raise ValueError("Incomplete answer")
    return sid, answer, mid

def reopen(root, sid, answer, prompt, mid):
    if not re.fullmatch(r"ses_[A-Za-z0-9]{10,64}", sid):
        raise ValueError("Invalid session")
    code, data = capture(["session","export",sid], root, lambda:False, 524288, 30)
    doc = json.loads(data)
    return validate_export(code, doc, sid, answer, prompt, mid)

def validate_export(code, doc, sid, answer, prompt, mid):
    info = doc["info"]
    if (code or info["id"] != sid or info["model"]["id"] != MODEL or
            info["model"]["providerID"] != "ollama"):
        raise ValueError("Native identity mismatch")
    user, reply, idle = doc["messages"]
    if (user["type"] != "user" or user["text"] != prompt or user["files"] or
            reply["type"] != "assistant" or reply["id"] != mid or
            reply["model"]["id"] != MODEL or reply["model"]["providerID"] != "ollama" or
            reply["finish"] != "stop" or idle["type"] != "idle" or idle["outcome"] != "succeeded"):
        raise ValueError("Native turn mismatch")
    part, = reply["content"]
    if part["type"] != "text" or part["text"].strip() != answer:
        raise ValueError("Native answer mismatch")
    return answer

class OpenCode:
    def ready(self):
        if not getattr(self,"checked",False):
            check()
            self.checked = True
        return free_mb() >= 2048

    def run(self, task, root, cancelled, seen):
        with server(root / "runtime") as runtime:
            def stop():
                if runtime.poll() is not None or not owns_listener(runtime.pid) or free_mb() < 480:
                    raise MemoryError("Runtime lost or memory reserve reached")
                return cancelled()
            args = ["run","--format","json","--model",ROUTE,"--title",task.id,"--",task.prompt]
            sid, answer, mid = evidence(*capture(args, root, stop), seen)
        reopen(root, sid, answer, task.prompt, mid)
        return Result(answer, mid, "exit 0, step_start/text/step_finish stop, native export matched")
