#!/usr/bin/env python3
"""Query tool for the news database with filtering and JSON output.

Usage:
  python3 query.py                          # last 10 articles
  python3 query.py NA                       # last 10 from NA
  python3 query.py --source AP 5            # last 5 from AP
  python3 query.py --group international    # international sources
  python3 query.py --min-preview 100        # articles with preview >= 100 chars
  python3 query.py --search "iran"          # search in titles
  python3 query.py --id 5680                # specific article by ID
  python3 query.py --json                   # JSON output (for piping)
  python3 query.py --stats                  # summary statistics
  python3 query.py --sources                # list sources with counts
"""
import argparse
import json
import re
import sys
from config import DB_PATH, SOURCES
from storage.sqlite_store import SqliteStore
from filter_engine import NON_ARGENTINE_SOURCES
from filter_engine import TIER_ZO as COMMUNITY_SOURCES


def _source_group(src: str) -> str:
    if src in NON_ARGENTINE_SOURCES:
        return "international"
    if src in COMMUNITY_SOURCES:
        return "community"
    return "mainstream"


def main():
    store = SqliteStore(DB_PATH)

    parser = argparse.ArgumentParser(description="Query tool for news database")
    parser.add_argument("-s", "--source", help="Filter by source")
    parser.add_argument("-n", "--limit", type=int, default=10, help="Limit results")
    parser.add_argument("--offset", type=int, default=0, help="Offset results")
    parser.add_argument("-p", "--preview", action="store_true", help="Show preview")
    parser.add_argument("-j", "--json", action="store_true", help="JSON output")
    parser.add_argument("--min-preview", type=int, default=0, help="Min preview length")
    parser.add_argument("-g", "--group", choices=["mainstream", "community", "international"], help="Filter by group")
    parser.add_argument("-q", "--search", help="Search term in title/preview (AND entre términos)")
    parser.add_argument("--or", action="store_true", dest="search_or", help="Modo OR: coincide si ALGÚN término aparece (en vez de la frase exacta)")
    parser.add_argument("--id", type=int, help="Specific article ID")
    parser.add_argument("--stats", action="store_true", help="Show stats")
    parser.add_argument("--sources", action="store_true", help="List sources")

    args = parser.parse_args()

    if args.sources:
        rows = []
        for sk, sc in sorted(SOURCES.items()):
            grp = _source_group(sk)
            cnt = store.count(sk)
            rows.append({"key": sk, "name": sc["name"], "status": sc.get("status","?"), "group": grp, "count": cnt})
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return
        print(f"{'Key':<12} {'Source':<30} {'Status':<10} {'Group':<15} {'Count':<8}")
        print("-" * 75)
        for r in rows:
            print(f"{r['key']:<12} {r['name'][:28]:<30} {r['status']:<10} {r['group']:<15} {r['count']:<8}")
        return

    if args.stats:
        totals = {"mainstream": 0, "community": 0, "international": 0}
        all_arts = store.get_articles(limit=10000)
        for a in all_arts:
            grp = _source_group(a.get("source", ""))
            totals[grp] += 1
        source_stats = []
        for sk in sorted(SOURCES.keys()):
            cnt = store.count(sk)
            avg_preview = 0
            if cnt > 0:
                samples = store.get_articles(source=sk, limit=100)
                previews = [len(a.get("preview","") or "") for a in samples if a.get("preview")]
                avg_preview = sum(previews) // len(previews) if previews else 0
            grp = _source_group(sk)
            status = SOURCES[sk].get("status","?")
            source_stats.append({"key": sk, "count": cnt, "avg_preview": avg_preview, "group": grp, "status": status})
        if args.json:
            data = {
                "total": store.count(),
                "groups": totals,
                "sources": source_stats,
            }
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return
        print(f"Total artículos: {store.count()}")
        print(f"Grupos: mainstream={totals['mainstream']}, community={totals['community']}, international={totals['international']}")
        print()
        for r in source_stats:
            print(f"  {r['key']:<12} {r['count']:>5} artículos  preview_avg={r['avg_preview']:>3}  {r['group']:<15} {r['status']}")
        return

    if args.id:
        arts = store.get_articles(limit=10000)
        articles = [a for a in arts if a["id"] == args.id]
    else:
        articles = store.get_articles(source=args.source, limit=args.limit, offset=args.offset)

    if args.min_preview:
        articles = [a for a in articles if len((a.get("preview") or "").strip()) >= args.min_preview]
    if args.group:
        articles = [a for a in articles if _source_group(a.get("source","")) == args.group]
        articles.sort(key=lambda a: a.get("scraped_at",""), reverse=True)
    if args.search:
        term = args.search.lower()
        if args.search_or:
            terms = [t.strip() for t in term.split() if len(t.strip()) > 2]
            articles = [a for a in articles
                        if any(t in (a.get("title","") + " " + a.get("preview","")).lower() for t in terms)]
        else:
            articles = [a for a in articles
                        if term in (a.get("title","") + " " + a.get("preview","")).lower()]

    if args.json:
        out = []
        for a in articles:
            entry = {
                "id": a["id"],
                "source": a["source"],
                "title": (a.get("title") or "").strip(),
                "preview": (a.get("preview") or "").strip(),
                "preview_len": len((a.get("preview") or "").strip()),
                "url": a.get("url",""),
                "category": a.get("category",""),
                "scraped_at": a.get("scraped_at",""),
                "group": _source_group(a.get("source","")),
            }
            out.append(entry)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return

    header = f"{'ID':<6} {'Src':<14} {'Preview':<5} {'Título':<60} {'Scraped':<20}"
    print(header)
    print("-" * 105)
    for a in articles:
        title = (a["title"] or "")[:57] + "..." if len((a["title"] or "")) > 60 else (a["title"] or "")
        scraped = (a.get("scraped_at") or "")[:19]
        preview_len = len((a.get("preview") or "").strip())
        preview_tag = f"{preview_len:>3}" if preview_len else "  - "
        print(f"{a['id']:<6} {a['source']:<14} {preview_tag:<5} {title:<60} {scraped:<20}")
        if args.preview and a.get("preview"):
            pw = (a["preview"] or "").strip()
            print(f"{'':>6} {'':>14} {'':>5} {pw[:80]}")

    match_info = f" {args.group}" if args.group else ""
    print(f"\n{len(articles)} articles{match_info}")



if __name__ == "__main__":
    main()
