# Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
# SPDX-License-Identifier: AGPL-3.0-only
# Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"""Requests that need no model at all: "open Calculator", "scroll down", "tab baru".

match() returns command lines, or None when the request deserves a real think. It is strict on
purpose: a wrong guess here would act before anyone could reconsider.
"""
import json
import re
from urllib.parse import quote_plus

POLITE = re.compile(r"^(?:(?:hey |hai |ok |oke )?openwind[, ]+|please |tolong |coba |bisa(?:kah)? (?:kamu )?|can you |could you )+", re.I)
TAIL = re.compile(r"(?:[, ]+(?:please|ya|dong|sekarang|now))*[.!? ]*$", re.I)
MORE = re.compile(r"\b(and|then|dan|lalu|terus|kemudian|setelah|after|with|dengan|yang|for me to)\b|[,;\n]", re.I)
SITES = {"youtube": "youtube.com", "gmail": "mail.google.com", "google": "google.com", "instagram": "instagram.com", "whatsapp web": "web.whatsapp.com",
         "github": "github.com", "tiktok": "tiktok.com", "facebook": "facebook.com", "google drive": "drive.google.com", "chatgpt": "chatgpt.com", "claude": "claude.ai"}
SEARCH = {"google": "https://www.google.com/search?q=", "youtube": "https://www.youtube.com/results?search_query="}
WAY = {"down": "down", "up": "up", "bawah": "down", "atas": "up", "ke bawah": "down", "ke atas": "up"}
KEYS = [(re.compile(rf"^(?:{rx})$"), f">> press {keys}") for rx, keys in (
    (r"(?:open )?(?:a )?new tab|(?:buka )?tab baru", "ctrl+t"),
    (r"next tab|tab (?:berikutnya|selanjutnya)", "ctrl+tab"),
    (r"(?:previous|prev) tab|tab sebelumnya", "ctrl+shift+tab"),
    (r"go back|back|kembali", "alt+left"),
    (r"go forward|forward|maju", "alt+right"),
    (r"refresh|reload|muat ulang|segarkan", "f5"),
    (r"copy(?: that| this| it)?|salin(?: ini)?", "ctrl+c"),
    (r"paste(?: that| this| it)?|tempel(?:kan)?", "ctrl+v"),
    (r"undo(?: that)?|batalkan yang tadi", "ctrl+z"),
    (r"redo(?: that)?", "ctrl+y"),
    (r"select all|pilih semua", "ctrl+a"),
    (r"save(?: this| it| the file)?|simpan(?: ini| file(?: ini)?)?", "ctrl+s"),
    (r"zoom in|perbesar", "ctrl+="),
    (r"zoom out|perkecil", "ctrl+-"),
    (r"(?:go to )?(?:the )?top|ke paling atas", "ctrl+home"),
    (r"(?:go to )?(?:the )?bottom|ke paling bawah", "ctrl+end"),
    (r"show (?:the |my )?desktop|(?:tampilkan |lihat )desktop", "win+d"),
)] + [(re.compile(rf"^(?:{rx})$"), f">> media {key}") for rx, key in (
    (r"volume up|louder|turn it up|(?:besarkan|naikkan|kencangkan) (?:volume|suara)(?:nya)?", "volumeup"),
    (r"volume down|quieter|turn it down|(?:kecilkan|turunkan|pelankan) (?:volume|suara)(?:nya)?", "volumedown"),
    (r"mute|unmute|bisukan|matikan suara", "mute"),
    (r"play|pause|resume|jeda|putar|pause (?:the )?(?:music|video)|jeda (?:musik|video|lagu)", "playpause"),
    (r"next (?:song|track)|lagu (?:berikutnya|selanjutnya)", "nexttrack"),
    (r"previous (?:song|track)|lagu sebelumnya", "prevtrack"),
)]


def match(text, hands):
    said = TAIL.sub("", POLITE.sub("", text.strip()))
    low = " ".join(said.lower().split())
    if not low or len(low) > 160:
        return None
    for rx, line in KEYS:
        if rx.match(low):
            return [line]
    m = re.match(r"^(?:scroll|gulir)(?: (down|up|(?:ke )?bawah|(?:ke )?atas))?(?: (a bit|a little|sedikit|a lot|jauh|banyak|\d{1,2}))?$", low)
    if m:
        n = {None: 5, "a bit": 2, "a little": 2, "sedikit": 2, "a lot": 15, "jauh": 15, "banyak": 15}.get(m.group(2)) or int(m.group(2))
        return [f">> scroll {WAY[m.group(1) or 'down']} {n}"]
    if re.match(r"^(?:again|lagi|more|scroll (?:more|lagi))$", low) and hands.scrolled:
        return [">> scroll {} {}".format(*hands.scrolled)]
    m = re.match(r"^(?:press|tekan) ([\w+= -]{1,30})$", low)
    if m:
        keys = re.sub(r"\s*(?:\+|\s|plus)\s*", "+", m.group(1).strip())
        if re.fullmatch(r"(?:(?:ctrl|control|shift|alt)\+)*(?:f\d{1,2}|[a-z0-9]|enter|tab|esc|escape|space|backspace|home|end|pageup|pagedown|left|right|up|down)", keys):
            return [f">> press {keys}"]
    m = re.match(r'^(?:type|ketik)(?:kan)? ["\u201c](.+)["\u201d]$', said, re.I | re.S)
    if m:
        return [f">> type {json.dumps(m.group(1), ensure_ascii=False)}"]
    m = (re.match(r"^(?:search|cari)(?:kan)?(?: for)? (.+) (?:on|in|di) (google|youtube)$", said, re.I)
         or re.match(r"^(?:search|cari di|search on) (google|youtube)(?: for)? (.+)$", said, re.I))
    if m:
        what, site = m.groups() if m.group(2).lower() in SEARCH else m.groups()[::-1]
        if not MORE.search(what) or len(what.split()) < 9:
            return [f'>> url "{SEARCH[site.lower()]}{quote_plus(what)}"']
    m = re.match(r"^(?:open|launch|start|buka|bukakan|jalankan|go to|pergi ke)(?: up)?(?: the| my)? (.+?)(?: app| aplikasi)?$", said, re.I)
    if m and not MORE.search(m.group(1)):
        name = re.sub(r"^(?:aplikasi|app|situs|website|web) ", "", m.group(1).strip(), flags=re.I)
        if re.fullmatch(r"(?:https?://)?(?:[a-z0-9-]+\.)+(?:com|org|net|id|io|ai|dev|app|co|run|me|tv|gov|edu)(?:/\S*)?", name, re.I):
            return [f'>> url "{name}"']
        hit = hands.app_named(name, strict=True)
        if hit:
            return [f">> open {json.dumps(hit, ensure_ascii=False)}"]
        if name.lower() in SITES:
            return [f'>> url "https://{SITES[name.lower()]}"']
    return None
