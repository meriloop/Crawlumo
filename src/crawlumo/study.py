"""Business questions, traceable comparisons and source attribution."""

import re
from collections import Counter, defaultdict
from datetime import date
from urllib.parse import urlsplit, urlunsplit

from httpx import HTTPError

from .contract import digest, now
from .evidence import context_id
from .scan import origin

LINK = re.compile(r"""https?://[^\s<>\[\]()"']+""", re.I)


def string(s, limit=200):
    if not isinstance(s, str) or not s.strip() or len(s) > limit:
        raise ValueError("invalid text")
    return s.strip()


def host(value):
    d = string(value, 253).strip(".").lower().encode("idna").decode()
    if not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z][a-z0-9-]{1,62}", d):
        raise ValueError("domain required")
    return d.removeprefix("www.")


def source(value):
    url = string(value, 2000)
    u = urlsplit(url)
    clean = urlunsplit((u.scheme, u.netloc, u.path or "/", "", ""))
    origin(clean)
    return urlunsplit((u.scheme, host(u.hostname), u.path or "/", "", ""))


def alias_pattern(alias):
    a = string(alias, 80)
    # Unicode-aware boundaries keep partial brand names out.
    return re.compile(r"(?<!\w)" + re.escape(a) + r"(?!\w)", re.I)


def config_check(config, run):
    if not isinstance(config, dict):
        raise ValueError("panel required")
    for k in ("panel", "locale", "region"):
        string(config[k])
    host0 = host(urlsplit(run["pages"][0]["final_url"]).hostname)
    brands = config["brands"]
    if not isinstance(brands, list) or not 1 <= len(brands) <= 15:
        raise ValueError("brands")
    names = set()
    domains = set()
    for i, b in enumerate(brands):
        if not isinstance(b, dict):
            raise ValueError("brand object required")
        domain = host(b["domain"])
        if domain in domains or (
            not i and not (host0 == domain or host0.endswith("." + domain))
        ):
            raise ValueError("wrong domain")
        domains.add(domain)
        if not isinstance(b.get("aliases", []), list) or len(b.get("aliases", [])) > 10:
            raise ValueError("aliases")
        for name in [b["name"], *b.get("aliases", [])]:
            key = string(name, 80).casefold()
            if key in names:
                raise ValueError("ambiguous brand")
            names.add(key)
    prompts = config["questions"]
    if not isinstance(prompts, list) or not 1 <= len(prompts) <= 50:
        raise ValueError("questions")
    seen = set()
    for q in prompts:
        if not isinstance(q, dict):
            raise ValueError("question object required")
        key = string(q["question"], 700)
        if (
            key != q["question"]
            or key.casefold() in seen
            or q["kind"] not in ("brand", "category")
        ):
            raise ValueError("ambiguous prompt")
        if q["kind"] == "category" and "evidence" in q:
            raise ValueError("only brand questions take evidence")
        if "evidence" in q:
            string(q["evidence"], 360)
        seen.add(key.casefold())


def mention_hits(text, brands):
    content = re.sub(
        r"(?i)(?<!\w)(?:[\w-]+\.)+[a-z]{2,}(?:/[^\s]*)?", " ", LINK.sub(" ", text)
    )
    candidates = []
    for b in brands:
        content = re.sub(
            r"(?<![\w.-])(?:www\.)?" + re.escape(host(b["domain"])) + r"(?![\w.-])",
            " ",
            content,
            flags=re.I,
        )
    for b in brands:
        for term in [b["name"], *b.get("aliases", [])]:
            for m in alias_pattern(term).finditer(content):
                candidates.append((m.start(), -len(m[0]), m.end(), b["name"], m[0]))
    hits = {}
    end = -1
    for start, _, stop, name, phrase in sorted(candidates):
        if start < end:
            continue
        hits.setdefault(name, phrase)
        end = stop
    return hits


def cited_brand(url, brands):
    domain = urlsplit(url).hostname
    matches = [
        b
        for b in brands
        if domain == host(b["domain"]) or domain.endswith("." + host(b["domain"]))
    ]
    return max(matches, key=lambda b: len(b["domain"]))["name"] if matches else None


def judge(row, blocks, anchor=None):
    item = row.get("review")
    if item is not None and not isinstance(item, dict):
        raise ValueError("review object required")
    if not item:
        return dict(status="unreviewed", reason=row.get("review_error", ""))
    answer = row["text"]
    meta = {
        "reviewer": string(item["reviewer"]),
        "version": string(item.get("version", "unknown")),
    }
    result = item.get("result", {})
    if not isinstance(result, dict):
        return dict(status="unclear", reason="format", **meta)
    verdict = result.get("verdict")
    if verdict not in ("match", "conflict"):
        return dict(status="unclear", reason="insufficient", **meta)
    idx = result.get("block")
    if (
        item.get("context_id") != context_id(blocks)
        or type(idx) is not int
        or not 1 <= idx <= len(blocks)
    ):
        return dict(status="unclear", reason="snapshot", **meta)
    b = blocks[idx - 1]
    a = result.get("answer_quote")
    s = result.get("page_quote")
    if not all(
        isinstance(x, str) and len(x.strip()) >= 4 and x in full
        for x, full in [(s, b["text"]), (a, answer)]
    ):
        return dict(status="unclear", reason="quote", **meta)

    if anchor and item.get("method") == "sentence-2":
        # Other sentences in the same paragraph may negate unrelated claims.
        s = next((part for part in re.split(r"(?<=[.?!])\s+", s) if anchor in part), s)

    def numbers(x):
        return set(re.findall(r"\b\d+(?:[.,]\d+)?\b", re.sub(r"\[[\d, ]+\]", "", x)))

    if verdict == "conflict" and item.get("method") == "sentence-2":
        # Require comparable quantities or contrasting polarity for automatic conflicts.
        negative = r"(?i)\b(?:no|not|never|without|\u043d\u0435|\u043d\u0435\u0442|\u0431\u0435\u0437)\b|n['’]t\b"
        hedge = r"(?i)\b(?:as of|last update|might|could|around|\u043f\u0440\u0438\u043c\u0435\u0440\u043d\u043e|\u0432\u043e\u0437\u043c\u043e\u0436\u043d\u043e)\b"
        different = bool(
            numbers(a) and numbers(s) and numbers(a).isdisjoint(numbers(s))
        )
        opposite = bool(re.search(negative, a)) != bool(re.search(negative, s))
        shared = set(re.findall(r"\w{4,}", a.casefold())) & set(
            re.findall(r"\w{4,}", s.casefold())
        )
        if re.search(hedge, answer) or not (different or (opposite and shared)):
            return dict(
                status="unclear",
                reason="scope",
                candidate_answer=a,
                candidate_page=s,
                candidate_block=idx,
                **meta,
            )
    if verdict == "match":
        if numbers(a) - numbers(s):
            return dict(status="unclear", reason="numbers", **meta)
        if (
            re.search(
                r"(?i)\b(?:however|falls? back|unless|except|\u043e\u0434\u043d\u0430\u043a\u043e|\u043a\u0440\u043e\u043c\u0435)\b",
                answer,
            )
            and a != answer
        ):
            return dict(status="unclear", reason="qualifier", **meta)
    return dict(
        status=verdict,
        answer_quote=a,
        page_quote=s,
        block=idx,
        url=b["url"],
        path=b["path"],
        **meta,
    )


def question_kind(q, brands):
    hits = mention_hits(q["question"], brands)
    named = hits or any(host(b["domain"]) in q["question"].casefold() for b in brands)
    return ("prompted" if q["kind"] == "category" and named else q["kind"]), hits


def observe(row, config, blocks):
    for key in ("panel", "locale", "region"):
        if row[key] != config[key]:
            raise ValueError("panel mismatch")
    for key in ("model", "trial", "version"):
        if string(row[key]) != row[key]:
            raise ValueError("untrimmed identity")
    if date.fromisoformat(row["date"]).isoformat() != row["date"]:
        raise ValueError("ISO date")
    mode = row["mode"]
    if "protocol" in row:
        string(row["protocol"])
    if mode not in ("memory", "context", "search", "unknown"):
        raise ValueError("mode")
    q = next((x for x in config["questions"] if x["question"] == row["question"]), None)
    if not q:
        raise ValueError("question")
    brands = config["brands"]
    kind, prompted = question_kind(q, brands)
    if mode == "context" and kind == "category":
        kind = "prompted"
    obs = {
        k: row[k]
        for k in ("model", "trial", "version", "mode", "date", "status", "question")
    }
    obs.update(
        kind=kind, origin=string(row.get("origin", "import")), prompted=list(prompted)
    )
    for key in (
        "context_id",
        "generated_at",
        "temperature",
        "seed",
        "protocol",
        "request_hash",
    ):
        if key in row:
            obs[key] = row[key]
    if (
        mode == "context"
        and row["status"] == "observed"
        and (not blocks or row.get("context_id") != context_id(blocks))
    ):
        raise ValueError("context snapshot mismatch")
    if row["status"] == "unavailable":
        obs["reason"] = string(row.get("reason", "unknown"))
        return obs
    if row["status"] != "observed":
        raise ValueError("status")
    text = string(row["text"], 16000)
    supplied = row.get("citations")
    if supplied is not None and (
        not isinstance(supplied, list)
        or len(supplied) > 100
        or mode in ("memory", "context")
    ):
        raise ValueError("citations")
    citations = (
        sorted(set(source(u) for u in supplied)) if supplied is not None else None
    )
    generated = set()
    for link in LINK.findall(text):
        try:
            generated.add(source(link.rstrip(".,;:!?")))
        except ValueError:
            continue
    references = []
    if mode == "context" and row.get("context_id") == context_id(blocks):
        references = sorted(
            {
                int(n)
                for group in re.findall(r"\[([\d, ]+)\]", text)
                for n in re.findall(r"\b\d{1,3}\b", group)
                if 1 <= int(n) <= len(blocks)
            }
        )
    obs.update(
        text=text,
        mentions=mention_hits(text, brands),
        citations=citations,
        links=sorted(generated),
        references=references,
    )
    if kind == "brand":
        obs["assessment"] = judge(row, blocks, q.get("evidence"))
        if (
            q.get("evidence")
            and obs["assessment"].get("block")
            and q["evidence"] not in blocks[obs["assessment"]["block"] - 1]["text"]
        ):
            obs["assessment"] = dict(status="unclear", reason="anchor")
    return obs


def group_summary(rows, brands):
    ok = [r for r in rows if r["status"] == "observed"]
    measured = [r for r in ok if r["citations"] is not None]
    counters = Counter(r["assessment"]["status"] for r in ok if "assessment" in r)
    sources = Counter(url for r in measured for url in r["citations"])
    hosts = Counter(
        h for r in measured for h in {urlsplit(u).hostname for u in r["citations"]}
    )
    comparisons = []
    for brand in brands:
        name = brand["name"]
        mentions = sum(name in r["mentions"] for r in ok)
        cited = sum(
            any(cited_brand(url, brands) == name for url in r["citations"])
            for r in measured
        )
        comparisons.append(
            dict(
                name=name,
                mentions=mentions,
                cited=cited if measured else None,
                linked=sum(
                    any(cited_brand(url, brands) == name for url in r["links"])
                    for r in ok
                ),
            )
        )
    return dict(
        attempts=len(rows),
        answers=len(ok),
        questions=len({r["question"] for r in ok}),
        citation_denominator=len(measured),
        cited_answers=sum(bool(r["citations"]) for r in measured) if measured else None,
        sources=dict(sources.most_common()),
        domains=dict(hosts.most_common()),
        comparisons=comparisons,
        assessments=dict(counters),
        links=sum(bool(r["links"]) for r in ok),
        referenced=sum(bool(r["references"]) for r in ok),
    )


def trends(study, previous=None):
    """Only compare complete, paired neutral observations across dates."""
    old = []
    if previous:
        if previous.get("config") != study["config"]:
            return []
        old = previous["observations"]
    series = defaultdict(lambda: defaultdict(dict))
    for r in old + study["observations"]:
        if r["kind"] != "category" or r["mode"] in ("context", "unknown"):
            continue
        key = tuple(
            r.get(k, "") for k in ("origin", "model", "version", "mode", "protocol")
        )
        if "unknown" in key:
            continue
        bucket = series[key][r["date"]]
        trial = (r["question"], r["trial"])
        if trial in bucket and bucket[trial] != r:
            return []
        bucket[trial] = r
    data = []
    brands = study["config"]["brands"]
    for key, dates in series.items():
        ordered = sorted(dates)
        for before, after in zip(ordered, ordered[1:]):
            a, b = dates[before], dates[after]
            if a.keys() != b.keys() or any(
                r["status"] != "observed" for r in [*a.values(), *b.values()]
            ):
                continue
            left, right = (
                group_summary(list(batch.values()), brands) for batch in (a, b)
            )
            measured = (
                left["citation_denominator"] == right["citation_denominator"] == len(a)
            )
            data.append(
                dict(
                    origin=key[0],
                    model=key[1],
                    version=key[2],
                    mode=key[3],
                    before=before,
                    after=after,
                    n=len(a),
                    brands=[
                        dict(
                            name=x["name"],
                            mentions=[x["mentions"], y["mentions"]],
                            cited=[x["cited"], y["cited"]] if measured else None,
                        )
                        for x, y in zip(left["comparisons"], right["comparisons"])
                    ],
                )
            )
    return data


def analyze(run, config, rows):
    config_check(config, run)
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError("observations")
    blocks = run.get("context_blocks", [])
    seen = {}
    groups = defaultdict(list)
    observations = []
    fields = ("origin", "model", "version", "mode", "date", "kind", "protocol")
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("response object required")
        observation = observe(row, config, blocks)
        key = tuple(observation.get(k, "") for k in fields)
        trial = (*key, row["question"], row["trial"])
        if trial in seen:
            if seen[trial] != row:
                raise ValueError("conflicting trial")
            continue
        seen[trial] = row
        groups[key].append(observation)
        observations.append(observation)
    summaries = []
    for key, batch in sorted(groups.items()):
        info = dict(zip(fields, key))
        info.update(group_summary(batch, config["brands"]))
        info["missing_questions"] = [
            q["question"]
            for q in config["questions"]
            if question_kind(q, config["brands"])[0] == info["kind"]
            and not any(
                r["question"] == q["question"] and r["status"] == "observed"
                for r in batch
            )
        ]
        summaries.append(info)
    run["study"] = dict(
        config=config,
        panel_id=digest(config),
        context_id=context_id(blocks),
        groups=summaries,
        observations=observations,
    )
    run["study"]["trends"] = trends(run["study"])
    return run["study"]


def generate(run, config, engine, models, reviewer=None, repeats=1):
    config_check(config, run)
    blocks = run["context_blocks"]
    if (
        not models
        or len(set(models)) != len(models)
        or not 1 <= repeats <= 5
        or len(models) * repeats * len(config["questions"]) > 60
    ):
        raise ValueError("work limit")
    if any(
        m not in engine.installed for m in models + ([reviewer] if reviewer else [])
    ):
        raise ValueError("local model missing")
    rows = []
    for model in models:
        for q in config["questions"]:
            for mode in ["memory", "context"] if q["kind"] == "brand" else ["memory"]:
                for trial in range(1, repeats + 1):
                    row = dict(
                        panel=config["panel"],
                        locale=config["locale"],
                        region=config["region"],
                        origin="ollama",
                        mode=mode,
                        model=model,
                        version=engine.installed[model],
                        trial=str(trial),
                        date=now()[:10],
                        question=q["question"],
                    )
                    if mode == "context":
                        row["context_id"] = context_id(blocks)
                    try:
                        row.update(
                            engine.answer(model, q["question"], mode, blocks, trial)
                        )
                        row.update(status="observed", date=row["generated_at"][:10])
                    except (ValueError, KeyError, TypeError, OSError, HTTPError):
                        row.update(
                            status="unavailable",
                            reason="model_error"
                            if blocks or mode == "memory"
                            else "missing_context",
                        )
                    rows.append(row)
    if reviewer:
        review_rows(config, rows, blocks, engine, reviewer)
    return rows


def review_rows(config, rows, blocks, engine, reviewer):
    if not blocks or reviewer not in engine.installed:
        raise ValueError("missing reviewer or evidence")
    eligible = {
        q["question"]: q.get("evidence", "")
        for q in config["questions"]
        if q["kind"] == "brand"
    }
    for row in rows:
        if (
            row.get("status") != "observed"
            or row["question"] not in eligible
            or row.get("review")
        ):
            continue
        try:
            row.pop("review_error", None)
            anchor = eligible[row["question"]]
            positions = [i for i, b in enumerate(blocks) if anchor in b["text"]]
            if not positions:
                row["review_error"] = "missing_evidence"
                continue
            row["review"] = engine.review(
                reviewer, row["question"], row["text"], [blocks[i] for i in positions]
            )
            result = row["review"]["result"]
            if result.get("block"):
                result["block"] = positions[result["block"] - 1] + 1
            row["review"]["context_id"] = context_id(blocks)
        except (ValueError, KeyError, TypeError, OSError, HTTPError):
            row["review_error"] = "reviewer_unavailable"


def execute(run, config, rows=None, models=None, reviewer=None, repeats=1):
    from .inference import local_engine

    config_check(config, run)
    if rows is not None:
        if models:
            raise ValueError("choose a source")
        analyze(run, config, rows)
        if reviewer:
            # Review a repeated import only once so duplicate trials stay identical.
            rows = list({digest(r): r for r in rows}.values())
            if len(rows) > 120:
                raise ValueError("review limit")
            with local_engine() as engine:
                review_rows(config, rows, run["context_blocks"], engine, reviewer)
    else:
        with local_engine() as engine:
            rows = generate(run, config, engine, models or [], reviewer, repeats)
    study = analyze(run, config, rows)
    study["responses"] = rows
    study["incomplete"] = any(
        r["status"] == "unavailable" or r.get("review_error") for r in rows
    )
    return rows
