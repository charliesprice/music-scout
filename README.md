# Music Scout

**A Claude skill that gets you out of your streaming algorithm.**

Streaming services keep recommending more of what you already listen to, usually from one country and a handful of
genres. Music Scout acts like a well-travelled friend with good taste: it learns what you like, then deliberately
pulls you outward across countries, eras and genres, and gets better at it from your ratings.

- **A song of the day**, delivered as a weekly batch of 7: 2 *fit*, 2 *bridge* and 3 *reach* picks.
  - **Fit**: new to you, but squarely inside your taste.
  - **Bridge**: carries something you already love (a guitar tone, a groove, a vocal style) into a genre, country or era you don't know.
  - **Reach**: a deliberate stretch, with an easy way in and a "listen for" note.
- **An album of the week**, plus extra songs or albums whenever you ask ("3 more reach songs from Africa").
- **Real recommendations only.** Every pick is checked with a web search (artist, title, year, country, which album it is on) before it is saved. Recall alone gets years and album details wrong, so the skill never trusts it.
- **Built-in range.** Each week, most songs come from outside your home country, with at least 3 world regions, 2 non-English songs and 4 decades. No artist is ever repeated, and picks you already know are replaced on the spot.
- **A rating loop that calibrates without closing doors.** Rate 1-5, say "I know this one", or say "not mine, but I'd explore more". Tier win-rates tune how adventurous each tier is. Only musical features steer picks (never a country), and a genre is retried before it is written off.
- **A permanent archive**, with a phone-friendly page you can browse, filter and rate on.
- **Optional Spotify playlists.** Each week's songs and the album land in your Spotify app as private playlists.

## How it works

You talk to Claude; Claude follows [`music-scout/SKILL.md`](music-scout/SKILL.md) and uses small Python scripts for the
bookkeeping (archive, quota checks, calibration math). Your data stays on your computer.

1. **Setup.** Tell Claude "set up music-scout" or ask for "a song of the day". It asks where you're from, 5-20 favorite artists or songs, what you dislike, and optionally for your library (a Spotify "Liked Songs" CSV, Spotify's "Download your data", or a plain list of `Artist - Title`). With a library it can show how your taste has changed over time.
2. **Each week**, it plans 7 songs and 1 album against the quotas above, verifies every pick on the web, and saves them.
3. **You listen and rate.** Say "rate today's song 4, loved the bass", or tap ratings on the archive page.
4. **It calibrates.** See [`references/calibration.md`](music-scout/references/calibration.md) for how.

## Install

You need a Claude setup that supports skills, Python 3 (for the helper scripts) and web search (to verify picks).

- **Claude app:** download `music-scout.skill` from the [latest release](../../releases/latest) and add it in Claude's Skills settings.
- **Claude Code:** copy the `music-scout/` folder (the one containing `SKILL.md`) to `~/.claude/skills/music-scout`.

Then ask Claude for "a song of the day".

## Optional: Spotify playlists

`music-scout/scripts/spotify_sync.py` builds a private playlist for each week's 7 songs (in daily order) and one for the
album, using Spotify's Web API. It needs one-time setup that only the account holder can do:

1. Create a free app at <https://developer.spotify.com/dashboard>. Set the Redirect URI to exactly `http://127.0.0.1:8888/callback` and tick **Web API**. Copy the app's Client ID. Spotify's rules for developer apps change from time to time, so check what the dashboard asks for.
2. `python3 music-scout/scripts/spotify_sync.py setup <client_id>`
3. `python3 music-scout/scripts/spotify_sync.py auth`: opens Spotify's own consent page for you to approve.
4. `python3 music-scout/scripts/spotify_sync.py sync-week --dry-run` to preview the matches, then without `--dry-run` to create the playlists.

Everyone uses their own Spotify app, so no credentials are shared. Only artist and track names are sent to Spotify, and
tokens are stored locally and readable only by you. Spotify's API cannot trigger offline downloads: tap the download
toggle on a playlist in the app (Premium).

## Optional: automate it

Scheduled tasks (Claude desktop app or Claude Code) can build and verify each new week a day early and sync it to Spotify.
See [`references/delivery.md`](music-scout/references/delivery.md).

## Your data

Everything is stored in `~/music-scout-data` (override with `MUSIC_SCOUT_HOME`): profile, library summary, the archive of
every pick, ratings, the archive page and any Spotify tokens. None of it is in this repository. Web searches contain only
artist, album and song names, never your library or ratings.

## Status and limitations

- Built and used day to day on macOS with the Claude desktop app. Other platforms and install routes are untested, so please report what you find.
- Recommendation quality depends on the model verifying each pick on the web. If a pick looks wrong, say so in chat or open an issue.
- Not affiliated with, or endorsed by, Spotify or Anthropic.

## Feedback and contributing

Open an [issue](../../issues) for bugs, wrong picks, setup trouble or ideas. Pull requests are welcome, especially for the
explore map (`music-scout/references/explore-map.md`), which is a starting list of places to look and always needs more scenes
and countries.

## License

[MIT](LICENSE)

## Rate from your phone (optional)

`hosted-page/index.html` is a single-file ratings page (1-5, flags and a written note per pick) that works with any private page host offering a small document database; see `music-scout/references/delivery.md` for the data model and sync loop. `ledger.py export-page` and `ledger.py import-ratings` are the two ends of that loop.
