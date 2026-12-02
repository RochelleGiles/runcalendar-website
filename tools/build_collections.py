#!/usr/bin/env python3
"""Generate runcalendar.com/collections/… and /race/… from the live catalogue.

Run from the repo root:  python3 Tools/website/build_collections.py
Writes into website/ (the source of truth); sync to the deploy clone after.
Reads Supabase over the public anon REST endpoint — published rows only.
"""
import json, re, html, datetime, os, sys, urllib.request, urllib.parse, collections

REST = "https://rteqvslwxgsgvccrgtzg.supabase.co/rest/v1"
ANON = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InJ0ZXF2c2x3eGdzZ3ZjY3JndHpnIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NDM2NDExOTUsImV4cCI6MjA1OTIxNzE5NX0.9nS2ATC2p2bfruWNhKylrIPamtYfnb6hTSyv5GC5Ksw"
SITE = "https://runcalendar.com"
STORE = "https://apps.apple.com/app/apple-store/id6726998429?pt=2876806&mt=8&ct="
ROOT = os.environ.get("SITE_ROOT") or os.path.join(os.path.dirname(__file__), "..", "..", "website")
TODAY = datetime.date.today()
TAGLINE = "Save a race and RunCalendar tells you the morning entries open."      # was "Your next race, seen from above." until 30 Nov 2026 (owner): the site says one thing now

CC = {"US": ("us", "United States", "the United States", "en-US"), "AU": ("au", "Australia", "Australia", "en-AU"),
      "ZA": ("za", "South Africa", "South Africa", "en-ZA"), "GB": ("uk", "United Kingdom", "the UK", "en-GB"),
      "CA": ("ca", "Canada", "Canada", "en-CA"), "IE": ("ie", "Ireland", "Ireland", "en-IE"),
      "NZ": ("nz", "New Zealand", "New Zealand", "en-NZ")}  # owner order 2026-09-17: the download markets
HOME_EXCLUDE = {"great-10ks"}
MOOD_ORDER = ["world-marathon-majors", "flat-friendly", "chasing-a-pb", "pink-runs", "american-fall-classics",
              "beach-coast", "trail-escapes", "worth-the-flight", "big-city-halves", "great-10ks", "trails-worth-the-trip",
              "winter-sun", "run-europe", "race-guides"]  # globals = owner's tile order 2026-09-20 (db-requests 149e)

def get(path):
    req = urllib.request.Request(REST + path, headers={"apikey": ANON, "Authorization": "Bearer " + ANON})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())

def esc(s): return html.escape(s or "", quote=True)

def when(d, confirmed):
    dt = datetime.date.fromisoformat(d)
    return (dt.strftime("%-d"), dt.strftime("%b"), dt.strftime("%Y")) if confirmed else ("", dt.strftime("%b"), dt.strftime("%Y"))

NAMES = {"42.2": "Marathon", "42.195": "Marathon", "21.1": "Half marathon", "21.0975": "Half marathon", "10": "10K", "5": "5K",
         "16.1": "10 miles", "8": "5 miles", "8.0": "5 miles", "8.1": "5 miles", "12": "12K", "15": "15K", "50": "50K", "80.5": "50 miles", "160.9": "100 miles", "161": "100 miles", "100": "100K"}
def distances(summary):
    if not summary: return ""
    s = summary.strip()
    m = re.match(r"^(.*?)\s*(k|km|mi)$", s)
    unit = "km"
    if m: s, unit = m.group(1), ("mi" if m.group(2) == "mi" else "km")
    parts = [p.strip() for p in re.split(r"\s*/\s*", s)]
    out = []
    for p in parts:
        if unit == "km" and p in NAMES: out.append(NAMES[p])
        else: out.append(p + (" km" if unit == "km" else " mi"))
    return " · ".join(out)

def mood_of(c):
    slug = c["slug"]; countries = c.get("countries")
    if not countries: return None, slug
    iso = countries[0]
    suffix = "-" + iso.lower()
    mood = slug[:-len(suffix)] if slug.endswith(suffix) else slug
    return iso, mood

def page_path(c):
    if c["slug"] == "race-guides": return "/guides/"      # the guides hub (build_guides.py) replaced this collection's page, 2026-11-10
    iso, mood = mood_of(c)
    return f"/collections/{CC[iso][0]}/{mood}/" if iso else f"/collections/{mood}/"

def head(title, desc, canonical, lang="en", extra="", noindex=False, ld=None, og_image=None):
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{SITE}{canonical}">
{'<meta name="robots" content="noindex,follow">' if noindex else ''}
<link rel="icon" href="/assets/appicon-64.png" type="image/png">
<link rel="apple-touch-icon" href="/assets/appicon-180.png">
<meta property="og:type" content="website">
<meta property="og:site_name" content="RunCalendar">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{SITE}{canonical}">
<meta property="og:image" content="{esc(og_image or SITE + '/assets/og.jpg')}">
<link href="https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:ital,wght@0,400..900;1,400&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/_shared.css">
{('<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False) + '</script>') if ld else ''}
<style>{extra}</style>
</head>
<body>
<nav><div class="wrap navin">
  <a class="brand" href="/"><span class="mark"></span>RunCalendar</a>
  <div class="navlinks"><a href="/races/">Races</a><a href="/opening-this-week/">Opening this week</a><a href="/collections/">Collections</a><a href="/guides/">Race guides</a><a href="/entry-alerts/">For organisers</a><a href="/add-event/">Add your event</a><a class="navcta" href="/#download">Get the app</a></div>
</div></nav>
"""

FOOT = """<footer><div class="wrap fin">
  <div>© 2026 RunCalendar · Net Project Limited</div>
  <div class="flinks"><a href="/races/">Races</a><a href="/opening-this-week/">Opening this week</a><a href="/collections/">Collections</a><a href="/guides/">Race guides</a><a href="/add-event/">Add your event</a><a href="/entry-alerts/">For organisers</a><a href="/about/">About</a><a href="/contact/">Contact</a><a href="/privacy/">Privacy</a><a href="/terms/">Terms</a></div>
</div></footer>
<script>
(function(){
  // not on an iPhone (owner, 1 Dec 2026): "Save in RunCalendar" reads "See race"; the link lands on the race page's email box
  var ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  if (ios) return;
  document.querySelectorAll('a.save[data-alt]').forEach(function(a){
    a.href = a.getAttribute('data-alt'); a.textContent = a.getAttribute('data-altlabel'); a.classList.add('see');
  });
})();
</script>
</body></html>
"""

CSS_COLLECTION = """
.closecard{display:flex;align-items:center;justify-content:space-between;gap:24px 32px;flex-wrap:wrap;padding:26px 30px;border:1px solid #BFE4D6}
.closecard .tx{flex:1;min-width:250px}
.closecard .tx b{display:block;font-size:26px;font-weight:800;letter-spacing:-.03em;line-height:1.1;color:var(--ink)}.closecard .tx b span{color:var(--green)}
.closecard .tx p{font-size:15.5px!important;line-height:1.6;color:var(--greenDeep);font-weight:600;margin-top:8px!important}
.closecard .get{text-align:center}
.closecard .lock{display:flex;gap:10px;align-items:center;justify-content:center}
.closecard .lock img{display:block;height:52px;width:auto}.closecard .lock > img{width:52px;border-radius:12px}
.closecard small{display:block;font-size:12.5px;font-weight:600;color:var(--muted);margin-top:8px}
@media(max-width:720px){.closecard{padding:22px 20px}.closecard .tx b{font-size:23px}.closecard .get{width:100%}}
.tintcard.closecard{background:var(--greenTint);border-radius:16px;margin-top:30px}
.crumbs{font-size:13px;font-weight:600;color:var(--muted);padding-top:22px;max-width:760px;margin:0 auto}
.crumbs a{color:var(--secondary);text-decoration:none}.crumbs span{margin:0 6px;color:var(--hairline)}
.pagehead{padding-top:22px}
.eyebrow{font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--greenDeep);margin-bottom:12px}
.hero{max-width:760px;margin:26px auto 0;aspect-ratio:16/9;border-radius:16px;overflow:hidden;background:var(--surface)}
.hero img{width:100%;height:100%;object-fit:cover;display:block}
.count{font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin:34px 0 4px}
ul.races{list-style:none}
.race{display:grid;grid-template-columns:64px 1fr auto;gap:18px;align-items:start;padding:20px 0;border-top:1px solid var(--hairline)}
.race:first-child{border-top:0}
.d{text-align:center;line-height:1.05;padding-top:2px}
.d b{display:block;font-size:26px;font-weight:800;letter-spacing:-.02em;color:var(--ink)}
.d span{display:block;font-size:12.5px;font-weight:700;color:var(--secondary);margin-top:3px}
.d .y{font-size:11px;font-weight:600;color:var(--muted)}
.d.prov b{font-size:18px;padding-top:6px}
.race h3{font-size:18px;font-weight:800;letter-spacing:-.015em;line-height:1.2}
.race h3 a{color:inherit;text-decoration:none}.race h3 a:hover{color:var(--greenDeep)}
.meta{font-size:13.5px;font-weight:600;color:var(--secondary);margin-top:4px}
.hook{font-size:14.5px;line-height:1.55;color:var(--greenDeep);font-style:italic;margin-top:6px!important}
.acts{padding-top:2px}
.save{background:var(--green);color:#fff;font-weight:700;font-size:13px;padding:9px 14px;border-radius:99px;text-decoration:none;white-space:nowrap;display:inline-block}
.save:hover{background:var(--greenDeep)}
.save.see{background:var(--surface);color:var(--ink)}.save.see:hover{background:var(--hairline)}
.more{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.more a{font-size:13.5px;font-weight:700;color:var(--greenDeep);background:var(--greenTint);padding:8px 13px;border-radius:99px;text-decoration:none}
.dl{display:flex;align-items:center;gap:18px;flex-wrap:wrap}
.dl .btn{background:var(--ink);color:#fff;font-weight:700;padding:11px 18px;border-radius:99px;text-decoration:none;font-size:14px;white-space:nowrap}
.fine{font-size:12.5px;color:var(--muted);margin-top:22px!important}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:16px;margin-top:14px}
.ccard{border:1px solid var(--hairline);border-radius:16px;overflow:hidden;text-decoration:none;color:inherit;background:#fff;display:block}
.ccard .ph{aspect-ratio:16/9;background:var(--surface)}.ccard .ph img{width:100%;height:100%;object-fit:cover;display:block}
.ccard .cb{padding:12px 14px 14px}.ccard h3{font-size:16px;font-weight:800;letter-spacing:-.01em}
.ccard .cs{font-size:13px;color:var(--secondary);margin-top:3px}.ccard .cn{font-size:12px;font-weight:700;color:var(--greenDeep);margin-top:8px}
.content.wide{max-width:1120px}
@media(max-width:720px){.race{grid-template-columns:52px 1fr}.acts{grid-column:2}.d b{font-size:22px}}
"""

def write(path, content):
    full = os.path.join(ROOT, path.strip("/"), "index.html") if path.endswith("/") else os.path.join(ROOT, path.strip("/"))
    os.makedirs(os.path.dirname(full), exist_ok=True)
    open(full, "w").write(content)

def race_href(e, from_token): return f"/race/{e['slug']}/?from={from_token}"

def collection_page(c, evs, siblings, all_by_slug):
    iso, mood = mood_of(c)
    cc, cname, cin, lang = CC[iso] if iso else (None, None, None, "en")
    path = page_path(c); token = f"web-{cc}-{mood}" if iso else f"web-{mood}"
    title = f"{c['title']} — {c['subtitle']} | RunCalendar" if c.get("subtitle") else f"{c['title']} | RunCalendar"
    desc = (c.get("description") or c.get("subtitle") or c["title"])
    if len(desc) > 155: desc = desc[:152].rsplit(" ", 1)[0] + "…"
    rows = []
    for e in evs:
        day, mon, yr = when(e["next_event_date"], e["next_date_confirmed"])
        date_html = f'<div class="d"><b>{day}</b><span>{mon}</span><span class="y">{yr}</span></div>' if day else f'<div class="d prov"><b>{mon}</b><span class="y">{yr}</span></div>'
        place = esc(e["city_name"] or "")
        if e.get("state_code") and e["country"] in ("US", "AU", "CA"): place += ", " + esc(e["state_code"])
        elif e.get("state_name") and e["state_name"].lower() != (e["city_name"] or "").lower(): place += ", " + esc(e["state_name"])
        if not iso: place += ", " + esc(e["country_name"] or "")
        dist = distances(e.get("distance_summary"))
        hook = f'<p class="hook">{esc(e["hook"])}</p>' if e.get("hook") else ""
        href = race_href(e, token)
        rows.append(f'''<li class="race">
  {date_html}
  <div class="t"><h3><a href="{href}">{esc(e["name"])}</a></h3><div class="meta">{place}{(" · " + esc(dist)) if dist else ""}</div>{hook}</div>
  <div class="acts"><a class="save" href="{href}" data-alt="{href}#email" data-altlabel="See race">Save in RunCalendar</a></div>
</li>''')
    crumbs = f'<a href="/collections/">Collections</a><span>›</span>' + (f'<a href="/collections/{cc}/">{esc(cname)}</a><span>›</span>' if iso else "") + esc(c["title"])
    ld = {"@context": "https://schema.org", "@type": "ItemList", "name": c["title"] + (f" — {c['subtitle']}" if c.get("subtitle") else ""),
          "url": SITE + path, "numberOfItems": len(evs),
          "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": SITE + f"/race/{e['slug']}/", "item": {"@type": "SportsEvent", "name": e["name"], "startDate": e["next_event_date"], "endDate": e["next_event_date"], "sport": "Running",
                 "eventStatus": "https://schema.org/EventScheduled", "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
                 "description": e.get("hook") or f"{e['name']} in {e['city_name'] or e['country_name']}.",
                 "url": SITE + f"/race/{e['slug']}/",
                 **({"organizer": {"@type": "Organization", "name": e["name"], "url": e["website"]}} if e.get("website") else {}),
                 "location": {"@type": "Place", "name": e["city_name"], "address": {"@type": "PostalAddress", "addressLocality": e["city_name"], "addressCountry": e["country"]}}}} for i, e in enumerate(evs)]}
    more = "".join(f'<a href="{page_path(s)}">{esc(s["title"])}</a>' for s in siblings if s["slug"] != c["slug"])
    heading = f"{esc(c['title'])}" if iso is None else f"{esc(c['title'])}"
    eyebrow = f"Collection · {esc(cname)}" if iso else "Collection · Worldwide"
    body = head(title, desc, path, lang, CSS_COLLECTION, ld=ld, og_image=c.get("hero_image_url")) + f"""
<div class="wrap">
  <div class="crumbs">{crumbs}</div>
  <div class="pagehead">
    <div class="eyebrow">{eyebrow}</div>
    <h1>{heading}</h1>
    <p class="sub">{esc(c.get("subtitle") or "")}{". " if c.get("subtitle") and c.get("description") else ""}{esc(c.get("description") or "")}</p>
  </div>
  {f'<div class="hero"><img src="{esc(c["hero_image_url"])}" alt="{esc(c["title"])}"></div>' if c.get("hero_image_url") else ""}
</div>

<div class="content">
  <div class="count">{len(evs)} races · in date order</div>
  <ul class="races">
{chr(10).join(rows)}
  </ul>

  <h2>More collections{(" in " + esc(cin)) if iso else ""}</h2>
  <div class="more">{more}</div>

  {closing_card(f"{token}", "Save any of these to your season in RunCalendar and hear the morning entries open.")}

  <p class="fine">A confirmed date shows its day; a provisional one shows only its month, because we won't claim a day we don't have. This list is edited by RunCalendar and updated as the calendar moves. Last updated {TODAY.strftime("%-d %B %Y")}.</p>
</div>

""" + FOOT
    write(path, body)
    return path

def race_page(e, cols):
    day, mon, yr = when(e["next_event_date"], e["next_date_confirmed"])
    date_txt = f"{day} {mon} {yr}" if day else f"{mon} {yr}"
    place = e["city_name"] or ""
    if e.get("state_name") and e["state_name"].lower() != place.lower(): place += ", " + e["state_name"]
    place += ", " + (e["country_name"] or "")
    dist = distances(e.get("distance_summary"))
    title = f"{e['name']} — {date_txt} | RunCalendar"
    desc = (e.get("hook") or f"{e['name']} in {place}.") + " Save it to your season in RunCalendar."
    back = "".join(f'<a href="{page_path(c)}">{esc(c["title"])}</a>' for c in cols)
    body = head(title, desc, f"/race/{e['slug']}/", "en", CSS_COLLECTION + """
.racehead{max-width:760px;margin:0 auto;padding-top:40px}
.racehead .when{font-size:13px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--greenDeep)}
.racehead h1{font-size:40px;font-weight:800;letter-spacing:-.03em;line-height:1.08;margin-top:8px}
.racehead .place{font-size:16px;color:var(--secondary);font-weight:600;margin-top:8px}
.racehead .hook{font-size:17px;margin-top:14px!important}
.open{display:inline-block;background:var(--green);color:#fff;font-weight:800;font-size:16px;padding:14px 22px;border-radius:14px;text-decoration:none;margin-top:26px}
.open:hover{background:var(--greenDeep)}
.small{font-size:13px;color:var(--muted);margin-top:12px}
@media(max-width:720px){.racehead h1{font-size:30px}}
""", noindex=True) + f"""
<div class="wrap">
  <div class="crumbs"><a href="/collections/">Collections</a><span>›</span>{esc(e["name"])}</div>
  <div class="racehead">
    <div class="when">{esc(date_txt)}{(" · " + esc(dist)) if dist else ""}</div>
    <h1>{esc(e["name"])}</h1>
    <div class="place">{esc(place)}</div>
    {f'<p class="hook">{esc(e["hook"])}</p>' if e.get("hook") else ""}
    <a class="open" id="open" href="{STORE}web-race">Open in RunCalendar</a>
    <p class="small">Opens the race in the app if you have it, or the App Store if you don't. {TAGLINE}</p>
  </div>
</div>
<div class="content">
  <h2>In these collections</h2>
  <div class="more">{back}</div>
</div>
<script>
(function(){{
  var from = new URLSearchParams(location.search).get('from');
  var store = "{STORE}" + (from ? from : "web-race");
  var btn = document.getElementById('open'); btn.href = store;
  var deep = "runcalendar://event/{e['id']}";
  var ios = /iPhone|iPad|iPod/.test(navigator.userAgent);
  if (ios) {{
    var f = document.createElement('iframe'); f.style.display = 'none'; f.src = deep; document.body.appendChild(f);
    setTimeout(function(){{ if (!document.hidden) location.replace(store); }}, 1500);
  }}
}})();
</script>
""" + FOOT
    write(f"/race/{e['slug']}/", body)

def card(c, n):
    ph = f'<div class="ph"><img loading="lazy" src="{esc(c["hero_image_url"])}" alt=""></div>' if c.get("hero_image_url") else '<div class="ph"></div>'
    return f'<a class="ccard" href="{page_path(c)}">{ph}<div class="cb"><h3>{esc(c["title"])}</h3><div class="cs">{esc(c.get("subtitle") or "")}</div><div class="cn">{n} {"guides" if c["slug"] == "race-guides" else "races"} ›</div></div></a>'

def hub(cols, counts):
    globals_ = [c for c in cols if not c.get("countries")]
    by_iso = collections.defaultdict(list)
    for c in cols:
        if c.get("countries"): by_iso[c["countries"][0]].append(c)
    sections = "".join(f'<h2 id="{CC[iso][0]}">{esc(CC[iso][1])}</h2><div class="hubgrid">{"".join(home_tile(c, counts[c["id"]]) for c in by_iso[iso])}</div>' for iso in ["US", "AU", "ZA", "GB", "CA", "IE", "NZ"] if by_iso.get(iso))
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Race collections", "url": SITE + "/collections/"}
    body = head("Race collections — flat and fast, beach, trail, first races and more | RunCalendar",
                "Hand-edited lists of running races by country: flat and fast courses for a PB, beach and coast runs, trail escapes, friendly first finish lines, the pink runs, and the world's great races.",
                "/collections/", "en", CSS_COLLECTION + TILE_CSS, ld=ld) + f"""
<div class="wrap">
  <div class="pagehead" style="padding-top:56px">
    <div class="eyebrow">Collections</div>
    <h1>Not sure which race? <span class="g">Start with why.</span></h1>
    <p class="sub">Hand-edited lists from the RunCalendar calendar: the flat, fast courses for a personal best, the beach runs, the trail escapes, the friendliest first finish lines and the pink runs, one set per country, plus the races worth a flight.</p>
  </div>
</div>
<div class="content wide">
  <h2 style="margin-top:8px">Everywhere</h2>{tile_grid(globals_, counts)}
  {sections}
  {closing_card(f"web-collections", "Every list here lives in the app, with the dates, the entry openings and a reminder the morning they open.")}
</div>
""" + FOOT
    write("/collections/", body)

def country_hub(iso, cols, counts):
    cc, cname, cin, lang = CC[iso]
    own = [c for c in cols if c.get("countries") and c["countries"][0] == iso]
    globals_ = [c for c in cols if not c.get("countries")]
    body = head(f"Running races in {cname} — collections | RunCalendar",
                f"Race collections for runners in {cin}: flat, fast courses for a PB, beach and coast runs, trail escapes, friendly first finish lines and the pink runs, with dates and distances.",
                f"/collections/{cc}/", lang, CSS_COLLECTION + TILE_CSS) + f"""
<div class="wrap">
  <div class="crumbs"><a href="/collections/">Collections</a><span>›</span>{esc(cname)}</div>
  <div class="pagehead">
    <div class="eyebrow">Collections · {esc(cname)}</div>
    <h1>Races in {esc(cin)}, <span class="g">sorted by the reason</span> you'd run them</h1>
    <p class="sub">Hand-edited lists from the RunCalendar calendar for runners in {esc(cin)}, plus the world's great races.</p>
  </div>
</div>
<div class="content wide">
  <h2 style="margin-top:8px">{esc(cname)}</h2><div class="hubgrid">{"".join(home_tile(c, counts[c["id"]]) for c in own)}</div>
  <h2>Everywhere</h2>{tile_grid(globals_, counts)}
  {closing_card(f"web-{cc}", "Every list here lives in the app, with the dates, the entry openings and a reminder the morning they open.")}
</div>
""" + FOOT
    write(f"/collections/{cc}/", body)


HOME_START, HOME_END = "<!-- COLLECTIONS:START (generated by Tools/website/build_collections.py — do not hand-edit) -->", "<!-- COLLECTIONS:END -->"
LANG_CC = {"gb": "uk", "au": "au", "za": "za", "ca": "ca", "ie": "ie", "nz": "nz", "us": "us"}

TILE_CSS = """.colsec{padding:76px 32px 68px}
.colsec .dhead h2{font-size:44px;font-weight:800;letter-spacing:-.03em;line-height:1.05;margin-top:10px}
.cgrid{display:grid;grid-template-columns:repeat(4,1fr);grid-auto-rows:190px;grid-auto-flow:dense;gap:12px;margin-top:28px}
.ct{position:relative;border-radius:16px;overflow:hidden;background:#2c4a3e;color:#fff;text-decoration:none;display:block}
.ct.big{grid-column:span 2;grid-row:span 2}.ct.wide{grid-column:span 2}
.ct img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;transition:transform .5s ease}
.ct:hover img{transform:scale(1.04)}
.ct .sc{position:absolute;inset:0;background:linear-gradient(180deg,rgba(0,0,0,0) 35%,rgba(0,0,0,.62) 100%)}
.ct .tx{position:absolute;left:16px;right:16px;bottom:14px;text-align:left}
.ct i{display:block;font-style:italic;font-size:13.5px;opacity:.95}.ct b{display:block;font-size:21px;font-weight:800;letter-spacing:-.01em;margin-top:2px}
.ct.big b{font-size:34px}.ct.big i{font-size:16px}
.ct u{display:inline-block;text-decoration:none;font-size:11.5px;font-weight:800;letter-spacing:.04em;text-transform:uppercase;background:rgba(255,255,255,.22);padding:4px 9px;border-radius:99px;margin-top:8px}
.colsec .tag{font-size:15px;line-height:1.7;color:var(--secondary);margin-top:22px}.colsec .tag a{color:var(--greenDeep);font-weight:700;text-decoration:none}
@media(prefers-reduced-motion:reduce){.ct img{transition:none}.ct:hover img{transform:none}}
@media(max-width:960px){.cgrid{grid-template-columns:1fr 1fr;grid-auto-rows:160px}.colsec .dhead h2{font-size:34px}}
@media(max-width:720px){.colsec{padding:52px 20px 48px}.cgrid{grid-auto-rows:140px;gap:10px}.ct b{font-size:17px}.ct.big b{font-size:26px}.ct i{font-size:12.5px}.ct .tx{left:12px;right:12px;bottom:11px}}
.hubgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));grid-auto-rows:170px;gap:12px;margin-top:14px}
.content.wide h2{margin-top:44px}
"""

def tile_grid(globals_, counts):
    # the Majors lead at double size; the rest fill the grid
    lead = next((c for c in globals_ if c["slug"] == "world-marathon-majors"), globals_[0] if globals_ else None)
    rest = [c for c in globals_ if c is not lead]
    return '<div class="cgrid">' + (home_tile(lead, counts[lead["id"]], " big") if lead else "") + "".join(home_tile(c, counts[c["id"]]) for c in rest) + '</div>'

def closing_card(token, line):
    # the same closing card as the catalogue's (owner, 30 Nov 2026)
    return f'''<div class="tintcard closecard">
    <div class="tx"><b>Never miss <span>entry day.</span></b><p>{line}</p></div>
    <div class="get"><div class="lock"><img src="/assets/appicon.png" width="52" height="52" alt="RunCalendar app icon"><a href="{STORE}{token}"><img class="badge" src="/assets/appstore-badge-black.svg" width="156" height="52" alt="Download on the App Store"></a></div><small>Free on iPhone · No account needed</small></div>
  </div>'''

def home_tile(c, n, cls=""):
    # the app's tile: the title set on the photograph (owner, 30 Nov 2026; Design/website_home_sections_and_email_mock.html)
    img = f'<img loading="lazy" src="{esc(c["hero_image_url"])}" alt="">' if c.get("hero_image_url") else ""
    q = f'<i>{esc(c["hook"])}</i>' if c.get("hook") else ""
    return (f'<a class="ct{cls}" href="{page_path(c)}">{img}<span class="sc"></span><span class="tx">{q}<b>{esc(c["title"])}</b>'
            f'<u>{n} {"guides" if c["slug"] == "race-guides" else "races"}</u></span></a>')

def home_section(cols, counts):
    # great-10ks stays OFF the home page (owner 2026-09-20): it lives on /collections/ and in the app.
    # The Majors lead at double size, six globals follow, and the last tile, twice as wide, stands for every
    # country's own lists under the Chasing a PB photograph (no country is named on the home page) and closes the grid.
    globals_ = [c for c in cols if not c.get("countries") and c["slug"] not in HOME_EXCLUDE]
    lead = next((c for c in globals_ if c["slug"] == "world-marathon-majors"), globals_[0] if globals_ else None)
    rest = [c for c in globals_ if c is not lead]
    pb = next((c for c in cols if c["slug"].startswith("chasing-a-pb-") and c.get("hero_image_url")), None)
    # the country tile closes the last row of four: one cell when three are taken, two when two are
    gap = (4 - (4 + len(rest)) % 4) % 4; wide = "" if gap == 1 else " wide"
    country_tile = (f'<a class="ct{wide}" href="/collections/"><img loading="lazy" src="{esc(pb["hero_image_url"])}" alt=""><span class="sc"></span>'
                    f'<span class="tx"><i>Closer to home?</i><b>Your country’s own lists</b><u>Pick your country</u></span></a>') if pb else ""
    tiles = (home_tile(lead, counts[lead["id"]], " big") if lead else "") + "".join(home_tile(c, counts[c["id"]]) for c in rest) + country_tile
    return f"""{HOME_START}
<style>
{TILE_CSS}</style>
<section class="colsec wrap" id="collections">
  <div class="dhead">
    <div><span class="k">Collections</span><h2>Not sure which race? <span class="g" style="color:var(--green)">Start with why.</span></h2></div>
    <a class="all" href="/collections/">All collections ›</a>
  </div>
  <div class="cgrid">{tiles}</div>
  <p class="tag">Every collection is hand-picked, and every race earns its place. <a href="/guides/">Explore our race guides ›</a></p>
</section>
{HOME_END}"""

def write_home(cols, counts):
    p = os.path.join(ROOT, "index.html"); s = open(p).read()
    block = home_section(cols, counts)
    if HOME_START in s:
        s = s[:s.index(HOME_START)] + block + s[s.index(HOME_END) + len(HOME_END):]
    else:
        anchor = "<!-- ================= SATELLITE BAND (the wow) ================= -->"   # collections sit straight under the hero (owner 2026-09-21)
        assert anchor in s, "home page anchor missing"
        s = s.replace(anchor, block + "\n\n" + anchor, 1)
    open(p, "w").write(s)

def load():
    cols = get("/event_collections?status=eq.published&select=id,slug,title,subtitle,description,hook,countries,sort_order,hero_image_url&order=sort_order,slug")
    for c in cols:      # the website's own words where the app's would mislead (see WEB_DESCRIPTION)
        if c["slug"] in WEB_DESCRIPTION: c["description"] = WEB_DESCRIPTION[c["slug"]]
    members = get("/event_collection_members?select=collection_id,event_id,position&limit=5000")
    ids = sorted({m["event_id"] for m in members})
    events = {}
    for i in range(0, len(ids), 80):
        chunk = ",".join(ids[i:i+80])
        for e in get(f"/events?id=in.({chunk})&status=eq.published&select=id,slug,display_name,name,city_name,state_name,state_code,next_event_date,next_date_confirmed,distance_summary,hook,tier,website,co:countries!country_id(iso_code,name)"):
            if e.get("tier") == "excluded" or not e.get("next_event_date"): continue
            e["name"] = e.get("display_name") or e["name"]
            e["country"] = (e.get("co") or {}).get("iso_code"); e["country_name"] = (e.get("co") or {}).get("name")
            events[e["id"]] = e
    by_col = collections.defaultdict(list)
    for m in members:
        if m["event_id"] in events: by_col[m["collection_id"]].append((m["position"], events[m["event_id"]]))
    counts = {c["id"]: len(by_col[c["id"]]) for c in cols}
    def rank(c):
        iso, mood = mood_of(c); return (MOOD_ORDER.index(mood) if mood in MOOD_ORDER else 99, c["slug"])
    cols.sort(key=rank)
    return cols, events, by_col, counts

# THE WEBSITE'S OWN DESCRIPTION for a collection whose database text is written for the app. The app reads the same row,
# so the row stays as it is. Fly the course (owner, 2 Dec 2026): the row says "Tap play on the race page", and a website
# race page has no play button: the flight runs on Apple's 3D map inside the app only.
WEB_DESCRIPTION = {
    "fly-the-course": "Every race here carries its real course. In the RunCalendar app you can fly it from above, pause on the hills, "
                      "and pinch in to see the streets you will run. The flight is in the app only, free on iPhone.",
}

def main():
    cols, events, by_col, counts = load()
    if "--home-only" in sys.argv:      # refresh only the home page's section (a design change between nightly runs)
        write_home(cols, counts); print("home page collections section written"); return
    if "--hubs-only" in sys.argv:      # the collections hub, the country hubs and the home section; race pages untouched
        hub(cols, counts); write_home(cols, counts)
        for iso in CC: country_hub(iso, cols, counts)
        print("collections hubs written"); return
    ev_cols = collections.defaultdict(list)
    urls = ["/collections/"] + [f"/collections/{CC[iso][0]}/" for iso in CC]
    for c in cols:
        evs = [e for _, e in sorted(by_col[c["id"]], key=lambda t: (t[1]["next_event_date"], t[1]["name"]))]
        iso, _ = mood_of(c)
        sibs = [s for s in cols if (mood_of(s)[0] == iso) or not s.get("countries")] if iso else [s for s in cols if not s.get("countries")]
        if c["slug"] != "race-guides": urls.append(collection_page(c, evs, sibs, None))   # its page is the /guides/ hub
        for e in evs: ev_cols[e["id"]].append(c)
    for eid, cs in ev_cols.items(): race_page(events[eid], cs)
    hub(cols, counts)
    write_home(cols, counts)
    for iso in CC: country_hub(iso, cols, counts)
    sm = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "".join(f"  <url><loc>{SITE}{u}</loc><lastmod>{TODAY}</lastmod></url>\n" for u in ["/", "/about/", "/add-event/"] + urls) + "</urlset>\n"
    open(os.path.join(ROOT, "sitemap.xml"), "w").write(sm)
    open(os.path.join(ROOT, "robots.txt"), "w").write(f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n")
    print(f"collections {len(cols)} · races {len(ev_cols)} · sitemap urls {len(urls) + 3}")

if __name__ == "__main__": main()
