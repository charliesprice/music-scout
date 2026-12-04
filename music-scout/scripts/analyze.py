#!/usr/bin/env python3
"""Summarize a Spotify-style CSV export (Exportify and similar) to reveal the listener's taste and how it has changed.

Usage: python3 analyze.py <liked_songs.csv>

Prints: size and date range, top artists (overall and per third of the timeline), genre-family share by year,
audio-feature trends, and the release-decade spread. Columns used when present: Track Name, Artist Name(s),
Release Date, Added At, Genres, Popularity, and the audio features. Only aggregate taste facts are printed; personal
columns such as the account name are never read.
"""
import csv, statistics as st, sys
from collections import Counter

FAMILIES = {
    "hip hop/rap": ["rap", "hip hop", "trap", "drill", "grime"],
    "r&b/soul/funk": ["r&b", "soul", "funk"],
    "indie/alt/dream": ["indie", "alternative", "shoegaze", "dream pop", "jangle", "bedroom", "lo-fi", "post-punk", "new wave", "emo"],
    "folk/singer-songwriter/country": ["folk", "singer-songwriter", "country", "americana"],
    "rock": ["rock", "psychedelic", "progressive", "yacht", "jam band"],
    "jazz/latin/world": ["jazz", "bossa", "samba", "mpb", "latin", "salsa", "reggae", "afro", "flamenco", "k-pop", "j-pop", "city pop", "world", "cumbia", "reggaeton"],
    "electronic": ["electronic", "house", "techno", "ambient", "synth", "disco", "edm"],
    "pop": ["pop"],
}
AUDIO = ["Danceability", "Energy", "Valence", "Acousticness", "Speechiness", "Tempo"]


def families(genres):
    g = genres.lower()
    out = {f for f, keys in FAMILIES.items() if any(k in g for k in keys)}
    return out or {"(no genre tag)"}


def num(r, k):
    try:
        return float(r[k])
    except (KeyError, ValueError, TypeError):
        return None


def main(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    if not rows:
        sys.exit("No rows found.")
    cols = set(rows[0])
    primary = lambda r: (r.get("Artist Name(s)") or "?").split(";")[0].strip()
    print(f"{len(rows)} songs")
    has_dates = "Added At" in cols and any(r["Added At"] for r in rows)
    if has_dates:
        for r in rows:
            r["y"], r["d"] = r["Added At"][:4], r["Added At"][:10]
        print(f"Added {min(r['d'] for r in rows if r['d'])} to {max(r['d'] for r in rows if r['d'])}")
        print("Per year added:", sorted(Counter(r["y"] for r in rows if r["y"]).items()))
    print("\nTop artists overall:", Counter(primary(r) for r in rows).most_common(25))
    if "Genres" in cols:
        print("Top genre tags:", Counter(g.strip() for r in rows for g in (r["Genres"] or "").split(",") if g.strip()).most_common(20))
        for r in rows:
            r["f"] = families(r["Genres"] or "")
    if has_dates and "Genres" in cols:
        print("\nGenre-family share of each year's likes (%), newest years last:")
        fams = list(FAMILIES) + ["(no genre tag)"]
        print("year   n   " + " | ".join(f[:11] for f in fams))
        for y in sorted({r["y"] for r in rows if r["y"]}):
            rs = [r for r in rows if r["y"] == y]
            print(y, str(len(rs)).rjust(4), " " + " | ".join(str(round(100 * sum(f in r["f"] for r in rs) / len(rs))).rjust(3) for f in fams))
        srt = sorted((r for r in rows if r["d"]), key=lambda r: r["Added At"])
        n = len(srt)
        for label, seg in (("OLDEST third", srt[: n // 3]), ("MIDDLE third", srt[n // 3 : 2 * n // 3]), ("NEWEST third", srt[2 * n // 3 :])):
            if not seg:
                continue
            print(f"\n{label} ({seg[0]['d']}..{seg[-1]['d']}): top artists", Counter(primary(r) for r in seg).most_common(12))
            print("  top genres:", Counter(g.strip() for r in seg for g in (r["Genres"] or "").split(",") if g.strip()).most_common(10))
            vals = {k: [num(r, k) for r in seg if num(r, k) is not None] for k in AUDIO}
            print("  audio:", ", ".join(f"{k} {round(st.mean(v), 2)}" for k, v in vals.items() if v))
            yrs = [int(r["Release Date"][:4]) for r in seg if r.get("Release Date", "")[:4].isdigit()]
            if yrs:
                print("  median release year:", int(st.median(yrs)))
    decades = Counter(r["Release Date"][:3] + "0s" for r in rows if r.get("Release Date", "")[:3].isdigit())
    if decades:
        tot = sum(decades.values())
        print("\nRelease decades (% of library):", {d: round(100 * c / tot) for d, c in sorted(decades.items())})


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
