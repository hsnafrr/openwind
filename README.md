# SkyDive

Talk to your Windows computer. SkyDive looks at your screen, draws an arrow at what it wants to click, then does the work with your mouse and keyboard. Touch the mouse and it stops.

It runs on your own computer and uses the Claude Code login you already have. There is no SkyDive account, server or API key.

![The highlight SkyDive draws before a click](docs/highlight.png)

> Built because someone asked for it in a comment: *You Ask, I Build*, by [Hasan Aufar](https://github.com/hsnafrr).
> SkyDive is an independent project. It is not made by, or connected to, OpenAI or Anthropic.

> **Status: early version (0.1).** The mouse, stop, permission and Claude Code connection are tested on a real desktop with a scripted model. Everyday use with a live model has only just begun, so expect rough edges.

## What it does

- **Sees your screen.** It takes a picture with each message and after each action. This is a series of pictures, not live video.
- **Listens.** Hold the mic, or turn on hands-free. Speech becomes text on your computer with Whisper, in English or Indonesian.
- **Shows its plan.** Steps first, then a highlight and arrow before every click.
- **Works in any app**, because it uses the real mouse and keyboard.
- **Asks before anything risky.** Sending, buying, deleting, publishing, installing, running commands, changing files.
- **Stops at once** when you touch the mouse, press a key, or hit Esc.
- **Uses your Claude Code skills.** Type `/` to run any skill or slash command in `~/.claude`.
- **Remembers** facts and preferences in a local file you can read and delete.
- **Does not bluff.** "Done" needs evidence from the screen. If it acted without proof, the panel says *Not verified*.

## Install

You need Windows 10 or 11, Python 3.10 or newer, and [Claude Code](https://claude.com/claude-code) with a paid Claude plan. The copy inside the Claude desktop app works too.

```powershell
git clone https://github.com/hsnafrr/skydive
cd skydive
pip install -e ".[voice]"
skydive
```

Leave out `[voice]` if you only want to type. After the first install you can also double-click `SkyDive.cmd`.

The first time, press **Sign in** in the panel. It opens Claude Code's own login window. SkyDive never sees your password or token. Requests count toward your plan's normal limits, and picture-heavy tasks use them faster than chat.

The first voice message downloads the Whisper model, about 150 MB.

## Try saying

- "Open Notepad and write a shopping list for fried rice."
- "What does this error mean?"
- "Buka kalkulator dan hitung 128 kali 46."
- `/graphify .`

## How the safety works

The rules are in code, so the model cannot talk its way past them.

| | |
|---|---|
| Emergency stop | Windows input hooks mark SkyDive's own events. Any other mouse or key event cancels the task. If the hooks fail to load, mouse control stays off. |
| Risky buttons | SkyDive reads the real name of the button from Windows. A button called "Send" asks for permission even if the model calls it "Next". |
| Permission | One click allows one exact action. If the screen changes while you decide, it has to ask again. |
| Secrets | It will not type into password fields or type things that look like keys or card numbers. |
| Text on screen | Web pages and emails are treated as information, not orders. |
| Local server | Only your computer can reach it, and only the panel can press Allow. |

This lowers the risk. It does not remove it. The word list cannot know every dangerous button, and icons without a name depend on the model's description. Keep an eye on it, and do not leave it alone with your bank. More in [SECURITY.md](SECURITY.md).

## What leaves your computer

Your messages, screenshots and tool results go to Anthropic through Claude Code. Voice recordings stay on your computer. Replies are read aloud by your browser, and its "Natural" voices may send that text to Microsoft. Turn off *Read replies aloud* to avoid it.

## Limits today

- Windows only, main monitor only.
- Each step takes a few seconds, because Claude looks at a fresh picture.
- It cannot control windows that run as administrator.
- Gmail and Calendar work through the screen, not through their APIs.

## Tests

```powershell
python tests/test_rules.py   # rules, no screen needed
python tests/live.py         # real Claude Code and real mouse, scripted model; hands off for a minute
python tests/panel.py        # the panel window
```

How it fits together: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

MIT licensed. The bundled fonts are under the SIL Open Font License.
