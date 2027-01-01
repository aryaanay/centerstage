"""One SQLite database and one Windows worker lock per installation."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, Callable
import msvcrt
import re
import sqlite3
import uuid
import time

MATH = "Explain 6 times 7 in one short sentence. Start with the numerical answer in digits."
EQUATION = "Calculate 6 * 7. Give the result in digits followed by one short explanation."
WRITE = "Write one cheerful sentence about a puffin on a windy beach."
POLICY = "local:prompt-only"
REASON = "Short synthetic text, local only, sole approved model. Recheck capacity at launch."

@dataclass(frozen=True)
class Task:
    id: str
    project: str
    prompt: str
    created: str
    updated: str
    status: str = "queued"
    provider: str = "opencode/ollama"
    model: str = "qwen2.5:1.5b"
    reason: str = REASON
    permissions: str = POLICY
    session: str | None = None
    verification: str = "unchecked"
    answer: str = ""
    cancel: int = 0
    message: str | None = None

@dataclass(frozen=True)
class Result:
    text: str
    message: str
    evidence: str

class Adapter(Protocol):
    def ready(self) -> bool: ...
    def run(self, task: Task, root: Path, cancelled: Callable[[],bool],
            seen: Callable[[str],None]) -> Result: ...

def now():
    return datetime.now(timezone.utc).isoformat()

def authorize(project, prompt, permissions=POLICY):
    if not re.fullmatch("[a-z][a-z0-9-]{0,31}", project) or permissions != POLICY:
        raise PermissionError("Only a local prompt is permitted")
    if not prompt.strip() or len(prompt.encode()) > 1500 or not prompt.isprintable():
        raise ValueError("Use 1-1500 bytes of printable text")

def selection(parent: Task, project, start, end, *, approved=False):
    if not approved or parent.project != project or parent.permissions != POLICY:
        raise PermissionError("Selection outside grant")
    source = parent.answer or parent.prompt
    if not 0 <= start < end <= len(source):
        raise ValueError("Invalid selection")
    return source[start:end]

def verify(task, answer):
    if task.prompt not in (MATH, EQUATION):
        return "unchecked"
    # The opening claim must state 42. Any number besides 6, 7 and 42 needs review.
    # This checks the result only, never the quality of the explanation.
    if not set(re.findall(r"\d+(?:[.,]\d+)*", answer)) <= {"6","7","42"}:
        return "review"
    equation = r"6\s*(?:\*|x|\u00d7|times|multiplied by)\s*7"
    claim = rf"(?:(?:The (?:result|calculation|product|answer)(?: of {equation})?|{equation})\s*(?:is|=|equals)\s*)?42"
    if not re.match(claim + r"(?=[\s,.!]|$)", answer, re.I):
        return "review"
    opening = re.split(r"[.!\n]", answer, maxsplit=1)[0]
    if re.search(r"\b(?:not|never)\b|n['\u2019]t\b", opening, re.I):
        return "review"
    # A correction, or a later claim of another number, also needs review.
    if re.search(r"\b(?:correction|actually|wait|instead|sorry|mistake|wrong|incorrect|not 42)\b", answer, re.I):
        return "review"
    number = (r"(?:[67]|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen"
              r"|(?!forty-two\b)(?:twen|thir|for|fif|six|seven|eigh|nine)ty(?:-\w+)?)\b")
    claims = r"(?:\b(?:is|was|equals?|makes?|gives?|results? in|answer:|result:)|['\u2019]s\b|=)\s*"
    factor = r"(?!\s*(?:\*|x\b|\u00d7|times|multiplied by))"
    return "review" if re.search(claims + number + factor, answer, re.I) else "answer-42"

class Queue:
    def __init__(self, root):
        self.root = root.resolve()
        self.root.mkdir(exist_ok=True, parents=True)
        self.db = sqlite3.connect(self.root/"queue.db", isolation_level=None)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS tasks(
          id TEXT PRIMARY KEY, project TEXT, prompt TEXT, created TEXT, updated TEXT,
          status TEXT, provider TEXT, model TEXT, reason TEXT, permissions TEXT,
          session TEXT UNIQUE, verification TEXT, answer TEXT, cancel INTEGER, message TEXT);
        CREATE TABLE IF NOT EXISTS events(id TEXT, stamp TEXT, status TEXT, detail TEXT);
        """)

        with self.tx():
            if "message" not in {r[1] for r in self.db.execute("PRAGMA table_info(tasks)")}:
                self.db.execute("ALTER TABLE tasks ADD COLUMN message TEXT")

    @contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        with self.db:
            yield

    def get(self, key):
        row = self.db.execute("SELECT * FROM tasks WHERE id=?", (key,)).fetchone()
        if not row:
            raise ValueError("Unknown task")
        return Task(*row)

    def tasks(self):
        return [Task(*r) for r in self.db.execute("SELECT * FROM tasks ORDER BY rowid")]

    def mark(self, key, state, detail=""):
        stamp = now()
        self.db.execute("UPDATE tasks SET status=?,updated=? WHERE id=?", (state,stamp,key))
        self.db.execute("INSERT INTO events VALUES (?,?,?,?)", (key,stamp,state,detail))

    def add(self, project, prompt):
        authorize(project,prompt)
        task = Task(uuid.uuid4().hex,project,prompt,now(),now())
        with self.tx():
            self.db.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            tuple(vars(task).values()))
            self.mark(task.id,"queued")
        return task.id

    def retry_preflight(self, key):
        with self.tx():
            task = self.get(key)
            last = self.db.execute("SELECT detail FROM events WHERE id=? ORDER BY rowid DESC LIMIT 1",(key,)).fetchone()
            if task.status != "failed" or task.session or last != ("Need 2048 MiB available before launch",):
                raise ValueError("Only a confirmed pre-launch memory failure can be requeued")
            self.mark(key,"queued","Preflight retry, no native invocation occurred")

    def recheck(self, key):
        with self.tx():
            t = self.get(key)
            if t.status != "finished":
                raise ValueError("No completed answer")
            verdict = verify(t,t.answer)
            self.db.execute("UPDATE tasks SET verification=? WHERE id=?", (verdict,key))
            self.mark(key,t.status,"Answer rechecked: " + verdict)

    def cancel(self, key):
        with self.tx():
            t = self.get(key)
            if t.status == "queued":
                self.mark(key,"cancelled")
            elif t.status in ("assigned","running"):
                self.db.execute("UPDATE tasks SET cancel=1 WHERE id=?", (key,))
                self.mark(key,t.status,"cancel requested")
            else:
                raise ValueError("Task already stopped")

    @contextmanager
    def slot(self):
        with (self.root/"slot.lock").open("a+b") as f:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            with self.tx():
                for t in self.tasks():
                    if t.status in ("assigned","running"):
                        self.mark(t.id, "cancelled" if t.cancel else "needs_attention",
                                  "Interrupted worker. Inspect native profile before retry.")
            yield

    def directory(self, t):
        authorize(t.project,t.prompt,t.permissions)
        if not re.fullmatch("[0-9a-f]{32}",t.id) or (t.provider,t.model) != ("opencode/ollama","qwen2.5:1.5b"):
            raise PermissionError("Route or task ID rejected")
        path = self.root/t.project/t.id
        if path.resolve() != path:
            raise PermissionError("Redirected profile")
        return path

    def drain(self, adapter: Adapter, wait_seconds=0):
        deadline = time.monotonic() + wait_seconds
        with self.slot():
            for t in self.tasks():
                if t.status != "queued":
                    continue
                while not adapter.ready():
                    if self.get(t.id).status != "queued":
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise MemoryError("Waiting for 2048 MiB free. Task remains queued.")
                    time.sleep(min(5, remaining))
                with self.tx():
                    if self.get(t.id).status != "queued":
                        continue
                    self.mark(t.id,"assigned",t.reason)
                self.execute(t,adapter)

    def execute(self,t,adapter):
        key = t.id
        def cancelled():
            return bool(self.get(key).cancel)
        def seen(sid):
            self.db.execute("UPDATE tasks SET session=? WHERE id=?", (sid,key))
        answer, verdict = "", "unchecked"
        try:
            root = self.directory(t)
            with self.tx():
                if cancelled():
                    raise InterruptedError()
                self.mark(key,"running")
            result = adapter.run(t,root,cancelled,seen)
            if not self.get(key).session or not result.text.strip() or not result.message:
                raise ValueError("Missing evidence")
            verdict, answer = verify(t,result.text), result.text
            state, detail = "finished", result.evidence
        except (RuntimeError,MemoryError) as e:
            state, detail = "failed", str(e)[:140]
        except Exception as e:
            state, detail = "needs_attention", str(e)[:140] if type(e) in (ValueError,TimeoutError) else type(e).__name__
        with self.tx():
            if cancelled():
                state,detail,answer,verdict = "cancelled","", "", "unchecked"
            self.db.execute("UPDATE tasks SET answer=?,verification=?,message=? WHERE id=?",
                            (answer,verdict,result.message if state == "finished" else None,key))
            self.mark(key,state,detail)
