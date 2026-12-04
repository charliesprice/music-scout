#!/usr/bin/env python3
"""Sync music-scout picks to private Spotify playlists (Spotify Web API, PKCE login, stdlib only).

One-time setup (the listener does this; it never involves a password in chat):
  1. Create a free app at https://developer.spotify.com/dashboard. Redirect URI must be exactly
     http://127.0.0.1:8888/callback and "Web API" must be ticked. Copy its Client ID.
  2. python3 spotify_sync.py setup <client_id>
  3. python3 spotify_sync.py auth      (opens Spotify's own consent page; the listener clicks Agree)

Then:
  python3 spotify_sync.py status
  python3 spotify_sync.py sync-week [--week YYYY-MM-DD] [--dry-run] [--save-album] [--evergreen] [--force]
  python3 spotify_sync.py sync-bonus [--dry-run]
  python3 spotify_sync.py override <pick id> <spotify:track:... | spotify:album:...>

sync-week is idempotent: re-running it (for example after a pick is replaced) rewrites the same playlists.
Spotify's API cannot trigger offline downloads: the listener taps the download toggle on a playlist in the app
(Premium); songs added later to a downloaded playlist download automatically.
Tokens are stored in $MUSIC_SCOUT_HOME/spotify.json (owner-read only). Only artist/title text is sent to Spotify.
"""
import argparse, base64, datetime as dt, hashlib, http.server, json, os, re, secrets, sys, time, unicodedata
import urllib.error, urllib.parse, urllib.request, webbrowser
from pathlib import Path

HOME = Path(os.environ.get("MUSIC_SCOUT_HOME", Path.home() / "music-scout-data"))
CFG, STATE = HOME / "spotify.json", HOME / "spotify_state.json"
API, ACCOUNTS = "https://api.spotify.com/v1", "https://accounts.spotify.com"
REDIRECT = "http://127.0.0.1:8888/callback"
SCOPES = "playlist-modify-private playlist-read-private user-library-modify"


class ApiError(Exception):
    def __init__(self, code, msg):
        super().__init__(f"HTTP {code}: {msg}")
        self.code = code


def fetch(method, url, data=None, headers=None, form=False):
    body, h = None, dict(headers or {})
    if data is not None:
        if form:
            body, h["Content-Type"] = urllib.parse.urlencode(data).encode(), "application/x-www-form-urlencoded"
        else:
            body, h["Content-Type"] = json.dumps(data).encode(), "application/json"
    for _ in range(3):
        req = urllib.request.Request(url, data=body, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(int(e.headers.get("Retry-After", "2")) + 1)
                continue
            raise ApiError(e.code, e.read().decode(errors="replace")[:300])
    raise ApiError(429, "rate limited")


def jload(p, default):
    return json.loads(p.read_text()) if p.exists() else default


def jsave(p, obj, private=False):
    HOME.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False))
    if private:
        os.chmod(p, 0o600)


def token():
    c = jload(CFG, {})
    if not c.get("client_id"):
        sys.exit("No Client ID yet. Run: spotify_sync.py setup <client_id>")
    if not c.get("refresh_token"):
        sys.exit("Not authorized yet. Run: spotify_sync.py auth")
    if time.time() > c.get("expires_at", 0) - 60:
        r = fetch("POST", ACCOUNTS + "/api/token", {"grant_type": "refresh_token", "refresh_token": c["refresh_token"],
                                                    "client_id": c["client_id"]}, form=True)
        c["access_token"], c["expires_at"] = r["access_token"], time.time() + r["expires_in"]
        c["refresh_token"] = r.get("refresh_token", c["refresh_token"])
        jsave(CFG, c, private=True)
    return c["access_token"]


def api(method, path, data=None, params=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    return fetch(method, url, data, {"Authorization": "Bearer " + token()})


# ---------- setup / auth ----------
def cmd_setup(a):
    c = jload(CFG, {})
    c["client_id"] = a.client_id.strip()
    jsave(CFG, c, private=True)
    print("Client ID saved. Next: python3 spotify_sync.py auth")


def cmd_auth(a):
    c = jload(CFG, {})
    if not c.get("client_id"):
        sys.exit("Run setup first: spotify_sync.py setup <client_id>")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    url = ACCOUNTS + "/authorize?" + urllib.parse.urlencode({
        "client_id": c["client_id"], "response_type": "code", "redirect_uri": REDIRECT, "scope": SCOPES,
        "code_challenge_method": "S256", "code_challenge": challenge, "state": state})

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.urlparse(self.path)
            if q.path != "/callback":
                self.send_response(404); self.end_headers(); return
            self.server.result = urllib.parse.parse_qs(q.query)
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(b"<h3>Music Scout is connected to Spotify. You can close this tab.</h3>")

        def log_message(self, *x):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 8888), H)
    srv.timeout, srv.result = 5, None
    print("Opening Spotify's consent page. If nothing opens, paste this URL into your browser:\n" + url)
    webbrowser.open(url)
    deadline = time.time() + 300
    while srv.result is None and time.time() < deadline:
        srv.handle_request()
    srv.server_close()
    res = srv.result or {}
    if res.get("state", [""])[0] != state or "code" not in res:
        sys.exit(f"Authorization did not complete ({res.get('error', ['timed out'])[0]}).")
    r = fetch("POST", ACCOUNTS + "/api/token", {"grant_type": "authorization_code", "code": res["code"][0], "redirect_uri": REDIRECT,
                                               "client_id": c["client_id"], "code_verifier": verifier}, form=True)
    c.update(access_token=r["access_token"], refresh_token=r["refresh_token"], expires_at=time.time() + r["expires_in"])
    jsave(CFG, c, private=True)
    print("Authorized.")


def cmd_status(a):
    me = api("GET", "/me")
    print(f"Connected to Spotify as {me.get('display_name') or me.get('id')} (plan: {me.get('product', 'unknown')}).")


# ---------- matching ----------
def nm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\(.*?\)|\[.*?\]", "", s)
    s = re.split(r" - ", s)[0]
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def artist_ok(want, names):
    w = nm(want)
    return any(w and n and (w == n or w in n or n in w) for n in map(nm, names))


def find_track(p):
    want_t, want_al = nm(p["title"]), nm(p.get("album", ""))
    seen = []
    for q in (f'track:{p["title"]} artist:{p["artist"]}', f'{p["title"]} {p["artist"]}'):
        items = api("GET", "/search", params={"q": q, "type": "track", "limit": 10}).get("tracks", {}).get("items", [])
        best, best_score = None, -1
        for t in items:
            seen.append(f'{", ".join(a["name"] for a in t["artists"])} - {t["name"]} [{t["album"]["name"]}] {t["uri"]}')
            tt = nm(t["name"])
            if not (artist_ok(p["artist"], [a["name"] for a in t["artists"]]) and (tt == want_t or tt.startswith(want_t) or want_t.startswith(tt))):
                continue
            score = 2 * (tt == want_t) + 3 * bool(want_al and nm(t["album"]["name"]).startswith(want_al)) - (t["album"].get("album_type") == "compilation")
            if score > best_score:
                best, best_score = t, score
        if best:
            return best["uri"], f'{best["name"]} [{best["album"]["name"]}]', seen
    return None, None, seen


def find_album(p):
    want_t = nm(p["title"])
    seen = []
    for q in (f'album:{p["title"]} artist:{p["artist"]}', f'{p["title"]} {p["artist"]}'):
        for al in api("GET", "/search", params={"q": q, "type": "album", "limit": 10}).get("albums", {}).get("items", []):
            seen.append(f'{", ".join(a["name"] for a in al["artists"])} - {al["name"]} {al["uri"]}')
            an = nm(al["name"])
            if artist_ok(p["artist"], [a["name"] for a in al["artists"]]) and (an == want_t or an.startswith(want_t)):
                return al["id"], al["name"], seen
    return None, None, seen


def album_track_uris(album_id):
    uris, path, params = [], f"/albums/{album_id}/tracks", {"limit": 50}
    while True:
        r = api("GET", path, params=params)
        uris += [t["uri"] for t in r["items"]]
        if not r.get("next"):
            return uris
        params = {"limit": 50, "offset": len(uris)}


# ---------- playlists ----------
def ensure_playlist(key, name, desc):
    st = jload(STATE, {"playlists": {}})
    pid = st["playlists"].get(key, {}).get("id")
    if pid:
        try:
            api("PUT", f"/playlists/{pid}", {"name": name, "description": desc, "public": False})
            return pid, st["playlists"][key]["url"]
        except ApiError as e:
            if e.code not in (403, 404):
                raise  # deleted by the listener: fall through and recreate
    body = {"name": name, "public": False, "description": desc}
    try:
        pl = api("POST", "/me/playlists", body)
    except ApiError:
        pl = api("POST", f"/users/{api('GET', '/me')['id']}/playlists", body)
    st.setdefault("sigs", {}).pop(key, None)  # new playlist: contents must be written again
    st["playlists"][key] = {"id": pl["id"], "url": pl["external_urls"]["spotify"], "name": name}
    jsave(STATE, st)
    return pl["id"], pl["external_urls"]["spotify"]


def put_items(pid, uris):
    last = None
    for path in (f"/playlists/{pid}/items", f"/playlists/{pid}/tracks"):  # Spotify renamed this endpoint
        try:
            api("PUT", path, {"uris": uris[:100]})
            return
        except ApiError as e:
            last = e
    raise last


def add_items(pid, uris):
    last = None
    for path in (f"/playlists/{pid}/items", f"/playlists/{pid}/tracks"):
        try:
            for i in range(0, len(uris), 100):
                api("POST", path, {"uris": uris[i:i + 100]})
            return
        except ApiError as e:
            last = e
    raise last


def unchanged(key, uris):
    sig = hashlib.md5(",".join(uris).encode()).hexdigest()
    return jload(STATE, {}).get("sigs", {}).get(key) == sig, sig


def remember(key, sig):
    st = jload(STATE, {"playlists": {}})
    st.setdefault("sigs", {})[key] = sig
    jsave(STATE, st)


def week_start(picks, week):
    if week:
        return week
    weeks = sorted({p["week"] for p in picks if p.get("week") and p["week"] != "bonus" and p["week"] <= str(dt.date.today())})
    if not weeks:
        sys.exit("No weekly batch has started yet.")
    return weeks[-1]


def cmd_sync_week(a):
    picks = jload(HOME / "picks.json", [])
    wk = week_start(picks, a.week)
    ov = jload(STATE, {}).get("overrides", {})
    songs = sorted((p for p in picks if p.get("week") == wk and p["kind"] == "song" and not p.get("replaced_by")
                    and p.get("status") not in ("known", "skipped")), key=lambda p: p["date"])
    albums = [p for p in picks if p.get("week") == wk and p["kind"] == "album" and not p.get("replaced_by")
              and p.get("status") not in ("known", "skipped")]
    uris, report = [], []
    for p in songs:
        uri, label, seen = (ov[p["id"]], "(manual override)", []) if p["id"] in ov else find_track(p)
        report.append((p, uri, label, seen))
        if uri:
            uris.append(uri)
    print(f"Week of {wk}: {len(songs)} songs")
    for p, uri, label, seen in report:
        print(f'  {p["date"]} [{p["tier"]}] {p["artist"]} - {p["title"]}: ' + (f"MATCHED {label}" if uri else "NOT FOUND (not added)"))
        if not uri and seen:
            print("      closest results:\n        " + "\n        ".join(dict.fromkeys(seen[:5])))
    album_info = None
    if albums:
        p = albums[0]
        if p["id"] in ov and ov[p["id"]].startswith("spotify:album:"):
            alb_id, alb_name = ov[p["id"]].split(":")[-1], p["title"]
        else:
            alb_id, alb_name, seen = find_album(p)
        print(f'  Album [{p["tier"]}] {p["artist"]} - {p["title"]}: ' + (f"MATCHED {alb_name}" if alb_id else "NOT FOUND"))
        if not alb_id and seen:
            print("      closest results:\n        " + "\n        ".join(dict.fromkeys(seen[:5])))
        album_info = (p, alb_id)
    if a.dry_run:
        print("Dry run: nothing written to Spotify.")
        return
    if uris:
        tiers = ", ".join(f'{p["date"][5:]} {p["tier"]}' for p in songs)
        pid, url = ensure_playlist(f"week:{wk}", f"Music Scout · Week of {wk}",
                                   f"Song of the day, in order. Tiers: {tiers}. Built by Music Scout.")
        same, sig = unchanged(f"week:{wk}", uris)
        if same and not a.force:
            print(f"Weekly playlist already up to date (your own edits are left alone): {url}")
        else:
            put_items(pid, uris)
            remember(f"week:{wk}", sig)
            print(f"Playlist updated ({len(uris)} tracks): {url}")
        if a.evergreen:
            st = jload(STATE, {"playlists": {}})
            done = set(st.get("evergreen_added", []))
            new = [u for u in uris if u not in done]
            epid, eurl = ensure_playlist("evergreen", "Music Scout · All picks", "Every Music Scout song, newest week last. Download this once and new songs download automatically.")
            if new:
                add_items(epid, new)
            st = jload(STATE, {"playlists": {}})
            st["evergreen_added"] = sorted(done | set(new))
            jsave(STATE, st)
            print(f"Evergreen playlist (+{len(new)} new): {eurl}")
    if album_info and album_info[1]:
        p, alb_id = album_info
        tracks = album_track_uris(alb_id)
        pid, url = ensure_playlist(f"album:{wk}", f'Music Scout · Album: {p["title"]} - {p["artist"]}',
                                   f'Album of the week ({p["tier"]}): {p["title"]} by {p["artist"]}, {p["year"]}. Built by Music Scout.')
        same, sig = unchanged(f"album:{wk}", tracks)
        if same and not a.force:
            print(f"Album playlist already up to date: {url}")
        else:
            put_items(pid, tracks)
            remember(f"album:{wk}", sig)
            print(f"Album playlist updated ({len(tracks)} tracks): {url}")
        if a.save_album:
            try:
                api("PUT", "/me/albums", None, {"ids": alb_id})
            except ApiError:
                try:
                    api("PUT", "/me/library", None, {"uris": f"spotify:album:{alb_id}"})
                except ApiError as e:
                    print(f"Could not save album to library: {e}")
                    return
            print("Album saved to your library.")


def cmd_sync_bonus(a):
    picks = jload(HOME / "picks.json", [])
    ov = jload(STATE, {}).get("overrides", {})
    songs = [p for p in picks if p.get("bonus") and p["kind"] == "song" and not p.get("replaced_by") and p.get("status") not in ("known", "skipped")]
    uris = []
    for p in sorted(songs, key=lambda p: p["date"]):
        uri, label, seen = (ov[p["id"]], "(manual override)", []) if p["id"] in ov else find_track(p)
        print(f'  {p["artist"]} - {p["title"]}: ' + (f"MATCHED {label}" if uri else "NOT FOUND"))
        if uri:
            uris.append(uri)
    if a.dry_run or not uris:
        return
    pid, url = ensure_playlist("bonus", "Music Scout · Bonus picks", "On-demand extras from Music Scout.")
    put_items(pid, uris)
    print(f"Bonus playlist updated ({len(uris)} tracks): {url}")


def cmd_override(a):
    st = jload(STATE, {"playlists": {}})
    st.setdefault("overrides", {})[a.id] = a.uri
    jsave(STATE, st)
    print(f"Saved override for {a.id}.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("setup"); s.add_argument("client_id"); s.set_defaults(f=cmd_setup)
    sp.add_parser("auth").set_defaults(f=cmd_auth)
    sp.add_parser("status").set_defaults(f=cmd_status)
    s = sp.add_parser("sync-week"); s.add_argument("--week"); s.add_argument("--dry-run", action="store_true")
    s.add_argument("--save-album", action="store_true"); s.add_argument("--evergreen", action="store_true")
    s.add_argument("--force", action="store_true", help="rewrite playlists even if nothing changed"); s.set_defaults(f=cmd_sync_week)
    s = sp.add_parser("sync-bonus"); s.add_argument("--dry-run", action="store_true"); s.set_defaults(f=cmd_sync_bonus)
    s = sp.add_parser("override"); s.add_argument("id"); s.add_argument("uri"); s.set_defaults(f=cmd_override)
    a = ap.parse_args()
    try:
        a.f(a)
    except ApiError as e:
        sys.exit(f"Spotify API error: {e}")


if __name__ == "__main__":
    main()
