#!/usr/bin/env python3
"""music-scout ledger: library import, archive, ratings, calibration, weekly planning.

Stdlib only. Data lives in $MUSIC_SCOUT_HOME (default ~/music-scout-data):
  profile.json      taste profile (seeded from assets/seed_profile.json)
  library.json      what the listener already knows (from their exports)
  picks.json        the archive of every song/album ever suggested, with ratings
  calibration.json  computed by `calibrate`

Commands: init, import, known, export-page, check, plan-week, add, rate, import-ratings, week-check, calibrate
"""
import argparse, csv, datetime as dt, json, math, os, random, re, shutil, sys, unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote

HOME = Path(os.environ.get("MUSIC_SCOUT_HOME", Path.home() / "music-scout-data"))
SKILL_DIR = Path(__file__).resolve().parent.parent
TIERS = ("fit", "bridge", "reach")
TARGET_HIT = {"fit": 0.70, "bridge": 0.50, "reach": 0.30}   # healthy "win" rate per tier
BASE_DIAL = {"fit": 2, "bridge": 5, "reach": 8}             # 1 = right at home, 10 = far away
TIER_OFFSET = {"fit": 0.0, "bridge": 0.25, "reach": 0.5}    # reach picks are expected to score lower
ALBUM_CYCLE = ["bridge", "reach", "fit", "reach"]
US = {"united states", "usa", "us", "united states of america", "america"}


def home_set(profile=None):
    """Countries counted as 'home' (not international). Set profile.json "home_country"; default United States."""
    prof = profile if profile is not None else load("profile.json", {})
    h = (prof.get("home_country") or "United States").strip().lower()
    return US if h in US else {h}
REQUIRED = ["kind", "tier", "artist", "title", "year", "country", "region", "genres", "tags", "why", "verified_by"]
PRIOR, K = 3.0, 3  # shrinkage: a tag with no evidence sits at 3.0; each rating counts against K pseudo-ratings
today = dt.date.today


# ---------- storage ----------
def load(name, default):
    f = HOME / name
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else default


def save(name, obj):
    HOME.mkdir(parents=True, exist_ok=True)
    f = HOME / name
    tmp = f.with_name(name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def load_lib():
    lib = load("library.json", {})
    lib.setdefault("artists", {}); lib.setdefault("tracks", {}); lib.setdefault("albums", {}); lib.setdefault("sources", [])
    return lib


# ---------- normalisation ----------
def _ascii(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def nart(s):
    s = re.sub(r"[^a-z0-9]+", " ", _ascii(s).replace("&", " and ")).strip()
    return re.sub(r"^the ", "", s)


def ntitle(s):
    s = re.sub(r"\(.*?\)|\[.*?\]", "", _ascii(s))
    s = re.split(r" - ", s)[0]
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def era(year):
    return f"{int(year) // 10 * 10}s"


# ---------- init / import ----------
def cmd_init(a):
    HOME.mkdir(parents=True, exist_ok=True)
    seed = SKILL_DIR / "assets" / "seed_profile.json"
    if not (HOME / "profile.json").exists() and seed.exists():
        shutil.copy(seed, HOME / "profile.json")
        print(f"Seeded {HOME/'profile.json'}")
    for name, default in (("picks.json", []), ("library.json", {}), ("calibration.json", {})):
        if not (HOME / name).exists():
            save(name, default)
    print(f"Data folder ready: {HOME}")


def read_rows(path):
    """Yield (artist, title, album, ms_played_or_None, genres) from CSV / JSON / text exports."""
    ext, rows = path.suffix.lower(), []
    if ext == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as f:
            r = csv.DictReader(f)
            cols = {c.lower().strip(): c for c in (r.fieldnames or [])}
            col = lambda *n: next((cols[x] for x in n if x in cols), None)
            ct, ca = col("track name", "track", "title", "song", "name"), col("artist name(s)", "artist name", "artist", "artists")
            cb, cg = col("album name", "album"), col("genres", "genre", "artist genres")
            if not (ct and ca):
                sys.exit(f"Could not find track/artist columns. Found: {list(cols)}")
            for row in r:
                genres = [g.strip() for g in re.split(r"[;,]", row[cg]) if g.strip()] if cg and row.get(cg) else []
                for artist in str(row[ca]).split(";"):  # every credited artist counts as known
                    rows.append((artist.strip(), row[ct], row.get(cb, "") if cb else "", None, genres))
    elif ext == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = data.get("tracks") or data.get("items") or []
        for d in data:
            a = d.get("master_metadata_album_artist_name") or d.get("artistName") or d.get("artist")
            t = d.get("master_metadata_track_name") or d.get("trackName") or d.get("track")
            al = d.get("master_metadata_album_album_name") or d.get("albumName") or d.get("album") or ""
            if a and t:
                rows.append((a, t, al, d.get("ms_played", d.get("msPlayed")), []))
    else:  # plain text: "Artist - Title" per line
        for line in path.read_text(encoding="utf-8").splitlines():
            if " - " in line:
                a, t = line.split(" - ", 1)
                rows.append((a.strip(), t.strip(), "", None, []))
    return rows


def cmd_import(a):
    lib, path = load_lib(), Path(a.file).expanduser()
    src = path.name
    rows = read_rows(path)
    plays = Counter()
    added = 0
    for artist, title, album, ms, genres in rows:
        if ms is not None and ms < 30000:  # skipped plays don't tell us the listener knows it
            continue
        ak = nart(artist)
        if not ak:
            continue
        ent = lib["artists"].setdefault(ak, {"name": artist, "tracks": 0, "plays": {}, "genres": {}})
        key = f"{ak}|{ntitle(title)}"
        if key not in lib["tracks"]:
            lib["tracks"][key] = album
            ent["tracks"] += 1
            added += 1
        for g in genres:
            ent["genres"][g] = ent["genres"].get(g, 0) + 1
        if ms is not None:
            plays[ak] += 1
    for ak, n in plays.items():
        lib["artists"][ak]["plays"][src] = n  # per-source so re-importing never double counts
    if src not in lib["sources"]:
        lib["sources"].append(src)
    lib["imported"] = str(today())
    save("library.json", lib)
    print(f"Imported {len(rows)} rows from {src}: {added} new tracks, {len(lib['artists'])} artists total.")
    top = sorted(lib["artists"].values(), key=lambda e: (-sum(e["plays"].values()), -e["tracks"]))[:25]
    print("Top artists:", "; ".join(f"{e['name']} ({e['tracks']} tracks, {sum(e['plays'].values())} plays)" for e in top))
    gc = Counter()
    for e in lib["artists"].values():
        gc.update(e["genres"])
    if gc:
        print("Top genres:", "; ".join(f"{g} ({n})" for g, n in gc.most_common(20)))


def cmd_known(a):
    """Register artists the listener says they already know (for people without a library export)."""
    lib = load_lib()
    for name in a.artists:
        ak = nart(name)
        if ak:
            lib["artists"].setdefault(ak, {"name": name, "tracks": 0, "plays": {}, "genres": {}})
    if "stated preferences" not in lib["sources"]:
        lib["sources"].append("stated preferences")
    save("library.json", lib)
    print(f"Registered {len(a.artists)} artist(s) as known. Library now has {len(lib['artists'])} artists.")


# ---------- dedupe ----------
def status_of(artist, title, lib, picks):
    ak, tk = nart(artist), ntitle(title or "")
    suggested = [p["id"] for p in picks if nart(p["artist"]) == ak]
    return {
        "artist": artist, "title": title,
        "artist_in_library": ak in lib["artists"],
        "artist_tracks_in_library": lib["artists"].get(ak, {}).get("tracks", 0),
        "track_in_library": bool(tk) and f"{ak}|{tk}" in lib["tracks"],
        "artist_suggested_before": suggested,
    }


def cmd_check(a):
    st = status_of(a.artist, a.title, load_lib(), load("picks.json", []))
    verdict = "NEW"
    if st["track_in_library"]:
        verdict = "KNOWN_TRACK"
    elif st["artist_suggested_before"]:
        verdict = "ALREADY_SUGGESTED_ARTIST"
    elif st["artist_in_library"]:
        verdict = "KNOWN_ARTIST"
    st["verdict"] = verdict
    print(json.dumps(st, indent=2))


# ---------- weekly rules ----------
def active_songs(picks, week):
    return [p for p in picks if p.get("week") == week and p["kind"] == "song" and not p.get("replaced_by")]


def week_rules(songs, home):
    """Return a list of rule violations for a 7-day batch of songs."""
    n, errs = len(songs), []
    if n == 0:
        return errs
    tc = Counter(s["tier"] for s in songs)
    if n == 7 and (tc["fit"], tc["bridge"], tc["reach"]) != (2, 2, 3):
        errs.append(f"tier mix is {dict(tc)}; need fit 2 / bridge 2 / reach 3")
    non_us = sum(1 for s in songs if s["country"].strip().lower() not in home)
    need = math.ceil(n * 4 / 7)
    if non_us < need:
        errs.append(f"only {non_us}/{n} songs are from outside the home country; need at least {need}")
    if n >= 5:
        if len({s["region"] for s in songs}) < 3:
            errs.append("fewer than 3 world regions represented")
        if sum(1 for s in songs if s.get("language", "English").lower() not in ("english", "instrumental")) < 2:
            errs.append("fewer than 2 non-English songs")
        if len({era(s["year"]) for s in songs}) < 4:
            errs.append("fewer than 4 distinct decades")
        if not any(int(s["year"]) < 1980 for s in songs):
            errs.append("nothing from before 1980")
        if len({s["genres"][0].lower() for s in songs}) < 4:
            errs.append("fewer than 4 distinct primary genres")
    ordered = sorted(songs, key=lambda s: s.get("date", ""))
    for x, y in zip(ordered, ordered[1:]):
        if x["genres"][0].lower() == y["genres"][0].lower():
            errs.append(f"adjacent days share primary genre '{x['genres'][0]}' ({x['artist']} / {y['artist']})")
    return errs


def cmd_week_check(a):
    errs = week_rules(active_songs(load("picks.json", []), a.week), home_set())
    print("OK: week passes all rules" if not errs else "Problems:\n- " + "\n- ".join(errs))
    sys.exit(1 if errs else 0)


# ---------- coverage ----------
def coverage(picks, since, home):
    sel = [p for p in picks if p.get("date", "") >= str(since) and not p.get("replaced_by")]
    n = len(sel)
    if not n:
        return {"n": 0}
    return {
        "n": n,
        "non_home_share": round(sum(1 for p in sel if p["country"].strip().lower() not in home) / n, 2),
        "regions": dict(Counter(p["region"] for p in sel)),
        "languages": dict(Counter(p.get("language", "English") for p in sel)),
        "decades": dict(Counter(era(p["year"]) for p in sel)),
        "primary_genres": dict(Counter(p["genres"][0] for p in sel)),
    }


# ---------- plan-week ----------
def cmd_plan(a):
    picks, cal = load("picks.json", []), load("calibration.json", {})
    if a.start:
        start = dt.date.fromisoformat(a.start)
    else:
        weeks = [dt.date.fromisoformat(p["week"]) for p in picks if p.get("week") and p["week"] != "bonus"]
        start = max(max(weeks) + dt.timedelta(days=7), today()) if weeks else today()
    tiers = ["fit"] * 2 + ["bridge"] * 2 + ["reach"] * 3
    for seed in range(5000):  # deterministic shuffle: day 1 is never a reach, no two reaches back to back
        rng = random.Random(f"{start}-{seed}")
        rng.shuffle(tiers)
        if tiers[0] != "reach" and not any(x == y == "reach" for x, y in zip(tiers, tiers[1:])):
            break
    slots = [{"date": str(start + dt.timedelta(days=i)), "kind": "song", "tier": t} for i, t in enumerate(tiers)]
    album_tier = ALBUM_CYCLE[start.isocalendar()[1] % 4]
    out = {
        "week": str(start),
        "song_slots": slots,
        "album_slot": {"date": str(start), "kind": "album", "tier": album_tier},
        "home_country": load("profile.json", {}).get("home_country") or "United States (ASSUMED: ask the listener and save it in profile.json)",
        "dials": cal.get("dials", BASE_DIAL),
        "dial_meaning": "1 = nearly what they already love, 10 = a different musical world. Aim each pick at its tier's dial.",
        "lean_in": cal.get("lean_in", []),
        "lean_out_soft": cal.get("lean_out_soft", []),
        "retry_due": cal.get("retry_due", []),
        "reach_doors_opened": cal.get("reach_doors_opened", []),
        "coverage_last_28_days": coverage(picks, start - dt.timedelta(days=28), home_set()),
        "already_suggested_artists": sorted({p["artist"] for p in picks}),
        "rules": {
            "songs": "tier mix 2 fit / 2 bridge / 3 reach; >=4 of 7 from outside the home country; >=3 regions; >=2 non-English; >=4 decades incl. >=1 pre-1980; >=4 primary genres; no adjacent same primary genre",
            "albums": "from outside the home country at least 3 weeks in 4; vary era and region from recent albums",
            "never_repeat_artist": True,
        },
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))


# ---------- add ----------
def make_links(p):
    q = quote(f"{p['artist']} {p['title']}")
    links = p.get("links", {})
    links.setdefault("spotify", f"https://open.spotify.com/search/{q}")
    links.setdefault("youtube", f"https://www.youtube.com/results?search_query={q}")
    links.setdefault("bandcamp", f"https://bandcamp.com/search?q={q}")
    return links


def cmd_add(a):
    raw = Path(a.file).read_text(encoding="utf-8") if a.file else sys.stdin.read()
    items = json.loads(raw)
    items = [items] if isinstance(items, dict) else items
    picks, lib = load("picks.json", []), load_lib()
    by_id = {p["id"]: p for p in picks}
    errs, warns, new = [], [], []
    seen_artists = {nart(p["artist"]) for p in picks if not p.get("replaced_by")} | {nart(p["artist"]) for p in picks}
    known_artist_fit = 0
    for i, it in enumerate(items):
        tag = f"item {i + 1} ({it.get('artist', '?')} - {it.get('title', '?')})"
        old = by_id.get(it.get("replaces")) if it.get("replaces") else None
        if it.get("replaces") and not old:
            errs.append(f"{tag}: replaces unknown id {it['replaces']}")
            continue
        if old and old.get("replaced_by"):
            errs.append(f"{tag}: {old['id']} was already replaced by {old['replaced_by']}")
            continue
        if old:
            for k in ("date", "week", "tier", "kind", "bonus"):
                if old.get(k) is not None:
                    it.setdefault(k, old.get(k))
        if it.get("bonus"):  # on-demand pick: outside the weekly schedule and its quotas
            it["bonus"] = True
            it.setdefault("week", "bonus")
            it.setdefault("date", str(today()))
        missing = [k for k in REQUIRED + ["date", "week"] if not it.get(k)]
        if it.get("kind") == "song" and not it.get("language"):
            missing.append("language")
        if missing:
            errs.append(f"{tag}: missing {missing}")
            continue
        if it["tier"] not in TIERS or it["kind"] not in ("song", "album"):
            errs.append(f"{tag}: bad tier/kind")
            continue
        st = status_of(it["artist"], it["title"] if it["kind"] == "song" else "", lib, picks)
        ak = nart(it["artist"])
        if ak in seen_artists:
            errs.append(f"{tag}: artist already suggested before (or twice in this batch)")
        if st["track_in_library"]:
            errs.append(f"{tag}: track is already in the listener's library")
        if st["artist_in_library"]:
            if it["tier"] == "fit":
                known_artist_fit += 1
                warns.append(f"{tag}: artist is in library (allowed once per batch for fit; must be a different album/era)")
                if known_artist_fit > 1:
                    errs.append(f"{tag}: more than one known-artist fit pick in the batch")
            else:
                errs.append(f"{tag}: bridge/reach picks must be artists the listener does not already know")
        seen_artists.add(ak)
        d = it["date"]
        n = sum(1 for p in picks + new if p["id"].startswith(f"{it['kind'][0]}-{d}"))
        it["id"] = f"{it['kind'][0]}-{d}" + (f"-{n + 1}" if n else "")
        it.update(status="pending", added=str(today()), links=make_links(it))
        it["genres"] = list(it["genres"]); it["tags"] = list(it["tags"])
        new.append(it)
    # weekly quota check on the resulting active set
    tentative = picks + new
    replaced = {it["replaces"] for it in new if it.get("replaces")}
    for wk in {it["week"] for it in new if it["week"] != "bonus"}:  # bonus picks have no weekly quotas
        songs = [p for p in tentative if p.get("week") == wk and p["kind"] == "song" and not p.get("replaced_by") and p["id"] not in replaced]
        if len(songs) == 7:
            errs += [f"week {wk}: {e}" for e in week_rules(songs, home_set())]
    for w in warns:
        print("WARN", w)
    if errs and not a.force:
        print("NOT ADDED. Fix these and retry (or pass --force to override):\n- " + "\n- ".join(errs))
        sys.exit(1)
    for e in errs:
        print("FORCED", e)
    for it in new:
        if it.get("replaces"):
            by_id[it["replaces"]]["replaced_by"] = it["id"]
    save("picks.json", picks + new)
    print(f"Added {len(new)} pick(s): " + ", ".join(p["id"] for p in new))


# ---------- ratings ----------
def apply_rating(picks, lib, pid, rating=None, known=False, skip=False, replay=False, why=None, more=None):
    pk = next((p for p in picks if p["id"] == pid), None)
    if not pk:
        raise SystemExit(f"No pick with id {pid}")
    pk["rated_at"] = str(today())
    if known:
        pk["status"] = "known"
        if rating:
            pk["known_rating"] = rating
        ak = nart(pk["artist"])
        ent = lib["artists"].setdefault(ak, {"name": pk["artist"], "tracks": 0, "plays": {}, "genres": {}})
        if pk["kind"] == "song":
            lib["tracks"][f"{ak}|{ntitle(pk['title'])}"] = pk.get("album", "")
            ent["tracks"] += 1
        else:
            lib["albums"][f"{ak}|{ntitle(pk['title'])}"] = 1
    elif skip:
        pk["status"] = "skipped"
    else:
        if rating is None or not 1 <= int(rating) <= 5:
            raise SystemExit("Give a rating from 1 to 5, or use --known / --skip")
        pk["status"], pk["rating"] = "rated", int(rating)
    if replay:
        pk["replay"] = True
    if more:
        pk["more"] = more == "yes"
    if why:
        pk["why_rating"] = why
    return pk


def cmd_rate(a):
    picks, lib = load("picks.json", []), load_lib()
    pk = apply_rating(picks, lib, a.id, a.rating, a.known, a.skip, a.replay, a.why, a.more)
    save("picks.json", picks); save("library.json", lib)
    msg = f"Saved: {pk['artist']} - {pk['title']} -> {pk['status']}"
    if pk["status"] in ("known", "skipped"):
        msg += f"\nNEEDS REPLACEMENT: same slot (date {pk['date']}, tier {pk['tier']}, kind {pk['kind']}). Add a new pick with \"replaces\": \"{pk['id']}\"."
    print(msg)


def cmd_import_ratings(a):
    """Apply ratings exported from the archive page or the hosted ratings page.
    Item fields: id, rating (1-5), known, skipped, replay, more (bool or yes/no), why or note."""
    items = json.loads(Path(a.file).expanduser().read_text(encoding="utf-8"))
    picks, lib = load("picks.json", []), load_lib()
    ids = {p["id"] for p in picks}
    need, applied, skipped_ids = [], 0, []
    for it in items:
        if it.get("id") not in ids:
            skipped_ids.append(it.get("id"))
            continue
        more = it.get("more")
        if isinstance(more, bool):
            more = "yes" if more else "no"
        why = it.get("why") or it.get("note")
        if not (it.get("rating") or it.get("known") or it.get("skipped")):  # note/replay/more only
            pk = next(p for p in picks if p["id"] == it["id"])
            if why:
                pk["why_rating"] = why
            if it.get("replay"):
                pk["replay"] = True
            if more:
                pk["more"] = more == "yes"
            applied += 1
            continue
        pk = apply_rating(picks, lib, it["id"], it.get("rating"), it.get("known", False), it.get("skipped", False),
                          it.get("replay", False), why, more)
        applied += 1
        if pk["status"] in ("known", "skipped"):
            need.append(pk["id"])
    save("picks.json", picks); save("library.json", lib)
    print(f"Applied {applied} rating(s). Needing replacement: {need or 'none'}")
    if skipped_ids:
        print(f"Ignored unknown ids: {skipped_ids}")


# ---------- hosted ratings page ----------
PAGE_FIELDS = ["id", "kind", "tier", "date", "week", "bonus", "artist", "title", "album", "year", "country", "language",
               "genres", "why", "listen_for", "bridge_from", "links", "status", "replaced_by"]


def cmd_export_page(a):
    """Emit the documents the hosted ratings page reads: every pick (picks/<id>) and a calibration summary (meta/calibration)."""
    picks, cal = load("picks.json", []), load("calibration.json", {})
    docs = {p["id"]: {k: p[k] for k in PAGE_FIELDS if p.get(k) is not None} for p in picks}
    meta = {"updated": str(today()), "n_rated": cal.get("n_rated", 0), "tiers": cal.get("tiers", {}),
            "lean_in": cal.get("lean_in", []), "lean_out_soft": cal.get("lean_out_soft", []),
            "reach_doors_opened": cal.get("reach_doors_opened", [])}
    text = json.dumps({"picks": docs, "meta": meta}, ensure_ascii=False)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"Wrote {len(docs)} pick documents and the calibration summary to {a.out}")
    else:
        print(text)


# ---------- calibration ----------
def is_win(p):
    return p["rating"] >= 4 or (p["rating"] == 3 and bool(p.get("more")))


def adj(p):
    r = p["rating"] + TIER_OFFSET[p["tier"]] + (0.5 if p.get("replay") else 0) + (0.25 if p.get("more") else 0)
    return min(5.0, r)


def attrs(p):
    for g in p["genres"]:
        yield "genre", g.lower()
    for t in p["tags"]:
        yield "feature", t.lower()
    yield "country", p["country"]
    yield "region", p["region"]
    yield "era", era(p["year"])
    if p.get("language"):
        yield "language", p["language"]


def cmd_calibrate(a):
    picks = load("picks.json", [])
    rated = [p for p in picks if p.get("status") == "rated"]
    known = [p for p in picks if p.get("status") == "known"]
    out = {"generated": str(today()), "n_rated": len(rated), "tiers": {}, "dials": {}}
    lines = [f"# Calibration report ({today()})", f"{len(rated)} rated, {len(known)} already-known, {len(picks)} total suggestions.", ""]
    for t in TIERS:
        rs = [p for p in rated if p["tier"] == t]
        kn = [p for p in known if p["tier"] == t]
        n = len(rs)
        hit = sum(is_win(p) for p in rs) / n if n else None
        mean = sum(p["rating"] for p in rs) / n if n else None
        kr = len(kn) / (len(kn) + n) if (len(kn) + n) else None
        dial = BASE_DIAL[t]
        if n:
            dial = BASE_DIAL[t] + 6 * (hit - TARGET_HIT[t]) * n / (n + 4)  # idempotent: recomputed from scratch each run
            dial = round(max(1, min(10, dial)), 1)
        verdict = "not enough ratings yet (need ~4+)"
        if n >= 4:
            if hit < TARGET_HIT[t] - 0.2:
                verdict = "landing too rarely: pulling this tier closer to your taste"
            elif hit > TARGET_HIT[t] + 0.2:
                verdict = "landing too easily: pushing this tier further out"
            else:
                verdict = "well calibrated"
        out["tiers"][t] = {"n": n, "mean": round(mean, 2) if mean else None, "win_rate": round(hit, 2) if hit is not None else None,
                           "target_win_rate": TARGET_HIT[t], "known_rate": round(kr, 2) if kr is not None else None, "dial": dial, "verdict": verdict}
        out["dials"][t] = dial
        lines.append(f"- {t.upper()}: n={n}, mean={mean and round(mean,2)}, wins={hit is not None and round(hit*100)}% (target {int(TARGET_HIT[t]*100)}%), "
                     f"known-already={kr is not None and round(kr*100)}%, dial {dial}/10 -> {verdict}")
    tot_known = len(known) / (len(known) + len(rated)) if (known or rated) else 0
    out["known_rate"] = round(tot_known, 2)
    if tot_known > 0.25 and len(known) >= 3:
        lines.append(f"\nWARNING: {round(tot_known*100)}% of suggestions were already known. Re-import a fresh library export and widen sources.")
    # tag weights with shrinkage
    ev = defaultdict(list)
    for p in rated:
        for k, v in attrs(p):
            ev[(k, v)].append(p)
    weights = {}
    for (k, v), ps in ev.items():
        n = len(ps)
        w = (sum(adj(p) for p in ps) + PRIOR * K) / (n + K) - PRIOR
        weights[f"{k}:{v}"] = {"n": n, "weight": round(w, 2), "artists": sorted({p["artist"] for p in ps}),
                               "last": max(p["date"] for p in ps)}
    out["weights"] = weights
    # Only musical attributes (genre, feature) steer picks. Country, region, language and era weights are
    # reported for information but never used to steer: steering by geography is how the bubble forms.
    steer = lambda k: k.split(":", 1)[0] in ("genre", "feature")
    out["lean_in"] = sorted([k for k, w in weights.items() if steer(k) and w["n"] >= 2 and w["weight"] >= 0.5], key=lambda k: -weights[k]["weight"])
    out["lean_out_soft"] = sorted([k for k, w in weights.items() if steer(k) and w["n"] >= 3 and len(w["artists"]) >= 2 and w["weight"] <= -0.7],
                                  key=lambda k: weights[k]["weight"])
    out["geography_signals_info_only"] = {k: w["weight"] for k, w in weights.items() if k.split(":", 1)[0] in ("country", "region", "language", "era") and w["n"] >= 2}
    cutoff = str(today() - dt.timedelta(days=56))
    out["retry_due"] = [k for k in out["lean_out_soft"] if weights[k]["last"] <= cutoff]
    out["reach_doors_opened"] = [f"{p['artist']} - {p['title']} ({p['country']}, {', '.join(p['genres'][:2])})"
                                 for p in rated if p["tier"] == "reach" and is_win(p)]
    out["coverage_last_28_days"] = coverage(picks, today() - dt.timedelta(days=28), home_set())
    lines += ["", "Lean in (use for fit/bridge): " + (", ".join(out["lean_in"]) or "none yet"),
              "Soft lean out (needs 3+ low ratings across 2+ artists; still retried): " + (", ".join(out["lean_out_soft"]) or "none yet"),
              "Retry due (>8 weeks since last attempt): " + (", ".join(out["retry_due"]) or "none"),
              "Reach doors that opened: " + ("; ".join(out["reach_doors_opened"]) or "none yet")]
    cov = out["coverage_last_28_days"]
    if cov.get("n"):
        lines.append(f"Last 28 days: {round(cov['non_home_share']*100)}% from outside the home country; regions {cov['regions']}")
    save("calibration.json", out)
    print("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("init").set_defaults(f=cmd_init)
    s = sp.add_parser("import"); s.add_argument("file"); s.set_defaults(f=cmd_import)
    s = sp.add_parser("known"); s.add_argument("artists", nargs="+"); s.set_defaults(f=cmd_known)
    s = sp.add_parser("check"); s.add_argument("artist"); s.add_argument("title", nargs="?", default=""); s.set_defaults(f=cmd_check)
    s = sp.add_parser("plan-week"); s.add_argument("--start"); s.set_defaults(f=cmd_plan)
    s = sp.add_parser("add"); s.add_argument("--file"); s.add_argument("--force", action="store_true"); s.set_defaults(f=cmd_add)
    s = sp.add_parser("rate"); s.add_argument("id"); s.add_argument("rating", nargs="?", type=int)
    s.add_argument("--known", action="store_true"); s.add_argument("--skip", action="store_true"); s.add_argument("--replay", action="store_true")
    s.add_argument("--more", choices=["yes", "no"]); s.add_argument("--why"); s.set_defaults(f=cmd_rate)
    s = sp.add_parser("export-page"); s.add_argument("--out"); s.set_defaults(f=cmd_export_page)
    s = sp.add_parser("import-ratings"); s.add_argument("file"); s.set_defaults(f=cmd_import_ratings)
    s = sp.add_parser("week-check"); s.add_argument("week"); s.set_defaults(f=cmd_week_check)
    sp.add_parser("calibrate").set_defaults(f=cmd_calibrate)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
