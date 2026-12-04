# Music Scout

A Claude skill that helps you get out of streaming-algorithm ruts. It gives you a song of the day, an album of the
week, and extra picks whenever you ask. Each pick is a "fit" (squarely your taste), a "bridge" (carries something
you love somewhere new) or a "reach" (a deliberate stretch). Picks span countries, eras and genres, you rate
them, and the skill calibrates future picks from your ratings without closing doors.

## Install
Add this skill to Claude (Claude app: Customize, then Skills, then upload the `.skill` file; or copy the folder to
`~/.claude/skills/music-scout` for Claude Code). It needs Python 3 for its helper scripts and web search so it can verify
that every recommendation is real.

## Get started
Tell Claude "set up music-scout" or ask for "a song of the day". It will ask for:
- where you're from (so "international" means outside your country),
- 5-20 favorite artists or songs, what you like and dislike, and any languages you'd rather skip,
- optionally, your library: a Spotify "Liked Songs" CSV (for example from Exportify), Spotify's
  "Download your data" files, or just a list of `Artist - Title`. A library lets it see how your taste has changed over time.

## Your data
Everything is stored on your computer in `~/music-scout-data` (override with `MUSIC_SCOUT_HOME`): your profile, library
summary, the archive of every pick, ratings and the archive page (`archive.html`). Web searches contain only artist and
song names, never your library or ratings.

## What's inside
- `SKILL.md`: the workflows (setup, weekly batch, daily pick, bonus picks, ratings, check-ins, reviews).
- `scripts/ledger.py`: library import, archive, validation of weekly quotas, ratings and calibration.
- `scripts/analyze.py`: summarizes a library export (taste over time).
- `scripts/build_site.py`: builds the archive page.
- `scripts/spotify_sync.py`: optional; builds private Spotify playlists for the week's songs and the album (you create a
  free Spotify developer app once and approve access in your browser; no password is shared).
- `references/`: how calibration works, where to look for bridges and reaches, and delivery options (chat, archive
  page, scheduled daily email).
