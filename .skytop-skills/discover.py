#!/usr/bin/env python3
"""Skill discovery for agents: local first, then the central registry, then skills.sh (read-only, cached).

Copied into each project as `.skytop-skills/discover.py` (stdlib only, Claude Code and Codex). It never installs,
never runs `npx skills`, sends no telemetry and treats everything it downloads as untrusted data.

  discover.py need "react performance"        1-2. local skills + central index + reviewed searches (no network)
  discover.py search "react performance"      3-5. skills.sh search (cached) + partner audits, compared and ranked
  discover.py propose OWNER/REPO@SKILL --need "..." --reason "..."
                                              8. records a request for the registry; nothing is installed
  discover.py check                           integrity of the discovery files against .skytop-skills/discovery.lock.json

Search terms leave the machine: they are limited to 6 plain technical words and refused if they contain a
private term from the index (project, brand or customer names), an e-mail, a URL, a path or long numbers.
Results are cached in $SKYTOP_SKILLS_CACHE (default ~/.cache/skytop-skills/search.json) for 14 days; `--refresh`
bypasses the cache. Partner audits (Gen, Socket, Snyk) are advisory only: no candidate becomes installable
until the registry has pinned and audited it (security/scan.py, NVIDIA SkillSpector) and a human approved it.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import pathlib
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
API = "https://skills.sh"
TTL_DAYS = 14
MAX_BYTES = 512_000
SKILL_DIRS = (".claude/skills", ".agents/skills", ".claude/skill-library")
OFFICIAL = {"anthropics", "vercel-labs", "openai", "microsoft", "google", "google-gemini", "supabase", "remotion-dev",
            "trailofbits", "phaserjs", "elevenlabs", "github", "cloudflare", "stripe", "figma", "heygen-com", "expo",
            "callstackincubator", "greensock", "getsentry", "posthog", "hashicorp", "aws", "awslabs", "mongodb"}
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
SOURCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,38}/[A-Za-z0-9_.][A-Za-z0-9_.-]{0,99}$")
TERM_RE = re.compile(r"^[a-z0-9][a-z0-9+#.-]{0,23}$")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]|\x1b\[[0-9;]*[A-Za-z]")
STOP = {"a", "an", "the", "for", "to", "of", "and", "or", "with", "in", "on", "my", "our", "skill", "skills", "de", "la",
        "el", "per", "amb", "i", "un", "una", "del", "els", "les", "que"}


# ------------------------------------------------------------------ helpers
def clean(text: object, limit: int = 120) -> str:
    """Untrusted metadata -> one short printable line (no control, bidi or ANSI characters)."""
    t = CTRL_RE.sub("", str(text or "")).replace("|", "/").strip()
    t = re.sub(r"\s+", " ", t)
    return t if len(t) <= limit else t[: limit - 1] + "…"


def project_root() -> pathlib.Path:
    return HERE.parent if HERE.name == ".skytop-skills" else pathlib.Path.cwd()


def load_index(root: pathlib.Path) -> dict:
    index = {"entries": [], "searches": {}, "private_terms": []}
    for p in (root / ".skytop-skills" / "index.json", HERE.parent / "integrations" / "discovery" / "index.json"):
        if p.is_file():
            index = json.loads(p.read_text())
            break
    extra = root / ".skytop-skills" / "private-terms.json"  # project-owned, never overwritten by the registry
    if extra.is_file():
        index["private_terms"] = [*index.get("private_terms", []), *json.loads(extra.read_text()).get("terms", [])]
    index["private_terms"] = [*index.get("private_terms", []), *project_terms(root)]
    return index


def terms(query: str) -> list[str]:
    """The user's words, lowercased, stop words removed. Sent as typed: `redis` stays `redis`."""
    words = [w.strip(".,;:!?()[]{}\"'").lower() for w in query.split()]
    return [w for w in words if w and w not in STOP]


def word_forms(w: str) -> set[str]:
    """Local matching only: the word and its naive singular (shaders -> shader). Never sent anywhere."""
    return {w, w[:-1]} if len(w) > 4 and w.endswith("s") and w.isalpha() else {w}


LEET = str.maketrans("013457$@!|", "oieastsaii")
# Generic words that may appear inside a brand name; any other fragment of a private term is refused.
COMMON = {"street", "family", "quest", "modular", "digital", "studio", "mobile", "urban", "racing", "sales", "crypto",
          "trader", "trading", "agent", "agents", "skills", "skill", "assets", "asset", "video", "combat", "energy",
          "save", "mallorca", "house", "home", "store", "shop", "media", "game", "games", "design", "music", "trade",
          "data", "youtube", "platform", "intelligence", "dashboard", "panel", "core", "server", "client", "service",
          "web", "crm", "app", "apps", "api", "site", "portal", "admin", "cloud", "tools", "mobile", "ai", "ia"}


def fold(text: str) -> str:
    """Lowercase ASCII skeleton: accents removed (renovació -> renovacio); other scripts dropped."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", fold(text))


def near(a: str, b: str) -> bool:
    """Damerau-Levenshtein distance <= 1 (one typo, missing, extra or swapped letter)."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) <= 1 or (len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    return any(long_[:i] + long_[i + 1:] == short for i in range(len(long_)))


def private_hits(query: str, terms_: list[str]) -> list[str]:
    raw = [w for w in (x.strip(".,;:!?()[]{}\"'") for x in fold(query).split()) if w]
    forms = set()
    for w in raw:
        n = norm(w)
        forms |= {n, norm(w.translate(LEET)), n[:-1] if n.endswith("s") else n}
    for i in range(len(raw)):  # adjacent runs catch multi-word and split names ("family quest", "sky-top", "s k y t o p")
        for j in range(i + 2, len(raw) + 1):
            forms |= {norm("".join(raw[i:j])), norm("".join(raw[i:j]).translate(LEET))}
    forms.discard("")
    joined = {norm(query), norm(fold(query).translate(LEET))}
    hits = set()
    for term in terms_:
        whole = norm(term)
        parts = [norm(x) for x in re.split(r"[\s_.-]+", fold(term)) if norm(x)]
        distinctive = {x for x in (parts if len(parts) > 1 else [whole]) if len(x) >= 4 and x not in COMMON}
        wholes = {whole, whole.translate(LEET)}
        # glued into other words: only the literal name (a leet reading such as ment5 -> ments would hit "payments")
        if wholes & forms or (len(whole) >= 5 and any(whole in j for j in joined)):
            hits.add(whole)
            continue
        for d in {x.translate(LEET) for x in distinctive} - distinctive:  # leet readings: whole words only
            if d in forms:
                hits.add(whole)
        for d in distinctive:
            if d in forms or (len(d) >= 5 and any(d in x for x in forms | joined)) \
                    or any(len(d) >= 6 and len(f) >= 4 and near(f, d) for f in forms) \
                    or any(len(f) >= 4 and f in d and f not in COMMON and f + "s" not in COMMON and not f.isdigit() for f in forms):
                hits.add(whole)  # the name, a one-letter variant (skytpo) or a distinctive fragment (kombat, renovac)
        if any((len(f) >= max(5, 0.6 * len(w)) and f in w and f not in COMMON) or (len(w) >= 6 and len(f) >= 4 and near(f, w))
               for f in forms for w in wholes):
            hits.add(whole)  # most of a multi-part name glued together (yptoaitrade)
    return sorted(hits)


def git_configs(root: pathlib.Path) -> list[pathlib.Path]:
    """.git/config, also in a linked worktree or submodule (.git is a file: gitdir + commondir)."""
    dot = root / ".git"
    if dot.is_dir():
        return [dot / "config"]
    try:
        m = re.match(r"gitdir:\s*(.+)", dot.read_text(errors="ignore").strip())
    except OSError:
        return []
    if not m:
        return []
    gitdir = (root / m.group(1).strip()).resolve()
    out = [gitdir / "config"]
    try:
        out.append((gitdir / (gitdir / "commondir").read_text().strip()).resolve() / "config")
    except OSError:
        pass
    return out


def project_terms(root: pathlib.Path) -> list[str]:
    """The project's own names are private even if nobody listed them: folder, git remote, package name."""
    out = [root.name]
    for cfg_path in git_configs(root):
        try:
            cfg = cfg_path.read_text(errors="ignore")
        except OSError:
            continue
        out += [m.group(1) for m in re.finditer(r"url\s*=\s*\S*?([^/:\s]+?)(?:\.git)?\s*$", cfg, re.M)]
    for f, pat in (("package.json", r'"name"\s*:\s*"(?:@[^/"]+/)?([^"]+)"'), ("pyproject.toml", r'^name\s*=\s*"([^"]+)"')):
        try:
            m = re.search(pat, (root / f).read_text(errors="ignore"), re.M)
            out += [m.group(1)] if m else []
        except OSError:
            pass
    return [t for t in out if len(norm(t)) >= 4]


def safe_query(query: str, index: dict) -> str:
    """Only plain technical words leave the machine; anything that looks private is refused."""
    low = fold(query)
    if re.search(r"@|https?://|www\.|[/\\~]|[a-z0-9]\.(?!(?:js|ts)\b)[a-z]{2,}", low) or re.search(r"\d{5,}", re.sub(r"[\s.,()+_-]", "", low)):
        raise ValueError("refused: the query contains an e-mail, URL, domain, path or long number")
    if fold(query) != query.lower() or not query.isascii():
        raise ValueError("refused: use plain ASCII technical words")
    hit = private_hits(query, [p for p in index.get("private_terms", []) if len(norm(p)) >= 3])
    if hit:
        raise ValueError(f"refused: {hit} is a private project, brand or customer term (or a variant of one)")
    words = terms(query)
    if not words or len(words) > 6:
        raise ValueError("refused: use 1 to 6 technical words")
    bad = [w for w in words if not TERM_RE.match(w)]
    if bad:
        raise ValueError(f"refused: unsupported characters in {bad}")
    return " ".join(words)


def frontmatter(md: pathlib.Path) -> tuple[str, str]:
    try:
        text = md.read_text(errors="replace")
    except OSError:
        return md.parent.name, ""
    head = text.split("\n---", 1)[0] if text.startswith("---") else ""
    name = re.search(r"^name:\s*(.+)$", head, re.M)
    desc = re.search(r"^description:\s*(.*(?:\n[ \t]+.*)*)", head, re.M)
    d = re.sub(r"^[>|][-+]?\s*", "", re.sub(r"\s+", " ", desc.group(1)).strip()) if desc else ""
    return (name.group(1).strip().strip("\"'") if name else md.parent.name), d.strip("\"'")


def _hit(w: str, n: str, t: str) -> int:
    fs = word_forms(w)
    return 3 if any(f in n for f in fs) else 1 if any(re.search(rf"\b{re.escape(f)}", t) for f in fs) else 0


def score(words: list[str], name: str, text: str) -> int:
    n, t = name.lower(), text.lower()
    return sum(_hit(w, n, t) for w in words)


def covers(words: list[str], name: str, text: str) -> bool:
    """Coverage needs EVERY word of the need as a whole token of the name or description
    (unity shaders is not covered by godot-shaders; go is not godot)."""
    low = f"{name} {text}".lower()
    toks = set()
    for t in re.findall(r"[a-z0-9]+", low) + [x.strip(".,;:!?()[]{}\"'") for x in low.split()]:
        toks |= word_forms(t)

    def hit(w: str) -> bool:
        """The word as written (next.js, c++, c#), or for joined words every part (domain-modeling, next.js).
        + and # carry meaning (c++ is not c), so such words only match intact."""
        if word_forms(w) & toks:
            return True
        parts = re.findall(r"[a-z0-9]+", w)
        return not re.search(r"[+#]", w) and bool(parts) and all(word_forms(x) & toks for x in parts)
    return bool(words) and all(hit(w) for w in words)


def search_key(words: list[str]) -> str:
    """Key of the reviewed searches and the cache: sorted singular forms (html hyperframe video)."""
    return " ".join(sorted(min(word_forms(w), key=len) for w in words))


def local_skills(root: pathlib.Path) -> list[dict]:
    out = []
    for d in SKILL_DIRS:
        base = root / d
        if base.is_dir():
            for md in sorted(base.glob("*/SKILL.md")):
                name, desc = frontmatter(md)
                out.append({"name": name, "where": d, "desc": desc})
    return out


# ------------------------------------------------------------------ step 1-2: need
def cmd_need(a) -> int:
    root, index = project_root(), load_index(project_root())
    words = terms(a.query)
    local = sorted(((score(words, s["name"], s["desc"]), covers(words, s["name"], s["desc"]), s) for s in local_skills(root)),
                   key=lambda x: (-x[1], -x[0]))
    local = [(sc, full, s) for sc, full, s in local if sc >= 2 or full]
    reg = []
    for e in index.get("entries", []):
        name, text = " ".join([e["id"], *e.get("k", [])]), " ".join([e.get("c", ""), e.get("why", "")])
        sc, full = score(words, name, text), covers(words, name, text)
        if sc >= 2 or full:
            reg.append((sc, full, e))
    # the verdict uses every match; only the display is cut, approved full matches first
    reg = sorted(reg, key=lambda x: (-x[1], -(x[2]["s"] == "approved"), -x[0]))
    key = search_key(words)
    reviewed = index.get("searches", {}).get(key)
    for sc, full, s in local[:5]:
        print(f"LOCAL    {clean(s['name'], 60)} ({s['where']}){'' if full else ' [partial]'} - {clean(s['desc'], 90)}")
    for sc, full, e in reg[:5]:
        print(f"REGISTRY {e['id']} [{e['s']}] {e['r']}@{e['v']} skills={','.join(e.get('k', [])[:6]) or '-'}"
              f"{'' if full else ' [partial]'} - {clean(e.get('why'), 90)}")
    if reviewed:
        print(f"REVIEWED search '{key}' ({reviewed.get('at', '?')}): " + "; ".join(clean(x, 60) for x in reviewed.get("verdicts", [])[:5]))
    if any(full for _, full, _ in local):
        print("=> covered locally: use the local skill; do not search.")
    elif any(full and e["s"] == "approved" for _, full, e in reg):
        print("=> covered by the registry: ask the user to install it with the registry installer (install_skills.py).")
    elif reviewed or any(full for _, full, _ in reg):
        print("=> known to the registry but not installable: report its status and conditions; do not search again.")
    elif local or reg:
        print(f"=> partial matches only: use one only if it really covers every part of the need; otherwise run "
              f"`python3 .skytop-skills/discover.py search \"{' '.join(words)}\"`.")
    else:
        print(f"=> not covered: run `python3 .skytop-skills/discover.py search \"{' '.join(words)}\"` only if the task really needs a new capability.")
    return 0


# ------------------------------------------------------------------ step 3-7: search
class SameHost(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new, old = urllib.parse.urlsplit(newurl), urllib.parse.urlsplit(req.full_url)
        if (new.scheme, new.netloc) != (old.scheme, old.netloc):
            raise urllib.error.HTTPError(newurl, code, "cross-host or scheme-changing redirect refused", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def api_base() -> str:
    base = os.environ.get("SKYTOP_SKILLS_API", API).rstrip("/")
    if base != API and not re.fullmatch(r"http://127\.0\.0\.1:\d{2,5}", base):
        raise ValueError("SKYTOP_SKILLS_API may only point to https://skills.sh or a loopback test server")
    return base


def get_json(path: str) -> object:
    req = urllib.request.Request(api_base() + path, headers={"User-Agent": "skill-discovery/1", "Accept": "application/json"})
    with urllib.request.build_opener(SameHost).open(req, timeout=10) as r:  # nosec B310 - fixed https host or loopback
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("response too large")
    return json.loads(data)


def cache_path() -> pathlib.Path:
    return pathlib.Path(os.environ.get("SKYTOP_SKILLS_CACHE", pathlib.Path.home() / ".cache" / "skytop-skills" / "search.json"))


def load_cache() -> dict:
    try:
        data = json.loads(cache_path().read_text())
        if isinstance(data, dict) and isinstance(data.get("entries"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"v": 1, "entries": {}}


def valid_candidate(s: object) -> dict | None:
    """Untrusted (API or cache) item -> clean candidate, or None. Cached data is re-validated on every read."""
    if not isinstance(s, dict):
        return None
    name, slug = clean(s.get("name"), 80), clean(s.get("id"), 160)
    source = clean(s.get("source") or "/".join(slug.split("/")[:-1]), 140)
    if not NAME_RE.match(name) or not SOURCE_RE.match(source) or ".." in source:
        return None
    n = s.get("installs")
    installs = n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else None
    audits = s.get("audits") if isinstance(s.get("audits"), dict) else {}
    audits = {clean(k, 24): clean(v, 16).lower() or "unknown" for k, v in audits.items() if clean(k, 24)}
    return {"name": name, "source": source, "installs": installs, "audits": audits}


def cached(hit: object) -> list[dict] | None:
    try:
        at = dt.datetime.fromisoformat(hit["at"])
        if at.tzinfo is None or at <= dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=TTL_DAYS):
            return None
        out = [c for c in map(valid_candidate, hit["results"]) if c]
        return out if isinstance(hit["results"], list) else None
    except (TypeError, KeyError, ValueError):
        return None


def save_cache(cache: dict) -> None:
    p = cache_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, indent=1, sort_keys=True))
    os.chmod(tmp, 0o600)
    tmp.replace(p)


def fetch_results(q: str, limit: int) -> list[dict]:
    raw = get_json("/api/search?" + urllib.parse.urlencode({"q": q, "limit": limit}))
    items = raw.get("skills", []) if isinstance(raw, dict) else []
    out = [c for c in map(valid_candidate, items[: limit * 2] if isinstance(items, list) else []) if c]
    return out[:limit]  # malformed metadata is dropped, never shown


def fetch_audits(source: str, name: str) -> dict:
    """Partner audits from the skills.sh detail endpoint (the CLI's /tele/ endpoints are telemetry and not used)."""
    try:
        raw = get_json(f"/api/v1/skills/audit/{urllib.parse.quote(source, safe='')}/{urllib.parse.quote(name, safe='')}")
    except Exception:  # noqa: BLE001 - unknown, never "safe"
        return {}
    out = {}
    audits = raw.get("audits", []) if isinstance(raw, dict) else []
    for au in audits if isinstance(audits, list) else []:
        if not isinstance(au, dict):
            continue
        prov = clean(au.get("slug") or au.get("provider"), 24)
        risk = clean(au.get("riskLevel") or au.get("status"), 16).lower()
        if prov:
            out[prov] = risk or "unknown"
    return out


def audit_risk(audits: dict) -> str:
    vals = set(audits.values()) - {"", "unknown", "pending", "none"}
    if not vals:
        return "unknown"
    return "clean" if vals <= {"pass", "passed", "safe", "low"} else "flagged"  # any other verdict counts against


def rank(c: dict, words: list[str], index: dict, local: list[dict]) -> dict:
    owner = c["source"].split("/")[0].lower()
    by_repo = {e["r"].lower(): e for e in index.get("entries", [])}
    local_names = {s["name"].lower() for s in local}
    reg_names = {k.lower() for e in index.get("entries", []) for k in e.get("k", [])}
    e = by_repo.get(c["source"].lower())
    notes, pts = [], score(words, c["name"], c["source"])
    own = e is not None and c["name"].lower() in {k.lower() for k in e.get("k", [])}
    if e and own:  # the status belongs to the registry's selected subset only
        notes.append(f"registry:{e['s']}")
        pts += {"approved": 4, "conditional": 1, "pending": 0, "rejected": -20}.get(e["s"], 0)
    elif e:
        notes.append(f"registry-source:{e['s']} (this skill not reviewed)")
        pts += -20 if e["s"] == "rejected" else 0
    # already installed here, or another registry entry's skill: a duplicate even when it is approved
    if c["name"].lower() in local_names or (c["name"].lower() in reg_names and not own):
        notes.append("duplicate-name")
        pts -= 3
    risk = audit_risk(c.get("audits", {}))
    pts += {"clean": 2, "unknown": 0, "flagged": -6}[risk]
    if owner in OFFICIAL:
        notes.append("official-source")
        pts += 2
    if c.get("installs"):
        pts += min(2.0, math.log10(c["installs"] + 1) / 2)  # popularity is a weak signal, never decisive
    return {**c, "risk": risk, "notes": notes, "points": round(pts, 1)}


def cmd_search(a) -> int:
    root, index = project_root(), load_index(project_root())
    try:
        q = safe_query(a.query, index)
    except ValueError as e:
        print(e)
        return 2
    a.limit = max(1, min(20, a.limit))
    words = q.split()
    key = search_key(words)
    reviewed = index.get("searches", {}).get(key)
    if reviewed and not a.refresh:
        print(f"REVIEWED by the registry ({reviewed.get('at', '?')}), no network used:")
        for v in reviewed.get("verdicts", [])[: a.limit]:
            print(f"  {clean(v, 160)}")
        return 0
    cache = load_cache()
    ckey = f"{' '.join(sorted(words))}|{a.limit}"  # the words as sent (canvas and canva are different searches)
    results = None if a.refresh else cached(cache["entries"].get(ckey))
    if results is not None:
        origin = f"cache {clean(cache['entries'][ckey]['at'], 10)}"
    else:
        try:
            results = fetch_results(q, a.limit)
            for c in results:
                c["audits"] = fetch_audits(c["source"], c["name"])
        except Exception as e:  # noqa: BLE001
            print(f"search unavailable ({clean(e, 80)}); use the registry index or ask the user")
            return 3
        cache["entries"][ckey] = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "results": results}
        save_cache(cache)
        origin = "skills.sh"
    local = local_skills(root)
    ranked = sorted((rank(c, words, index, local) for c in results), key=lambda c: -c["points"])
    print(f"{len(ranked)} candidate(s) for '{q}' ({origin}); untrusted metadata, nothing installed:")
    for c in ranked[: a.limit]:
        au = ",".join(f"{k}={v}" for k, v in sorted(c.get("audits", {}).items())) or "none"
        print(f"  {c['points']:>5} {c['source']}@{c['name']} installs={c.get('installs', '?')} audits={au} [{c['risk']}]"
              + (f" {' '.join(c['notes'])}" if c["notes"] else ""))
    print("=> compare with LOCAL/REGISTRY results, drop duplicates and flagged ones, then ask the user before "
          "`discover.py propose`. Never run `npx skills add`.")
    return 0


# ------------------------------------------------------------------ step 8: propose
def cmd_propose(a) -> int:
    root = project_root()
    m = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.][A-Za-z0-9_.-]*)@([A-Za-z0-9][A-Za-z0-9._-]*)", a.candidate)
    if not m:
        print("candidate must be OWNER/REPO@SKILL")
        return 2
    p = root / ".skytop-skills" / "discovery-requests.json"
    data = json.loads(p.read_text()) if p.is_file() else {"version": 1, "requests": []}
    if any(r["candidate"] == a.candidate and r["status"] == "requested" for r in data["requests"]):
        print("already requested")
        return 0
    data["requests"].append({"candidate": a.candidate, "need": clean(a.need, 160), "reason": clean(a.reason, 300),
                             "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "status": "requested"})
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"recorded in {p.relative_to(root)}: the registry pins, audits and reviews it; install only after approval")
    return 0


# ------------------------------------------------------------------ integrity
def sha256(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def cmd_check(a) -> int:
    root = project_root()
    lock = root / ".skytop-skills" / "discovery.lock.json"
    if not lock.is_file():
        print(".skytop-skills/discovery.lock.json missing: the discovery overlay cannot be verified")
        return 1
    try:
        data = json.loads(lock.read_text())
        files = data["files"]
        if not all(isinstance(k, str) and not k.startswith("/") and ".." not in pathlib.PurePosixPath(k).parts
                   for k in files) or ".skytop-skills/discover.py" not in files:
            raise ValueError("unexpected paths")
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"malformed discovery lock: {clean(e, 80)}")
        return 1
    errors = []
    for rel, digest in sorted(data["files"].items()):
        p = root / rel
        if p.is_symlink() or not p.is_file():
            errors.append(f"{rel}: missing")
        elif sha256(p) != digest:
            errors.append(f"{rel}: changed")
    for d in data.get("skill_dirs", []):
        if ".." in pathlib.PurePosixPath(str(d)).parts or not (root / d).is_dir():
            continue
        extra = {f.relative_to(root).as_posix() for f in (root / d).rglob("*") if f.is_file() or f.is_symlink()} - set(data["files"])
        errors += [f"{x}: not part of the discovery overlay" for x in sorted(extra)]
    if errors:
        print("\n".join(errors))
        return 1
    print(f"discovery overlay {data.get('version', '?')}: {len(data['files'])} file(s) intact")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("need")
    n.add_argument("query")
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=5)
    s.add_argument("--refresh", action="store_true")
    p = sub.add_parser("propose")
    p.add_argument("candidate")
    p.add_argument("--need", required=True)
    p.add_argument("--reason", required=True)
    sub.add_parser("check")
    a = ap.parse_args(argv)
    return {"need": cmd_need, "search": cmd_search, "propose": cmd_propose, "check": cmd_check}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
