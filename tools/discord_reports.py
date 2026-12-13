#!/usr/bin/env python3
"""Brings the reports of the Discord's #vista-compatibility forum into
compatibility.json.

    DISCORD_TOKEN=... DISCORD_FORUM_ID=... tools/discord_reports.py [--dry-run] [--summary FILE]

It only reads Discord, as a bot (README.md, "Reports from Discord"). In each
post it looks for:
  the rating    the post's tag (Playable, Ingame +, ...)
  the title ID  in its title, its first message, or its author's replies. A
                post without one goes by its name, if the list has that game
  the speed     "Handheld: 30 fps (Status Monitor: 28-30) Docked: 60 fps"

A rating goes to every region of the game in the list. It is only ever raised:
a post that rates a game lower than the list changes nothing. Posts that can't
be used, and those that disagree, are named in the summary and change nothing.

discord.json keeps what the posts said about each game at the last pull
request. After that only a post that says something new changes the list, so
corrections made by hand stay.
"""
import argparse
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://discord.com/api/v10"
STATES = ["Nothing", "Bootable", "Intro", "Menu", "Ingame -", "Ingame +", "Playable"]
FORUM = 15  # channel type
PINNED = 1 << 1  # channel flag

TITLE_ID = re.compile(r"(?<![A-Za-z0-9])(?:([A-Z]{4})|([Pp][Cc][Ss][A-Za-z]))[- ]?(\d{5})(?![0-9])")
REGION = re.compile(r"\s*\((?:US|USA|Europe|EU|Japan|JP|Asia|port|homebrew|PC port)\)\s*$|\s+(?:USA|EUR)\s*$", re.I)
PLACE = re.compile(r"\b(handheld|docked)\b", re.I)
FPS = re.compile(r"(?<![\d.])(\d{2,3})(?:\s*[-–/~]\s*(\d{2,3}))?\s*fps\b", re.I)
FIRST = re.compile(r"\W*(\d{2,3})(?:\s*[-–/~]\s*(\d{2,3}))?(?![\w.%])")  # "Docked: 60 at stock clocks"
MONITOR = re.compile(r"status monitor\D{0,4}(\d{2,3})\s*[-–/~]\s*(\d{2,3})", re.I)
OVERCLOCK = re.compile(r"\bmax(?:imum)?\s+oc\b|(?<!not )(?<!non )(?<!non-)\boverclocked\b", re.I)


class Problem(Exception):
    pass


class Discord:
    def __init__(self, token, sleep=time.sleep):
        self.token = token
        self.sleep = sleep

    def get(self, path, **query):
        url = API + path + ("?" + urllib.parse.urlencode(query) if query else "")
        request = urllib.request.Request(url, headers={
            "Authorization": "Bot " + self.token,
            "User-Agent": "DiscordBot (https://discord.com, 1.0)",
        })
        for attempt in range(6):
            try:
                with urllib.request.urlopen(request, timeout=30) as answer:
                    data = json.load(answer)
                    if answer.headers.get("X-RateLimit-Remaining") == "0":
                        self.sleep(float(answer.headers.get("X-RateLimit-Reset-After") or 1))
                    return data
            except urllib.error.HTTPError as error:
                error.close()
                if error.code == 429:
                    self.sleep(float(error.headers.get("Retry-After") or 5))
                elif error.code >= 500:
                    self.sleep(2 ** attempt)
                elif error.code == 401:
                    raise Problem("Discord refused the token: check the DISCORD_TOKEN secret.") from None
                elif error.code in (403, 404):
                    raise Problem(f"Discord answered {error.code} for {path}: check DISCORD_FORUM_ID, and that the "
                                  "bot is in the server with View Channels and Read Message History.") from None
                else:
                    raise Problem(f"Discord answered {error.code} for {path}.") from None
            except (urllib.error.URLError, TimeoutError):
                self.sleep(2 ** attempt)
        raise Problem(f"Discord did not answer for {path}.")


def read_posts(discord, forum_id):
    """The forum's posts, oldest first, with their tags' names and messages."""
    forum = discord.get(f"/channels/{forum_id}")
    if forum.get("type") != FORUM:
        raise Problem("DISCORD_FORUM_ID is not a forum channel.")
    tags = {tag["id"]: tag["name"] for tag in forum.get("available_tags", [])}
    threads = {}
    for thread in discord.get(f"/guilds/{forum['guild_id']}/threads/active")["threads"]:
        if thread.get("parent_id") == forum_id:
            threads[thread["id"]] = thread
    before = {}
    while True:
        page = discord.get(f"/channels/{forum_id}/threads/archived/public", limit=100, **before)
        for thread in page["threads"]:
            threads.setdefault(thread["id"], thread)
        if not page.get("has_more") or not page["threads"]:
            break
        before = {"before": page["threads"][-1]["thread_metadata"]["archive_timestamp"]}

    posts = []
    for thread in sorted(threads.values(), key=lambda t: int(t["id"])):
        if thread.get("flags", 0) & PINNED:  # the rules
            continue
        # A post's first message has the post's own ID.
        messages = discord.get(f"/channels/{thread['id']}/messages", after=int(thread["id"]) - 1, limit=100)
        author = thread.get("owner_id")
        first, replies = "", []
        for message in sorted(messages, key=lambda m: int(m["id"])):
            if message["id"] == thread["id"]:
                first = message.get("content", "")
            elif message.get("author", {}).get("id") == author:
                replies.append(message.get("content", ""))
        posts.append({
            "name": thread["name"],
            "url": f"https://discord.com/channels/{forum['guild_id']}/{thread['id']}",
            "tags": [tags.get(tag, "") for tag in thread.get("applied_tags", [])],
            "text": first,
            "replies": replies,
        })
    if posts and not any(post["text"] or any(post["replies"]) for post in posts):
        raise Problem("Every message came back empty: turn on Message Content Intent for the bot.")
    return posts


def title_ids(text):
    return list(dict.fromkeys((a or b).upper() + n for a, b, n in TITLE_ID.findall(text)))


def state_of(tag):
    key = re.sub(r"[^a-z+-]", "", tag.lower().replace("−", "-").replace("–", "-"))
    return next((state for state in STATES if state.lower().replace(" ", "") == key), None)


def name_key(name):
    """A game's name without its title ID, region, case, accents and punctuation."""
    name = TITLE_ID.sub(" ", name)
    name = re.sub(r"\(\s*[,/]*\s*\)|\[\s*[,/]*\s*\]", " ", name)
    name = REGION.sub("", name.strip())
    name = unicodedata.normalize("NFKD", name).replace("&", " and ")
    return "".join(c for c in name.lower() if c.isalnum())


def game_name(name):
    name = re.sub(r"[(\[][\s,/]*[)\]]", " ", TITLE_ID.sub("", name))
    return re.sub(r"\s+", " ", name).strip(" -–|:,/")[:80]


def speed(text):
    """"30 fps handheld, 60 fps docked", from what a post says of each."""
    text = re.sub(r"[*_`]", "", text)
    marks = list(PLACE.finditer(text))
    found = {}
    for i, mark in enumerate(marks):
        part = text[mark.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        place = mark[1].lower()
        # Status Monitor's numbers are what it really runs at.
        fps = MONITOR.search(part) or FIRST.match(part) or FPS.search(part[:80])
        if not fps or place in found:
            continue
        low, high = sorted((int(fps[1]), int(fps[2] or fps[1])))
        if high > 120:
            continue
        # 28-30 is 30.
        value = f"{high} fps" if low >= high * 0.9 else f"{low}-{high} fps"
        found[place] = value + " " + place
    note = ", ".join(found[place] for place in ("handheld", "docked") if place in found)
    if found and OVERCLOCK.search(text):
        note += ", overclocked"
    return note


def read_reports(posts, games):
    """What the posts say: {title ID: {state, note, name}}, and the posts that can't be used."""
    by_name = {}
    for title_id, game in games.items():
        by_name.setdefault(name_key(game.get("title", "")), []).append(title_id)
    by_name.pop("", None)

    said, unclear = {}, []
    for post in posts:
        states = {state for state in map(state_of, post["tags"]) if state}
        if len(states) != 1:
            unclear.append((post, "more than one rating" if states else "no rating tag"))
            continue
        ids = title_ids(post["name"])
        if not ids:
            ids = title_ids(post["text"]) or title_ids("\n".join(post["replies"]))
            if len(ids) > 1:
                unclear.append((post, "several title IDs: " + ", ".join(ids[:6])))
                continue
        if any(re.match("PSC[A-Z]", title_id) for title_id in ids):
            unclear.append((post, "mistyped title ID: " + ", ".join(ids)))
            continue
        regions = by_name.get(name_key(post["name"]), [])
        for title_id in ids:
            if title_id in games:
                regions = regions + by_name.get(name_key(games[title_id].get("title", "")), [])
        ids = list(dict.fromkeys(ids + regions))
        if not ids:
            unclear.append((post, "no title ID"))
            continue
        report = {"state": states.pop(), "note": speed(post["text"]), "name": game_name(post["name"]), "post": post}
        for title_id in ids:
            said.setdefault(title_id, []).append(report)

    reports, told = {}, set()
    for title_id, entries in said.items():
        if len({entry["state"] for entry in entries}) > 1:
            for entry in entries:
                if entry["post"]["url"] not in told:
                    told.add(entry["post"]["url"])
                    unclear.append((entry["post"], f"says {entry['state']}, another post of this game doesn't"))
            continue
        notes = [entry["note"] for entry in entries if entry["note"]]
        reports[title_id] = {"state": entries[-1]["state"], "note": notes[-1] if notes else "", "name": entries[-1]["name"]}
    return reports, unclear


def merge(games, seen, reports):
    """Puts what is new in the reports into games and seen. Returns the changes."""
    changes = []
    for title_id, report in sorted(reports.items()):
        last = seen.get(title_id)
        now = {key: report[key] for key in ("state", "note") if report[key]}
        if last == now:
            continue
        seen[title_id] = now
        old = games.get(title_id)
        # Only a person lowers a rating: older posts don't know of later fixes.
        if old and STATES.index(report["state"]) < STATES.index(state_of(old["state"])):
            continue
        new = dict(old or {"title": report["name"]})
        if state_of(new.get("state", "")) != report["state"]:
            new["state"] = report["state"]
        if report["note"] and (not new.get("note") or (last and last.get("note") != report["note"])):
            new["note"] = report["note"]
        if new != old:
            games[title_id] = new
            changes.append((title_id, old, new))
    return changes


def load(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save(path, entries):
    lines = [f"  {json.dumps(key)}: {json.dumps(entries[key], ensure_ascii=False)}" for key in sorted(entries)]
    path.write_text("{\n" + ",\n".join(lines) + "\n}\n" if lines else "{}\n", encoding="utf-8")


def code(text):
    """Discord text for GitHub: as code, so it can't mention or link anything."""
    return "`" + (re.sub(r"[`\s]+", " ", text).strip()[:100].strip() or "?") + "`"


def summary(changes, unclear):
    def rating(game):
        return game.get("state", "") + (f" ({game['note']})" if game.get("note") else "")

    lines = []
    if changes:
        lines += ["| Title ID | Game | Was | Now |", "| --- | --- | --- | --- |"]
        for title_id, old, new in changes[:300]:
            lines.append(f"| {title_id} | {code(new['title']).replace('|', '/')} | {rating(old) if old else 'not listed'} | {rating(new)} |")
    else:
        lines.append("Nothing new in the forum.")
    if unclear:
        lines += ["", f"**Posts that were not used ({len(unclear)})**", ""]
        lines += [f"- [{code(post['name']).replace('[', '(').replace(']', ')')}]({post['url']}): {why}" for post, why in unclear[:150]]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Brings the Discord forum's reports into compatibility.json.")
    parser.add_argument("--dry-run", action="store_true", help="only print what would change")
    parser.add_argument("--summary", type=Path, help="write the summary here too")
    args = parser.parse_args()
    token, forum_id = os.environ.get("DISCORD_TOKEN", "").strip(), os.environ.get("DISCORD_FORUM_ID", "").strip()
    if not token or not forum_id.isdecimal():
        raise Problem("Set DISCORD_TOKEN, and DISCORD_FORUM_ID to the forum's channel ID.")

    games, seen = load(ROOT / "compatibility.json"), load(ROOT / "discord.json")
    reports, unclear = read_reports(read_posts(Discord(token), forum_id), games)
    changes = merge(games, seen, reports)
    text = summary(changes, unclear)
    print(text, end="")
    if args.summary:
        args.summary.write_text(text, encoding="utf-8")
    if changes and not args.dry_run:
        save(ROOT / "compatibility.json", games)
        save(ROOT / "discord.json", seen)


if __name__ == "__main__":
    try:
        main()
    except Problem as problem:
        sys.exit(str(problem))
