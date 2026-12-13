#!/usr/bin/env python3
"""Tests discord_reports.py against a small stand-in for Discord's API."""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discord_reports as dr

TAGS = {"1": "Playable", "2": "Ingame +", "3": "Ingame −", "4": "Homebrew", "5": "Nothing"}


def post(number, name, tags, text, replies=(), **more):
    return {"id": str(number * 1000), "name": name, "tags": tags, "text": text, "replies": replies, **more}


POSTS = [
    post(1, "How to post", [], "Rules PCSA99999", flags=dr.PINNED),
    post(2, "FIFA 15 (PCSE00481, PCSE00482)", ["1"], "**Update** runs at 60 fps **Handheld:** Didn't check fps, menu loads fine"),
    post(3, "Gravity Rush", ["1"], "Handheld: 30 FPS (Status Monitor: 25-30) max OC sys-clk Docked: not tried yet"),
    post(4, "Hatsune Miku Project Diva F2nd(PCSE00434)", ["1"], "**Rating:** Playable **Handheld:** 30 fps (Status Monitor: 28-30) **Docked:** did not try"),
    post(5, "TxK (PCSE00397)", ["1"], "**Handheld:** not tried **Docked:** 60 at stock clocks."),
    post(6, "Yakuza 0! Companion App (PCSG00503)", ["1", "2"], "**Handheld**: runs well"),
    post(7, "Geometry Wars³: Dimensions (PSCE00655)", ["1"], "Docked: 60 fps (Status Monitor: 55-60)"),
    post(8, "Unknown Game", ["1"], "runs fine"),
    post(9, "No Tag (PCSE00999)", [], "runs fine"),
    post(10, "Halo CE (HCEV00001) Homebrew", ["1", "4"], "Docked: Gameplay around 30 fps"),
    post(11, "Asked Later", ["3"], "what ID?", ["it's pcsb00777"]),
    post(12, "Street Fighter x Tekken", ["1"], "Handheld: 30 FPS menu 60 FPS in-game (Status Monitor: 55-60) Docked: not tried"),
    post(13, "Split (PCSE00555)", ["1"], "ok"),
    post(14, "Split again PCSE00555", ["5"], "does not start"),
    post(15, "@someone `x` [a](http://b) | c", ["1"], "hi"),
    post(16, "Two In Text", ["1"], "PCSE00001 or PCSE00002"),
    post(17, "Samurai warriors 4-II USA", ["1"], "Handheld 30 fps, not overclocked"),
]


class FakeDiscord(BaseHTTPRequestHandler):
    empty = False
    limited = 0

    def log_message(self, *args):
        pass

    def answer(self, status, data, **headers):
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        url = urlsplit(self.path)
        query = {key: value[0] for key, value in parse_qs(url.query).items()}
        if self.headers["Authorization"] != "Bot good":
            return self.answer(401, {})
        threads = [{"id": p["id"], "name": p["name"], "parent_id": "77", "owner_id": "9", "applied_tags": p["tags"],
                    "flags": p.get("flags", 0), "thread_metadata": {"archive_timestamp": f"2026-12-{int(p['id']) // 1000:02}T00:00:00+00:00"}}
                   for p in POSTS]
        if url.path == "/channels/77":
            return self.answer(200, {"type": 15, "guild_id": "5", "available_tags": [{"id": k, "name": v} for k, v in TAGS.items()]})
        if url.path == "/channels/78":
            return self.answer(200, {"type": 0, "guild_id": "5"})
        if url.path == "/guilds/5/threads/active":
            return self.answer(200, {"threads": threads[:6] + [{"id": "1", "name": "other", "parent_id": "78"}]})
        if url.path == "/channels/77/threads/archived/public":
            if not FakeDiscord.limited:
                FakeDiscord.limited += 1
                return self.answer(429, {}, Retry_After="0.25")
            left = [t for t in reversed(threads[6:]) if t["thread_metadata"]["archive_timestamp"] < query.get("before", "9")]
            return self.answer(200, {"threads": left[:4], "has_more": len(left) > 4})
        for p in POSTS:
            if url.path == f"/channels/{p['id']}/messages":
                assert query["after"] == str(int(p["id"]) - 1)
                content = "" if FakeDiscord.empty else p["text"]
                messages = [{"id": p["id"], "author": {"id": "9"}, "content": content}]
                messages += [{"id": str(int(p["id"]) + i + 1), "author": {"id": "9"}, "content": r} for i, r in enumerate(p["replies"])]
                messages.append({"id": str(int(p["id"]) + 50), "author": {"id": "10"}, "content": "" if FakeDiscord.empty else "mine is PCSB00001"})
                return self.answer(200, messages[::-1])
        return self.answer(404, {})


class Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeDiscord)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        dr.API = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        FakeDiscord.empty, FakeDiscord.limited = False, 0
        self.slept = []
        self.games = {
            "PCSA00011": {"title": "Gravity Rush (US)", "state": "Playable"},
            "PCSF00024": {"title": "Gravity Rush (Europe)", "state": "Ingame +", "note": "by hand"},
            "PCSE00005": {"title": "Street Fighter X Tekken (US)", "state": "Menu"},
            "PCSE00737": {"title": "Samurai Warriors 4-II (US)", "state": "Playable"},
            "PCSB00554": {"title": "Hatsune Miku: Project DIVA F 2nd (Europe)", "state": "Playable"},
            "PCSE00434": {"title": "Hatsune Miku: Project DIVA F 2nd (US)", "state": "Playable"},
        }

    def posts(self, token="good", forum="77"):
        return dr.read_posts(dr.Discord(token, self.slept.append), forum)

    def test_reads_every_post_once(self):
        posts = self.posts()
        self.assertEqual([p["name"] for p in posts], [p["name"] for p in POSTS[1:]])
        self.assertEqual(posts[9]["replies"], ["it's pcsb00777"])
        self.assertEqual(self.slept, [0.25])

    def test_reports(self):
        reports, unclear = dr.read_reports(self.posts(), self.games)
        said = {key: (value["state"], value["note"]) for key, value in reports.items()}
        self.assertEqual(said, {
            "PCSE00481": ("Playable", ""), "PCSE00482": ("Playable", ""),
            "PCSA00011": ("Playable", "25-30 fps handheld, overclocked"), "PCSF00024": ("Playable", "25-30 fps handheld, overclocked"),
            "PCSE00434": ("Playable", "30 fps handheld"), "PCSB00554": ("Playable", "30 fps handheld"),
            "PCSE00397": ("Playable", "60 fps docked"), "HCEV00001": ("Playable", "30 fps docked"),
            "PCSB00777": ("Ingame -", ""), "PCSE00005": ("Playable", "60 fps handheld"), "PCSE00737": ("Playable", "30 fps handheld"),
        })
        why = [(p["name"][:12], reason) for p, reason in unclear]
        self.assertEqual(why, [
            ("Yakuza 0! Co", "more than one rating"), ("Geometry War", "mistyped title ID: PSCE00655"), ("Unknown Game", "no title ID"),
            ("No Tag (PCSE", "no rating tag"), ("@someone `x`", "no title ID"), ("Two In Text", "several title IDs: PCSE00001, PCSE00002"),
            ("Split (PCSE0", "says Playable, another post of this game doesn't"), ("Split again ", "says Nothing, another post of this game doesn't"),
        ])
        self.assertEqual(reports["PCSE00481"]["name"], "FIFA 15")
        self.assertEqual(reports["HCEV00001"]["name"], "Halo CE Homebrew")

    def test_merge_keeps_corrections(self):
        reports, unclear = dr.read_reports(self.posts(), self.games)
        seen = {}
        changes = dr.merge(self.games, seen, reports)
        self.assertEqual(self.games["PCSF00024"], {"title": "Gravity Rush (Europe)", "state": "Playable", "note": "by hand"})
        self.assertEqual(self.games["PCSE00397"], {"title": "TxK", "state": "Playable", "note": "60 fps docked"})
        self.assertEqual(dr.merge(self.games, seen, reports), [])
        self.games["PCSE00397"]["state"] = "Ingame +"  # corrected by hand
        self.assertEqual(dr.merge(self.games, seen, reports), [])
        reports["PCSE00397"] = {"state": "Playable", "note": "30 fps docked", "name": "TxK"}  # the post was edited
        self.assertEqual([c[0] for c in dr.merge(self.games, seen, reports)], ["PCSE00397"])
        self.assertEqual(self.games["PCSE00397"]["note"], "30 fps docked")
        text = dr.summary(changes, unclear)
        self.assertIn("| PCSF00024 | `Gravity Rush (Europe)` | Ingame + (by hand) | Playable (by hand) |", text)
        self.assertIn("- [`@someone x (a)(http://b) | c`](https://discord.com/channels/5/15000): no title ID", text)

    def test_never_lowers_a_rating(self):
        for listed in dr.STATES:
            for said in dr.STATES:
                games = {"PCSE00001": {"title": "Game (US)", "state": listed}}
                dr.merge(games, {}, {"PCSE00001": {"state": said, "note": "20 fps handheld", "name": "Game"}})
                best = max(listed, said, key=dr.STATES.index)
                self.assertEqual(games["PCSE00001"]["state"], best)
                # The speed in a post that is out of date is too.
                self.assertEqual("note" in games["PCSE00001"], best == said)

    def test_problems(self):
        for arguments, words in (({"token": "bad"}, "refused the token"), ({"forum": "78"}, "not a forum"), ({"forum": "79"}, "answered 404")):
            with self.assertRaisesRegex(dr.Problem, words):
                self.posts(**arguments)
        FakeDiscord.empty = True
        with mock.patch.object(dr, "title_ids"), self.assertRaisesRegex(dr.Problem, "Message Content Intent"):
            for p in POSTS:
                p["was"], p["replies"] = p["replies"], ()
            try:
                self.posts()
            finally:
                for p in POSTS:
                    p["replies"] = p.pop("was")

    def test_main_and_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            dr.save(root / "compatibility.json", self.games)
            before = (root / "compatibility.json").read_bytes()
            with mock.patch.object(dr, "ROOT", root), mock.patch.dict(os.environ, DISCORD_TOKEN="good", DISCORD_FORUM_ID="77"), \
                    mock.patch("builtins.print"):
                with mock.patch.object(sys, "argv", ["x", "--dry-run"]):
                    dr.main()
                self.assertEqual((root / "compatibility.json").read_bytes(), before)
                with mock.patch.object(sys, "argv", ["x", "--summary", str(root / "s.md")]):
                    dr.main()
                    after = (root / "compatibility.json").read_bytes()
                    self.assertNotEqual(after, before)
                    dr.main()
                self.assertEqual((root / "compatibility.json").read_bytes(), after)
                self.assertTrue((root / "s.md").read_text().startswith("Nothing new"))

    def test_the_list_itself(self):
        path = Path(__file__).resolve().parent.parent / "compatibility.json"
        games = dr.load(path)
        for title_id, game in games.items():
            self.assertRegex(title_id, r"^[A-Z]{4}\d{5}$")
            self.assertIn(dr.state_of(game["state"]), dr.STATES)
            self.assertLessEqual(len(game.get("note", "")), 40, title_id)
        with tempfile.TemporaryDirectory() as folder:
            dr.save(Path(folder) / "a.json", games)
            self.assertEqual((Path(folder) / "a.json").read_bytes(), path.read_bytes())


if __name__ == "__main__":
    unittest.main()
