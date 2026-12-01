#!/usr/bin/env python3
"""Tell Bing (and the search services that read its index) which pages the nightly rebuild changed.
Owner decision 2 Dec 2026 ("Yes, add it"). IndexNow is a notice, not a ranking lever: it only brings the
crawler sooner. Google does not read it.

Run by nightly.yml after the push:  python3 tools/indexnow.py <commit before the rebuild>
  * the changed pages = files that differ between that commit and HEAD, kept only when the page is in
    one of our sitemaps (so a noindex race page or a form is never sent);
  * a rebuild that touches more than BIG pages is a template change, not news: only the list pages go
    (everything outside /race/);
  * it waits for the deploy before sending, and it never fails the nightly (always exits 0).
The key is public by design: it is the file /<KEY>.txt at the site root, which proves the sender owns the site.
"""
import glob, json, re, subprocess, sys, time, urllib.request

HOST = "runcalendar.com"
KEY = "39b0eaec393987ba9e348b1afe2501ee"
ENDPOINT = "https://api.indexnow.org/indexnow"
BIG = 3000          # more changed pages than this = a template change
WAIT = 420          # seconds for the push to be live (deploys take 4-7 minutes)

def sitemap_urls():
    urls = set()
    for f in glob.glob("sitemap-*.xml"):
        urls.update(re.findall(r"<loc>([^<]+)</loc>", open(f, encoding="utf-8").read()))
    return urls

def changed_urls(before):
    out = subprocess.run(["git", "diff", "--name-only", before, "HEAD"], capture_output=True, text=True, check=True).stdout
    urls = []
    for p in out.splitlines():
        if p == "index.html": urls.append(f"https://{HOST}/")
        elif p.endswith("/index.html"): urls.append(f"https://{HOST}/{p[:-len('index.html')]}")
    return urls

def send(urls):
    body = json.dumps({"host": HOST, "key": KEY, "keyLocation": f"https://{HOST}/{KEY}.txt", "urlList": urls}).encode()
    req = urllib.request.Request(ENDPOINT, data=body, headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=30) as r: return r.status

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry" in sys.argv
    if "--urls" in sys.argv:                      # a hand test: python3 indexnow.py --urls https://runcalendar.com/
        urls = args
    else:
        if not args: print("indexnow: no base commit given"); return
        known = sitemap_urls()
        urls = [u for u in changed_urls(args[0]) if u in known]
        if len(urls) > BIG:
            print(f"indexnow: {len(urls)} pages changed, a template change: sending the list pages only")
            urls = [u for u in urls if "/race/" not in u]
    if not urls: print("indexnow: nothing to send"); return
    print(f"indexnow: {len(urls)} pages, e.g. {urls[:3]}")
    if dry: return
    if "--urls" not in sys.argv and "--no-wait" not in sys.argv: time.sleep(WAIT)
    for i in range(0, len(urls), 10000):
        print("indexnow: sent", len(urls[i:i + 10000]), "status", send(urls[i:i + 10000]))

if __name__ == "__main__":
    try: main()
    except Exception as e: print("indexnow: failed, the rebuild is unaffected:", e)
