# Architecture

One Python process and one Claude Code process. No database server, queue or cloud.

```
panel (Edge app window)  <-- events / requests -->  server.py  <-->  app.py
                                                        ^               |
                                                        | MCP           | stream-json
                                                        +---- claude ---+
app.py -> tools.py -> risk.py (may it?) -> guard.py (still allowed?) -> win.py (do it)
```

| File | Job |
|---|---|
| `app.py` | One request at a time: state, permission questions, results |
| `brain.py` | Starts Claude Code, sends messages, interrupts it |
| `tools.py` | Everything the model may do |
| `risk.py` | Decides which actions need a yes. Pure functions, easy to test |
| `guard.py` | The emergency stop |
| `overlay.py` | Arrow, highlight and status pill |
| `uia.py` | Names and positions of controls, from Windows UI Automation |
| `win.py` | Screenshots, mouse, keyboard, windows |
| `store.py` | Memories, tasks and action log in SQLite |
| `skills.py` | Finds skills and slash commands in `~/.claude` |
| `stt.py` | Speech to text |
| `server.py`, `web/` | The panel |

## The life of a click

1. Claude calls `click(x, y, target)`.
2. SkyDive hides its panel, waits until your hand is still, and arms the stop.
3. It asks Windows what is really under that point.
4. `risk.py` answers: go, ask, or refuse. "Ask" shows the panel and waits for you.
5. The arrow appears. The target is checked again, in case the window moved.
6. The click happens, then a new picture goes back to Claude.

A human touch at any point cancels the rest.

## Task states

`PLANNING -> EXECUTING <-> WAITING_APPROVAL -> VERIFYING -> COMPLETED`

Other endings: `PARTIAL`, `FAILED`, `CANCELLED` (you stopped it), `UNVERIFIED` (it acted but showed no proof), `ANSWERED` (just chat). Tasks cut off by a crash become `INTERRUPTED` and wait for you to press Continue. Nothing restarts by itself.

## Using another model

`brain.py` is the only file that knows about Claude Code. The tools are a normal MCP server, so another agent that speaks MCP can use them.
