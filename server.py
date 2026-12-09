#!/usr/bin/env python3
"""MUN News Desk - pulls RSS/Atom feeds from major outlets, refreshes itself,
and lets you filter by country and committee. No dependencies (Python 3.8+).

Run:  python3 server.py      then open http://localhost:8000
"""
import json, os, re, threading, time, urllib.request, html
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

REFRESH_SECONDS = 600  # how often the server re-reads every feed
PORT = int(os.environ.get("PORT", 8000))  # hosts set PORT for you

# Add or remove feeds freely: name -> RSS/Atom URL.
# If a feed URL stops working, the server skips it and keeps going.
FEEDS = {
    "UN News": "https://news.un.org/feed/subscribe/en/news/all/rss.xml",
    "BBC World": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "Al Jazeera": "https://www.aljazeera.com/xml/rss/all.xml",
    "The Guardian World": "https://www.theguardian.com/world/rss",
    "DW": "https://rss.dw.com/rdf/rss-en-all",
    "France 24": "https://www.france24.com/en/rss",
    "NPR World": "https://feeds.npr.org/1004/rss.xml",
    "NYT World": "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
    "Euronews": "https://www.euronews.com/rss?format=mrss",
    "ABC Australia": "https://www.abc.net.au/news/feed/2942460/rss.xml",
    "The Hindu": "https://www.thehindu.com/news/international/feeder/default.rss",
    "CNA": "https://www.channelnewsasia.com/rssfeeds/8395986",
}

# Committee -> keywords that suggest an article is relevant to its agenda.
COMMITTEES = {
    "UN Security Council": ["security council", "ceasefire", "peacekeeping", "sanctions", "veto", "resolution", "armed conflict", "war", "military", "troops"],
    "GA First (DISEC)": ["disarmament", "nuclear", "arms control", "weapons", "missile", "non-proliferation", "arms trade", "cyber", "drone", "chemical weapons"],
    "GA Second (ECOFIN)": ["economy", "trade", "debt", "development", "inflation", "tariff", "imf", "world bank", "poverty", "growth", "investment"],
    "GA Third (SOCHUM)": ["human rights", "refugee", "migrant", "women's rights", "children", "discrimination", "freedom of expression", "asylum", "torture", "gender"],
    "GA Fourth (SPECPOL)": ["decolonization", "self-determination", "occupied", "unrwa", "palestin", "peacekeeping", "non-self-governing", "sovereignty", "outer space"],
    "GA Sixth (Legal)": ["international law", "icc", "icj", "international court", "treaty", "tribunal", "war crimes", "sovereign immunity", "extradition"],
    "Human Rights Council": ["human rights", "un rights", "torture", "arbitrary detention", "free speech", "press freedom", "minorities", "indigenous", "rights council"],
    "ECOSOC": ["sustainable development", "sdg", "poverty", "social development", "economic council", "inequality", "unemployment", "aid"],
    "WHO": ["who ", "world health organization", "pandemic", "outbreak", "vaccine", "disease", "epidemic", "health", "public health", "cholera", "ebola"],
    "UNEP / Climate": ["climate", "emissions", "cop", "carbon", "biodiversity", "environment", "renewable", "global warming", "deforestation", "pollution"],
    "UNHCR": ["refugee", "displaced", "asylum", "migration", "migrant", "unhcr", "stateless", "humanitarian"],
    "UNESCO": ["unesco", "education", "cultural heritage", "world heritage", "literacy", "science", "press freedom"],
    "UNICEF / Children": ["unicef", "children", "child", "school", "education", "child labour", "famine", "malnutrition"],
    "UN Women": ["women", "gender", "gender equality", "violence against women", "femicide", "maternal"],
    "IAEA": ["iaea", "nuclear", "uranium", "enrichment", "nuclear plant", "atomic", "safeguards"],
    "ICJ / ICC": ["icj", "icc", "international court", "war crimes", "genocide", "tribunal", "hague"],
    "NATO": ["nato", "alliance", "article 5", "defence spending", "eastern flank"],
    "African Union": ["african union", "sahel", "ecowas", "sudan", "ethiopia", "somalia", "congo", "libya"],
    "OAS": ["organization of american states", "oas", "venezuela", "latin america", "caribbean", "haiti", "mercosur"],
    "ASEAN": ["asean", "south china sea", "myanmar", "indo-pacific", "southeast asia"],
    "Arab League": ["arab league", "gulf", "gcc", "middle east", "syria", "yemen", "lebanon", "iraq"],
    "WTO / Trade": ["wto", "tariff", "trade war", "export", "import", "supply chain", "trade deal", "sanctions"],
    "Crisis committee (any)": ["coup", "crisis", "emergency", "attack", "summit", "talks", "negotiations", "protest"],
}

# Extra names a country is known by in headlines.
ALIASES = {
    "United States": ["united states", "u.s.", "us ", "washington", "american", "white house", "pentagon"],
    "United Kingdom": ["united kingdom", "uk ", "britain", "british", "downing street", "london"],
    "Russia": ["russia", "russian", "kremlin", "moscow"],
    "China": ["china", "chinese", "beijing"],
    "France": ["france", "french", "paris", "elysee"],
    "Germany": ["germany", "german", "berlin"],
    "India": ["india", "indian", "new delhi"],
    "Iran": ["iran", "iranian", "tehran"],
    "Israel": ["israel", "israeli", "jerusalem", "tel aviv"],
    "Palestine": ["palestin", "gaza", "west bank"],
    "Ukraine": ["ukraine", "ukrainian", "kyiv", "kiev"],
    "South Korea": ["south korea", "seoul"],
    "North Korea": ["north korea", "pyongyang", "dprk"],
    "Saudi Arabia": ["saudi", "riyadh"],
    "Turkey": ["turkey", "turkish", "ankara", "turkiye"],
    "Japan": ["japan", "japanese", "tokyo"],
    "Brazil": ["brazil", "brazilian", "brasilia"],
    "Pakistan": ["pakistan", "islamabad"],
    "Egypt": ["egypt", "egyptian", "cairo"],
    "South Africa": ["south africa", "pretoria"],
    "Luxembourg": ["luxembourg"],
}
COUNTRIES = sorted(set(ALIASES) | {
    "Afghanistan", "Algeria", "Argentina", "Australia", "Austria", "Bangladesh", "Belgium", "Canada",
    "Chile", "Colombia", "Cuba", "Denmark", "Ethiopia", "Finland", "Ghana", "Greece", "Haiti",
    "Hungary", "Indonesia", "Iraq", "Ireland", "Italy", "Jordan", "Kenya", "Lebanon", "Libya",
    "Malaysia", "Mexico", "Morocco", "Myanmar", "Netherlands", "New Zealand", "Nigeria", "Norway",
    "Philippines", "Poland", "Portugal", "Qatar", "Romania", "Rwanda", "Singapore", "Somalia",
    "Spain", "Sudan", "Sweden", "Switzerland", "Syria", "Taiwan", "Thailand", "Tunisia", "UAE",
    "Venezuela", "Vietnam", "Yemen", "Zimbabwe"})

NEWS = []          # cached items, newest first
STATUS = {"updated": None, "feeds_ok": 0, "feeds_failed": []}
LOCK = threading.Lock()


def strip_tags(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def parse_date(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def local(tag):
    return tag.rsplit("}", 1)[-1]


IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']", re.I)
IMG_EXT = re.compile(r"\.(jpe?g|png|webp|gif)(\?|$)", re.I)


def parse_feed(xml_bytes, source):
    root = ET.fromstring(xml_bytes)
    out = []
    for el in root.iter():
        if local(el.tag) not in ("item", "entry"):
            continue
        f, image = {}, ""
        for c in el:
            name = local(c.tag)
            if name == "link":
                f.setdefault("link", c.attrib.get("href") or (c.text or "").strip())
            elif name in ("title", "description", "summary", "pubDate", "published",
                          "updated", "date", "encoded", "content"):
                f.setdefault(name, c.text or "")
            url = c.attrib.get("url") or ""
            if url and not image:
                kind = c.attrib.get("type", "") + c.attrib.get("medium", "")
                if name == "thumbnail" or (name in ("content", "enclosure") and
                                           ("image" in kind or IMG_EXT.search(url))):
                    image = url
        if not image:  # fall back to the first <img> inside the article text
            for key in ("encoded", "description", "summary", "content"):
                m = IMG_RE.search(html.unescape(f.get(key) or ""))
                if m:
                    image = m.group(1)
                    break
        if image.startswith("//"):
            image = "https:" + image
        image = image.replace("http://", "https://", 1) if image.startswith("http://") else image
        if not image.startswith("https://"):
            image = ""
        title = strip_tags(f.get("title"))
        link = f.get("link", "")
        if not title or not link:
            continue
        ts = parse_date(f.get("pubDate") or f.get("published") or f.get("updated") or f.get("date"))
        out.append({"title": title, "link": link, "source": source, "image": image,
                    "summary": strip_tags(f.get("description") or f.get("summary"))[:280],
                    "ts": ts or time.time()})
    return out


def refresh():
    items, failed, ok = [], [], 0
    for name, url in FEEDS.items():
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "MUN-News-Desk/1.0"})
            with urllib.request.urlopen(req, timeout=15) as r:
                items += parse_feed(r.read(), name)
            ok += 1
        except Exception as e:
            failed.append(name)
            print(f"[feed failed] {name}: {e}")
    seen, unique = set(), []
    for it in sorted(items, key=lambda i: i["ts"], reverse=True):
        if it["link"] not in seen:
            seen.add(it["link"])
            unique.append(it)
    with LOCK:
        NEWS[:] = unique[:1500]
        STATUS.update(updated=time.time(), feeds_ok=ok, feeds_failed=failed)
    print(f"[refresh] {len(unique)} articles from {ok}/{len(FEEDS)} feeds")


def loop():
    while True:
        try:
            refresh()
        except Exception as e:
            print("[refresh error]", e)
        time.sleep(REFRESH_SECONDS)


def terms_for_country(c):
    for k, v in ALIASES.items():
        if k.lower() == c.lower():
            return v
    return [c.lower()]


def matches(item, terms):
    text = (item["title"] + " " + item["summary"]).lower() + " "
    return any(t in text for t in terms)


def query(country, committee, q, source):
    with LOCK:
        pool = list(NEWS)
    if source:
        pool = [i for i in pool if i["source"] == source]
    if country:
        t = terms_for_country(country)
        pool = [i for i in pool if matches(i, t)]
    if committee in COMMITTEES:
        t = COMMITTEES[committee]
        pool = [i for i in pool if matches(i, t)]
    if q:
        t = [w for w in q.lower().split() if w]
        pool = [i for i in pool if all(w in (i["title"] + " " + i["summary"]).lower() for w in t)]
    return pool[:150]


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MUN News Desk</title>
<style>
:root{--bg:#e9eef3;--ink:#14202b;--mute:#566878;--line:#cfd8e1;--card:#fff;--accent:#0b5cad;--tag:#e3edf7;--ph1:#17507f;--ph2:#2f86c9}
@media(prefers-color-scheme:dark){:root{--bg:#0d141b;--ink:#e6edf3;--mute:#93a3b3;--line:#24313d;--card:#16202a;--accent:#5aa7f0;--tag:#1d2b39;--ph1:#12395c;--ph2:#1f6aa5}}
*{box-sizing:border-box}
body{margin:0;color:var(--ink);font:16px/1.5 Georgia,"Times New Roman",serif;
 background:
  radial-gradient(circle at 15% 0,rgba(47,134,201,.16),transparent 45%),
  radial-gradient(circle at 90% 30%,rgba(23,80,127,.12),transparent 40%),
  var(--bg);
 background-attachment:fixed}
.hero{background:linear-gradient(135deg,#0a2540 0%,#12456f 55%,#1d6fa8 100%);color:#fff;position:relative;overflow:hidden}
.hero:before{content:"";position:absolute;inset:0;opacity:.22;
 background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='520' height='260' viewBox='0 0 520 260' fill='none' stroke='white' stroke-width='1'%3E%3Ccircle cx='400' cy='130' r='120'/%3E%3Cellipse cx='400' cy='130' rx='60' ry='120'/%3E%3Cellipse cx='400' cy='130' rx='120' ry='40'/%3E%3Cpath d='M280 130h240M400 10v240'/%3E%3C/svg%3E");
 background-repeat:no-repeat;background-position:right -40px center;background-size:auto 130%}
.hero div{max-width:1000px;margin:auto;padding:34px 20px 26px;position:relative}
h1{font:700 34px/1.1 "Gill Sans","Trebuchet MS",sans-serif;margin:0 0 6px}
.sub{opacity:.85;font:15px "Gill Sans","Trebuchet MS",sans-serif;max-width:560px}
.bar{position:sticky;top:0;background:color-mix(in srgb,var(--bg) 92%,transparent);backdrop-filter:blur(8px);border-bottom:1px solid var(--line);z-index:5}
.filters{max-width:1000px;margin:auto;padding:12px 20px;display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:10px}
label{display:flex;flex-direction:column;font:13px "Gill Sans","Trebuchet MS",sans-serif;color:var(--mute);gap:3px}
input,select{font:15px "Gill Sans","Trebuchet MS",sans-serif;padding:9px 10px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--ink);width:100%}
input:focus-visible,select:focus-visible,a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
main{max-width:1000px;margin:auto;padding:16px 20px 60px}
.meta{display:flex;justify-content:space-between;gap:10px;font:13px "Gill Sans","Trebuchet MS",sans-serif;color:var(--mute);margin-bottom:10px}
article{display:flex;gap:16px;background:var(--card);border:1px solid var(--line);border-radius:8px;overflow:hidden;margin-bottom:12px;box-shadow:0 1px 2px rgba(10,37,64,.06)}
.pic{flex:0 0 220px;min-height:140px;background:linear-gradient(135deg,var(--ph1),var(--ph2));position:relative;display:flex;align-items:center;justify-content:center;color:rgba(255,255,255,.85);font:700 15px "Gill Sans","Trebuchet MS",sans-serif;text-align:center;padding:8px}
.pic img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.body{padding:14px 16px 12px 0;flex:1;min-width:0}
article h2{font-size:19px;line-height:1.3;margin:0 0 6px}
article a{color:var(--ink);text-decoration:none}
article a:hover{color:var(--accent);text-decoration:underline}
article p{margin:0 0 8px;color:var(--mute);font-size:15px}
.src{font:13px "Gill Sans","Trebuchet MS",sans-serif;color:var(--mute)}
.src b{background:var(--tag);color:var(--ink);padding:2px 8px;border-radius:3px;font-weight:600;margin-right:8px}
.empty{padding:40px 0;text-align:center;color:var(--mute)}
@media(max-width:760px){.filters{grid-template-columns:1fr 1fr}}
@media(max-width:560px){.filters{grid-template-columns:1fr}article{flex-direction:column;gap:0}.pic{flex:none;height:170px;min-height:0}.body{padding:12px 14px}}
</style></head><body>
<header class="hero"><div><h1>MUN News Desk</h1>
<div class="sub">Live headlines from major outlets, filtered by your country and committee. Every story links to its original source.</div></div></header>
<div class="bar"><div class="filters">
<label>Country <input id="country" list="countries" placeholder="e.g. Brazil"></label>
<label>Committee <select id="committee"><option value="">All committees</option></select></label>
<label>Source <select id="source"><option value="">All sources</option></select></label>
<label>Keyword <input id="q" placeholder="e.g. water, sanctions"></label>
</div></div>
<datalist id="countries"></datalist>
<main><div class="meta"><span id="count"></span><span id="status"></span></div><div id="list"></div></main>
<script>
const $=id=>document.getElementById(id);
let lastUpdated=null,timer;
function ago(t){const s=Math.max(0,Date.now()/1000-t);if(s<3600)return Math.max(1,Math.round(s/60))+" min ago";if(s<86400)return Math.round(s/3600)+" h ago";return Math.round(s/86400)+" d ago"}
function esc(s){return s.replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]))}
async function meta(){
  const m=await (await fetch("/api/meta")).json();
  $("countries").innerHTML=m.countries.map(c=>`<option value="${esc(c)}">`).join("");
  m.committees.forEach(c=>$("committee").add(new Option(c,c)));
  m.sources.forEach(c=>$("source").add(new Option(c,c)));
  const p=new URLSearchParams(location.hash.slice(1));
  ["country","committee","source","q"].forEach(k=>{if(p.get(k))$(k).value=p.get(k)});
}
function card(i){
  const img=i.image?`<img src="${esc(i.image)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">`:"";
  return `<article><a class="pic" href="${esc(i.link)}" target="_blank" rel="noopener" tabindex="-1" aria-hidden="true"><span>${esc(i.source)}</span>${img}</a>
  <div class="body"><h2><a href="${esc(i.link)}" target="_blank" rel="noopener">${esc(i.title)}</a></h2>${i.summary?`<p>${esc(i.summary)}</p>`:""}
  <div class="src"><b>${esc(i.source)}</b>${ago(i.ts)}</div></div></article>`;
}
async function load(){
  const p=new URLSearchParams();
  ["country","committee","source","q"].forEach(k=>{if($(k).value)p.set(k,$(k).value)});
  history.replaceState(null,"","#"+p.toString());
  const r=await (await fetch("/api/news?"+p)).json();
  lastUpdated=r.updated;
  $("count").textContent=r.items.length+" articles";
  $("list").innerHTML=r.items.length?r.items.map(card).join(""):
  `<div class="empty">No matches yet. Try a broader committee, remove the keyword, or check back after the next refresh.</div>`;
  tick();
}
function tick(){$("status").textContent=lastUpdated?"Feeds refreshed "+ago(lastUpdated):"Loading feeds…"}
["country","committee","source"].forEach(k=>$(k).addEventListener("change",load));
$("country").addEventListener("input",()=>{clearTimeout(timer);timer=setTimeout(load,400)});
$("q").addEventListener("input",()=>{clearTimeout(timer);timer=setTimeout(load,400)});
meta().then(load);
setInterval(load,60000);setInterval(tick,30000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, body, ctype, code=200):
        b = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        p = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/":
            self.send(PAGE, "text/html")
        elif u.path == "/api/meta":
            self.send(json.dumps({"countries": COUNTRIES, "committees": list(COMMITTEES), "sources": list(FEEDS)}), "application/json")
        elif u.path == "/api/news":
            items = query(p.get("country", "").strip(), p.get("committee", ""), p.get("q", "").strip(), p.get("source", ""))
            self.send(json.dumps({"items": items, "updated": STATUS["updated"], "failed": STATUS["feeds_failed"]}), "application/json")
        else:
            self.send("Not found", "text/plain", 404)


if __name__ == "__main__":
    threading.Thread(target=loop, daemon=True).start()
    print(f"MUN News Desk running at http://localhost:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
