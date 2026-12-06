#!/usr/bin/env python3
"""ينشر محتوى اليوم على قناة تليغرام: morning=مفردات، noon=قواعد، evening=قصة (+اختبار)."""
import argparse
import asyncio
import datetime as dt
import html
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests

ROOT = Path(__file__).parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")
DRY = False
esc = html.escape


def api(method, data, files=None):
    if DRY:
        print(f"[dry-run] {method}: {json.dumps(data, ensure_ascii=False)[:700]}\n")
        return
    r = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/{method}",
        data=data, files=files, timeout=60,
    )
    if not r.ok:
        raise RuntimeError(f"{method} failed: {r.status_code} {r.text}")
    time.sleep(1.5)


def send_text(text):
    api("sendMessage", {
        "chat_id": CHAT, "text": text[:4096], "parse_mode": "HTML",
        "disable_web_page_preview": True,
    })


def make_voice(text):
    """نص ألماني -> ملف ogg/opus. عند أي فشل نتخطى الصوت ولا نوقف النشر."""
    if DRY:
        print(f"[dry-run] TTS: {text[:120]}...\n")
        return None
    try:
        import edge_tts
        d = Path(tempfile.mkdtemp())
        mp3, ogg = d / "a.mp3", d / "a.ogg"
        asyncio.run(edge_tts.Communicate(text, CFG["voice"], rate=CFG["rate"]).save(str(mp3)))
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3),
             "-c:a", "libopus", "-b:a", "32k", str(ogg)],
            check=True,
        )
        return ogg
    except Exception as e:  # noqa: BLE001
        print("TTS skipped:", e)
        return None


def send_voice(text, caption):
    ogg = make_voice(text)
    if not ogg:
        return
    try:
        with open(ogg, "rb") as f:
            api("sendVoice", {"chat_id": CHAT, "caption": caption}, files={"voice": f})
    except Exception as e:  # noqa: BLE001
        print("Voice send skipped:", e)


def post_words(d):
    lines = [f"🌅 <b>كلمات اليوم</b> — اليوم {d['day']}: {esc(d['title'])}",
             f"#A1 #مفردات #يوم{d['day']}", ""]
    audio = []
    for w in d["words"]:
        lines.append(f"🔹 <b>{esc(w['de'])}</b> — {esc(w['ar'])}")
        lines.append(f"    <i>{esc(w['ex'])}</i>")
        lines.append(f"    {esc(w['ex_ar'])}\n")
        audio.append(f"{w['de']}. {w['ex']}")
    send_text("\n".join(lines))
    send_voice("\n\n".join(audio), "🔊 النطق")


def post_grammar(d):
    g = d["grammar"]
    lines = [f"☀️ <b>قاعدة اليوم</b> — {esc(g['title'])}",
             f"#A1 #قواعد #يوم{d['day']}", "", esc(g["body_ar"]), ""]
    audio = []
    for de, ar in g["examples"]:
        lines.append(f"▫️ <b>{esc(de)}</b>\n    {esc(ar)}")
        audio.append(de)
    send_text("\n".join(lines))
    send_voice("\n\n".join(audio), "🔊 الأمثلة")


def post_story(d):
    s = d["story"]
    lines = [f"🌙 <b>قصة اليوم</b> — {esc(s['title'])}",
             f"#A1 #قصة #يوم{d['day']}", "",
             esc(s["de"]), "",
             f"<tg-spoiler>{esc(s['ar'])}</tg-spoiler>", "",
             "❓ <b>أسئلة فهم</b> (اضغط على الجواب بعد التفكير)"]
    for i, qa in enumerate(s["questions"], 1):
        lines.append(f"{i}. {esc(qa['q'])}\n<tg-spoiler>{esc(qa['a'])}</tg-spoiler>")
    send_text("\n".join(lines))
    send_voice(s["de"], "🔊 استمع إلى القصة")
    for q in d.get("quiz", []):
        api("sendPoll", {
            "chat_id": CHAT, "question": q["q"][:300], "type": "quiz",
            "options": json.dumps(q["options"], ensure_ascii=False),
            "correct_option_id": q["correct"],
            "explanation": q["explain"][:200], "is_anonymous": "true",
        })


SLOTS = {"morning": post_words, "noon": post_grammar, "evening": post_story}


def main():
    global DRY
    p = argparse.ArgumentParser()
    p.add_argument("--slot", required=True, choices=SLOTS)
    p.add_argument("--day", type=int, help="رقم اليوم يدوياً (للتجربة)")
    p.add_argument("--dry-run", action="store_true", help="طباعة فقط بدون إرسال")
    a = p.parse_args()
    DRY = a.dry_run
    if not DRY and (not TOKEN or not CHAT):
        sys.exit("Missing TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID")

    n = a.day
    if n is None:
        start = dt.date.fromisoformat(CFG["start_date"])
        n = (dt.datetime.now(dt.timezone.utc).date() - start).days + 1
    if n < 1:
        print("Not started yet.")
        return
    days = {}
    for f in sorted((ROOT / "content").glob("*.json")):
        for d in json.loads(f.read_text(encoding="utf-8")):
            days[d["day"]] = d
    if n not in days:
        print(f"No content for day {n} (finished or not written yet).")
        return
    SLOTS[a.slot](days[n])


if __name__ == "__main__":
    main()
