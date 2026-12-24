#!/usr/bin/env python
"""Sync the publication lists with INSPIRE-HEP (https://inspirehep.net).

Reads the author id `inspirehep_id` from _data/socials.yml and then
  * adds papers that are missing from _bibliography/papers.bib and _data/cv.yml;
  * fills in the journal reference and DOI of preprints that have since been published.

Nothing else in existing entries is changed, and entries are never removed, so manual edits are safe.
Run from the repo root:  python bin/update_publications.py [--dry-run]
Uses only the standard library. Scheduled by .github/workflows/update-publications.yml.
"""

import json
import re
import sys
import urllib.parse
import urllib.request

BIB = "_bibliography/papers.bib"
CV = "_data/cv.yml"
SOCIALS = "_data/socials.yml"

# INSPIRE record ids that must never be added (e.g. papers wrongly attributed to me).
IGNORE = set()

# Badge shown next to the paper; other journals use the journal name itself.
BADGES = {"Phys. Rev. Lett.": "PRL", "Phys. Lett. B": "PLB", "Eur. Phys. J. C": "EPJC", "Eur. Phys. J. A": "EPJA"}
BADGES.update({f"Phys. Rev. {x}": f"PR{x}" for x in "ABCDEX"})

SYMBOLS = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "eta": "η", "theta": "θ",
    "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ",
    "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Lambda": "Λ", "Sigma": "Σ",
    "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω", "sim": "∼", "approx": "≈", "simeq": "≃", "times": "×", "pm": "±", "ll": "≪",
    "gg": "≫", "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "lesssim": "≲", "gtrsim": "≳", "to": "→", "infty": "∞",
    "cdot": "·", "odot": "⊙", "hbar": "ℏ", "ell": "ℓ",
}  # fmt: skip
SUPERSCRIPTS = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")
SUBSCRIPTS = str.maketrans("0123456789+-", "₀₁₂₃₄₅₆₇₈₉₊₋")


def plain_text(text):
    """Turn INSPIRE text (HTML, simple LaTeX) into plain Unicode that is safe inside a BibTeX field."""
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\\(?:mathrm|mathcal|mathbf|text|rm|sqrt)\b\s*", "", text)
    text = re.sub(r"\\([A-Za-z]+)", lambda m: SYMBOLS.get(m.group(1), m.group(1)), text)
    text = re.sub(r"\^(?:\{([0-9+-]+)\}|([0-9+-]))", lambda m: (m[1] or m[2]).translate(SUPERSCRIPTS), text)
    text = re.sub(r"_(?:\{([0-9+-]+)\}|([0-9+-]))", lambda m: (m[1] or m[2]).translate(SUBSCRIPTS), text)
    text = text.replace("---", "—").replace("--", "–")
    text = re.sub(r"[\\${}]", "", text)
    text = re.sub(r"([%&#])", r"\\\1", text)
    return " ".join(text.split())


def fetch(author_id):
    query = urllib.parse.urlencode(
        {
            "q": f"authors.recid:{author_id}",
            "sort": "mostrecent",
            "size": 250,
            "fields": "titles,abstracts,authors.full_name,arxiv_eprints,texkeys,control_number,"
            "publication_info,dois,document_type,preprint_date",
        }
    )
    request = urllib.request.Request(
        f"https://inspirehep.net/api/literature?{query}", headers={"User-Agent": "publication-list-updater"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        hits = json.load(response)["hits"]["hits"]
    if not hits:
        sys.exit(f"INSPIRE returned no papers for author {author_id}; nothing changed.")
    return [hit["metadata"] for hit in hits]


def parse(record):
    """Reduce an INSPIRE record to the values used below."""
    eprint = (record.get("arxiv_eprints") or [{}])[0]
    authors = [a["full_name"] for a in record.get("authors", [])]
    abstracts = record.get("abstracts") or [{"value": ""}]
    # The arXiv abstract is simple LaTeX; publishers often send MathML.
    abstract = next((a for a in abstracts if a.get("source") == "arXiv"), abstracts[0])["value"]
    paper = {
        "id": str(record["control_number"]),
        "key": (record.get("texkeys") or [f"inspire{record['control_number']}"])[0],
        "title": plain_text(record["titles"][0]["title"]),
        "abstract": plain_text(abstract),
        "authors": authors,
        "arxiv": eprint.get("value"),
        "class": (eprint.get("categories") or [""])[0],
        "date": record.get("preprint_date", "")[:7],
        "doi": None,
        "journal": None,
    }
    for info in record.get("publication_info", []):
        if info.get("journal_title") and info.get("year") and info.get("material", "publication") == "publication":
            paper["journal"] = re.sub(r"\.(?=\w)", ". ", info["journal_title"])
            paper["volume"] = info.get("journal_volume")
            paper["number"] = info.get("journal_issue")
            paper["pages"] = info.get("artid") or info.get("page_start")
            paper["year"] = str(info["year"])
            break
    if paper["journal"] and record.get("dois"):
        paper["doi"] = record["dois"][0]["value"]
    return paper


# ---------------------------------------------------------------- papers.bib


def journal_fields(p):
    fields = [(k, p[k]) for k in ("journal", "volume", "number", "pages", "year", "doi")]
    return [(k, v) for k, v in fields if v]


def field(name, value):
    return f"  {name:<13} = {{{value}}}"


def bib_entry(p):
    def bib_author(name):
        last, _, first = name.partition(", ")
        return f"{{{last}}}, {first}" if last[:1].islower() else name

    fields = [
        ("abbr", BADGES.get(p["journal"], p["journal"]) or "arXiv"),
        ("title", p["title"]),
        ("author", " and ".join(map(bib_author, p["authors"]))),
        ("abstract", p["abstract"]),
    ]
    if p["journal"]:
        fields += journal_fields(p)
    else:
        year, _, month = p["date"].partition("-")
        fields += [("journal", "arXiv e-prints"), ("year", year)]
        if month:
            fields.append(("month", "jan feb mar apr may jun jul aug sep oct nov dec".split()[int(month) - 1]))
    if p["arxiv"]:
        fields += [("eprint", p["arxiv"]), ("archivePrefix", "arXiv"), ("primaryClass", p["class"]), ("arxiv", p["arxiv"])]
    fields += [("inspirehep_id", p["id"]), ("bibtex_show", "true")]
    return f"@article{{{p['key']},\n" + ",\n".join(field(k, v) for k, v in fields if v) + "\n}\n"


def find_bib(bib, p):
    """Return the (start, end) of the entry for this paper, or None."""
    for m in re.finditer(r"^@\w+\{([^,]+),\n.*?^\}\n?", bib, re.M | re.S):
        same_id = re.search(rf"^\s*inspirehep_id\s*=\s*\{{{p['id']}\}}", m[0], re.M)
        same_eprint = p["arxiv"] and re.search(rf"^\s*(?:eprint|arxiv)\s*=\s*\{{{re.escape(p['arxiv'])}\}}", m[0], re.M)
        if m[1] == p["key"] or same_id or same_eprint:
            return m.span()
    return None


def publish_bib(entry, p):
    """Replace the arXiv placeholder reference of an entry by the journal reference."""
    drop = r"^  (?:journal|volume|number|pages|year|month|doi)\s*=.*\n"
    position = re.search(r"^  journal\s*=", entry, re.M) or re.search(r"^  year\s*=", entry, re.M)
    if not position:
        return entry
    head, tail = entry[: position.start()], entry[position.start() :]
    new = "".join(field(k, v) + ",\n" for k, v in journal_fields(p))
    entry = re.sub(drop, "", head, flags=re.M) + new + re.sub(drop, "", tail, flags=re.M)
    badge = BADGES.get(p["journal"], p["journal"])
    return re.sub(r"^(  abbr\s*=\s*)\{arXiv\}", lambda m: f"{m[1]}{{{badge}}}", entry, flags=re.M)


# -------------------------------------------------------------------- cv.yml


def yaml_text(value):
    """Quote a one-line YAML string only when needed (matches Prettier's style)."""
    if re.match(r"^[A-Za-z][^#]*$", value) and ": " not in value and not value.endswith(":"):
        return value
    return json.dumps(value, ensure_ascii=False)


def cv_reference(p):
    """The publisher/journal/date/doi/url lines of a CV entry."""
    if p["journal"]:
        if p["journal"] in ("JHEP", "JCAP"):
            text = f"{p['journal']} {p['volume']} ({p['year']}) {p['pages'] or ''}"
        else:
            text = " ".join(filter(None, [p["journal"], p["volume"]])) + (f", {p['pages']}" if p["pages"] else "") + f" ({p['year']})"
        date = p["year"]
    else:
        text, date = f"arXiv:{p['arxiv']} [{p['class']}]", p["date"]
    text = yaml_text(text.strip())
    lines = [f"publisher: {text}", f"journal: {text}", f"date: {date}"]
    if p["doi"]:
        lines += [f"doi: {p['doi']}", f"url: https://doi.org/{p['doi']}"]
    elif p["arxiv"]:
        lines.append(f"url: https://arxiv.org/abs/{p['arxiv']}")
    return "".join(f"        {line}\n" for line in lines)


def cv_entry(p):
    names = [" ".join(reversed(a.split(", ", 1))) for a in p["authors"]]
    if len(names) > 6:
        names = names[:3] + ["et al."]
    title = yaml_text(re.sub(r"\\([%&#])", r"\1", p["title"]))
    return f"      - title: {title}\n        authors:\n" + "".join(f"          - {n}\n" for n in names) + cv_reference(p)


def update_cv(cv, p, is_new):
    section = re.search(r"^    Publications:\n(.*?)(?=^    \S|\Z)", cv, re.M | re.S)
    if not section:
        sys.exit(f"No Publications section found in {CV}; nothing changed.")
    body = section[1]
    known = (p["arxiv"] and p["arxiv"] in body) or (p["doi"] and p["doi"] in body)
    if is_new and not known:
        body = cv_entry(p) + "\n" + body
    elif p["doi"] and p["arxiv"]:
        # Swap the arXiv reference for the journal one; title and authors stay as they are.
        old = rf"        publisher: arXiv:{re.escape(p['arxiv'])}.*\n(?:        \S.*\n)*"
        body = re.sub(old, lambda _: cv_reference(p), body)
    return cv[: section.start(1)] + body + cv[section.end(1) :]


# ----------------------------------------------------------------------------


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def main():
    match = re.search(r"^inspirehep_id:\s*(\d+)", read(SOCIALS), re.M)
    if not match:
        sys.exit(f"No inspirehep_id in {SOCIALS}.")
    old_bib, old_cv = read(BIB), read(CV)
    bib, cv, new_entries = old_bib, old_cv, []

    # INSPIRE lists newest first. Go oldest to newest so that the newest paper ends up on top.
    for record in reversed(fetch(match[1])):
        if str(record["control_number"]) in IGNORE:
            continue
        if not {"article", "conference paper"} & set(record.get("document_type", [])):
            continue
        p = parse(record)
        if not (p["arxiv"] or p["journal"]):
            continue
        span = find_bib(bib, p)
        if span is None:
            print(f"New paper: {p['title']} ({p['arxiv'] or p['doi']})")
            new_entries.insert(0, bib_entry(p))
            cv = update_cv(cv, p, is_new=True)
        elif p["doi"] and not re.search(r"^\s*doi\s*=", bib[slice(*span)], re.M):
            print(f"Now published: {p['title']} ({p['journal']} {p['volume'] or ''})")
            bib = bib[: span[0]] + publish_bib(bib[slice(*span)], p) + bib[span[1] :]
            cv = update_cv(cv, p, is_new=False)

    if new_entries:
        first = re.search(r"^@", bib, re.M)
        at = first.start() if first else len(bib)
        bib = bib[:at] + "\n".join(new_entries) + "\n" + bib[at:]
    if (bib, cv) == (old_bib, old_cv):
        print("Publication lists are already up to date.")
    elif "--dry-run" in sys.argv:
        print("Dry run: no files written.")
    else:
        for path, text in ((BIB, bib), (CV, cv)):
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)


if __name__ == "__main__":
    main()
