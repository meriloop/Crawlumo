"""Parse saved provider responses without network access or provider credentials."""

from .study import source, string

WEB = ("ChatGPT", "Perplexity", "Gemini", "Qwen")


def urls(items):
    if items is None:
        return None
    if not isinstance(items, list) or len(items) > 150:
        raise ValueError("URL list")
    cleaned = list(dict.fromkeys(source(x) for x in items))
    if any(u in ("https://google.com/goto", "https://google.com/url") for u in cleaned):
        raise ValueError("provide final publisher links")
    return cleaned


def api(provider, data):
    links = []
    refs = []
    results = []
    signal = ""
    if provider == "OpenAI Responses":
        parts = []
        if data.get("status") != "completed":
            raise ValueError("unfinished")
        for item in data["output"]:
            if item["type"] == "web_search_call" and item.get("status") == "completed":
                signal = "web_search_call · completed"
                results.extend(
                    s["url"]
                    for s in item.get("action", {}).get("sources", [])
                    if "url" in s
                )
            if item["type"] != "message" or item.get("role") != "assistant":
                continue
            for part in item["content"]:
                if part["type"] != "output_text":
                    continue
                parts.append(part["text"])
                for a in part.get("annotations", []):
                    if a["type"] == "url_citation":
                        links.append(a["url"])
                        i, j = a.get("start_index"), a.get("end_index")
                        if (
                            type(i) is int
                            and type(j) is int
                            and 0 <= i < j <= len(part["text"])
                        ):
                            quote = part["text"][i:j].strip()
                            if len(quote) >= 10:
                                refs.append(dict(url=a["url"], quote=quote))
        text = "\n".join(parts)
        if not signal:
            links = None
            refs = []
    elif provider == "Gemini API":
        if len(data["candidates"]) != 1:
            raise ValueError("single candidate required")
        c = data["candidates"][0]
        if c.get("finishReason") != "STOP":
            raise ValueError("unfinished")
        text = "".join(
            p["text"]
            for p in c["content"]["parts"]
            if "text" in p and not p.get("thought")
        )
        meta = c.get("groundingMetadata", {})
        chunks = meta.get("groundingChunks", [])
        results = [x["web"]["uri"] for x in chunks if x.get("web")]
        if meta.get("webSearchQueries") or results:
            signal = "groundingMetadata · web"
        if "groundingSupports" not in meta:
            links = None
        for support in meta.get("groundingSupports", []):
            for n in support["groundingChunkIndices"]:
                if type(n) is not int or not 0 <= n < len(chunks):
                    raise ValueError("grounding index")
                if not chunks[n].get("web"):
                    continue
                url = chunks[n]["web"]["uri"]
                links.append(url)
                quote = support.get("segment", {}).get("text", "").strip()
                if len(quote) >= 10 and quote in text:
                    refs.append(dict(quote=quote, url=url))
    elif provider == "Perplexity Sonar":
        if len(data["choices"]) != 1:
            raise ValueError("single choice required")
        choice = data["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise ValueError("unfinished")
        text = choice["message"]["content"]
        results = [s["url"] for s in data.get("search_results", []) if "url" in s]
        links = data.get("citations")
        if links or results:
            signal = "Sonar · citations / search_results"
    else:
        raise ValueError("unknown API")
    return dict(
        text=text,
        signal=signal,
        citations=links,
        results=results,
        hyperlinks=urls(data.get("hyperlinks", [])),
        attributions=refs,
        model=data.get("model", data.get("modelVersion", "unknown")),
    )


def unpack(record, batch):
    provider = record["provider"]
    if provider in WEB:
        data = record
        kind = "web"
    elif provider == "Local":
        data = record
        kind = "local"
    else:
        data = api(provider, record["payload"])
        kind = "api"
    row = dict(
        provider=provider,
        kind=kind,
        model=string(data.get("model", "unknown")),
        trial=string(record.get("trial", "1")),
        version=string(record.get("version", "unknown")),
    )
    if data.get("unavailable"):
        if data.get("text"):
            raise ValueError("ambiguous status")
        return dict(row, status="unavailable", reason=string(data["unavailable"], 500))
    text = string(data["text"], 16000)
    signal = string(data["signal"], 350) if data.get("signal") else ""
    links = urls(data.get("citations"))
    results = urls(data.get("results", []))
    if kind == "local":
        from .contract import digest

        docs = [
            dict(url=source(d["url"]), text=string(d["text"], 1500))
            for d in batch["documents"]
        ]
        if data.get("documents_hash") != digest(docs):
            raise ValueError("wrong documents")
        results = [d["url"] for d in docs]
        signal = "Local model · search excerpts supplied"
        links = None
        row["documents"] = docs
        for k in ("request_hash", "generated_at", "documents_hash"):
            row[k] = string(data[k])
        if row["generated_at"][:10] != batch["date"]:
            raise ValueError("local date mismatch")
        if data.get("question_hash") and data["question_hash"] != digest(
            batch["question"]
        ):
            raise ValueError("local question mismatch")
    if provider == "Perplexity Sonar" and links is not None:
        row["numbered"] = [source(url) for url in data["citations"]]
    refs = []
    for a in data.get("attributions", []):
        quote = string(a["quote"], 16000)
        url = source(a["url"])
        if not links or url not in links or quote not in text or len(quote) < 10:
            raise ValueError("citation mismatch")
        refs.append(dict(quote=quote, url=url))
    return dict(
        row,
        status="observed",
        text=text,
        signal=signal,
        results=results,
        citations=links,
        hyperlinks=urls(data.get("hyperlinks", [])),
        attributions=refs,
    )
