"""Market watch: indicator prices from the full CoolPC catalog (no extra requests).

config["market"]:
  exclude   words excluded from every entry (open-box, refurbished, ...)
  groups    [{name, entries: [...]}]; entry modes:
              min   (default) cheapest listing matching category/match/exclude -> {price, name, count}
              list  every matching model (deduped by name)               -> {items: [{name, price}]}
  arrivals  [{name, category, regex}]: model keys extracted with `regex` from normalized names
            (lowercase, no spaces); a key never seen on any earlier day is a new model.

Entry matching: "category" (substring of the CoolPC category), "group" (substring of the
<optgroup> label), "match"/"exclude" (same rules as config items; inner lists = any-of).
"""
from __future__ import annotations

import datetime as dt
import re

from .match import in_category, name_matches, nz


def _rows_for(entry: dict, rows: list[dict], global_exclude: list[str]) -> list[dict]:
    rules = {"match": entry.get("match", []), "exclude": entry.get("exclude", []) + global_exclude}
    g = nz(entry.get("group", ""))
    return [r for r in rows
            if in_category(r, entry.get("category")) and (not g or g in nz(r.get("group", "")))
            and name_matches(r["name"], rules)]


def entries(cfg: dict):
    for grp in (cfg.get("market") or {}).get("groups", []):
        for e in grp.get("entries", []):
            yield grp["name"], e


def compute(cfg: dict, rows: list[dict]) -> dict:
    m = cfg.get("market") or {}
    ex = m.get("exclude", [])
    out: dict = {"entries": {}, "arrivals": {}}
    for _, e in entries(cfg):
        hits = _rows_for(e, rows, ex)
        if e.get("mode") == "list":
            # the same product can sit in two optgroups under slightly different names;
            # its order code in ｛｝ (when present) identifies it
            seen: dict[str, dict] = {}
            for r in hits:
                code = re.findall(r"｛([^｝]+)｝", r["name"])
                key = code[-1] if code else r["name"]
                if key not in seen or (r["price"], len(r["name"])) < (seen[key]["price"], len(seen[key]["name"])):
                    seen[key] = {"name": r["name"], "price": r["price"]}
            out["entries"][e["name"]] = {"items": sorted(seen.values(), key=lambda i: (i["price"], i["name"]))}
        else:
            best = min(hits, key=lambda r: r["price"]) if hits else None
            out["entries"][e["name"]] = ({"price": best["price"], "name": best["name"], "count": len(hits)}
                                         if best else {"price": None, "name": None, "count": 0})
    for a in m.get("arrivals", []):
        rx = re.compile(a["regex"])
        keys: dict[str, dict] = {}
        for r in rows:
            if not in_category(r, a.get("category")) or any(nz(w) in nz(r["name"]) for w in ex):
                continue
            for k in rx.findall(nz(r["name"])):
                k = k if isinstance(k, str) else k[0]
                if k and (k not in keys or r["price"] < keys[k]["price"]):
                    keys[k] = {"price": r["price"], "name": r["name"]}
        out["arrivals"][a["name"]] = keys
    return out


# ---------------------------------------------------------------- alerts / digest

def _m(entry):
    return (entry or {}).get("market") or {}


def alerts(cfg: dict, hist: dict, date: str, pct_limit: float = 5.0) -> list[str]:
    from .notify import fmt
    if not (cfg.get("market") or {}).get("alerts", True):
        return []
    cur = _m(hist[date])
    if not cur:
        return []
    prev_dates = [d for d in sorted(hist) if d < date and _m(hist[d])]
    if not prev_dates:
        return []
    prev = _m(hist[prev_dates[-1]])
    out = []
    for _, e in entries(cfg):
        n = e["name"]
        c, p = cur["entries"].get(n), prev.get("entries", {}).get(n)
        if not c or not p:
            continue
        if e.get("mode") == "list":
            before = {i["name"]: i["price"] for i in p.get("items", [])}
            for i in c.get("items", []):
                if i["name"] not in before:
                    out.append(f"🆕 {n} 新上架：{i['name'][:50]}　{fmt(i['price'])}")
                elif before[i["name"]] and abs(i["price"] - before[i["name"]]) / before[i["name"]] * 100 >= pct_limit:
                    out.append(f"📊 {n}：{i['name'][:40]} {fmt(before[i['name']])} → {fmt(i['price'])}")
        elif c.get("price") and p.get("price"):
            pct = (c["price"] - p["price"]) / p["price"] * 100
            if abs(pct) >= pct_limit:
                out.append(f"📊 {n} 最低價 {pct:+.1f}%：{fmt(p['price'])} → {fmt(c['price'])}")
        elif c.get("price") and not p.get("price"):
            out.append(f"🆕 {n} 原價屋開始有貨：{fmt(c['price'])}（{(c.get('name') or '')[:40]}）")
    seen_before: dict[str, set] = {}
    for d in prev_dates:
        for an, keys in _m(hist[d]).get("arrivals", {}).items():
            seen_before.setdefault(an, set()).update(keys)
    for an, keys in cur.get("arrivals", {}).items():
        if an not in seen_before:
            continue          # first day this watcher exists: baseline only
        for k, v in keys.items():
            if k not in seen_before[an]:
                out.append(f"🆕 {an}：原價屋出現 {k.upper()}　{fmt(v['price'])}（{v['name'][:40]}）")
    return out


def weekly_digest(cfg: dict, hist: dict, date: str) -> str:
    """Monday digest: each 'min' indicator vs ~7 days ago."""
    from .notify import fmt
    if dt.date.fromisoformat(date).weekday() != 0 or not _m(hist.get(date)):
        return ""
    target = (dt.date.fromisoformat(date) - dt.timedelta(days=7)).isoformat()
    older = [d for d in sorted(hist) if d <= target and _m(hist[d])]
    base = _m(hist[older[-1]]) if older else None
    lines = ["📈 本週市場指標（原價屋最低價，對比 7 天前）"]
    for grp, e in entries(cfg):
        if e.get("mode") == "list":
            items = _m(hist[date])["entries"].get(e["name"], {}).get("items", [])
            if items:
                lines.append(f"・{e['name']}：{len(items)} 款，最低 {fmt(items[0]['price'])}")
            continue
        c = _m(hist[date])["entries"].get(e["name"], {})
        if not c.get("price"):
            continue
        p = (base or {}).get("entries", {}).get(e["name"], {}).get("price") if base else None
        chg = ("（持平）" if p == c["price"] else f"（{(c['price'] - p) / p * 100:+.1f}%）") if p else ""
        lines.append(f"・{e['name']} {fmt(c['price'])}{chg}")
    return "\n".join(lines) if len(lines) > 1 else ""
