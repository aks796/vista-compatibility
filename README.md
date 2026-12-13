# Vista compatibility

How PlayStation Vita games run on [Vista](https://github.com/aks796/Vista),
tested on the Switch. A game's other regions are listed with the same rating,
without being tested one by one.

Vista reads [`compatibility.json`](compatibility.json) from here each time it
starts and shows each game's rating, with its note, in the Library and on the
home screen. A rating here replaces Vita3K's PC one for that game; games not
listed keep Vita3K's.

## Format

```json
{
  "PCSE00120": { "title": "Persona 4 Golden", "state": "Playable", "note": "60 fps handheld, 720p docked" }
}
```

- The key is the game's title ID.
- `state` is one of the ratings below. `Ingame -` with a plain hyphen works too.
- `note` is optional: how fast it runs and anything worth knowing. Vista shows
  it after the rating, so keep it short (about 40 characters fit).
- `title` is for people reading the file. Vista shows the game's own name.

| State | Meaning |
| --- | --- |
| Nothing | Doesn't start |
| Bootable | Starts, then stops |
| Intro | Reaches the intro |
| Menu | Reaches the menus |
| Ingame − | Playable, with big problems |
| Ingame + | Playable, with small problems |
| Playable | Can be finished |

A change reaches a Switch the next time Vista starts, online (GitHub can take a
few minutes to serve a new version). Offline, Vista uses the last copy it
fetched. If the file is not valid JSON, Vista ignores it and keeps its last copy.

## Reports from Discord

Once a day, a GitHub job reads the #vista-compatibility forum of Vista's
[Discord](https://discord.gg/aZfS5TEeTh) and opens a pull request with what is
new in it. Nothing changes in the list until the pull request is merged.

A post needs one rating tag and the title ID:

```
Gravity Rush (PCSA00011)
Handheld: 30 fps (Status Monitor: 28-30)
Docked: not tried
```

- Ratings are only ever raised this way. To lower one, edit `compatibility.json`.
- A post without a title ID is used if the list already has a game of that name.
- Posts without a rating or a known game, and posts that disagree, are named in
  the pull request and change nothing.
- To refuse a change, undo it in the pull request's `compatibility.json`, keep
  its line in `discord.json`, and merge. It comes back only if the post says
  something new. A pull request closed without merging is opened again.
- The next pull request waits until the last one is merged or closed.

Setting it up:

1. At [discord.com/developers](https://discord.com/developers/applications), make
   an application. Under Bot, turn on Message Content Intent.
2. Under OAuth2, make an invite link with the scope `bot` and the permissions
   View Channels and Read Message History, and add it to the server.
3. Here, under Settings > Secrets and variables > Actions, add the secret
   `DISCORD_TOKEN` (the bot's token) and the variable `DISCORD_FORUM_ID` (the
   forum's channel ID: Developer Mode in Discord, right-click, Copy Channel ID).
4. Under Settings > Actions > General, turn on "Allow GitHub Actions to create
   and approve pull requests".

To try it, run "Reports from Discord" under Actions, or on a computer
`tools/discord_reports.py --dry-run` with both set in the environment.
