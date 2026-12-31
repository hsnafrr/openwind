# Security

SkyDive can move your mouse, type, and (with your permission) run commands. Treat it like a person sitting at your desk.

## Boundaries

- The server listens on 127.0.0.1 only and checks the Host header, the Origin header and a session cookie.
- The model connects with a separate key. That key cannot answer permission questions.
- SkyDive refuses to click or type into its own panel.
- Screenshots are not saved by SkyDive. Claude Code keeps its own session history under `~/.claude`, which can include them.
- `~/.skydive` holds settings, memories, the task list and an action log. Text that looks like a secret is masked in the log.

## Known limits

- Risk detection depends on button names in English and Indonesian. Other languages rely on the model marking the step as risky.
- A program already running as you can read your files and imitate your input. SkyDive cannot protect against that.
- An allowed command can do whatever that command does. Read it before you click Allow.

## Reporting

Please report problems privately through GitHub's **Report a vulnerability** button on the Security tab.
