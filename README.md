# Local dispatcher | Windows x64 preview

Python 3.13 standard library. Use disposable synthetic prompts only. No hosted fallback.
Run from this folder in normal Windows PowerShell. A restricted shell may time out.
The current machine already has the pinned files. For another machine, use the
[OpenCode release](https://github.com/anomalyco/opencode/releases/tag/v2.6.4)
Windows x64 zip, verify its signature and extract opencode.exe to
%LOCALAPPDATA%\Sidequest\OpenCode. Use [Ollama](https://ollama.com/download/windows)
under %LOCALAPPDATA%\Programs\Ollama and run ollama pull qwen2.5:1.5b
only after approving installation and download. Compare SHA256 with native.PINS.
A different build needs review before use. No auto-install.

~~~powershell
python -B dispatch.py doctor
python -B -m unittest
python -B dispatch.py list
# Only for a fresh queue
python -B dispatch.py demo
python -B dispatch.py add "Describe rain in ten words" --project weather
# Substitute the printed ID
python -B dispatch.py cancel ID
python -B dispatch.py run
python -B dispatch.py show ID
python -B dispatch.py open ID
python -B dispatch.py open ID --tui
~~~

Wait for at least 2048 MiB free before running. Low memory can fail a task.
Open checks the persisted native export. The optional TUI is for viewing only.
The dedicated Ollama server stops after each inference.

~~~text
dispatch.py -> engine.Queue -> .local/queue.db (tasks + transitions)
                    | Windows byte lock, one worker
                    v
               Adapter.run -> native.py -> OpenCode standalone JSON
                    ^                         | loopback 11449
                    | matched export          v
                    +--------------------- Ollama / Qwen
~~~

Restart run to quarantine interrupted assignments and drain remaining queued work.
Check the per-task profile under .local/project/id before manually resubmitting.
No automatic retries. Only the leading answer field is checked for the built-in
math task. Writing stays unchecked. Tests use mock execution.

## Threat model

Trust the local user, pinned executables, installed model files and OS.
Untrusted prompts get no attachments, memory, MCP grants or tool permissions.
The process environment omits credentials. Output capture, execution time and
context are bounded. A Windows job terminates descendants on worker exit.
Configuration and proxies are not an OS firewall or filesystem sandbox.
Local port impersonation, native telemetry, tool denial in practice, memory spikes,
profile growth and plaintext local history need further testing or containment.
Never use private data. No adversarial host testing or unrestricted agent tools.

## Roadmap

1. Complete two native runs, verify reopen and interruption, independently review
   isolation and add OS-level restrictions and defensive regression fixtures.
2. Add priority, dependencies, explicit retries, scoped context and inline branches.
   Evaluate routing on held-out tasks against fixed and static baselines before UI.
3. Prototype invite-only rooms on synthetic repos. Separate accounts, signed
   identities, revocation, scoped previews, bounded acknowledgements, durable
   claims and explicit Git merge approval. Test reconnect and spoof rejection.
   [Coopagents](https://github.com/Weichenleeeee123/coopagents) offers MIT
   iroh rooms with client-specific wake hooks. [Concord](https://github.com/Get-Concord-AI/concord-mcp)
   offers MIT MCP coordination with native SQLite dependencies on Windows.
   Prefer a small message schema until delivery and trust guarantees are tested.
   [Harness²](https://github.com/google-research/harness2) targets recursive
   harness improvement. Revisit after baselines. No external code integrated.
