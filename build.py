"""Builds a static Stremio addon from titles.json using Cinemeta.
Run by GitHub Actions; writes manifest.json, catalog/ and meta/."""
import json, os, re, time, urllib.parse, urllib.request

BASE = "https://v3-cinemeta.strem.io"
FESTIVE = re.compile(r"christmas|xmas|noel|nativity|santa|new year|hogmanay|festive|yule|auld lang", re.I)

def get(path):
    url = BASE + path
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "uk-christmas-stremio"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:
            print("retry", url, e)
            time.sleep(2 + attempt * 2)
    return {}

def norm(s): return re.sub(r"[^a-z0-9]", "", (s or "").lower().replace("&", "and"))

def year_of(m):
    y = re.match(r"\d{4}", str(m.get("releaseInfo") or m.get("year") or ""))
    return int(y.group()) if y else None

def search(kind, name, year, alts=(), strict=False):
    names = [name] + list(alts)
    best = None
    for n in names:
        metas = get(f"/catalog/{kind}/top/search={urllib.parse.quote(n)}.json").get("metas", [])
        for m in metas:
            y, mn = year_of(m), norm(m.get("name"))
            yr_ok = y is not None and abs(y - year) <= 1
            nm_ok = any(norm(x) and (norm(x) in mn or mn in norm(x)) for x in names) and len(mn) > 2
            if yr_ok and nm_ok:
                if norm(m.get("name")) in [norm(x) for x in names] and y == year:
                    return m
                best = best or m
        if best:
            return best
    if strict:
        return None
    for n in names:
        metas = get(f"/catalog/{kind}/top/search={urllib.parse.quote(n)}.json").get("metas", [])
        for m in metas:
            if year_of(m) == year:
                return m
    return None

JUNK = re.compile(r"doctor who extra|best of|farewell to|compilation|comedy classic|classics|lost tapes|story of|world of|unintelligent design|new kind of hero|ghost story for christmas|rover advert|lockdown|blooper|outtake|behind|interview|q&a|bfi|proms|making of|tribute|text santa|comic relief|bafta|connections|fundrais|moments|extended", re.I)

def festive(v):
    title = v.get("name") or v.get("title") or ""
    if JUNK.search(title):
        return False
    if (v.get("released") or "").startswith("1970-01-01"):
        return False
    if FESTIVE.search(v.get("name") or v.get("title") or ""):
        return True
    d = (v.get("released") or v.get("firstAired") or "")[:10]
    if len(d) == 10:
        mo, day = int(d[5:7]), int(d[8:10])
        return (mo == 12 and day >= 18) or (mo == 1 and day <= 3)
    return False

def slug(s): return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

def write(path, data):
    if isinstance(data, dict) and (path.startswith("catalog/") or path.startswith("meta/")):
        data = {**data, "cacheMaxAge": 300, "staleRevalidate": 300}
    if os.path.dirname(path): os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False)

titles = json.load(open("titles.json"))
report = []
series_items, film_items = [], []

for t in titles["specials"]:
    m = search("series", t["name"], t["year"])
    if not m:
        report.append(f"NOT FOUND series: {t['name']} ({t['year']})"); continue
    full = get(f"/meta/series/{m['id']}.json").get("meta", {})
    os.makedirs("dump", exist_ok=True)
    with open(f"dump/{slug(t['name'])}-{t['year']}.txt", "w") as df:
        for v in sorted(full.get("videos", []), key=lambda v: (v.get("released") or "")):
            df.write(f"S{v.get('season')}E{v.get('episode') or v.get('number')}|{(v.get('released') or '')[:10]}|{v.get('name') or v.get('title')}|{v.get('id')}\n")
    if t.get("episodes"):
        wanted = {norm(x): x for x in t["episodes"]}
        eps = [v for v in full.get("videos", []) if norm(v.get("name") or v.get("title")) in wanted]
        found = {norm(v.get("name") or v.get("title")) for v in eps}
        for k, x in wanted.items():
            if k not in found:
                report.append(f"MISSING in Cinemeta: {t['name']} - {x}")
        for x in t.get("extra", []):
            eps.append({"id": f"{m['id']}:{x['season']}:{x['episode']}", "name": x["title"],
                        "season": x["season"], "episode": x["episode"],
                        "released": x["released"] + "T00:00:00.000Z", "manual": True})
    else:
        eps = [v for v in full.get("videos", []) if festive(v)]
    eps.sort(key=lambda v: (v.get("released") or ""))
    label = full.get("name") or t["name"]
    if t["name"] == "Doctor Who":
        label = f"Doctor Who ({t['year']})"
    if t["name"] == "The Morecambe & Wise Show":
        label = "Morecambe & Wise (BBC)" if t["year"] == 1968 else "Morecambe & Wise (ITV)"
    if not eps:
        series_items.append({"id": m["id"], "type": "series", "name": label, "poster": m.get("poster")})
        report.append(f"NO SPECIALS FOUND, whole series used: {label} {m['id']}"); continue
    cid = "ukxmas-" + slug(label)
    videos = []
    for v in eps:
        videos.append({
            "id": v["id"], "title": v.get("name") or v.get("title") or "Christmas special",
            "season": v.get("season"), "episode": v.get("episode") or v.get("number"),
            "released": v.get("released") or v.get("firstAired"),
            "thumbnail": v.get("thumbnail"), "overview": v.get("overview") or v.get("description"),
        })
    meta = {
        "id": cid, "type": "series", "name": f"{label}: Christmas specials",
        "poster": full.get("poster") or m.get("poster"), "background": full.get("background"),
        "logo": full.get("logo"), "description": f"The Christmas and festive episodes of {label}.",
        "genres": full.get("genres"), "releaseInfo": full.get("releaseInfo"), "videos": videos,
    }
    write(f"meta/series/{cid}.json", {"meta": meta})
    series_items.append({"id": cid, "type": "series", "name": meta["name"], "poster": meta["poster"],
                         "description": meta["description"]})
    report.append(f"OK {label} {m['id']}: {len(videos)} specials -> " +
                  "; ".join(f"S{v['season']}E{v['episode']} {v['title']} ({(v['released'] or '')[:10]})" for v in videos))

for t in titles["films"]:
    if t.get("id"):
        film_items.append({"id": t["id"], "type": "movie", "name": t["name"], "group": t.get("group"), "year": t.get("year"),
                           "poster": f"https://images.metahub.space/poster/small/{t['id']}/img"})
        report.append(f"OK film {t['name']} -> pinned {t['id']}"); continue
    kind = "movie"
    m = search("movie", t["name"], t["year"], t.get("alts", []), strict=True)
    if not m:
        m = search("series", t["name"], t["year"], t.get("alts", []), strict=True)
        kind = "series"
    if not m:
        report.append(f"SKIPPED film (no confident match): {t['name']} ({t['year']})"); continue
    film_items.append({"id": m["id"], "type": kind, "name": m.get("name"), "poster": m.get("poster"), "group": t.get("group"), "year": t.get("year")})
    report.append(f"OK film {t['name']} ({t['year']}) -> {m.get('name')} {m.get('releaseInfo')} {m['id']} [{kind}]")

groups = []
for f in film_items:
    if f.get("group") and f["group"] not in groups:
        groups.append(f["group"])
group_cats = []
collection_tiles = {}
for g in groups:
    gid = "ukxmas-" + slug(g)
    members = sorted([f for f in film_items if f.get("group") == g], key=lambda f: f.get("year") or 0)
    lines = "\n".join(f"{i+1}. {f['name']}" for i, f in enumerate(members))
    videos = []
    for i, f in enumerate(members):
        link = f"stremio:///detail/{f['type']}/{f['id']}/{f['id']}"
        vid = f"{gid}-{i+1}"
        stream = {"name": "Open film", "title": f"Go to {f['name']}", "externalUrl": link}
        write(f"stream/series/{vid}.json", {"streams": [stream]})
        videos.append({"id": vid, "title": f["name"], "season": 1, "episode": i + 1,
                       "released": f"{f.get('year') or 2000}-01-01T00:00:00.000Z",
                       "thumbnail": (f.get("poster") or "").replace("/poster/small/", "/background/medium/"),
                       "overview": f"Tap, then 'Open film' to go to {f['name']}.",
                       "streams": [stream]})
    meta = {
        "id": gid, "type": "series", "name": f"{g} collection",
        "poster": members[0].get("poster"),
        "background": (members[0].get("poster") or "").replace("/poster/small/", "/background/medium/"),
        "description": f"{len(members)} films. Tap one, then 'Open film' to go to its page.",
        "videos": videos,
    }
    write(f"meta/series/{gid}.json", {"meta": meta})
    collection_tiles[g] = {"id": gid, "type": "series", "name": meta["name"], "poster": meta["poster"]}
movies = []
for f in film_items:
    if f["type"] != "movie":
        continue
    if f.get("group"):
        tile = collection_tiles.pop(f["group"], None)
        if tile:
            movies.append(tile)
    else:
        movies.append({k: v for k, v in f.items() if k != "group"})
extra_series = [{k: v for k, v in f.items() if k != "group"} for f in film_items if f["type"] == "series" and not f.get("group")]

write("catalog/series/ukxmas-specials.json", {"metas": series_items + extra_series})
write("catalog/movie/ukxmas-films.json", {"metas": movies})
write("manifest.json", {
    "id": "community.ukchristmas.mrgingelo",
    "version": "1.0." + time.strftime("%Y%m%d%H%M"),
    "name": "UK Christmas Telly",
    "description": "Classic British Christmas TV specials, Wallace & Gromit, The Snowman and the films the family gathers round for.",
    "resources": ["catalog", {"name": "meta", "types": ["series", "movie"], "idPrefixes": ["ukxmas-"]}, {"name": "stream", "types": ["series"], "idPrefixes": ["ukxmas-"]}],
    "types": ["series", "movie"],
    "idPrefixes": ["ukxmas-"],
    "catalogs": [
        {"type": "series", "id": "ukxmas-specials", "name": "UK Christmas TV specials"},
        {"type": "movie", "id": "ukxmas-films", "name": "UK Christmas films & shorts"},
    ] + group_cats,
    "behaviorHints": {"configurable": False},
})
open("report.txt", "w").write("\n".join(report) + "\n")
print("\n".join(report))
