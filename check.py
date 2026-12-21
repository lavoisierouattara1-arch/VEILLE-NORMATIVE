
#!/usr/bin/env python3
"""Veille normative et réglementaire avec alertes Gmail."""

import os
import re
import json
import time
import html
import hashlib
import datetime
import urllib.request
import urllib.parse
import smtplib
import ssl
import sys
import xml.etree.ElementTree as ET

from pathlib import Path
from email.utils import parsedate_to_datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

ROOT = Path(__file__).parent

def locate_file(name):
    candidates = [
        ROOT / "data" / name,
        ROOT / name,
        ROOT / "docs" / "data" / name
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[0]

CATALOG = locate_file("catalog.json")
SOURCES = locate_file("sources.json")
UPDATES = locate_file("updates.json")
STATE = ROOT / "state" / "state.json"

EMAIL = os.environ.get("GMAIL_ADDRESS", "").strip()
PASSWORD = os.environ.get("GMAIL_APP_PASSWORD", "").strip()
RECIPIENT = "lavoisierdmq@gmail.com"

UA = "Mozilla/5.0 (compatible; veille-reglementaire/2.0)"
MAX_AGE_DAYS = 60
KEEP = 400


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def fetch(url, timeout=30):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": UA, "Accept-Language": "fr"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read().decode(
            response.headers.get_content_charset() or "utf-8",
            errors="replace"
        )


def norm(value):
    return re.sub(r"[\s\u00a0]+", " ", value or "").strip().lower()


def key(value):
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:16]



def send_email(subject, body):
    if not EMAIL or not PASSWORD:
        raise RuntimeError("Les secrets Gmail ne sont pas configurés.")

    message = MIMEMultipart()
    message["From"] = EMAIL
    message["To"] = RECIPIENT
    message["Subject"] = subject
    message.attach(MIMEText(body, "plain", "utf-8"))

    context = ssl.create_default_context()

    with smtplib.SMTP_SSL(
        "smtp.gmail.com",
        465,
        timeout=30,
        context=context
    ) as server:
        server.login(EMAIL, PASSWORD)
        server.sendmail(
            EMAIL,
            [RECIPIENT],
            message.as_string()
        )

    print("Notification Gmail envoyée :", subject)



def news(query):
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({
        "q": query,
        "hl": "fr",
        "gl": "BF",
        "ceid": "BF:fr"
    })

    root = ET.fromstring(fetch(url))
    results = []

    for item in root.iter("item"):
        title = html.unescape(item.findtext("title") or "")
        link = item.findtext("link") or ""
        source = item.findtext("source") or ""

        try:
            published = parsedate_to_datetime(item.findtext("pubDate"))
            if published.tzinfo is None:
                published = published.replace(tzinfo=datetime.timezone.utc)
        except Exception:
            published = now()

        results.append({
            "title": title,
            "link": link,
            "source": source,
            "pub": published
        })

    return results


def links_of(page, base):
    found = {}

    pattern = r'<a\s[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>'

    for href, content in re.findall(pattern, page, re.S | re.I):
        title = html.unescape(re.sub(r"<[^>]+>", " ", content))
        title = re.sub(r"\s+", " ", title).strip()

        if len(title) < 12:
            continue

        url = urllib.parse.urljoin(base, href.strip())
        found[url] = title[:160]

    return found


def main():
    for path in (CATALOG, SOURCES):
        if not path.exists():
            raise FileNotFoundError(f"Fichier introuvable : {path}")

    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    sources = json.loads(SOURCES.read_text(encoding="utf-8"))

    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    first_run = not state.get("seen")

    state.setdefault("seen", {})
    state.setdefault("pages", {})

    updates = []
    if UPDATES.exists():
        updates = json.loads(
            UPDATES.read_text(encoding="utf-8")
        ).get("updates", [])

    new = []
    errors = []
    cutoff = now() - datetime.timedelta(days=MAX_AGE_DAYS)

    # Surveillance des textes et normes du catalogue
    for item in catalog:
        try:
            results = news(item["q"])
        except Exception as error:
            errors.append(f'{item["id"]}: {error}')
            continue

        seen = set(state["seen"].get(item["id"], []))
        needles = [norm(n) for n in item.get("match", [])]

        for result in results:
            identifier = key(result["link"] or result["title"])

            if identifier in seen:
                continue

            seen.add(identifier)

            if result["pub"] < cutoff:
                continue

            title_normalized = norm(result["title"])
            strong = bool(needles) and any(
                needle in title_normalized for needle in needles
            )

            if needles and not strong:
                continue

            kind = "news"

            match = re.search(
                re.escape(item["ref"]) + r"\s*[:\-–]\s*((?:19|20)\d\d)",
                result["title"],
                re.I
            ) if item.get("ref") else None

            if match and item.get("version"):
                if match.group(1) > item["version"]:
                    kind = "edition"

            new.append({
                "id": identifier,
                "itemId": item["id"],
                "titre": item["titre"],
                "dom": item["dom"],
                "prio": item["prio"],
                "kind": kind,
                "strong": strong,
                "title": result["title"],
                "link": result["link"],
                "source": result["source"],
                "pub": result["pub"].isoformat(),
                "detected": now().isoformat()
            })

        state["seen"][item["id"]] = list(seen)[-300:]
        time.sleep(0.4)

    # Surveillance des pages des sources officielles
    for source in sources:
        try:
            page = fetch(source["url"])
        except Exception as error:
            errors.append(f'{source["id"]}: {error}')
            continue

        links = links_of(page, source["url"])
        old = set(
            state["pages"].get(source["id"], {}).get("links", [])
        )

        added = [(url, title) for url, title in links.items() if url not in old]

        state["pages"][source["id"]] = {
            "links": list(links)[:1500],
            "checked": now().isoformat()
        }

        # Première observation : création de la référence de départ
        if not old:
            continue

        for url, title in added[:15]:
            new.append({
                "id": key(url),
                "itemId": "src:" + source["id"],
                "titre": source["name"],
                "dom": "Sources officielles",
                "prio": "Élevée",
                "kind": "source",
                "strong": True,
                "title": title,
                "link": url,
                "source": source["name"],
                "pub": now().isoformat(),
                "detected": now().isoformat()
            })

    known = {update["id"] for update in updates}
    new = [item for item in new if item["id"] not in known]

    # Envoi des alertes Gmail
    if first_run:
        send_email(
            "VEILLE-NORMATIVE – Initialisation",
            f"""Bonjour,

La veille réglementaire et normative est initialisée.

Textes et normes surveillés : {len(catalog)}
Sources officielles surveillées : {len(sources)}

Les prochaines nouveautés détectées seront signalées par courrier électronique.

Cordialement,
Système automatique VEILLE-NORMATIVE
"""
        )

        for item in new:
            item["baseline"] = True

    elif new:
        ordered = sorted(
            new,
            key=lambda item: (
                item["kind"] != "edition",
                item["kind"] != "source",
                item["prio"] != "Très élevée"
            )
        )

        lines = [
            "Bonjour,",
            "",
            "De nouvelles informations ont été détectées par VEILLE-NORMATIVE.",
            ""
        ]

        for item in ordered:
            lines.extend([
                f"Nature : {item['kind']}",
                f"Référence : {item['titre']}",
                f"Priorité : {item['prio']}",
                f"Source : {item['source']}",
                f"Information : {item['title']}",
                f"Lien : {item['link']}",
                "-" * 60
            ])

        lines.extend([
            "",
            f"Nombre de nouveautés détectées : {len(ordered)}",
            "",
            "Attention : chaque information doit être vérifiée dans le document officiel avant toute décision.",
            "",
            "Système automatique VEILLE-NORMATIVE"
        ])

        send_email(
            f"VEILLE-NORMATIVE – {len(ordered)} nouvelle(s) information(s)",
            "\n".join(lines)
        )

    updates = (new + updates)[:KEEP]

    STATE.parent.mkdir(parents=True, exist_ok=True)
    UPDATES.parent.mkdir(parents=True, exist_ok=True)

    STATE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    UPDATES.write_text(
        json.dumps({
            "generated": now().isoformat(),
            "count_new": len(new),
            "errors": errors[:20],
            "updates": updates
        }, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    print(f"{len(new)} nouveauté(s), {len(errors)} erreur(s).")

    if errors and len(errors) > len(catalog) // 2:
        print("Trop d'erreurs réseau :", errors[:3])
        sys.exit(1)


if __name__ == "__main__":
    main()
