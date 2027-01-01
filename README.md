# CenterStage | Windows x64 preview

Python 3.13 standard library. Use disposable synthetic prompts only. No hosted fallback.
Double-click **Open CenterStage.cmd** to open the Phase 0 console and see your
saved tasks. The desktop dashboard is a later milestone.
Run the commands below from this folder in normal Windows PowerShell. A restricted shell may time out.
The current machine already has the pinned files. For another machine, use the
[OpenCode release](https://github.com/anomalyco/opencode/releases/tag/v2.6.4)
Windows x64 zip, verify its signature and extract opencode.exe to
%LOCALAPPDATA%\Sidequest\OpenCode. Use [Ollama 0.40.26](https://github.com/ollama/ollama/releases/tag/v0.40.26)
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

Wait for at least 2048 MiB free before running. Use python -B dispatch.py run --wait 900 to wait up to 15 minutes for capacity. Pending work stays queued.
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
No automatic retries. Only the leading numeric field or a supported full equation is checked for the built-in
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
   Give eligible agents a shared routing snapshot with authorized model availability,
   capacity, quota bands and recent performance. Let agents exchange bounded,
   structured recommendations. The scheduler filters permissions and resource
   limits before considering those recommendations and records the final reason.
   Redact precise account usage and project data from any provider payload unless
   the owner authorizes that disclosure. Compare panel-assisted routing with fixed
   and static baselines, including added latency and usage, before UI.
3. Prototype invite-only rooms on synthetic repos. Separate accounts, signed
   identities, revocation, scoped previews, bounded acknowledgements, durable
   claims and explicit Git merge approval. Test reconnect and spoof rejection.
   [Coopagents](https://github.com/Weichenleeeee123/coopagents) offers MIT
   iroh rooms with client-specific wake hooks. [Concord](https://github.com/Get-Concord-AI/concord-mcp)
   offers MIT MCP coordination with native SQLite dependencies on Windows.
   Prefer a small message schema until delivery and trust guarantees are tested.
   [Harness²](https://github.com/google-research/harness2) targets recursive
   harness improvement. Revisit after baselines. No external code integrated.

## Phase 0 evidence and limits

On Windows, three sequential native sessions survived CLI restarts and reopened
with OpenCode session export. The first math answer was wrong ("Sixty-nine.")
and remains marked review. An explicit multiplication expression returned
"The result of 6 * 7 is 42." The verifier accepted that equation. The puffin
sentence remains unchecked. A pre-launch memory rejection was requeued after
confirming no invocation. No ambiguous run was retried. See Windows verification follow-up for the interactive TUI check. The 13 automated tests include a real worker process
exit with a mock adapter. Run python -B -m unittest from this directory.

## Windows download and product page

After Phase 0 passes, package the desktop app for Windows x64 and publish a
download under GitHub Releases. Bundle Python or freeze the application so
users can launch it from Explorer without installing Python or using a
terminal. Guide users through approved model and runtime setup in the app.
Verify the download on clean Windows with no Python on PATH. Check first
launch, local dispatch, native session reopen, uninstall, and bundled notices
before release.

Add a product page later with a download link, screenshots, Windows
requirements, and a short explanation of how local data is handled. The page
can present the app without introducing hosted inference or an account
requirement.

## Design review

[Albilich](https://github.com/uw-math-ai/albilich) and the
[UW metaharness project](https://ai.math.uw.edu/projects/fall-2026/) are prior
art. Versioned proof state and independent closure checks suggest a useful
split here. SQLite records execution, the native export confirms identity and
content, and a separate task-specific check evaluates the answer. Treat every
model assertion, imported document and future peer message as untrusted.
Keep incomplete evidence in needs_attention. Never promote model confidence
to verified success. The worker takes one queue snapshot and serializes tasks.
Add a queue size bound and dependency checks before multi-step work. Block
dependents on failed prerequisites. After repeated failures, stop and record
a different strategy. Learn only from reviewed outcomes. Preserve the Windows
native session as the result across domains. This is a design goal, with no
novelty claim.

Before release, review the private provenance register against the exact Git
diff, verify licenses, notices, agreements, data exclusions and claims, then
obtain publication approval. No release automation is configured.

## Source and reuse

The OpenCode adapter adapts the local profile and command setup from Sidequest,
with the owner's permission. See the
[original Sidequest source](https://github.com/aryaanay/Sidequest/blob/59d24f7/localchat.py).
Python, SQLite, OpenCode, Ollama and the Qwen model are external runtimes or
dependencies. This repository distributes source only. The repository has no
general reuse license at present.

## Windows verification follow-up

The interactive command reopened the saved math session and rendered its
verified answer in captured OpenCode terminal output. The command ran with
stdin held open and was stopped after 18 seconds. Keyboard navigation was
outside this check.

A benign child running under the same Windows Job Object and isolated
environment read a synthetic sibling file and connected to an unrelated
loopback listener. The harness therefore provides process lifetime controls,
application permissions and scoped context, with no OS file or network
isolation. The loopback test did not attempt external network access.
Keep the demo synthetic. Complete enforced Windows isolation before Phase 1.
