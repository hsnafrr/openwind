![OpenWind: talk to your Windows computer and it does the work. Made by Hasan Aufar](docs/cover.png)

# OpenWind

Hold a key, say what you want, and your Windows computer does it. OpenWind reads the screen, shows you what it is about to touch, and works with your real mouse and keyboard. Touch the mouse and it stops.

It runs on your own computer with the Claude Code login you already have. There is no OpenWind account, server or API key.

![OpenWind frames a button before it clicks](docs/highlight.png)

> *You Ask, I Build*, by [Hasan Aufar](https://github.com/hsnafrr).
> OpenWind is an independent project. It is not made by, or connected to, OpenAI or Anthropic.

> **Status: early version (0.5).** Mouse, stop, permissions and voice are tested on a real desktop. The safety tests use a scripted model; a few short tasks were tested with the real Claude. Long everyday tasks have hardly been tried, so expect rough edges.

## Why it feels quick

- **Commands run while Claude is still writing.** Claude writes one short command per line, and each line runs the moment it is complete. Several steps fit in one reply, so there is no round trip for every click.
- **Plain requests need no AI.** "Open Calculator", "scroll down", "new tab", "volume down" and "search fried rice on YouTube" run at once. Indonesian works too when you type it.
- **It writes along while you talk.** When you let go of the key, the text is usually already there. Hands-free starts writing 0.16 s into a pause.
- **It does not interrupt.** It works in silence and speaks only after you have been quiet for 10 seconds, also when it needs to ask something. Change that in Settings. A plain question is answered at once.
- **Keep talking.** Orders you give while it works wait in line and are done in order. For that use hands-free: touching the keyboard or mouse still stops it.
- **No fixed pauses.** It goes on as soon as the screen has answered.
- **Light when idle.** The Claude engine starts with OpenWind and closes after 15 quiet minutes, the voice model after 30.

Measured on an 8-thread laptop with a 1920x1200 screen:

| | |
|---|---:|
| Your hand on the mouse until it stops | 1 to 2 ms |
| "Scroll down", "copy", from request to finished | about 0.2 to 0.3 s |
| "Open Calculator", until Calculator is in front | about 0.5 s |
| Pasting 641 characters into Notepad, exactly | 0.5 s |
| Hands-free, last word until it acts: "Open Calculator" | 0.5 to 0.7 s |
| Hands-free, last word until Claude answers a question aloud | about 1.7 to 1.9 s |
| Hands-free, last word until Claude starts typing 12 x 8 | about 1.5 s |
| Idle: CPU | 0% |
| Idle, everything loaded: memory of OpenWind, panel and Claude Code | about 300 MB |

Anything that is not a plain request depends on your connection and on how busy Claude is. The Claude rows are single runs with a made-up screen and no picture; a screenshot adds to them.

## What it does

- **Talk from anywhere.** Hold **Ctrl + Alt + Space** in any app. Tap it to open the panel. Hands-free is there too.
- **Shows before it acts.** A gust of wind flies to the target and frames it, with the name of what it will do.
- **Two modes.** *Do it* works for you. *Show me* only points and explains, and never clicks.
- **Asks before anything risky.** Sending, buying, deleting, publishing, installing, running commands, changing files.
- **Uses your Claude Code skills.** Type `/` to run any skill or slash command in `~/.claude`.
- **Remembers** facts and preferences in a local file you can read and delete.
- **Speaks English**, and Indonesian if you choose it in Settings.
- **Does not bluff.** "Done" only counts after it has seen the result. If it acted without proof, the panel says *Not verified*.

## Install

You need Windows 10 or 11, Python 3.10 or newer, and [Claude Code](https://claude.com/claude-code) with a paid Claude plan. The copy inside the Claude desktop app works too.

```powershell
git clone https://github.com/hsnafrr/openwind
cd openwind
pip install -e ".[voice]"
openwind
```

Leave out `[voice]` if you only want to type. For an OpenWind icon on your Desktop, run `openwind --shortcut` once. Double-clicking `OpenWind.cmd` works too.

OpenWind records with Windows' own microphone, so the browser never asks for permission. If it hears nothing, check Windows Settings, Privacy, Microphone, "Let desktop apps access your microphone".

The first time, press **Sign in** in the panel. It opens Claude Code's own login window. OpenWind never sees your password or token. Requests count toward your plan's normal limits, and picture-heavy tasks use them faster than chat.

The first voice message downloads the Whisper model, about 150 MB.

## How the safety works

The rules are in code, so the model cannot talk its way past them.

| | |
|---|---|
| Emergency stop | Windows input hooks mark OpenWind's own events. Any other mouse or key event cancels the task. If the hooks fail to load, mouse control stays off. |
| Risky buttons | OpenWind reads the real name of the button from Windows. A button called "Send" asks for permission even if the model calls it "Next". |
| Permission | One click allows one exact action. If the screen changes while you decide, it has to ask again. |
| Secrets | It will not type into password fields or type things that look like keys or card numbers. Windows of known password managers are blacked out of every picture. |
| Your clipboard | Longer text is pasted. What you had copied is put back, and the pasted text is marked to stay out of the clipboard history. |
| Text on screen | Web pages and emails are treated as information, not orders. |
| Local server | Only your computer can reach it, and only the panel can press Allow. |

This lowers the risk. It does not remove it. The word list cannot know every dangerous button, and icons without a name depend on the model's description. Keep an eye on it, and do not leave it alone with your bank. More in [SECURITY.md](SECURITY.md).

## What leaves your computer

Your messages, screenshots, the names of the controls in the front window and tool results go to Anthropic through Claude Code. Voice recordings stay on your computer. Replies are read by a voice on your computer. If you choose the natural voice in Settings, Microsoft gets the text it reads.

## Limits today

- Windows only, main monitor only.
- It cannot control windows that run as administrator.
- If the clipboard holds something that cannot be put back exactly, text is typed key by key instead. Windows 11 Notepad can lose letters that way, and OpenWind tells the model to check.
- Gmail and Calendar work through the screen, not through their APIs.

## Tests

```powershell
python tests/test_rules.py   # rules, no screen needed
python tests/live.py         # real Claude Code and real mouse, scripted model; hands off for a minute
python tests/apps.py         # opens Calculator; --notepad also types into a temporary file
python tests/panel.py        # the panel window and what it costs while idle
python tests/voice.py        # speech, with a Windows voice as the speaker
python tests/talk.py         # last word to action and answer, hands-free; --claude asks the real Claude
```

How it fits together: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Thanks

Two ideas here, running commands as the model streams them and answering plain requests without a model, were learned from [Freefall](https://github.com/walidboulanouar/freefall) (MIT), which works best on the Mac. OpenWind shares no code with it.

## License

[GNU AGPL v3](LICENSE) with [additional terms](NOTICE.md). In short:

- You may use, study, change and share OpenWind, also commercially.
- If you share a version, or let others use it over a network, you share its source code under the same license.
- Every version keeps **"Made by Hasan Aufar"** in the code and visible in the app.
- A changed version says that it is changed.

Versions before 0.4.0 were released under MIT. The bundled fonts are under the SIL Open Font License.

---

**Made by Hasan Aufar.** The official OpenWind lives at [github.com/hsnafrr/openwind](https://github.com/hsnafrr/openwind).
