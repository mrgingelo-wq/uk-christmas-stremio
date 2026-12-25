"""Builds a static Stremio addon from titles.json using Cinemeta.
Run by GitHub Actions; writes manifest.json, catalog/ and meta/."""
import json, os, re, time, urllib.parse, urllib.request

BASE = "https://v3-cinemeta.strem.io"
FESTIVE = re.compile(r"christmas|xmas|noel|nativity|santa", re.I)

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

def search(kind, name, year):
    q = urllib.parse.quote(name)
    metas = get(f"/catalog/{kind}/top/search={q}.json").get("metas", [])
    def norm(s): return re.sub(r"[^a-z0-9]", "", (s or "").lower().replace("&", "and"))
    for m in metas:
        if str(m.get("releaseInfo", "")).startswith(str(year)) and norm(m.get("name")) == norm(name):
            return m
    for m in metas:
        if str(m.get("releaseInfo", "")).startswith(str(year)):
            return m
    for m in metas:
        if norm(m.get("name")) == norm(name):
            return m
    return metas[0] if metas else None

def festive(v):
    if FESTIVE.search(v.get("name") or v.get("title") or ""):
        return True
    d = (v.get("released") or v.get("firstAired") or "")[:10]
    if len(d) == 10:
        mo, day = int(d[5:7]), int(d[8:10])
        return (mo == 12 and day >= 20) or (mo == 1 and day == 1)
    return False

def slug(s): return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

def write(path, data):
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
    eps = [v for v in full.get("videos", []) if festive(v)]
    eps.sort(key=lambda v: (v.get("released") or ""))
    label = full.get("name") or t["name"]
    if t["name"] == "Doctor Who":
        label = f"Doctor Who ({t['year']})"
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
    m = search("movie", t["name"], t["year"])
    if not m:
        m = search("series", t["name"], t["year"])
        kind = "series"
    else:
        kind = "movie"
    if not m:
        report.append(f"NOT FOUND film: {t['name']} ({t['year']})"); continue
    film_items.append({"id": m["id"], "type": kind, "name": m.get("name"), "poster": m.get("poster")})
    report.append(f"OK film {t['name']} ({t['year']}) -> {m.get('name')} {m.get('releaseInfo')} {m['id']} [{kind}]")

movies = [f for f in film_items if f["type"] == "movie"]
extra_series = [f for f in film_items if f["type"] == "series"]

write("catalog/series/ukxmas-specials.json", {"metas": series_items + extra_series})
write("catalog/movie/ukxmas-films.json", {"metas": movies})
write("manifest.json", {
    "id": "community.ukchristmas.mrgingelo",
    "version": "1.0." + time.strftime("%Y%m%d%H%M"),
    "name": "UK Christmas Telly",
    "description": "Classic British Christmas TV specials, Wallace & Gromit, The Snowman and the films the family gathers round for.",
    "resources": ["catalog", {"name": "meta", "types": ["series"], "idPrefixes": ["ukxmas-"]}],
    "types": ["series", "movie"],
    "idPrefixes": ["ukxmas-"],
    "catalogs": [
        {"type": "series", "id": "ukxmas-specials", "name": "UK Christmas TV specials"},
        {"type": "movie", "id": "ukxmas-films", "name": "UK Christmas films & shorts"},
    ],
    "behaviorHints": {"configurable": False},
})
open("report.txt", "w").write("\n".join(report) + "\n")
print("\n".join(report))
