# Architecture

One Python process and one Claude Code process. No database server, queue or cloud.

```
panel (Edge app window)  <-- events / requests -->  server.py  <-->  app.py
                                                        ^             |   ^
                                                        | MCP         |   | text, line by line
                                                        +---- claude -+---+
app.py -> hands.py -> risk.py (may it?) -> guard.py (still allowed?) -> win.py (do it)
```

| File | Job |
|---|---|
| `app.py` | One request at a time: state, rounds with the model, permission questions, results |
| `instant.py` | Recognises plain requests that need no model |
| `brain.py` | The prompt, Claude Code itself, and cutting its stream into speech and commands |
| `hands.py` | Every command that touches the screen |
| `tools.py` | What the model calls as real tools: memory, skills, approval of files and shell |
| `risk.py` | Decides which actions need a yes. Pure functions, easy to test |
| `guard.py` | The emergency stop and the talk key |
| `overlay.py` | The gust, the frame and the status pill |
| `uia.py` | Names and positions of controls, from Windows UI Automation |
| `win.py` | Screenshots, mouse, keyboard, clipboard, windows |
| `mic.py`, `stt.py` | Microphone and speech to text |
| `store.py` | Memories, tasks and action log in SQLite |
| `skills.py` | Finds skills and slash commands in `~/.claude` |
| `server.py`, `web/` | The panel |

## The life of a request

1. `instant.py` looks first. If it knows the request, the same commands run without a model and steps 2, 3 and 6 are skipped.
2. Claude gets the request, a picture, and a numbered list of the controls in the front window.
3. It writes lines such as `>> open "Notepad"` and `>> type "..."`. Text without `>>` is speech.
4. Each complete line goes to `hands.py` while Claude keeps writing. If one fails, the rest of that reply is dropped.
5. A click: wait until your hand is still, arm the stop, ask Windows what is really there, ask `risk.py`, show the target, check it again, click.
6. When the reply ends, Claude gets a report and a fresh view. `>> done` counts only in a reply that did not act itself, so the result has been seen.

A human touch at any point cancels everything that is left.

## Task states

`PLANNING -> EXECUTING <-> WAITING_APPROVAL -> VERIFYING -> COMPLETED`

Other endings: `PARTIAL`, `FAILED`, `CANCELLED` (you stopped it), `UNVERIFIED` (it acted but showed no proof), `ANSWERED` (just chat). Tasks cut off by a crash become `INTERRUPTED` and wait for you to press Continue. Nothing restarts by itself.

## Using another model

`brain.py` is the only file that knows about Claude Code. Anything that can stream text can write the command lines.
