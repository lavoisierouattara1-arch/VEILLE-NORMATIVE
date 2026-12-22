#!/usr/bin/env python3
"""Veille réglementaire : détecte les nouveautés et envoie une notification Android via ntfy.

Exécuté chaque jour par GitHub Actions (voir .github/workflows/veille.yml).
Usage local :  python3 check.py            (NTFY_TOPIC et SITE_URL facultatifs)
"""
import json, os, re, sys, time, html, hashlib, datetime, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).parent
CATALOG = ROOT / "catalog.json"
SOURCES = ROOT / "sources.json"
UPDATES = ROOT / "updates.json"
STATE = ROOT / "state/state.json"
UA = "Mozilla/5.0 (compatible; veille-reglementaire/1.0)"
MAX_AGE_DAYS = 60          # on ignore les actualités plus anciennes
MAX_PUSH = 8               # notifications individuelles max par exécution
KEEP = 400                 # nombre de nouveautés conservées
STOP = {"textes", "relatifs", "réglementation", "règles", "techniques", "burkina", "nationale", "dangereux", "installations"}

NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
SITE_URL = os.environ.get("SITE_URL", "").strip()
if not SITE_URL and os.environ.get("GITHUB_REPOSITORY"):
    owner, repo = os.environ["GITHUB_REPOSITORY"].split("/")
    SITE_URL = f"https://{owner}.github.io/{repo}/"


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def fetch(url, timeout=20, retries=2):
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fr"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                enc = r.headers.get_content_charset() or "utf-8"
                return raw.decode(enc, errors="replace")
        except Exception as e:  # noqa
            last = e
            code = getattr(e, "code", None)
            if code in (403, 404):
                break
            time.sleep(15 * (attempt + 1) if code in (429, 503) else 3)
    raise last


def norm(s):
    return re.sub(r"[\s\u00a0]+", " ", s or "").strip().lower()


def news(query):
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": query, "hl": "fr", "gl": "BF", "ceid": "BF:fr"})
    root = ET.fromstring(fetch(url))
    out = []
    for it in root.iter("item"):
        title = html.unescape(it.findtext("title") or "")
        link = it.findtext("link") or ""
        src = it.findtext("source") or ""
        try:
            pub = parsedate_to_datetime(it.findtext("pubDate"))
        except Exception:
            pub = now()
        out.append(dict(title=title, link=link, source=src, pub=pub))
    return out


def links_of(page, base):
    found = {}
    for href, text in re.findall(r'<a\s[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', page, re.S | re.I):
        t = html.unescape(re.sub(r"<[^>]+>", " ", text))
        t = re.sub(r"\s+", " ", t).strip()
        if len(t) < 12:
            continue
        found[urllib.parse.urljoin(base, href.strip())] = t[:160]
    return found


def push(title, message, click=None, priority=3, tags=("bell",)):
    if not NTFY_TOPIC:
        print("[ntfy désactivé]", title, "-", message)
        return
    body = {"topic": NTFY_TOPIC, "title": title, "message": message[:900], "priority": priority, "tags": list(tags)}
    if click:
        body["click"] = click
    if SITE_URL:
        body["actions"] = [{"action": "view", "label": "Tableau de bord", "url": SITE_URL}]
    req = urllib.request.Request("https://ntfy.sh/", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=30).read()
    except Exception as e:  # noqa
        print("Échec ntfy :", e)


def key(s):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:16]


def main():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    sources = json.loads(SOURCES.read_text(encoding="utf-8"))
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    first_run = not state.get("seen")
    state.setdefault("seen", {})
    state.setdefault("pages", {})
    updates = []
    if UPDATES.exists():
        updates = json.loads(UPDATES.read_text(encoding="utf-8")).get("updates", [])
    new = []
    errors = []
    cutoff = now() - datetime.timedelta(days=MAX_AGE_DAYS)

    # 1) Actualités liées à chaque texte / norme
    fails = 0
    for it in catalog:
        if fails >= 6:
            errors.append("Google Actualités ne répond plus : vérification des actualités interrompue, réessai à la prochaine exécution.")
            break
        try:
            results = news(it["q"])
            fails = 0
        except Exception as e:  # noqa
            fails += 1
            errors.append(f'{it["id"]}: {e}')
            print("Erreur actualités", it["id"], e)
            continue
        seen = set(state["seen"].get(it["id"], []))
        needles = [norm(n) for n in it.get("match", [])]
        for r in results:
            k = key(r["link"] or r["title"])
            if k in seen:
                continue
            seen.add(k)
            if r["pub"] < cutoff:
                continue
            text = norm(r["title"])
            strong = bool(needles) and any(n in text for n in needles)
            if needles and not strong:
                continue  # le texte cherché n'apparaît pas dans le titre : bruit probable
            if not needles:
                # texte sans référence précise : on exige que le titre de l'article reprenne au moins 2 mots-clés du sujet
                toks = {w for w in re.findall(r"[a-zà-ÿ]{6,}", norm(it["titre"])) if w not in STOP}
                hits = sum(1 for w in toks if w[:7] in text)
                if toks and hits < min(2, len(toks)):
                    continue
            kind = "news"
            # nouvelle édition d'une norme ? (ex. « ISO 9001:2026 » alors que la version connue est 2015)
            m = re.search(re.escape(it["ref"]) + r"\s*[:\-–]\s*((?:19|20)\d\d)", r["title"], re.I) if it.get("ref") else None
            if m and it.get("version") and m.group(1) > it["version"]:
                kind = "edition"
            new.append(dict(id=k, itemId=it["id"], titre=it["titre"], dom=it["dom"], prio=it["prio"],
                            kind=kind, strong=strong, title=r["title"], link=r["link"], source=r["source"],
                            pub=r["pub"].isoformat(), detected=now().isoformat()))
        state["seen"][it["id"]] = list(seen)[-300:]
        time.sleep(1.5)

    # 2) Sources officielles : nouveaux liens ou page modifiée
    for s in sources:
        try:
            page = fetch(s["url"])
        except Exception as e:  # noqa
            errors.append(f'{s["id"]}: {e}')
            print("Erreur source", s["id"], e)
            continue
        links = links_of(page, s["url"])
        old = set(state["pages"].get(s["id"], {}).get("links", []))
        added = [(u, t) for u, t in links.items() if u not in old]
        state["pages"][s["id"]] = {"links": list(links)[:1500], "checked": now().isoformat()}
        if not old:
            continue  # première observation : référence de départ
        for u, t in added[:15]:
            new.append(dict(id=key(u), itemId="src:" + s["id"], titre=s["name"], dom="Sources officielles",
                            prio="Élevée", kind="source", strong=True, title=t, link=u, source=s["name"],
                            pub=now().isoformat(), detected=now().isoformat()))

    known = {u["id"] for u in updates}
    new = [n for n in new if n["id"] not in known]

    # 3) Notifications (rien lors de la toute première exécution : simple référence de départ)
    if first_run:
        if state["seen"] or state["pages"]:
            push("Veille initialisée", f"{len(catalog)} textes et {len(sources)} sources sont surveillés. "
                 "Vous serez notifié des prochaines nouveautés.", SITE_URL or None, 2, ("white_check_mark",))
        else:
            print("Aucune donnée récupérée : la référence de départ sera refaite à la prochaine exécution.")
        for n in new:
            n["baseline"] = True
    elif new:
        ordered = sorted(new, key=lambda n: (n["kind"] != "edition", n["kind"] != "source", n["prio"] != "Très élevée"))
        # notification individuelle seulement si le texte exact est cité (ou source officielle / nouvelle édition) ;
        # les actualités plus vagues sont regroupées dans une seule notification récapitulative
        direct = [n for n in ordered if n["strong"] or n["kind"] != "news"]
        for n in direct[:MAX_PUSH]:
            label = {"edition": "Nouvelle édition possible", "source": "Source officielle", "news": "Mise à jour"}[n["kind"]]
            push(f"{label} – {n['titre'][:70]}", n["title"], n["link"],
                 4 if n["kind"] == "edition" or n["prio"] == "Très élevée" else 3,
                 ("rotating_light",) if n["kind"] == "edition" else ("bell",))
        rest = len(ordered) - min(len(direct), MAX_PUSH)
        if rest > 0:
            push("Veille réglementaire", f"{rest} autre(s) nouveauté(s) à consulter dans le tableau de bord.", SITE_URL or None)

    updates = (new + updates)[:KEEP]
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    UPDATES.write_text(json.dumps({"generated": now().isoformat(), "count_new": len(new),
                                   "errors": errors[:20], "updates": updates}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
    print(f"{len(new)} nouveauté(s), {len(errors)} erreur(s).")
    if errors:
        print("Avertissements :", errors[:5])


if __name__ == "__main__":
    main()
