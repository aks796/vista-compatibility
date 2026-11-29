# Vista compatibility

How PlayStation Vita games run on [Vista](https://github.com/aks796/Vista),
tested on the Switch.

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
