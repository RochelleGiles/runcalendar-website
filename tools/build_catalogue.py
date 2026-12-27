#!/usr/bin/env python3
"""Generate the catalogue on runcalendar.com: /races/ hubs (world → country → region → month)
and one /race/<slug>/ page for every upcoming visible race.

    python3 Tools/website/build_catalogue.py [--out <dir>] [--only US,GB]

Reads the public anon REST endpoint (published rows only — the app's own visibility rule:
status = published, tier ≠ excluded, next_event_date ≥ today). Writes into website/ by default
(the hand-made pages' source of truth); the nightly job writes straight into the deploy clone.
Generated directories (/races/, /race/, sitemap*.xml, search indexes) are NOT committed to the
app repo — they are rebuilt nightly in the website repository's own workflow.

Design: Design/web_catalogue_mock (owner-approved 12 Oct 2026). Satellite frames come from the
manifest the snapshot fetcher writes to the public `web-assets` bucket; a race without a frame
gets the brand gradient, never an empty box.
"""
import json, re, html, datetime, os, sys, urllib.request, urllib.parse, collections, unicodedata

REST = "https://rteqvslwxgsgvccrgtzg.supabase.co/rest/v1"
ANON = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InJ0ZXF2c2x3eGdzZ3ZjY3JndHpnIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NDM2NDExOTUsImV4cCI6MjA1OTIxNzE5NX0.9nS2ATC2p2bfruWNhKylrIPamtYfnb6hTSyv5GC5Ksw"
BUCKET = "https://rteqvslwxgsgvccrgtzg.supabase.co/storage/v1/object/public"
MANIFEST = BUCKET + "/web-assets/sat/manifest.json"
FN_EMAIL = "https://rteqvslwxgsgvccrgtzg.supabase.co/functions/v1/email-alerts"
TS_SITEKEY = "0x4AAAAAAGY9fD3N0GoiA6Zt"      # Cloudflare Turnstile, the "RunCalendar website" widget (public by design; the secret lives in Supabase)
SITE = "https://runcalendar.com"
STORE = "https://apps.apple.com/app/apple-store/id6726998429?pt=2876806&mt=8&ct="
TAGLINE = "Save a race and RunCalendar tells you the morning entries open."      # was "Your next race, seen from above." until 30 Nov 2026 (owner): the site says one thing now
TODAY = datetime.date.fromisoformat(os.environ["RC_AS_OF"]) if os.environ.get("RC_AS_OF") else datetime.date.today()      # RC_AS_OF = a pretend day, previews only
HORIZON_HIDE_DAYS = 60          # a provisional date inside 60 days is hidden from lists (app rule 2026-09-04)
COMING_UP = 10
PAGE = 1000

args = sys.argv[1:]
ROOT = os.path.abspath(args[args.index("--out") + 1]) if "--out" in args else os.environ.get("SITE_ROOT") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "website")
ONLY = set(args[args.index("--only") + 1].split(",")) if "--only" in args else None
# the stylesheet link carries a hash of its content: the CDN keeps /_catalogue.css for a day (s-maxage=86400), so a
# CSS change would otherwise reach cached edges a day late (the search-icon fix, 2026-10-13)
import hashlib
CSS_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalogue.css")
CSS_VER = hashlib.sha1(open(CSS_SRC, "rb").read()).hexdigest()[:8]

# Countries whose region codes read at a glance (the app's placeShort rule)
CODE_COUNTRIES = {"US", "AU", "CA"}
# Country slugs: the download markets keep their short, familiar slugs; everything else is the ISO code lowercased
CC_SLUG = {"GB": "uk"}
# Owner-chosen hero places per country (event slug); a country not listed leads with its first core race
HERO = {"US": "130th-boston-marathon", "GB": "tcs-london-marathon-2026", "AU": "tcs-sydney-marathon", "ZA": "cape-town-marathon",
        "CA": "2026-bmo-vancouver-marathon-international", "IE": "dublin-marathon", "NZ": "new-zealand-sotheby-s-international-realty-queenstown-marathon",
        "FR": "paris-marathon", "DE": "bmw-berlin-marathon", "JP": "tokyo-marathon-2026", "ES": "valencia-marathon", "IT": "run-rome-the-marathon", "IN": "mumbai-marathon"}
MAIN_MARKETS = ["US", "GB", "AU", "ZA", "CA", "IE", "NZ"]
ALSO_ON = ["FR", "DE", "ES", "IT", "JP", "IN", "AE"]      # the world hub's second row: "Also on the calendar"
# countries whose name takes "the" in a sentence ("races in the United States")
THE = {"US", "GB", "NL", "PH", "AE", "CZ", "DO", "BS", "MV", "GM", "CD", "CF", "KM", "SC", "MH", "SB", "VG", "VI", "KY", "TC", "FO", "IM"}
def in_country(code, name): return ("the " + name) if code in THE else name
US_ADJ = {"Alabama":["Florida","Georgia","Mississippi","Tennessee"],"Alaska":[],"Arizona":["California","Colorado","Nevada","New Mexico","Utah"],"Arkansas":["Louisiana","Mississippi","Missouri","Oklahoma","Tennessee","Texas"],"California":["Arizona","Nevada","Oregon"],"Colorado":["Arizona","Kansas","Nebraska","New Mexico","Oklahoma","Utah","Wyoming"],"Connecticut":["Massachusetts","New York","Rhode Island"],"Delaware":["Maryland","New Jersey","Pennsylvania"],"District of Columbia":["Maryland","Virginia"],"Florida":["Alabama","Georgia"],"Georgia":["Alabama","Florida","North Carolina","South Carolina","Tennessee"],"Hawaii":[],"Idaho":["Montana","Nevada","Oregon","Utah","Washington","Wyoming"],"Illinois":["Indiana","Iowa","Kentucky","Missouri","Wisconsin"],"Indiana":["Illinois","Kentucky","Michigan","Ohio"],"Iowa":["Illinois","Minnesota","Missouri","Nebraska","South Dakota","Wisconsin"],"Kansas":["Colorado","Missouri","Nebraska","Oklahoma"],"Kentucky":["Illinois","Indiana","Missouri","Ohio","Tennessee","Virginia","West Virginia"],"Louisiana":["Arkansas","Mississippi","Texas"],"Maine":["New Hampshire"],"Maryland":["Delaware","District of Columbia","Pennsylvania","Virginia","West Virginia"],"Massachusetts":["Connecticut","New Hampshire","New York","Rhode Island","Vermont"],"Michigan":["Indiana","Ohio","Wisconsin"],"Minnesota":["Iowa","North Dakota","South Dakota","Wisconsin"],"Mississippi":["Alabama","Arkansas","Louisiana","Tennessee"],"Missouri":["Arkansas","Illinois","Iowa","Kansas","Kentucky","Nebraska","Oklahoma","Tennessee"],"Montana":["Idaho","North Dakota","South Dakota","Wyoming"],"Nebraska":["Colorado","Iowa","Kansas","Missouri","South Dakota","Wyoming"],"Nevada":["Arizona","California","Idaho","Oregon","Utah"],"New Hampshire":["Maine","Massachusetts","Vermont"],"New Jersey":["Delaware","New York","Pennsylvania"],"New Mexico":["Arizona","Colorado","Oklahoma","Texas","Utah"],"New York":["Connecticut","Massachusetts","New Jersey","Pennsylvania","Vermont"],"North Carolina":["Georgia","South Carolina","Tennessee","Virginia"],"North Dakota":["Minnesota","Montana","South Dakota"],"Ohio":["Indiana","Kentucky","Michigan","Pennsylvania","West Virginia"],"Oklahoma":["Arkansas","Colorado","Kansas","Missouri","New Mexico","Texas"],"Oregon":["California","Idaho","Nevada","Washington"],"Pennsylvania":["Delaware","Maryland","New Jersey","New York","Ohio","West Virginia"],"Rhode Island":["Connecticut","Massachusetts"],"South Carolina":["Georgia","North Carolina"],"South Dakota":["Iowa","Minnesota","Montana","Nebraska","North Dakota","Wyoming"],"Tennessee":["Alabama","Arkansas","Georgia","Kentucky","Mississippi","Missouri","North Carolina","Virginia"],"Texas":["Arkansas","Louisiana","New Mexico","Oklahoma"],"Utah":["Arizona","Colorado","Idaho","Nevada","New Mexico","Wyoming"],"Vermont":["Massachusetts","New Hampshire","New York"],"Virginia":["District of Columbia","Kentucky","Maryland","North Carolina","Tennessee","West Virginia"],"Washington":["Idaho","Oregon"],"West Virginia":["Kentucky","Maryland","Ohio","Pennsylvania","Virginia"],"Wisconsin":["Illinois","Iowa","Michigan","Minnesota"],"Wyoming":["Colorado","Idaho","Montana","Nebraska","South Dakota","Utah"]}

# ---------------------------------------------------------------- fetch
def get(path, tries=6):
    req = urllib.request.Request(REST + path, headers={"apikey": ANON, "Authorization": "Bearer " + ANON})
    for i in range(tries):
        try: return json.loads(urllib.request.urlopen(req, timeout=120).read())
        except Exception as e:
            if i == tries - 1: raise
            print(f"  retry {i + 1} after {e}", file=sys.stderr); import time; time.sleep(5 * (i + 1))

def get_all(path):
    out, off = [], 0
    while True:
        chunk = get(path + f"&limit={PAGE}&offset={off}")
        out += chunk
        if len(chunk) < PAGE: return out
        off += PAGE

EVENT_SELECT = ("id,slug,name,display_name,hook,description,course_summary,scenery_tags,event_type,trail_pct,website,distance_summary,"
                "city_name,state_name,state_code,next_event_date,next_date_confirmed,tier,"
                "primary_city:cities!primary_city_id(lat,lng),country:countries!country_id(name,iso_code),"
                "event_editions(id,event_date,date_confirmed,registration_opens,registration_closes,registration_state,sold_out,edition_year,"
                "event_distances(title,distance_km,source_unit,elevation_gain_m,cutoff_minutes,is_timed_event,timed_duration_minutes))")

def fetch_events():
    q = (f"/events?select={EVENT_SELECT}&status=eq.published&or=(tier.eq.core,tier.eq.local,tier.is.null)"
         f"&next_event_date=gte.{TODAY.isoformat()}&event_editions.event_date=gte.{TODAY.isoformat()}"
         f"&event_editions.order=event_date&event_editions.limit=1&order=id")
    # Pages of 500 AFTER the last id, never by offset: an offset makes the database work through every skipped race
    # again, and 1000-row offset pages ran at its 3 s limit for public reads (nightly run #106 failed on it, 10 Dec 2026).
    out, last = [], None
    while True:
        chunk = get(q + "&limit=500" + (f"&id=gt.{last}" if last else ""))
        out += chunk
        if len(chunk) < 500: return out
        last = chunk[-1]["id"]

def fetch_collections():
    cols = get("/event_collections?select=id,slug,title,subtitle,hook,hero_image_url,countries,sort_order,strip_order&status=eq.published&order=sort_order")
    members = get_all("/event_collection_members?select=collection_id,event_id&order=collection_id,position")
    by_col = collections.defaultdict(list)
    for m in members: by_col[m["collection_id"]].append(m["event_id"])
    for c in cols: c["members"] = by_col.get(c["id"], [])
    return cols

FLIPS = {}    # edition_id → {"opened": date, "sold": date}: what the checker SAW change in the last seven days (the app's Openings band rule)
def fetch_flips():
    since = (TODAY - datetime.timedelta(days=7)).isoformat()
    out = collections.defaultdict(dict)
    rows = get_all(f"/registration_flips?select=edition_id,old_state,new_state,old_sold_out,new_sold_out,changed_at&changed_at=gte.{since}&order=changed_at")
    for r in rows:
        day = r["changed_at"][:10]
        # a first-ever read (old_state NULL) is not an opening
        if r.get("new_state") == "open" and r.get("old_state") in ("not_yet_open", "closed"): out[r["edition_id"]]["opened"] = day
        if (r.get("new_sold_out") and not r.get("old_sold_out")) or (r.get("new_state") == "sold_out" and r.get("old_state") not in (None, "sold_out")): out[r["edition_id"]]["sold"] = day
    return out

GUIDES = {}   # event_id → published guide (slug, title, tagline, hero_image_url); filled in main(), read by rows and pages
def fetch_guides():
    try:
        rows = get("/featured_guides?select=slug,title,tagline,hero_image_url,event_id&status=eq.published")
        return {g["event_id"]: g for g in rows}
    except Exception as e:
        print("no guides read:", e, file=sys.stderr); return {}

PHOTOS = {}   # event_id → published organiser photographs in position order; filled in main(), read by race pages
def fetch_photos():
    # ORGANISER PHOTOS (owner decision 2026-11-12, CLAUDE.md): published event_photos rows, display columns only (the
    # anon grant allows nothing else). A failed read renders no Photos sections tonight, never a broken build.
    # RC_PHOTOS_FIXTURE = a local JSON list of rows (with image_url/thumb_url) for previews; never set in the nightly.
    fix = os.environ.get("RC_PHOTOS_FIXTURE")
    try:
        rows = json.load(open(fix)) if fix else get(
            "/event_photos?select=event_id,position,image_path,thumb_path,width,height,credit,photographer"
            "&status=eq.published&order=event_id,position")
    except Exception as e:
        print("no event photos read:", e, file=sys.stderr); return {}
    out = collections.defaultdict(list)
    for r in rows: out[r["event_id"]].append(r)
    return out

def photo_url(r, kind):
    # our own public bucket, never the organiser's link; a preview fixture may carry its own URLs
    return r.get(kind + "_url") or f"{BUCKET}/event-photos/{r[kind + '_path']}"

def photos_block(e):
    # under Course, before Key dates (same place as the app): "Photos" with "From <organiser>" on the right, two to four
    # tiles at the collection strip's size (148 × 104, 10 apart, radius 14) scrolling sideways on a phone, one row on a
    # laptop; a tap opens the full-screen view ("2 of 4", the credit, the photographer only there). No type on a photo.
    ps = sorted(PHOTOS.get(e["id"]) or [], key=lambda r: r["position"])[:4]
    if not ps: return ""
    credit = ps[0]["credit"]; n = len(ps)
    tiles = "".join(f'<button class="ph" type="button" data-i="{i}" aria-label="Photo {i + 1} of {n}, from {esc(credit)}">'
                    f'<img src="{esc(photo_url(r, "thumb"))}" alt="" width="148" height="104" loading="lazy"></button>' for i, r in enumerate(ps))
    data = json.dumps({"credit": credit, "photos": [{"src": photo_url(r, "image"), "by": r.get("photographer") or ""} for r in ps]},
                      ensure_ascii=False).replace("</", "<\\/")
    return f"""<h2 class="phead">Photos <span class="r">From {esc(credit)}</span></h2>
  <div class="pstrip">{tiles}</div>
  <div class="pview" id="pview" hidden role="dialog" aria-modal="true" aria-label="Photos from {esc(credit)}">
    <button class="pclose" type="button" aria-label="Close">✕</button><div class="pcount"></div>
    <button class="pprev" type="button" aria-label="Previous photo">‹</button><img class="pimg" alt="">
    <button class="pnext" type="button" aria-label="Next photo">›</button><div class="pcredit"></div>
  </div>
  <script type="application/json" id="pdata">{data}</script>
  <script>
  (function(){{
    var d = JSON.parse(document.getElementById('pdata').textContent), n = d.photos.length, i = 0, x0 = null;
    var v = document.getElementById('pview'), img = v.querySelector('.pimg');
    function show(k){{ i = (k + n) % n; img.src = d.photos[i].src;
      v.querySelector('.pcount').textContent = (i + 1) + ' of ' + n;
      v.querySelector('.pcredit').textContent = d.credit + (d.photos[i].by ? ' · Photo: ' + d.photos[i].by : ''); }}
    function open(k){{ show(k); v.hidden = false; document.body.style.overflow = 'hidden'; v.querySelector('.pclose').focus(); }}
    function close(){{ v.hidden = true; document.body.style.overflow = ''; img.removeAttribute('src'); }}
    document.querySelectorAll('.pstrip .ph').forEach(function(b){{ b.addEventListener('click', function(){{ open(+b.dataset.i); }}); }});
    v.querySelector('.pclose').addEventListener('click', close);
    v.querySelector('.pprev').addEventListener('click', function(){{ show(i - 1); }});
    v.querySelector('.pnext').addEventListener('click', function(){{ show(i + 1); }});
    if (n < 2) {{ v.querySelector('.pprev').hidden = true; v.querySelector('.pnext').hidden = true; }}
    v.addEventListener('click', function(ev){{ if (ev.target === v) close(); }});
    document.addEventListener('keydown', function(ev){{ if (v.hidden) return;
      if (ev.key === 'Escape') close(); else if (ev.key === 'ArrowLeft') show(i - 1); else if (ev.key === 'ArrowRight') show(i + 1); }});
    v.addEventListener('touchstart', function(ev){{ x0 = ev.touches[0].clientX; }}, {{passive: true}});
    v.addEventListener('touchend', function(ev){{ if (x0 === null) return; var dx = ev.changedTouches[0].clientX - x0; x0 = null;
      if (Math.abs(dx) > 40) show(i + (dx < 0 ? 1 : -1)); }});
  }})();
  </script>"""

def guide_path(e): return f"/race/{e['slug']}/guide/"

def guide_row(e):
    # the app's E3 row (owner decision 2026-11-09): one green row, a keylined photo square, one line, a chevron
    g = GUIDES.get(e["id"])
    if not g: return ""
    sq = f'<span class="sq"><img src="{esc(g["hero_image_url"])}" alt=""></span>' if g.get("hero_image_url") else ""
    return (f'<a class="guiderow" href="{guide_path(e)}">{sq}<span>Read the race guide'
            f'<span class="sub">Course, climbs, entries and race-day detail</span></span><span class="chev">›</span></a>')

def guide_strip(evs, where):
    # a country hub's own guides, newest race day first is wrong here — date order, like everything on the site.
    # EVERY guide of the country, no cap (owner, 11 Nov 2026: a cap of 6 hid New York, the US's 7th guide)
    mine = [e for e in evs if e["id"] in GUIDES]
    if not mine: return ""
    cards = ""
    for e in mine:
        g = GUIDES[e["id"]]
        ph = f'<img src="{esc(g["hero_image_url"])}" alt="" loading="lazy">' if g.get("hero_image_url") else '<span class="grad"></span>'
        date = weekday_date(e["next_event_date"], False) if e.get("next_date_confirmed") else month_year(e["next_event_date"])
        cards += f'<a class="ccard" href="{guide_path(e)}"><div class="ph">{ph}</div><div class="cb"><h3>{esc(g.get("title") or ename(e))}</h3><div class="cs">{esc(date)} · {esc(place_short(e))}</div></div></a>'
    return f'<div class="label">Race guides · {esc(where)} <a class="r" href="/guides/">All guides ›</a></div><div class="cards">{cards}</div>'

def fetch_manifest():
    try:
        req = urllib.request.Request(MANIFEST + "?t=" + str(datetime.datetime.now().timestamp()))
        raw = json.loads(urllib.request.urlopen(req, timeout=60).read())
        # a JSON list of event ids (the fetcher's format since 12 Oct); an older dict of id → url still works
        return {i: BUCKET + "/web-assets/sat/" + i + ".jpg" for i in raw} if isinstance(raw, list) else raw
    except Exception as e:
        print("no satellite manifest yet:", e, file=sys.stderr); return {}

# ---------------------------------------------------------------- helpers
def esc(s): return html.escape(s or "", quote=True)

def slugify(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    s = re.sub(r"['’]", "", s)
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s or "other"

def d(s): return datetime.date.fromisoformat(s)
def weekday_date(s, year_always=True):
    dt = d(s); return dt.strftime("%a %-d %b %Y") if year_always or dt.year != TODAY.year else dt.strftime("%a %-d %b")
def long_date(s): return d(s).strftime("%A %-d %B %Y")
def month_year(s): return d(s).strftime("%B %Y")
def month_key(s): return s[:7]
def month_label(key, with_year=False):
    dt = datetime.date(int(key[:4]), int(key[5:]), 1)
    return dt.strftime("%b %Y") if with_year or dt.year != TODAY.year or key[5:] == "01" else dt.strftime("%b")
def relative(s):
    n = (d(s) - TODAY).days
    if n < 0: return ""
    if n == 0: return "today"
    if n == 1: return "tomorrow"
    if n < 15: return f"in {n} days"
    w = round(n / 7); return f"in {w} week{'s' if w != 1 else ''}"

def ename(e): return e.get("display_name") or e["name"]
def iso(e): return (e.get("country") or {}).get("iso_code") or ""
def cslug(code): return CC_SLUG.get(code, code.lower())
def region_short(e):
    code, name = e.get("state_code"), e.get("state_name")
    if iso(e) in CODE_COUNTRIES and code: return code.split("-")[-1]
    if name and name.lower() != (e.get("city_name") or "").lower(): return name
    return ""
def place_short(e):
    r = region_short(e); c = e.get("city_name") or ""
    return f"{c}, {r}" if r and c else (c or r)
def place_long(e):
    c = e.get("city_name") or ""; n = e.get("state_name") or ""
    p = c if not n or n.lower() == c.lower() else (f"{c}, {n}" if c else n)
    return p + " · " + ((e.get("country") or {}).get("name") or "")

def edition(e):
    eds = e.get("event_editions") or []
    return eds[0] if eds else {}

def visible_in_lists(e):
    # the app's feedScope: a provisional date inside 60 days is hidden from browse
    if e.get("next_date_confirmed") is False and d(e["next_event_date"]) < TODAY + datetime.timedelta(days=HORIZON_HIDE_DAYS): return False
    return True

def indexable(e):
    # index what Google can trust: a confirmed day, or an edited hook line
    return bool(e.get("next_date_confirmed")) or bool(e.get("hook"))

NAMES = {5: "5K", 8: "5 miles", 10: "10K", 15: "15K", 16.1: "10 miles", 21.1: "Half marathon", 42.2: "Marathon", 50: "50K", 80.5: "50 miles", 100: "100K", 160.9: "100 miles"}
def std_name(km):
    for k, v in NAMES.items():
        if abs(km - k) <= (0.15 if k < 30 else 0.6): return v
    return None
def km_text(km): return f"{round(km, 1):g} km"
def mi_text(km): return f"{km / 1.609344:.1f} mi".replace(".0 mi", " mi")

def legs(e):
    out = []
    for l in (edition(e).get("event_distances") or []):
        km = l.get("distance_km")
        if l.get("is_timed_event") and l.get("timed_duration_minutes"):
            h = l["timed_duration_minutes"] / 60
            out.append({"title": (l.get("title") or f"{h:g} Hour")[:28], "sub": "timed", "km": 10 ** 6 + h})
        elif km and km >= 0.1:
            t = l.get("title") or ""
            title = t if 0 < len(t) <= 18 else (std_name(km) or km_text(km))
            unit = l.get("source_unit")
            sub = mi_text(km) if unit == "mi" else km_text(km)
            out.append({"title": title, "sub": sub, "km": km})
    seen, uniq = set(), []
    for l in sorted(out, key=lambda x: -x["km"]):
        k = (l["title"].lower(), l["sub"])
        if k not in seen: seen.add(k); uniq.append(l)
    return uniq[:6]

def dist_line(e):
    # the card's distance text: standard names where they exist, in the event's own unit
    ls = legs(e)
    if ls: return " · ".join(l["title"] for l in ls)
    s = (e.get("distance_summary") or "").strip()
    if not s: return ""
    m = re.match(r"^(.*?)\s*(k|km|mi)$", s); unit = "km"
    if m: s, unit = m.group(1), ("mi" if m.group(2) == "mi" else "km")
    parts = []
    for p in re.split(r"\s*/\s*", s):
        try: v = float(p)
        except ValueError: parts.append(p); continue
        parts.append((std_name(v) if unit == "km" else None) or f"{p} {unit}")
    return " · ".join(parts)

TYPE = {"road": "Road", "trail": "Trail", "mountain": "Mountain", "track": "Track", "ultra": "Ultra", "fun_run": "Fun run", "relay": "Relay", "stage_race": "Stage race", "obstacle": "Obstacle", "multi_day": "Multi-day"}
def chips(e):
    out = []
    t = TYPE.get(e.get("event_type") or "")
    if t: out.append(("", t))
    tags = e.get("scenery_tags") or []
    if tags: out.append(("", tags[0].replace("_", " ").capitalize()))
    tp = e.get("trail_pct")
    if tp and tp >= 1 and t != "Trail": out.append(("g", f"{tp}% trail"))
    ed = edition(e)
    if ed.get("sold_out") or ed.get("registration_state") == "sold_out": out.append(("n", "Sold out"))
    elif ed.get("registration_state") == "open": out.append(("g", "Entries open"))
    elif ed.get("registration_opens") and d(ed["registration_opens"]) > TODAY: out.append(("g", "Entries open " + weekday_date(ed["registration_opens"], False)))
    return out

def key_dates(e):
    ed = edition(e); rows = []
    opens, closes, state = ed.get("registration_opens"), ed.get("registration_closes"), ed.get("registration_state")
    sold = ed.get("sold_out") or state == "sold_out"
    if opens:
        if d(opens) <= TODAY: rows.append(("n", "✓", "Entries opened", weekday_date(opens), ""))
        else: rows.append(("g", "!", "Entries open", weekday_date(opens) + " · " + relative(opens), "g"))
    elif state == "open": rows.append(("g", "!", "Registration", "Open now", "g"))
    elif state == "not_yet_open": rows.append(("n", "·", "Registration", "Not open yet", ""))
    elif state == "closed" and not sold: rows.append(("n", "✓", "Registration", "Closed", ""))
    if sold: rows.append(("n", "·", "Entries", "Sold out", ""))
    elif closes:
        if d(closes) < TODAY: rows.append(("n", "✓", "Entries closed", weekday_date(closes), ""))
        else: rows.append(("g", "!", "Entries close", weekday_date(closes) + " · " + relative(closes), ""))
    if e.get("next_date_confirmed"): rows.append(("gold", "★", "Race day", weekday_date(e["next_event_date"]), ""))
    else: rows.append(("gold", "★", "Race day", month_year(e["next_event_date"]) + " · date to be announced", ""))
    return rows

# ---------------------------------------------------------------- page chrome
CSS_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalogue.css")

def head(title, desc, canonical, lang="en", ld=None, og_image=None, noindex=False):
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
<link rel="stylesheet" href="/_catalogue.css?v={CSS_VER}">
{('<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False) + '</script>') if ld else ''}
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
  // not on an iPhone: the list's Save buttons lead to the email reminder (or the race page) instead of the App Store
  var ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  if (ios) return;
  document.querySelectorAll('a.save[data-alt]').forEach(function(a){
    var label = a.getAttribute('data-altlabel');
    a.href = a.getAttribute('data-alt'); a.textContent = label; a.classList.add(label === 'Email me' ? 'mail' : 'see');
  });
  document.querySelectorAll('.notios').forEach(function(n){ n.hidden = false; });
})();
</script>
</body></html>
"""

SEARCH_JS = """
<script>
(function(){
  var box=document.getElementById('q'), out=document.getElementById('qout'), idx=null, src=box.getAttribute('data-index');
  function norm(s){return s.toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'');}
  function render(q){
    if(!idx){out.innerHTML='';return;}
    var words=norm(q).split(/\\s+/).filter(Boolean); if(!words.length){out.innerHTML='';out.style.display='none';return;}
    var hits=[]; for(var i=0;i<idx.length;i++){var r=idx[i],h=r[5]; var ok=true; for(var w=0;w<words.length;w++){if(h.indexOf(words[w])<0){ok=false;break;}} if(ok){var nm=norm(r[1]); var sc=0; for(var w2=0;w2<words.length;w2++){if(nm.indexOf(words[w2])<0)sc++;} hits.push([sc,i,r]);}}
    hits.sort(function(a,b){return a[0]-b[0]||a[1]-b[1];}); hits=hits.slice(0,12).map(function(x){return x[2];});
    if(!hits.length){out.innerHTML='<div class="qnone">Nothing matches yet — try the race name or its town.</div>';out.style.display='block';return;}
    out.innerHTML=hits.map(function(r){return '<a href="/race/'+r[0]+'/"><b>'+r[1]+'</b><span>'+r[3]+' · '+r[2]+(r[4]?' · '+r[4]:'')+'</span></a>';}).join('');
    out.style.display='block';
  }
  box.addEventListener('input',function(){ var q=box.value; if(!idx){fetch(src).then(function(r){return r.json();}).then(function(j){idx=j;render(box.value);});} else render(q); });
  document.addEventListener('click',function(ev){ if(!out.contains(ev.target)&&ev.target!==box){out.style.display='none';} });
  box.addEventListener('focus',function(){ if(box.value) render(box.value); });
  // a search typed on the home page arrives as ?q= and runs on arrival (home-page calendar band, 2026-10-13)
  var q0=new URLSearchParams(location.search).get('q'); if(q0&&!box.disabled){ box.value=q0; fetch(src).then(function(r){return r.json();}).then(function(j){idx=j;render(q0);}); }
})();
</script>
"""

written = []
def write(path, content):
    dd = os.path.join(ROOT, path.strip("/"))
    os.makedirs(dd, exist_ok=True)
    fp = os.path.join(dd, "index.html")
    new = content.encode()
    try:
        if open(fp, "rb").read() == new: written.append(path); return
    except FileNotFoundError: pass
    with open(fp, "wb") as f: f.write(new)
    written.append(path)

def frame(manifest, e):
    return manifest.get(e["id"])

ALT = {}
def alt_attrs(e):
    # THE BUTTON FOR A VISITOR WHO IS NOT ON AN IPHONE (owner, 1 Dec 2026): on a list a Save that opens the App Store is
    # a dead end on Android or a laptop. The page's script (FOOT) swaps it: "Email me" → the race page's email box when
    # that page has one, else "See race" → the race page. On an iPhone nothing changes.
    if e["id"] not in ALT:
        try: a = entry_answer(e, ename(e), (e.get("country") or {}).get("name") or "")
        except Exception: a = None
        href = f"/race/{e['slug']}/"
        ALT[e["id"]] = (f' data-alt="{href}#email" data-altlabel="Email me"' if (a and a.get("mail"))
                        else f' data-alt="{href}" data-altlabel="See race"')
    return ALT[e["id"]]

def row(e, token, manifest):
    href = f"/race/{e['slug']}/"
    img = frame(manifest, e)
    sq = f'<img src="{esc(img)}" alt="" loading="lazy">' if img else '<span class="grad"></span>'
    date = weekday_date(e["next_event_date"], False) if e.get("next_date_confirmed") else month_year(e["next_event_date"])
    dist = dist_line(e)
    hook = f'<p class="hook">{esc(e["hook"])}</p>' if e.get("hook") else ""
    return f'''<li class="race">
  <a class="sq" href="{href}">{sq}</a>
  <div class="t"><h3><a href="{href}">{esc(ename(e))}</a>{f' <a class="gbadge" href="{guide_path(e)}">Guide</a>' if e["id"] in GUIDES else ''}</h3><div class="meta"><b>{esc(date)}</b> · {esc(place_short(e))}{(" · " + esc(dist)) if dist else ""}</div>{hook}</div>
  <div class="acts"><a class="save" href="{STORE}{token}"{alt_attrs(e)}>Save</a></div>
</li>'''

def cta(token, line="Save any of these in RunCalendar and your phone tells you the morning entries open."):
    # the closing card (owner, 30 Nov 2026): the header's promise, the app icon and Apple's badge, as on the home page's close
    return f'''<div class="tintcard closecard">
    <div class="tx"><b>Never miss <span>entry day.</span></b><p>{line}</p></div>
    <div class="get"><div class="lock"><img src="/assets/appicon.png" width="52" height="52" alt="RunCalendar app icon"><a href="{STORE}{token}"><img class="badge" src="/assets/appstore-badge-black.svg" width="156" height="52" alt="Download on the App Store"></a></div><small>Free on iPhone · No account needed</small></div>
  </div>'''

FINE = ("Every race here is published by its organiser; RunCalendar checks the date and the entry window against the organiser's own page and rebuilds this calendar every night. "
        "A confirmed date shows its day; a provisional one shows only its month. Last updated " + TODAY.strftime("%-d %B %Y") + ".")

# A local partner's credit: ONE grey line under the fine print of a region hub, keyed by the hub's path. Nowhere else
# (race pages, month lists, the app stay untouched; no names or logos in the app). First and only: New Jersey, the
# Shop Your County link swap (owner decision 2026-11-26: all three of their links, one line; they publish a race
# roundup linking to /races/us/new-jersey/ and the App Store with ct=shop-your-county). Judge on that campaign.
CREDITS = {
    "/races/us/new-jersey/": 'Local news and things to do across New Jersey: <a href="https://shopyourcounty.com/nj/">Shop Your County</a>, '
                             'with its own guides to <a href="https://shopmorriscounty.com">Morris County</a> and '
                             '<a href="https://shopsussexcounty.com">Sussex County</a>.',
}

def collection_cards(cols, code, by_id):
    mine = [c for c in cols if c.get("countries") and code in c["countries"]]
    glob = [c for c in cols if not c.get("countries")]
    picks = (mine + glob)[:5]
    if not picks: return ""
    cards = ""
    for c in picks:
        iso_ = (c.get("countries") or [None])[0]
        mood = c["slug"][:-3] if iso_ and c["slug"].endswith("-" + iso_.lower()) else c["slug"]
        path = "/guides/" if c["slug"] == "race-guides" else (f"/collections/{cslug(iso_)}/{mood}/" if iso_ else f"/collections/{mood}/")
        ph = f'<img src="{esc(c["hero_image_url"])}" alt="" loading="lazy">' if c.get("hero_image_url") else '<span class="grad"></span>'
        cards += f'<a class="ccard" href="{path}"><div class="ph">{ph}</div><div class="cb"><h3>{esc(c["title"])}</h3><div class="cs">{esc(c.get("hook") or c.get("subtitle") or "")}</div></div></a>'
    return f'<div class="label">Collections{(" in " + esc(by_id["name"])) if by_id else ""}</div><div class="cards">{cards}</div>'

# ---------------------------------------------------------------- hubs
def hero_block(eyebrow, h1, sub, placeholder, index_url, img, cap):
    pic = f'<img src="{esc(img)}" alt="{esc(cap)}">' if img else '<span class="grad"></span>'
    return f'''<div class="hubhero{'' if img else ' nopic'}">
    {pic}
    <div class="hubhero-in">
      <div class="eyebrow">{eyebrow}</div>
      <h1>{esc(h1)}</h1>
      <p class="sub">{esc(sub)}</p>
      <div class="search"><input id="q" type="search" placeholder="{esc(placeholder)}" data-index="{index_url}" autocomplete="off"><div id="qout" class="qout"></div></div>
    </div>
    {f'<div class="hubhero-cap">{esc(cap)} · seen from above</div>' if img else ''}
  </div>'''

def hub_page(path, crumbs, eyebrow, h1, sub, placeholder, index_url, hero_img, hero_cap, months, regions, nearby, coming, see_all, token, cols_html, lang, noindex=False):
    mp = "".join(f'<a href="{m[1]}">{esc(m[0])}</a>' for m in months)
    rg = "".join(f'<a href="{r[1]}">{esc(r[0])}</a>' for r in regions) if regions else ""
    nb = "".join(f'<a href="{r[1]}">{esc(r[0])}</a>' for r in nearby) if nearby else ""
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": h1, "url": SITE + path}
    body = head(h1 + " | RunCalendar", sub, path, lang, ld=ld, og_image=hero_img, noindex=noindex) + f"""
<div class="wrap">
  <div class="crumbs wide">{crumbs}</div>
  {hero_block(eyebrow, h1, sub, placeholder, index_url, hero_img, hero_cap)}
  {ny_banner() if path == "/races/us/" else ""}
  <div class="box">
    {('<div class="label">Browse by month</div><div class="pills">' + mp + '</div>') if mp else ''}
    {('<div class="label">Browse by region</div><div class="states">' + rg + '</div>') if rg else ''}
    {('<div class="label">Nearby</div><div class="pills">' + nb + '</div>') if nb else ''}
  </div>
</div>

<div class="content wide">
  {('<div class="label">Coming up <span class="r">in date order</span></div><ul class="races cols">' + coming + '</ul>') if coming else '<p class="sub">No upcoming races listed here yet.</p>'}
  {f'<div class="pills" style="margin-top:20px"><a class="on" href="{see_all[1]}">{esc(see_all[0])}</a></div>' if see_all else ''}

  {cols_html}

  {cta(token)}

  <p class="fine">{FINE}</p>
  {f'<p class="fine credit">{CREDITS[path]}</p>' if path in CREDITS else ''}
</div>
{SEARCH_JS}
""" + FOOT
    write(path, body)

def list_page(path, crumbs, eyebrow, h1, sub, rows, token, lang, back, noindex=False):
    ld = {"@context": "https://schema.org", "@type": "ItemList", "name": h1, "url": SITE + path, "numberOfItems": len(rows)}
    body = head(h1 + " | RunCalendar", sub, path, lang, ld=ld, noindex=noindex) + f"""
<div class="wrap">
  <div class="crumbs wide">{crumbs}</div>
  <div class="pagehead wide">
    <div class="eyebrow">{eyebrow}</div>
    <h1>{esc(h1)}</h1>
    <p class="sub">{esc(sub)}</p>
  </div>
</div>
<div class="content wide">
  <div class="label">{len(rows)} race{'s' if len(rows) != 1 else ''} <span class="r">in date order</span></div>
  <ul class="races cols">
{"".join(rows)}
  </ul>
  <div class="pills" style="margin-top:20px">{"".join(f'<a href="{b[1]}">{esc(b[0])}</a>' for b in back)}</div>
  {cta(token)}
  <p class="fine">{FINE}</p>
</div>
""" + FOOT
    write(path, body)

# ---------------------------------------------------------------- the entry answer
# Design/website_race_entry_answer_mock.html (owner: "Build as drawn", 30 Nov 2026). A runner who searches
# "<race> registration" gets the answer in the Google title and description and again at the top of the page, with
# the one thing only we do as the button. "Registration" in the US and Canada (what they type), "entries" elsewhere.
# No known state → None → the page keeps the old title and the "Save to my season" row.
def entry_answer(e, name, cname):
    ed = edition(e); code = iso(e)
    opens, closes, state = ed.get("registration_opens"), ed.get("registration_closes"), ed.get("registration_state")
    sold = bool(ed.get("sold_out")) or state == "sold_out"
    reg = code in ("US", "CA")
    noun = "registration" if reg else "entries"; Noun = noun.capitalize()
    it = "it" if reg else "they"
    year = str(ed.get("edition_year") or e["next_event_date"][:4])
    has_year = year in name
    the_race = name if has_year else f"the {year} {name}"
    def near(s, fmt_far, fmt_near):   # the year only when the day is most of a year away
        dt = d(s); return dt.strftime(fmt_far if (dt - TODAY).days > 300 else fmt_near)
    def short(s): return near(s, "%a %-d %b %Y", "%a %-d %b")
    def full(s): return near(s, "%A %-d %B %Y", "%A %-d %B")
    confirmed = bool(e.get("next_date_confirmed"))
    place = place_short(e) or cname
    race_day = (f"Race day is {d(e['next_event_date']).strftime('%A %-d %B')}" + (f" in {place}" if place else "") + ".") if confirmed else f"Race day is in {month_year(e['next_event_date'])}."
    rel = lambda s: (relative(s)[:1].upper() + relative(s)[1:]) if relative(s) else ""
    a = {"label": f"{year} {noun}", "neutral": False, "org": False, "mail": None, "reg": reg, "button": f"Tell me the morning {it} open{'s' if reg else ''}"}
    if sold:
        a.update(tail="sold out", big="Sold out", sub="Save the race, tell us you want a place, and we tell you if a way in opens.", neutral=True,
                 button="Tell me if a way in opens",
                 desc=f"{the_race[:1].upper() + the_race[1:]} is sold out. {race_day} Save it and RunCalendar tells you if a way in opens.")
    elif opens and d(opens) >= TODAY and state in (None, "not_yet_open"):
        a.update(tail=f"{noun} open{'s' if reg else ''} {short(opens)}", big=f"Open{'s' if reg else ''} {full(opens)}", sub=rel(opens) + ".",
                 desc=f"{Noun} for {the_race} open{'s' if reg else ''} {d(opens).strftime('%A %-d %B %Y')}. {race_day} Get told the morning {it} open{'s' if reg else ''}.", mail="dated")
    elif state == "open" and not (closes and d(closes) < TODAY):
        dist = dist_line(e)
        if closes:
            remind = (d(closes) - TODAY).days > 3      # the app's closing reminder fires three days before
            if remind: a["mail"] = "closes"
            a.update(tail=f"{noun} {'is' if reg else 'are'} open, close{'s' if reg else ''} {short(closes)}", big="Open now",
                     sub=f"Closes {full(closes)}, {relative(closes)}.", button=f"Remind me before {it} close{'s' if reg else ''}" if remind else "Save to my season",
                     desc=f"{Noun} for {the_race} {'is' if reg else 'are'} open and close{'s' if reg else ''} {d(closes).strftime('%A %-d %B %Y')}. {race_day}" + (f" {dist}." if dist else ""))
        else:
            a.update(tail=f"{noun} {'is' if reg else 'are'} open", big="Open now", sub="", button="Save to my season",
                     desc=f"{Noun} for {the_race} {'is' if reg else 'are'} open. {race_day}" + (f" {dist}." if dist else ""))
        a["org"] = bool(e.get("website"))
    elif state == "closed" or (closes and d(closes) < TODAY and state != "not_yet_open"):
        a.update(tail=f"{noun} closed", big=f"{Noun} closed", sub=f"Save the race and hear when next year's open{'s' if reg else ''}.", neutral=True,
                 button=f"Tell me when next year's open{'s' if reg else ''}",
                 desc=f"{Noun} for {the_race} {'is' if reg else 'are'} closed. {race_day} Save it and RunCalendar tells you when next year's open{'s' if reg else ''}.")
    elif state == "not_yet_open" and not opens:
        a.update(tail=f"when {'does' if reg else 'do'} {noun} open?", big="Not announced yet",
                 sub=f"The organiser has not said when {it} open{'s' if reg else ''}. Save the race and we watch their page for you.", mail="undated",
                 desc=f"{the_race[:1].upper() + the_race[1:]} is {d(e['next_event_date']).strftime('%A %-d %B') if confirmed else 'in ' + month_year(e['next_event_date'])}. The organiser has not announced when {noun} open{'s' if reg else ''}. Save it and RunCalendar tells you the morning {it} do{'es' if reg else ''}.")
    else:
        return None
    # Google shows about 60 characters: a long name gives up our name first, then the closing day, never the answer
    stem = name if has_year else f"{name} {year}"
    t = stem + ": " + a["tail"]
    if len(t) > 60 and ", close" in a["tail"]: t = stem + ": " + a["tail"].split(", close")[0]
    a["title"] = t + " | RunCalendar" if len(t) + 14 <= 62 else t
    return a

def mail_row(e, a):
    # "Tell me by email" (owner sign-off 30 Nov 2026, Design/website_email_alerts_wording.html): for the runner without an
    # iPhone. Two emails at most, double opt-in, the address used for nothing else. The email-alerts edge function is the
    # only door; the wording here must stay in step with it and with the Privacy page.
    if not a.get("mail"): return ""
    reg = a["reg"]; opens = "registration opens" if reg else "entries open"; closes = "it closes" if reg else "they close"
    promise = {"dated": f"Two emails at most: the morning {opens}, and three days before {closes}.",
               "undated": f"We check the organiser’s page each night and email you when {opens}, and again three days before {closes}.",
               "closes": f"One email, three days before {'registration closes' if reg else 'entries close'}."}[a["mail"]]
    return (f'<form class="mailrow" id="email" data-event="{e["id"]}" novalidate><div class="lab">Not on iPhone? <span>Get the reminder by email.</span></div>'
            f'<div class="f"><input type="email" name="email" placeholder="Your email address" autocomplete="email" aria-label="Your email address" required>'
            f'<input class="hp" type="text" name="company" tabindex="-1" autocomplete="off" aria-hidden="true"><button type="submit">Email me</button></div>'
            f'<div class="fine">{promise} We use your address for nothing else. <a href="/privacy/">Privacy</a></div>'
            f'<div class="ts"></div><div class="merr" role="alert"></div></form>')

def entry_block(e, a, cc):
    org = (f'<a class="org" href="{esc(e["website"])}" rel="nofollow noopener">Enter on the organiser’s website ›</a>' if a["org"] else "")
    return (f'<div class="entry{" neutral" if a["neutral"] else ""}"><div class="q">{esc(a["label"])}</div><div class="a">{esc(a["big"])}</div>'
            + (f'<div class="b">{esc(a["sub"])}</div>' if a["sub"] else "")
            + f'<div class="go"><a class="savebtn" id="open" href="{STORE}web-{cc}-race">{esc(a["button"])}</a><div class="small">Opens in RunCalendar.<br>Free on iPhone · No account needed.</div></div>{org}{mail_row(e, a)}</div>')

# ---------------------------------------------------------------- race page
def race_page(e, manifest, siblings, cols_for_event):
    code = iso(e); cc = cslug(code); cname = (e.get("country") or {}).get("name") or ""
    slug = e["slug"]; path = f"/race/{slug}/"
    name = ename(e); confirmed = bool(e.get("next_date_confirmed"))
    date_txt = long_date(e["next_event_date"]) if confirmed else month_year(e["next_event_date"]) + " · date to be announced"
    short_date = weekday_date(e["next_event_date"]) if confirmed else month_year(e["next_event_date"])
    img = frame(manifest, e)
    region = e.get("state_name") or ""
    rslug = slugify(region) if region else ""
    crumbs = f'<a href="/races/">Races</a><span>›</span><a href="/races/{cc}/">{esc(cname)}</a><span>›</span>' + (f'<a href="/races/{cc}/{rslug}/">{esc(region)}</a><span>›</span>' if region else "") + esc(name)
    ch = "".join(f'<span class="chip {k}">{esc(t)}</span>' for k, t in chips(e))
    ls = legs(e)
    tiles = "".join(f'<div class="tile"><b>{esc(l["title"])}</b><span>{esc(l["sub"])}</span></div>' for l in ls if l["sub"] != "timed") + \
            "".join(f'<div class="tile"><b>{esc(l["title"])}</b><span>timed</span></div>' for l in ls if l["sub"] == "timed")
    course = e.get("course_summary")
    kd = "".join(f'<li><div class="k {k}">{sym}</div><div class="w">{esc(w)}</div><div class="v {vc}">{esc(v)}</div></li>' for k, sym, w, v, vc in key_dates(e))
    trust = ('<div class="trust"><span class="dot"></span>Date confirmed with the organiser · entry window checked by RunCalendar</div>' if confirmed
             else '<div class="trust"><span class="dot n"></span>Provisional date, projected from last year — the organiser has not announced this edition yet. We show the month only.</div>')
    desc = e.get("description") or ""
    about = f'<h2>About</h2><p>{esc(desc)}</p>' if len(desc) > 60 else ""
    dist = dist_line(e)
    more = "".join(row(s, f"web-{cc}-race", manifest) for s in siblings)
    more_label = f"More races in {esc(region)}" if region else f"More races in {esc(cname)}"
    more_href = f"/races/{cc}/{rslug}/" if region else f"/races/{cc}/"
    cols_html = ""
    if cols_for_event:
        cols_html = '<div class="label">In these collections</div><div class="more">' + "".join(f'<a href="{p}">{esc(t)}</a>' for t, p in cols_for_event) + '</div>'
    meta_desc = (e.get("hook") or f"{name} in {place_short(e)}.") + f" {short_date}." + (f" {dist}." if dist else "") + " Course, key dates and the race seen from above."
    ed = edition(e)
    ld = {"@context": "https://schema.org", "@type": "SportsEvent", "name": name, "sport": "Running", "url": SITE + path,
          "startDate": e["next_event_date"], "endDate": e["next_event_date"], "eventStatus": "https://schema.org/EventScheduled", "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
          "description": (e.get("hook") or desc[:200] or name),
          "location": {"@type": "Place", "name": place_short(e) or cname, "address": {"@type": "PostalAddress", "addressLocality": e.get("city_name") or "", "addressRegion": region, "addressCountry": code}}}
    if e.get("name") != name: ld["alternateName"] = e["name"]
    if img: ld["image"] = img
    if e["id"] in GUIDES: ld["subjectOf"] = {"@type": "Article", "headline": f"{name} race guide", "url": SITE + guide_path(e)}
    pc = e.get("primary_city") or {}
    if pc.get("lat") is not None: ld["location"]["geo"] = {"@type": "GeoCoordinates", "latitude": pc["lat"], "longitude": pc["lng"]}
    if e.get("website"):
        ld["organizer"] = {"@type": "Organization", "name": e["name"], "url": e["website"]}
        avail = "https://schema.org/SoldOut" if (ed.get("sold_out") or ed.get("registration_state") == "sold_out") else ("https://schema.org/InStock" if ed.get("registration_state") == "open" else None)
        # Entries not open yet, with a dated opening still ahead: say when they open (validFrom), so a machine
        # reading the page gets the same answer the green block gives a person.
        ro = ed.get("registration_opens")
        if not avail and ed.get("registration_state") in (None, "not_yet_open") and ro and d(ro) > TODAY: avail = "https://schema.org/PreOrder"
        if avail:
            ld["offers"] = {"@type": "Offer", "availability": avail, "url": e["website"]}
            if ro: ld["offers"]["validFrom"] = ro
            if ed.get("registration_closes"): ld["offers"]["validThrough"] = ed["registration_closes"]
    lang = {"US": "en-US", "GB": "en-GB", "AU": "en-AU", "CA": "en-CA", "IE": "en-IE", "NZ": "en-NZ", "ZA": "en-ZA"}.get(code, "en")
    ans = entry_answer(e, name, cname)
    if ans: ch = "".join(f'<span class="chip {k}">{esc(t)}</span>' for k, t in chips(e) if not (t.startswith("Entries open") or t == "Sold out"))   # the block says it
    title = f"{name} — {short_date}, {place_short(e) or cname} | RunCalendar"
    if ans and confirmed: title, meta_desc = ans["title"], ans["desc"]
    save_html = entry_block(e, ans, cc) if ans else f'<div class="saverow"><a class="savebtn" id="open" href="{STORE}web-{cc}-race">Save to my season</a><div class="small">Opens in RunCalendar.<br>Free on iPhone · No account needed.</div></div>'
    site_moved = bool(ans and ans["org"])     # the one outside link moves up into the block on an open race
    body = head(title, meta_desc, path, lang, ld=ld, og_image=img, noindex=not indexable(e)) + f"""
<div class="wrap">
  <div class="crumbs">{crumbs}</div>
  <div class="friend" id="friend" hidden>A friend wants to run this one with you</div>
  <div class="hero{'' if img else ' nopic'}">{f'<img src="{esc(img)}" alt="{esc(place_short(e) or cname)}, seen from above">' if img else '<span class="grad"></span>'}</div>
  <div class="racehead">
    <div class="when">{esc(date_txt)}</div>
    <h1>{esc(name)}</h1>
    <div class="place">{esc(place_long(e))}</div>
    {f'<div class="chips">{ch}</div>' if ch else ''}
    {f'<p class="hook">{esc(e["hook"])}</p>' if e.get("hook") else ''}
    {guide_row(e)}
    {save_html}
    {ny_line(e)}
  </div>
</div>

<div class="content">
  {('<h2>Course</h2>' + (f'<p>{esc(course)}</p>' if course else '') + (f'<div class="tiles">{tiles}</div>' if tiles else '')) if (course or tiles) else ''}

  {photos_block(e)}

  <h2>Key dates</h2>
  <ul class="dates">{kd}</ul>
  {trust}

  {about}

  {cta(f"web-{cc}-race", f"Save {esc(name)} in RunCalendar and your phone tells you the morning {'registration opens' if code in ('US', 'CA') else 'entries open'}, and again before {'it closes' if code in ('US', 'CA') else 'they close'}.")}

  {cols_html}

  {f'<div class="label">{more_label} <a class="r" href="{more_href}">All ›</a></div><ul class="races">{more}</ul>' if more else ''}

  <div class="foot">
    <div class="claim">Run this event? <a href="/claim/?event={e['id']}">Update it on runcalendar.com</a></div>
    {f'<a class="site" href="{esc(e["website"])}" rel="nofollow noopener">Visit event website ›</a>' if (e.get("website") and not site_moved) else ''}
  </div>
  <p class="fine">A confirmed date shows its day; a provisional one shows only its month, because we won't claim a day we don't have. This page is rebuilt every night from the RunCalendar catalogue.</p>
</div>
<script>
(function(){{
  var from = new URLSearchParams(location.search).get('from');
  var store = "{STORE}" + (from ? from : "web-{cc}-race");
  if (from === 'friend') document.getElementById('friend').hidden = false;   // the app's "Run it with me" link (17 Dec 2026)
  var btn = document.getElementById('open'); btn.href = store;
  var deep = "runcalendar://event/{e['id']}";
  if (/iPhone|iPad|iPod/.test(navigator.userAgent)) btn.addEventListener('click', function(ev){{
    ev.preventDefault();
    var f = document.createElement('iframe'); f.style.display = 'none'; f.src = deep; document.body.appendChild(f);
    setTimeout(function(){{ if (!document.hidden) location.href = store; }}, 1200);
  }});
  var mf = document.querySelector('form.mailrow');
  if (mf) {{
    // the email box, behind Cloudflare's bot check (loaded only when the runner goes to use the box, never on page view)
    var em = mf.querySelector('input[type=email]'), bt = mf.querySelector('button'), er = mf.querySelector('.merr');
    var tsId = null, tsToken = '', waiting = null;
    function fail(msg) {{ er.textContent = msg; bt.disabled = false; bt.textContent = 'Email me'; }}
    function loadCheck() {{
      if (document.getElementById('cf-ts')) return;
      window.rcTurnstile = function() {{
        tsId = turnstile.render(mf.querySelector('.ts'), {{ sitekey: '{TS_SITEKEY}', appearance: 'interaction-only',
          callback: function(t) {{ tsToken = t; if (waiting) {{ clearTimeout(waiting); waiting = null; send(); }} }},
          'expired-callback': function() {{ tsToken = ''; }},
          'error-callback': function() {{ tsToken = ''; if (waiting) {{ clearTimeout(waiting); waiting = null; fail('The robot check could not run. Please try again.'); }} }} }});
      }};
      var sc = document.createElement('script'); sc.id = 'cf-ts'; sc.async = true;
      sc.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=rcTurnstile';
      sc.onerror = function() {{ if (waiting) {{ clearTimeout(waiting); waiting = null; fail('The robot check could not load. Please try again.'); }} }};
      document.head.appendChild(sc);
    }}
    function send() {{
      var token = tsToken; tsToken = '';
      fetch('{FN_EMAIL}', {{method: 'POST', headers: {{'Content-Type': 'application/json', 'apikey': '{ANON}', 'Authorization': 'Bearer {ANON}'}},
        body: JSON.stringify({{action: 'subscribe', email: em.value.trim(), event_id: mf.getAttribute('data-event'), ts_token: token, company: mf.querySelector('input[name=company]').value}})}})
        .then(function(r){{ return r.json().then(function(j){{ return [r.ok, j]; }}); }})
        .then(function(x){{
          if (x[0] && x[1].ok) mf.innerHTML = '<div class="ok">Check your inbox. We have sent a link to confirm your address; the reminder starts once you click it.</div>';
          else {{ fail((x[1] && x[1].error) || 'Something went wrong. Please try again.'); if (tsId !== null && window.turnstile) turnstile.reset(tsId); }}
        }})
        .catch(function(){{ fail('Network problem. Please try again.'); if (tsId !== null && window.turnstile) turnstile.reset(tsId); }});
    }}
    em.addEventListener('focus', loadCheck, {{once: true}});
    mf.addEventListener('submit', function(ev){{
      ev.preventDefault(); er.textContent = '';
      if (!/^[^\\s@]+@[^\\s@]+\\.[^\\s@]{{2,}}$/.test(em.value.trim())) {{ er.textContent = 'Please enter a valid email address.'; em.focus(); return; }}
      bt.disabled = true; bt.textContent = 'Sending…';
      if (tsToken) {{ send(); return; }}
      loadCheck();
      waiting = setTimeout(function() {{ waiting = null; fail('The robot check is taking too long. Please try again.'); }}, 20000);
    }});
    // arriving from a list's "Email me" button: land on the box, cursor in it
    if (location.hash === '#email') window.addEventListener('load', function() {{ setTimeout(function() {{
      var box = mf.closest('.entry') || mf;      // show the whole answer block, the date above the box
      window.scrollTo(0, box.getBoundingClientRect().top + window.scrollY - 90); em.focus({{preventScroll: true}});
    }}, 80); }});
  }}
}})();
</script>
""" + FOOT
    write(path, body)

# ---------------------------------------------------------------- opening this week
# Design/website_opening_this_week_mock.html (owner: "Build as drawn", 30 Nov 2026). One page per main market, rebuilt
# nightly: what opens in the next seven days (organiser-dated), what the checker saw open or sell out in the last
# seven, what closes this week. "This week" is the next seven days from today. Core races lead, then guide races,
# then races with an edited hook. /opening-this-week/ is the United States page (canonical /opening-this-week/us/).
OPEN_SHOW = 6
def opening_lists(listed):
    week = TODAY + datetime.timedelta(days=7)
    lead = lambda e: (e.get("tier") != "core", e["id"] not in GUIDES, not e.get("hook"), ename(e).lower())
    opens, opened, closes, sold = [], [], [], []
    for e in listed:
        ed = edition(e); st = ed.get("registration_state"); so = bool(ed.get("sold_out")) or st == "sold_out"
        ro, rc = ed.get("registration_opens"), ed.get("registration_closes"); fl = FLIPS.get(ed.get("id")) or {}
        if so:
            if fl.get("sold"): sold.append((fl["sold"], e))
        elif ro and TODAY <= d(ro) <= week and st in (None, "not_yet_open"): opens.append((ro, e))
        elif st == "open":
            if fl.get("opened"): opened.append((fl["opened"], e))
            # a close the day before the race is just "this weekend's race": only windows that shut well ahead
            if rc and TODAY <= d(rc) <= week and (d(e["next_event_date"]) - d(rc)).days > 6: closes.append((rc, e))
    opens.sort(key=lambda x: (x[0], lead(x[1]))); closes.sort(key=lambda x: (x[0], lead(x[1])))
    opened.sort(key=lambda x: (-d(x[0]).toordinal(), lead(x[1]))); sold.sort(key=lambda x: (-d(x[0]).toordinal(), lead(x[1])))
    return opens, opened, closes, sold

def near_day(s):
    n = (d(s) - TODAY).days
    return "today" if n == 0 else "tomorrow" if n == 1 else "yesterday" if n == -1 else d(s).strftime("%a %-d %b")

def orow(e, token, manifest, status, cls="g"):
    href = f"/race/{e['slug']}/"; img = frame(manifest, e)
    sq = f'<img src="{esc(img)}" alt="" loading="lazy">' if img else '<span class="grad"></span>'
    date = weekday_date(e["next_event_date"]) if e.get("next_date_confirmed") else month_year(e["next_event_date"])
    dist = dist_line(e)
    return f"""<li class="race">
  <a class="sq" href="{href}">{sq}</a>
  <div class="t"><h3><a href="{href}">{esc(ename(e))}</a>{f' <a class="gbadge" href="{guide_path(e)}">Guide</a>' if e["id"] in GUIDES else ''}</h3><div class="meta"><b>{esc(date)}</b> · {esc(place_short(e))}{(" · " + esc(dist)) if dist else ""}</div><div class="ost {cls}">{esc(status)}</div></div>
  <div class="acts"><a class="save" href="{STORE}{token}"{alt_attrs(e)}>Save</a></div>
</li>"""

def folded(rows, label):
    # the first six show; the rest sit behind one pill, on the same page (Google reads them all)
    if len(rows) <= OPEN_SHOW: return f'<ul class="races">{"".join(rows)}</ul>'
    return (f'<ul class="races">{"".join(rows[:OPEN_SHOW])}</ul><details class="omore"><summary>{esc(label)} ›</summary>'
            f'<ul class="races">{"".join(rows[OPEN_SHOW:])}</ul></details>')

def opening_page(code, cname, cin, lang, listed, manifest, markets):
    cc = cslug(code); path = f"/opening-this-week/{cc}/"; token = f"web-{cc}-opening"
    reg = code in ("US", "CA"); noun = "registration" if reg else "entries"; Noun = noun.capitalize(); v = "s" if reg else ""
    opens, opened, closes, sold = opening_lists(listed)
    n = len(opens)
    # opening this week, by day: the day headings carry the first six, the fold carries the rest under their own headings
    def by_day(pairs):
        out, last = [], None
        for day, e in pairs:
            if day != last:
                out.append(f'</ul><div class="oday">{d(day).strftime("%A %-d %B")}{" <span>Today</span>" if d(day) == TODAY else ""}</div><ul class="races">'); last = day
            out.append(orow(e, token, manifest, f"{Noun} open{v} {near_day(day)}"))
        return ("".join(out)[5:] + "</ul>") if out else ""
    # the six that show are the week's leading races (core, then guide races, then hooked), still read by day
    lead = lambda e: (e.get("tier") != "core", e["id"] not in GUIDES, not e.get("hook"), ename(e).lower())
    top = {e["id"] for e in sorted((e for _, e in opens), key=lead)[:OPEN_SHOW]}
    opens_html = by_day([x for x in opens if x[1]["id"] in top]) + (f'<details class="omore"><summary>All {n} opening this week ›</summary>{by_day([x for x in opens if x[1]["id"] not in top])}</details>' if n > OPEN_SHOW else "")
    opened_html = folded([orow(e, token, manifest, f"Opened {near_day(day)}") for day, e in opened], f"All {len(opened)} just opened")
    closes_html = folded([orow(e, token, manifest, f"{Noun} close{v} {near_day(day)}") for day, e in closes], f"All {len(closes)} closing this week")
    sold_html = folded([orow(e, token, manifest, f"Sold out {near_day(day)}", "n") for day, e in sold], f"All {len(sold)} sold out this week")
    races = lambda k: f"{k} race{'s' if k != 1 else ''}"
    names = [ename(e) for e in sorted((e for _, e in opens), key=lead)[:2]]
    if n:
        title = f"Race {noun} opening this week: {races(n)} in {cin}"
        sub = f"{races(n).capitalize()} open{'s' if n == 1 else ''} {noun} in the next seven days. Save one and RunCalendar tells you the morning {'it' if reg else 'they'} open{v}."
        lead_names = (", ".join(names) + f" and {n - len(names)} more") if n > len(names) else " and ".join(names)
        desc = f"{lead_names} open {noun} in {cin} this week." + (f" {len(opened)} opened in the last seven days." if opened else "") + " Checked against each organiser's page and rebuilt every night."
    else:
        title = f"Race {noun} opening this week in {cin}"
        sub = (f"No race in {cin} has a dated opening in the next seven days. {races(len(opened)).capitalize()} opened in the last seven." if opened
               else f"No race in {cin} has a dated opening in the next seven days. Save a race and RunCalendar tells you the morning {noun} open{v}.")
        desc = f"Which races in {cin} open {noun} this week, which just opened and which sold out. Checked against each organiser's page and rebuilt every night."
    if len(title) + 14 <= 62: title += " | RunCalendar"
    on = ' class="on"'
    pills = "".join(f'<a{on if c == code else ""} href="/opening-this-week/{cslug(c)}/">{esc(nm)}</a>' for c, nm in markets)
    tiles = "".join(f'<div class="tile"><b>{k:,}</b><span>{esc(lbl)}</span></div>' for k, lbl in
                    [(n, "opening this week"), (len(opened), "opened in the last 7 days"), (len(closes), "closing this week"), (len(sold), "sold out this week")])
    sec = lambda label, right, body: f'<div class="label">{label} <span class="r">{right}</span></div>{body}' if body else ""
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": f"Race {noun} opening this week in {cin}", "url": SITE + path, "dateModified": TODAY.isoformat()}
    empty = not (n or opened or closes or sold)       # nothing to say this week: the page stays for the pills, out of Google
    body = head(title, desc, path, lang, ld=ld, noindex=empty) + f"""
<div class="wrap">
  <div class="owk">
    <div class="eyebrow">{esc(cname)} · updated {TODAY.strftime("%a %-d %b")}</div>
    <h1>Opening this week</h1>
    <p class="sub">{esc(sub)}</p>
    {f'<p class="notios" hidden>Not on iPhone? Choose a race and we’ll email you the morning {"it" if reg else "they"} open{v}.</p>' if n else ''}
    <div class="pills">{pills}</div>
    {ny_banner() if code == "US" else ""}
    <div class="ocount">{tiles}</div>
    {sec("Opening this week", f"{races(n)} · by day", opens_html) if n else ""}
    {sec("Just opened", f"{races(len(opened))} · newest first", opened_html) if opened else ""}
    {sec("Closing this week", races(len(closes)), closes_html) if closes else ""}
    {sec("Sold out this week", races(len(sold)), sold_html) if sold else ""}
    {cta(token, f"Save any of these in RunCalendar and your phone tells you the morning {noun} open{v}, and again before {'it' if reg else 'they'} close{v}.")}
    <p class="fine">Opening dates are the organisers’ own. “Just opened” and “Sold out” are what RunCalendar saw change on the organiser’s page or entry platform in the last seven days. This page is rebuilt every night. Last updated {TODAY.strftime("%-d %B %Y")}.</p>
  </div>
</div>
""" + FOOT
    write(path, body)
    if code == "US": write("/opening-this-week/", body)     # the menu's door; canonical stays /opening-this-week/us/
    return n, len(opened), len(closes), len(sold)

# ---------------------------------------------------------------- the home page's door
# Design/website_home_door_mock.html (owner: "Yes love it all - white first screen", 30 Nov 2026). The home page's
# first screen carries a moving strip of this week's real openings, and the band under it six of them; both live
# between markers in index.html (OPENING-STRIP, OPENING-BAND) and are refreshed here from the United States lists.
# ---------------------------------------------------------------- New Year's Day is entry day
# Design/website_new_years_day_mock.html (owner: "Yes, put the New Year's Day page live", 16 Dec 2026). /new-years-day/:
# every US race whose organiser opens registration on 1 January 2027, rebuilt nightly, so a race that moves its day
# leaves the page by itself and the words turn to "opened" after the day. Campaign token web-us-newyear.
NY_DAY = "2027-01-01"
NY_LEAD = ["detroit-free-press-marathon-presented-by-msufcu", "under-armour-chicago-10k", "hap-crim-festival-of-races",
           "vail-hillclimb", "denver-mother-s-day-5k", "erie-marathon-at-presque-isle"]
NY_NOTE = ["Detroit Free Press Marathon", "Denver Mother’s Day 5K"]      # the two reminders drawn in the hero
NY_CSS = """
.nyhero{background:linear-gradient(160deg,#0B6E4D,#053F2D);color:#fff}.nyhero .wrap{display:grid;grid-template-columns:1.25fr 1fr;gap:48px;align-items:center;padding-top:64px;padding-bottom:68px}
.nyhero h1{font-size:56px;font-weight:800;letter-spacing:-.035em;line-height:1.02;text-wrap:balance}.nyhero h1 span{color:#8FE6C4}
.nyhero p{font-size:18px;line-height:1.55;color:rgba(255,255,255,.9);margin-top:18px;max-width:500px}
.nyget{display:flex;align-items:center;gap:14px;margin-top:26px}.nyget img{height:52px;width:auto;display:block}.nyget > img{width:52px;border-radius:13px}
.nyphone{background:rgba(0,0,0,.28);border:1px solid rgba(255,255,255,.14);border-radius:28px;padding:26px 16px 18px}
.nyclock{text-align:center;font-weight:600;font-size:15px;color:rgba(255,255,255,.85)}.nyclock b{display:block;font-size:64px;font-weight:700;letter-spacing:-.03em;line-height:1;color:#fff;margin:2px 0 20px}
.nynote{display:flex;gap:11px;align-items:center;background:rgba(255,255,255,.14);border-radius:18px;padding:12px 13px;margin-top:8px}.nynote img{width:38px;height:38px;border-radius:9px}.nynote div{font-size:14px;line-height:1.3;min-width:0}.nynote b{display:block;font-weight:700}
.ny{max-width:1040px}.nyhero .wrap{max-width:1040px}.nynarrow{max-width:860px;margin:0 auto}
.nystats{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-top:28px}.nystats .tile b{font-size:26px;letter-spacing:-.02em}.nystats .tile span{font-size:13px}
.nyh{font-size:24px;font-weight:800;letter-spacing:-.02em;margin:48px 0 4px}.nysub{font-size:15.5px;line-height:1.5;color:var(--secondary);margin-bottom:16px}
.nybigs{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.nybig{border:1px solid var(--hairline);border-radius:14px;overflow:hidden;background:#fff;color:inherit;text-decoration:none}.nybig img{width:100%;display:block}
.nybig span{display:block;padding:12px 14px 14px}.nybig b{display:block;font-size:17px;font-weight:800;letter-spacing:-.015em;line-height:1.2}.nybig i,.nybig em{display:block;font-style:normal;font-size:13.5px;font-weight:600;color:var(--secondary);margin-top:4px}.nybig em{color:var(--greenDeep)}
.ny .pills a span{color:var(--muted);font-weight:600}.ny .oday{font-size:17px;margin-top:30px;scroll-margin-top:14px}.ny .races .race:first-child{border-top:0}.ny .notios{font-size:15px;font-weight:600;color:var(--secondary);margin:-8px 0 16px}.ny .fine{margin-bottom:60px}
@media(max-width:760px){.nyhero .wrap{grid-template-columns:1fr;gap:30px;padding-top:36px;padding-bottom:36px}.nyhero h1{font-size:40px}.nyhero p{font-size:16.5px}.nyclock b{font-size:52px;margin-bottom:14px}.nystats{grid-template-columns:1fr 1fr}.nybigs{grid-template-columns:1fr}}
@media(max-width:720px){.ny .race{grid-template-columns:60px minmax(0,1fr) auto;gap:12px}.ny .acts{grid-column:auto}}
"""
def ny_dist(e):
    # our Crim half marathon row is on no page we could read (16 Dec 2026): left off here until the organiser publishes its 2027 list
    if e["slug"] == "hap-crim-festival-of-races": return "10 Mile · 5 Mile · 5K"
    # a US page: a kids' dash of a few hundred metres is left off, and an untitled 6.4 km is the organizer's 4 mile
    return " · ".join("4 mile" if x == "6.4 km" else x for x in dist_line(e).split(" · ") if not re.match(r"0\.\d+ km$", x))

def ny_events(listed):
    ok = ("not_yet_open", None) if TODAY < d(NY_DAY) else ("not_yet_open", "open", None)
    return [e for e in listed if (ed := edition(e)).get("registration_opens") == NY_DAY and ed.get("registration_state") in ok and not ed.get("sold_out")]

# The doors to the page (owner: "Yes, add the banners and the race page lines", 16 Dec 2026): a bar under the home page's
# menu (between NEWYEAR markers in index.html), a banner on /races/us/ and the US opening-this-week page, one line on each
# listed race's page. ALL COME DOWN BY THEMSELVES after NY_BANNER_END; the page itself stays.
NY_BANNER_END = "2027-01-10"
NY = {"ids": set()}      # filled in main() before any page is written
def ny_fill(us_events):
    if TODAY <= d(NY_BANNER_END): NY["ids"] = {e["id"] for e in ny_events([e for e in us_events if visible_in_lists(e)])}
def ny_words(): return f"{len(NY['ids'])} US races {'opened registration' if TODAY >= d(NY_DAY) else 'open registration'} January&nbsp;1"
def ny_bar():
    if not NY["ids"]: return ""
    return ("<style>.nybar{display:block;background:#053F2D;color:#fff;text-decoration:none;text-align:center;font-size:15.5px;font-weight:600;line-height:1.4;padding:13px 20px}"
            ".nybar b{font-weight:800}.nybar b span{color:#8FE6C4}.nybar:hover u{text-decoration:underline}.nybar u{text-decoration:none;white-space:nowrap}@media(max-width:720px){.nybar{font-size:14px;padding:11px 16px}.nybar b{display:block;font-size:15.5px}}</style>"
            f'<a class="nybar" href="/new-years-day/"><b>New Year’s Day is <span>entry day.</span></b> {ny_words()} <u>›</u></a>')
def ny_banner():
    if not NY["ids"]: return ""
    return ("<style>.nyban{display:flex;align-items:center;justify-content:space-between;gap:16px 24px;background:linear-gradient(160deg,#0B6E4D,#053F2D);color:#fff;text-decoration:none;border-radius:16px;padding:18px 22px;margin-top:22px}"
            ".nyban b{display:block;font-size:21px;font-weight:800;letter-spacing:-.02em;line-height:1.2}.nyban b span{color:#8FE6C4}.nyban i{display:block;font-style:normal;font-size:14.5px;font-weight:600;color:rgba(255,255,255,.9);margin-top:4px}"
            ".nyban em{font-style:normal;font-size:14.5px;font-weight:700;background:#fff;color:#01754F;border-radius:999px;padding:9px 16px;white-space:nowrap}@media(max-width:720px){.nyban{padding:16px}.nyban b{font-size:18px}}</style>"
            f'<a class="nyban" href="/new-years-day/"><div><b>New Year’s Day is <span>entry day.</span></b><i>{ny_words()}</i></div><em>See them ›</em></a>')
def ny_line(e):
    if e["id"] not in NY["ids"]: return ""
    return f'<p style="margin-top:14px;font-size:15px;font-weight:700"><a href="/new-years-day/" style="color:var(--greenDeep);text-decoration:none">One of {len(NY["ids"])} US races {"that opened" if TODAY >= d(NY_DAY) else "opening"} on New Year’s Day ›</a></p>'

def new_year_page(listed, manifest):
    past = TODAY >= d(NY_DAY)
    evs = ny_events(listed)
    if not evs: return 0
    token = "web-us-newyear"; path = "/new-years-day/"; n = len(evs)
    states = sorted({e["state_name"] for e in evs if e.get("state_name")})
    has = lambda lo, hi: sum(any(lo <= (x.get("distance_km") or 0) <= hi for x in edition(e).get("event_distances") or []) for e in evs if not (lo > 20 and e["slug"] == "hap-crim-festival-of-races"))
    when = lambda e: weekday_date(e["next_event_date"]) if e.get("next_date_confirmed") else month_year(e["next_event_date"])
    verb = "opened" if past else "open"
    tiles = "".join(f'<div class="tile"><b>{k}</b><span>{l}</span></div>' for k, l in
                    [(n, f"races {verb} January 1"), (has(4.9, 5.1), "have a 5K"), (has(20.9, 21.5), "have a half marathon"), (has(42, 42.3), "have a marathon")])
    by = {e["slug"]: e for e in evs}
    bigs = "".join(f'<a class="nybig" href="/race/{e["slug"]}/"><img src="{esc(frame(manifest, e))}" alt="{esc(ename(e))} seen from above"><span><b>{esc(ename(e))}</b><i>{esc(when(e))} · {esc(place_short(e))}</i><em>{esc(ny_dist(e))}</em></span></a>'
                   for e in (by[s] for s in NY_LEAD if s in by) if frame(manifest, e))
    def nrow(e):
        img = frame(manifest, e); sq = f'<img src="{esc(img)}" alt="" loading="lazy">' if img else '<span class="grad"></span>'; dist = ny_dist(e)
        return f"""<li class="race">
  <a class="sq" href="/race/{e['slug']}/">{sq}</a>
  <div class="t"><h3><a href="/race/{e['slug']}/">{esc(ename(e))}</a></h3><div class="meta"><b>{esc(when(e))}</b> · {esc(place_short(e))}{(" · " + esc(dist)) if dist else ""}</div></div>
  <div class="acts"><a class="save" href="{STORE}{token}"{alt_attrs(e)}>Save</a></div>
</li>"""
    pills = "".join(f'<a href="#{slugify(s)}">{esc(s)} <span>{sum(e.get("state_name") == s for e in evs)}</span></a>' for s in states)
    lists = "".join(f'<h3 class="oday" id="{slugify(s)}">{esc(s)}</h3><ul class="races">{"".join(nrow(e) for e in sorted(evs, key=lambda e: e["next_event_date"]) if e.get("state_name") == s)}</ul>' for s in states)
    badge = f'<a href="{STORE}{token}"><img src="/assets/appstore-badge-black.svg" width="156" height="52" alt="Download on the App Store"></a>'
    notes = "".join(f'<div class="nynote"><img src="/assets/appicon-180.png" alt=""><div><b>Registration opens today</b>{x}</div></div>' for x in NY_NOTE)
    sub = (f"{n} races across {len(states)} states opened registration on January 1. Save yours, and RunCalendar tells you before it closes." if past
           else f"{n} races across {len(states)} states open registration on January 1. Pick yours now, and RunCalendar tells you on New Year’s morning.")
    title = f"{n} races {verb} registration on New Year's Day 2027"
    desc = f"Detroit Free Press Marathon, Chicago 10K and {n - 2} more US races {verb} registration on January 1, 2027. Find yours by state and get a reminder."
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "New Year's Day is entry day", "url": SITE + path, "dateModified": TODAY.isoformat()}
    lottery = " Waldo 100K opens its entry lottery on January 1." if "waldo-100k" in by else ""
    body = head(title, desc, path, "en-US", ld=ld).replace("</head>", f"<style>{NY_CSS}</style>\n</head>") + f"""
<header class="nyhero"><div class="wrap"><div><h1>New Year’s Day is <span>entry day.</span></h1>
<p>{sub}</p>
<div class="nyget"><img src="/assets/appicon-180.png" alt="RunCalendar app icon">{badge}</div></div>
<div class="nyphone" aria-label="What the reminder looks like"><div class="nyclock">Friday, January 1<b>8:00</b></div>{notes}</div></div></header>
<div class="wrap ny">
  <div class="nystats">{tiles}</div>
  <h2 class="nyh">Start the year with one of these</h2><p class="nysub">From a Mother’s Day 5K to a marathon that crosses into Canada and back.</p>
  <div class="nybigs">{bigs}</div>
  <div class="nynarrow">
    <h2 class="nyh">Find yours by state</h2><p class="nysub">{"Registration is open. Save a race and you’ll hear before it closes." if past else "Save a race now. You’ll hear the morning it opens."}</p>
    {"" if past else '<p class="notios" hidden>Not on iPhone? Choose a race and we’ll email you the morning it opens.</p>'}
    <div class="pills">{pills}</div>{lists}
    {cta(token, "Save any of these in RunCalendar and your phone tells you the morning registration opens, and again before it closes.")}
    <p class="fine">Opening dates are the organizers’ own, and some may change.{lottery} A date shown as a month only is still to be confirmed. This page is rebuilt every night. Last updated {TODAY.strftime("%B %-d, %Y")}.</p>
  </div>
</div>
""" + FOOT
    write(path, body)
    return n

HOME = {}
def home_cards(listed, manifest):
    opens, opened, closes, sold = opening_lists(listed)
    lead = lambda e: (e.get("tier") != "core", e["id"] not in GUIDES, not e.get("hook"), ename(e).lower())
    top = sorted(opens, key=lambda x: lead(x[1]))[:6]
    top.sort(key=lambda x: x[0])
    picks = ([("g", f"Opens {near_day(day)}", e) for day, e in top] + [("a", f"Closes {near_day(day)}", e) for day, e in closes[:2]]
             + [("n", f"Sold out {near_day(day)}", e) for day, e in sold[:2]] + [("g", f"Opened {near_day(day)}", e) for day, e in opened[:4]])
    def card(cls, status, e, tag="a"):
        img = frame(manifest, e)
        sq = f'<img src="{esc(img)}" alt="" loading="lazy">' if img else ""
        return (f'<{tag} class="tk" href="/race/{e["slug"]}/"><span class="sq">{sq}</span><span><b class="{cls}">{esc(status)}</b>'
                f'<i>{esc(ename(e))}</i><u>{esc(place_short(e))}</u></span></{tag}>')
    if not picks: return "", "", 0
    row = "".join(card(*p) for p in picks)
    # the row twice: the strip slides by half its width and starts again without a seam; the copy is hidden from readers
    again = row.replace("<a ", '<a tabindex="-1" ')
    strip = f'<div class="run">{row}<span class="again" aria-hidden="true">{again}</span></div>'
    band = "".join(card(*p) for p in picks[:6])
    return strip, band, len(opens)

# The wall's races, in order: the ones a runner anywhere recognises from the air. A slug that rolls with its edition
# simply drops out until it is corrected here (the fill below keeps the wall full).
WALL = ["130th-boston-marathon", "tcs-london-marathon-2026", "tcs-sydney-marathon", "tokyo-marathon-2026", "bmw-berlin-marathon",
        "tcs-new-york-city-marathon", "cape-town-marathon", "paris-marathon", "new-zealand-sotheby-s-international-realty-queenstown-marathon",
        "big-sur-international-marathon", "bank-of-america-chicago-marathon", "comrades-marathon"]
def home_wall(by_country, manifest):
    # the satellite wall (owner, 30 Nov 2026): the owner-chosen hero race of each country, whole frames at their own
    # 16:10 so Apple's mark is never cropped; the row twice for a seamless drift.
    by_slug = {x["slug"]: x for evs in by_country.values() for x in evs}
    picks = [by_slug[sl] for sl in WALL if sl in by_slug and frame(manifest, by_slug[sl])]
    if len(picks) < 6:      # a hero slug rolled with its edition: fill from the core races that have a frame
        seen = {e["id"] for e in picks}
        for code in MAIN_MARKETS:
            for x in by_country.get(code, []):
                if len(picks) >= 10: break
                if x.get("tier") == "core" and x["id"] not in seen and frame(manifest, x): picks.append(x); seen.add(x["id"])
    def tile(e, extra=""):
        where = place_short(e) if iso(e) in CODE_COUNTRIES else ((e.get("city_name") or "") + (", " if e.get("city_name") else "") + ((e.get("country") or {}).get("name") or ""))
        return (f'<a class="swt" href="/race/{e["slug"]}/"{extra}><img src="{esc(frame(manifest, e))}" alt="{esc(where)}, seen from above" loading="lazy" width="1280" height="800">'
                f'<span><b>{esc(ename(e))}</b><i>{esc(where)}</i></span></a>')
    if not picks: return ""
    first = "".join(tile(e) for e in picks); again = "".join(tile(e, ' tabindex="-1"') for e in picks)
    return f'<div class="run">{first}<span class="again" aria-hidden="true">{again}</span></div>'

# ---------------------------------------------------------------- main
# ---------------------------------------------------------------- the world Races page (owner: "Go ahead and build it", 1 Dec 2026)
# A page called Races showed no race: a grey box of country names. Now, under the search: a row of real races a visitor
# can still enter, then the seven main countries as photograph tiles (her picks, our own guide photographs), then the
# rest of the directory.
# OPEN FOR ENTRY NOW, chosen every night, never by hand: registration reads open (and not sold out), the day is
# confirmed and at least two days off; races with a published guide lead, then core races; soonest race day first;
# no more than two from one country; eight shown, in date order. A race leaves when it closes, sells out or is run.
NOW_SHOW = 8
def open_now(events, manifest):
    pool = []
    for e in events:
        if not visible_in_lists(e) or not e.get("next_date_confirmed") or not frame(manifest, e): continue
        ed = edition(e)
        if ed.get("registration_state") != "open" or ed.get("sold_out"): continue
        if (d(e["next_event_date"]) - TODAY).days < 2: continue
        if e["id"] not in GUIDES and e.get("tier") != "core": continue
        pool.append(e)
    pool.sort(key=lambda e: (e["id"] not in GUIDES, e["next_event_date"], ename(e).lower()))
    picks, per = [], collections.Counter()
    for e in pool:
        if per[iso(e)] >= 2: continue
        picks.append(e); per[iso(e)] += 1
        if len(picks) == NOW_SHOW: break
    picks.sort(key=lambda e: (e["next_event_date"], ename(e).lower()))
    cards = []
    for e in picks:
        reg = iso(e) in ("US", "CA"); ed = edition(e); rc = ed.get("registration_closes")
        st = ("Registration open" if reg else "Entries open") + (f" · closes {d(rc).strftime('%a %-d %b')}" if rc and d(rc) >= TODAY else "")
        where = place_short(e) or ""
        cname = (e.get("country") or {}).get("name") or ""
        if cname and iso(e) not in ("US",) and cname not in where: where = (where + ", " + cname) if where else cname
        cards.append(f'<a class="nw" href="/race/{e["slug"]}/"><span class="im"><img src="{esc(frame(manifest, e))}" alt="{esc(ename(e))} from above"></span>'
                     f'<b>{esc(ename(e))}</b><span class="m">{esc(weekday_date(e["next_event_date"], False))} · {esc(where)}</span><span class="s">{esc(st)}</span></a>')
    return "".join(cards)

# The seven main countries, each pictured by the race the owner named (1 Dec 2026). Matched by the race's display name,
# never by slug (slugs roll with editions); the photograph is that race's guide photograph from our own bucket.
TILE_RACE = {"US": "New York City Marathon", "GB": "London Marathon", "AU": "Sydney Marathon", "ZA": "Cape Town Marathon",
             "CA": "Vancouver Marathon", "IE": "Dublin Marathon", "NZ": "Queenstown Marathon"}
def country_tiles(by_country, country_name):
    tiles = []
    for k, code in enumerate(MAIN_MARKETS):
        if code not in by_country: continue
        want = TILE_RACE.get(code)
        e = next((x for x in by_country[code] if ename(x) == want and (GUIDES.get(x["id"]) or {}).get("hero_image_url")), None)
        if not e:      # the named race has no photograph today: any guide photograph from that country, else a plain tile
            e = next((x for x in by_country[code] if (GUIDES.get(x["id"]) or {}).get("hero_image_url")), None)
        img = f'<img src="{esc(GUIDES[e["id"]]["hero_image_url"])}" alt="{esc(ename(e))}" loading="lazy">' if e else ""
        cap = f'<i>{esc(ename(e))}</i>' if e else ""
        tiles.append(f'<a class="cy{" big" if k == 0 else ""}" href="/races/{cslug(code)}/">{img}<span class="sc"></span><span class="tx"><b>{esc(country_name[code])}</b>{cap}</span></a>')
    return "".join(tiles)

def main():
    os.makedirs(ROOT, exist_ok=True)
    with open(os.path.join(ROOT, "_catalogue.css"), "w") as f: f.write(open(CSS_SRC).read())
    print("fetching…", file=sys.stderr)
    events = fetch_events()
    cols = fetch_collections()
    manifest = fetch_manifest()
    GUIDES.update(fetch_guides())
    PHOTOS.update(fetch_photos())
    FLIPS.update(fetch_flips())
    print(f"{len(events)} events, {len(cols)} collections, {len(manifest)} satellite frames, {sum(map(len, PHOTOS.values()))} organiser photos on {len(PHOTOS)} races", file=sys.stderr)
    by_id = {e["id"]: e for e in events}
    col_paths = collections.defaultdict(list)
    for c in cols:
        iso_ = (c.get("countries") or [None])[0]
        mood = c["slug"][:-3] if iso_ and c["slug"].endswith("-" + iso_.lower()) else c["slug"]
        p = "/guides/" if c["slug"] == "race-guides" else (f"/collections/{cslug(iso_)}/{mood}/" if iso_ else f"/collections/{mood}/")
        for eid in c["members"]:
            if eid in by_id: col_paths[eid].append((c["title"], p))

    by_country = collections.defaultdict(list)
    for e in events:
        if iso(e): by_country[iso(e)].append(e)
    for code in by_country: by_country[code].sort(key=lambda e: (e["next_event_date"], e["id"]))
    country_name = {code: (evs[0].get("country") or {}).get("name") for code, evs in by_country.items()}
    codes = sorted(by_country, key=lambda c: (MAIN_MARKETS.index(c) if c in MAIN_MARKETS else 99, country_name[c]))

    sitemap_pages, sitemap_races = ["/races/"], []
    lang_of = lambda code: {"US": "en-US", "GB": "en-GB", "AU": "en-AU", "CA": "en-CA", "IE": "en-IE", "NZ": "en-NZ", "ZA": "en-ZA"}.get(code, "en")

    world_idx = []

    ny_fill(by_country.get("US", []))
    for code in codes:
        if ONLY and code not in ONLY: continue
        evs = by_country[code]; cname = country_name[code]; cc = cslug(code); lang = lang_of(code); cin = in_country(code, cname)
        listed = [e for e in evs if visible_in_lists(e)]
        token = f"web-{cc}-hub"
        # hero: owner's chosen race, else the first core race, else the first race
        hero_e = next((e for e in evs if e["slug"] == HERO.get(code)), None) or next((e for e in listed if e.get("tier") == "core" and frame(manifest, e)), None) \
                 or next((e for e in listed if frame(manifest, e)), None) or (listed[0] if listed else evs[0])
        hero_img = frame(manifest, hero_e); hero_cap = place_short(hero_e) or cname
        # search index
        idx = [[e["slug"], ename(e), place_short(e), (weekday_date(e["next_event_date"], False) if e.get("next_date_confirmed") else month_year(e["next_event_date"])), dist_line(e),
                re.sub(r"\s+", " ", (ename(e) + " " + (e.get("name") or "") + " " + (e.get("city_name") or "") + " " + (e.get("state_name") or "") + " " + (e.get("state_code") or "")).lower())] for e in listed]
        idx_path = f"/races/{cc}/search.json"
        os.makedirs(os.path.join(ROOT, "races", cc), exist_ok=True)
        with open(os.path.join(ROOT, "races", cc, "search.json"), "w") as f: json.dump(idx, f, ensure_ascii=False, separators=(",", ":"))
        # the world index (home-page card + world hub, 2026-10-13): the same rows with the country in the place and the haystack
        world_idx += [[r[0], r[1], (r[2] + " · " if r[2] else "") + cname, r[3], r[4], r[5] + " " + cname.lower()] for r in idx]
        # months
        months = sorted({month_key(e["next_event_date"]) for e in listed})[:14]
        month_links = [(month_label(m), f"/races/{cc}/{m}/") for m in months]
        # regions
        by_region = collections.defaultdict(list)
        for e in listed:
            if e.get("state_name"): by_region[e["state_name"]].append(e)
        regions = sorted(by_region)
        # the hub lists regions with a real calendar (3+); a one-race oddity still gets its (noindex) page but no slot in the box
        listed_regions = [r for r in regions if len(by_region[r]) >= 3]
        region_links = [(r, f"/races/{cc}/{slugify(r)}/") for r in listed_regions] if len(listed_regions) >= 2 else []
        coming = "".join(row(e, token, manifest) for e in listed[:COMING_UP])
        see_all = (f"See all {len(listed):,} races in {cin} by month ›", f"/races/{cc}/{months[0]}/") if months else None
        sub = f"{len(listed):,} upcoming races, from the big city starts to your own town's. Every date checked against the organiser. {TAGLINE}"
        cols_html = collection_cards(cols, code, {"name": cin})
        country_html = guide_strip(listed, cname) + cols_html
        hub_page(f"/races/{cc}/", f'<a href="/races/">Races</a><span>›</span>{esc(cname)}', f"Race calendar · {esc(cname)}", f"Running races in {cin}", sub,
                 f"Search {len(listed):,} races in {cin}", idx_path, hero_img, hero_cap, month_links, region_links, None, coming, see_all, token, country_html, lang)
        sitemap_pages.append(f"/races/{cc}/")
        if code in MAIN_MARKETS:
            markets = [(c, country_name[c]) for c in MAIN_MARKETS if c in by_country and (not ONLY or c in ONLY)]
            counts = opening_page(code, cname, cin, lang, listed, manifest, markets)
            if code == "US": HOME["cards"] = home_cards(listed, manifest)
            if code == "US" and new_year_page(listed, manifest): sitemap_pages.append("/new-years-day/")
            print(f"   opening this week {code}: {counts[0]} opening · {counts[1]} opened · {counts[2]} closing · {counts[3]} sold out", file=sys.stderr)
            if any(counts): sitemap_pages.append(f"/opening-this-week/{cc}/")
        # month pages
        for m in months:
            rows = [row(e, f"web-{cc}-month", manifest) for e in listed if month_key(e["next_event_date"]) == m]
            mlabel = month_label(m, True)
            list_page(f"/races/{cc}/{m}/", f'<a href="/races/">Races</a><span>›</span><a href="/races/{cc}/">{esc(cname)}</a><span>›</span>{esc(mlabel)}',
                      f"Race calendar · {esc(cname)}", f"Running races in {cin} in {mlabel}", f"{len(rows)} races across {cin} in {mlabel}. Every date checked against the organiser. {TAGLINE}",
                      rows, f"web-{cc}-month", lang, [(f"← {cname}", f"/races/{cc}/")] + [(month_label(x), f"/races/{cc}/{x}/") for x in months if x != m])
            sitemap_pages.append(f"/races/{cc}/{m}/")
        # region hubs + region months
        for r in regions:
            revs = by_region[r]; rs = slugify(r); rtoken = f"web-{cc}-region"
            rhero = next((e for e in revs if e.get("tier") == "core" and frame(manifest, e)), None) or next((e for e in revs if frame(manifest, e)), None) or revs[0]
            rmonths = sorted({month_key(e["next_event_date"]) for e in revs})[:14]
            rmonth_links = [(month_label(m), f"/races/{cc}/{rs}/{m}/") for m in rmonths]
            nearby = [(n, f"/races/{cc}/{slugify(n)}/") for n in US_ADJ.get(r, []) if n in by_region] if code == "US" else \
                     [(n, f"/races/{cc}/{slugify(n)}/") for n in regions if n != r][:12]
            rcoming = "".join(row(e, rtoken, manifest) for e in revs[:COMING_UP])
            rsee = (f"See all {len(revs):,} races in {r} by month ›", f"/races/{cc}/{rs}/{rmonths[0]}/") if rmonths else None
            rsub = f"{len(revs):,} upcoming races across {r}. Every date checked against the organiser. {TAGLINE}"
            hub_page(f"/races/{cc}/{rs}/", f'<a href="/races/">Races</a><span>›</span><a href="/races/{cc}/">{esc(cname)}</a><span>›</span>{esc(r)}',
                     f"Race calendar · {esc(r)}, {esc(cname)}", f"Running races in {r}", rsub, f"Search races in {cin}", idx_path,
                     frame(manifest, rhero), place_short(rhero) or r, rmonth_links, None, nearby, rcoming, rsee, rtoken, cols_html, lang, noindex=len(revs) < 3)
            if len(revs) >= 3: sitemap_pages.append(f"/races/{cc}/{rs}/")
            for m in rmonths:
                rows = [row(e, f"web-{cc}-region", manifest) for e in revs if month_key(e["next_event_date"]) == m]
                mlabel = month_label(m, True)
                list_page(f"/races/{cc}/{rs}/{m}/", f'<a href="/races/">Races</a><span>›</span><a href="/races/{cc}/">{esc(cname)}</a><span>›</span><a href="/races/{cc}/{rs}/">{esc(r)}</a><span>›</span>{esc(mlabel)}',
                          f"Race calendar · {esc(r)}", f"Running races in {r} in {mlabel}", f"{len(rows)} races across {r} in {mlabel}. {TAGLINE}",
                          rows, f"web-{cc}-region", lang, [(f"← {r}", f"/races/{cc}/{rs}/")] + [(month_label(x), f"/races/{cc}/{rs}/{x}/") for x in rmonths if x != m], noindex=len(rows) < 3)
                if len(rows) >= 3: sitemap_pages.append(f"/races/{cc}/{rs}/{m}/")
        # race pages
        for e in evs:
            pool = by_region.get(e.get("state_name") or "", None) or listed
            sibs = [s for s in pool if s["id"] != e["id"] and s["next_event_date"] >= e["next_event_date"]][:4] or [s for s in pool if s["id"] != e["id"]][:4]
            race_page(e, manifest, sibs, col_paths.get(e["id"]))
            if indexable(e): sitemap_races.append(f"/race/{e['slug']}/")
        print(f"{code} {cname}: {len(evs)} races, {len(regions)} regions, {len(months)} months", file=sys.stderr)

    # world hub
    if not ONLY:
        main_links = "".join(f'<a href="/races/{cslug(c)}/">{esc(country_name[c])}</a>' for c in MAIN_MARKETS if c in by_country)
        # the spread, said truthfully (owner, 30 Nov 2026): these are not where we run MOST, they are also here
        also_links = "".join(f'<a href="/races/{cslug(c)}/">{esc(country_name[c])}</a>' for c in ALSO_ON if c in by_country)
        others = sorted([c for c in by_country if c not in MAIN_MARKETS], key=lambda c: country_name[c])
        other_links = "".join(f'<a href="/races/{cslug(c)}/">{esc(country_name[c])}</a>' for c in others)
        total = sum(1 for e in events if visible_in_lists(e))
        now_html = open_now(events, manifest); tiles_html = country_tiles(by_country, country_name)
        hero_e = next((e for e in by_country.get("US", []) if e["slug"] == HERO["US"]), None)
        ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Running races around the world", "url": SITE + "/races/"}
        body = head("Running races around the world — the RunCalendar race calendar | RunCalendar", f"{total:,} upcoming running races in {len(by_country)} countries, every date checked against the organiser. {TAGLINE}", "/races/", ld=ld, og_image=frame(manifest, hero_e) if hero_e else None) + f"""
<div class="wrap">
  <div class="crumbs wide">Races</div>
  {hero_block("Race calendar · Worldwide", "Running races around the world", f"{total:,} upcoming races in {len(by_country)} countries, from the Majors to your own town's. Every date checked against the organiser. {TAGLINE}", f"Search {total:,} races…", "/races/search.json", frame(manifest, hero_e) if hero_e else None, place_short(hero_e) if hero_e else "")}
  {('<div class="label nowlab">Open for entry now</div><div class="nowrow">' + now_html + '</div>') if now_html else ''}
  <div class="label">Where RunCalendar runs most</div>
  <div class="cygrid">{tiles_html}</div>
  <div class="box">
    {('<div class="label">Also on the calendar</div><div class="pills">' + also_links + '</div>') if also_links else ''}
    <div class="label">Every country</div><div class="states">{other_links}</div>
  </div>
</div>
<div class="content wide">
  {collection_cards([c for c in cols if not c.get("countries")], "", None)}
  {cta("web-world")}
  <p class="fine">{FINE}</p>
</div>
""" + SEARCH_JS + FOOT
        with open(os.path.join(ROOT, "races", "search.json"), "w") as f: json.dump(world_idx, f, ensure_ascii=False, separators=(",", ":"))
        write("/races/", body)

        # sitemaps: an index + chunks (≤ 10,000 URLs each keeps every file small)
        def smfile(name, urls):
            with open(os.path.join(ROOT, name), "w") as f:
                f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
                for u in urls: f.write(f"<url><loc>{SITE}{u}</loc><lastmod>{TODAY.isoformat()}</lastmod></url>\n")
                f.write("</urlset>\n")
        static = ["/", "/about/", "/contact/", "/add-event/", "/claim/", "/entry-alerts/", "/photos/", "/privacy/", "/terms/", "/photo-terms/", "/collections/"]
        coll_pages = []
        for dirpath, _, files in os.walk(os.path.join(ROOT, "collections")):
            if "index.html" in files:
                rel = "/" + os.path.relpath(dirpath, ROOT).replace(os.sep, "/") + "/"
                if 'http-equiv="refresh"' in open(os.path.join(dirpath, "index.html"), encoding="utf-8").read(2000): continue
                if rel != "/collections/": coll_pages.append(rel)
        smfile("sitemap-pages.xml", static + sorted(coll_pages) + sitemap_pages)
        chunks = [sitemap_races[i:i + 10000] for i in range(0, len(sitemap_races), 10000)]
        names = []
        for i, ch in enumerate(chunks, 1):
            smfile(f"sitemap-races-{i}.xml", ch); names.append(f"sitemap-races-{i}.xml")
        with open(os.path.join(ROOT, "sitemap.xml"), "w") as f:
            f.write('<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
            for n in ["sitemap-pages.xml"] + names: f.write(f"<sitemap><loc>{SITE}/{n}</loc><lastmod>{TODAY.isoformat()}</lastmod></sitemap>\n")
            f.write("</sitemapindex>\n")
        print(f"sitemap: {len(static) + len(coll_pages) + len(sitemap_pages)} pages + {len(sitemap_races)} indexable races in {len(names)} chunks", file=sys.stderr)

        # the home page's calendar band (2026-10-13): the stat line and the per-country counts live between markers in
        # index.html so the nightly rebuild keeps them true; the band itself is hand-written there, never touched here.
        home = os.path.join(ROOT, "index.html")
        try:
            h = open(home, encoding="utf-8").read()
            stat = f"<b>{total:,} upcoming races in {len(by_country)} countries</b>"
            counts = {cslug(c): f"{sum(1 for e in by_country[c] if visible_in_lists(e)):,}" for c in MAIN_MARKETS if c in by_country}
            counts[""] = f"{total:,}"
            h2 = re.sub(r"(<!-- CATALOGUE-STAT:START -->).*?(<!-- CATALOGUE-STAT:END -->)", lambda m: m.group(1) + stat + m.group(2), h, flags=re.S)
            rounded = f"{total // 100 * 100:,}+"; nc = str(len(by_country))
            h2 = re.sub(r"(<!-- CATALOGUE-ROUND:START -->).*?(<!-- CATALOGUE-ROUND:END -->)", lambda m: m.group(1) + rounded + m.group(2), h2, flags=re.S)
            h2 = re.sub(r"(<!-- CATALOGUE-NC:START -->).*?(<!-- CATALOGUE-NC:END -->)", lambda m: m.group(1) + nc + m.group(2), h2, flags=re.S)
            # the two meta descriptions cannot hold markers: keep their "14,000+" floor, follow the country count
            h2 = re.sub(r"(races (?:across|in) )\d+( countries)", lambda m: m.group(1) + nc + m.group(2), h2)
            h2 = re.sub(r"(/\* CATALOGUE-COUNTS:START \*/).*?(/\* CATALOGUE-COUNTS:END \*/)",
                        lambda m: m.group(1) + json.dumps(counts, separators=(",", ":")) + m.group(2), h2, flags=re.S)
            if HOME.get("cards") and HOME["cards"][0]:
                strip, band, n_open = HOME["cards"]
                h2 = re.sub(r"(<!-- OPENING-STRIP:START -->).*?(<!-- OPENING-STRIP:END -->)", lambda m: m.group(1) + strip + m.group(2), h2, flags=re.S)
                h2 = re.sub(r"(<!-- OPENING-BAND:START -->).*?(<!-- OPENING-BAND:END -->)", lambda m: m.group(1) + band + m.group(2), h2, flags=re.S)
                h2 = re.sub(r"(<!-- OPENING-N:START -->).*?(<!-- OPENING-N:END -->)", lambda m: m.group(1) + str(n_open) + m.group(2), h2, flags=re.S)
            wall = home_wall(by_country, manifest)
            if wall: h2 = re.sub(r"(<!-- SAT-WALL:START -->).*?(<!-- SAT-WALL:END -->)", lambda m: m.group(1) + wall + m.group(2), h2, flags=re.S)
            h2 = re.sub(r"(<!-- NEWYEAR:START -->).*?(<!-- NEWYEAR:END -->)", lambda m: m.group(1) + ny_bar() + m.group(2), h2, flags=re.S)
            if h2 != h:
                open(home, "w", encoding="utf-8").write(h2); print("home page: counts, this week's openings and the satellite wall refreshed", file=sys.stderr)
        except FileNotFoundError:
            pass
    print(f"wrote {len(written)} pages into {ROOT}", file=sys.stderr)

if __name__ == "__main__":
    main()
