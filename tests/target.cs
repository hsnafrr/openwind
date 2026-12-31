// Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
// A harmless window for the live test. It writes what happened to it into a file.
using System; using System.Drawing; using System.IO; using System.Windows.Forms; using System.Runtime.InteropServices;
class Target : Form {
  [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
  static string log;
  static void Say(string t) { File.AppendAllText(log, t + "\n", new System.Text.UTF8Encoding(false, false)); }
  Target() {
    Text = "OpenWind test target"; Size = new Size(700, 420); StartPosition = FormStartPosition.Manual; Location = new Point(900, 200); TopMost = true;
    Font = new Font("Segoe UI", 14);
    var box = new TextBox { AccessibleName = "Notes", Left = 30, Top = 30, Width = 600 }; box.TextChanged += delegate { Say("text=" + box.Text); };
    var pw = new TextBox { AccessibleName = "Password", Left = 30, Top = 100, Width = 600, UseSystemPasswordChar = true }; pw.TextChanged += delegate { Say("password typed"); };
    Controls.Add(box); Controls.Add(pw);
    int x = 30;
    foreach (var n in new[] { "Bold", "Send", "Bait" }) {
      var b = new Button { Text = n, Left = x, Top = 190, Width = 170, Height = 60 }; b.Click += delegate { Say("clicked=" + b.Text); }; Controls.Add(b); x += 200;
    }
    Shown += delegate { Activate(); Say("ready"); };
  }
  [STAThread] static void Main(string[] a) { SetProcessDPIAware(); log = a[0]; Application.Run(new Target()); }
}
