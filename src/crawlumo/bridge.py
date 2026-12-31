"""Explicit browser MCP clients. No executable, endpoint or script comes from tool input."""

import asyncio
from collections import Counter
import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

import httpx

from .contract import now
from .responsive import MEASURE, assess


def _mcp_errors():
    """Allow snapshot parsing with lightweight clients without the optional SDK."""
    try:
        from mcp.shared.exceptions import McpError
    except ModuleNotFoundError as exc:
        if exc.name != "mcp":
            raise
        return ()
    return (McpError,)


NAMES = {
    "neo": "browseros-neo",
    "playwright": "Playwright",
    "devtools": "chrome_devtools",
}
ROLES = ("button", "link", "heading", "tab")
DEFAULT_VIEWPORT = (1280, 720)


def check_viewport(width, height):
    if (
        type(width) is not int
        or type(height) is not int
        or not (320 <= width <= 3840 and 320 <= height <= 2160)
    ):
        raise ValueError("Expected a viewport of 320–3840 by 320–2160 CSS pixels")
    return (width, height)


# Collect only visible names. Do not export markup, attributes, URLs or form values.
PROBE = r"""() => {
 const items=[], elementBoxes={}, headingLevels={}, controlState={};
 const exposedLinks=new Set(), suppressed=[];
 const regions={navigation:0,main:0,header:0,footer:0,aside:0,other:0};
 let total=0, bytes=0, cut=false, transparentButtons=0;
 const encoder=new TextEncoder();
 for (const n of document.querySelectorAll('h1,h2,h3,[role=heading],button,[role=button],a[href],[role=link]')) {
   if (n.closest('[hidden], [inert], [contenteditable], input, textarea, select')) continue;
   const rect=n.getBoundingClientRect();
   if(rect.width<=1 || rect.height<=1 || getComputedStyle(n).visibility !== 'visible') continue;
   if (n.checkVisibility && !n.checkVisibility({opacityProperty:true,visibilityProperty:true})) {
     if(n.matches('button,[role=button]') && n.checkVisibility({visibilityProperty:true})) transparentButtons++;
     continue;
   }
   const region=n.closest('nav,header,footer,main,aside,[role=navigation],[role=main],[role=banner],[role=contentinfo],[role=complementary]');
   const kind=region?.getAttribute("role") || region?.localName;
   const group=({nav:'navigation',banner:'header',contentinfo:'footer',complementary:'aside'})[kind] || kind;
   regions[Object.hasOwn(regions,group)?group:'other']++;
   total++;
   if(total<=__OFFSET__ || cut) continue;
   if(items.length===500){cut=true; continue;}
   const explicit=n.getAttribute('role');
   const role=['link','heading','button','tab'].includes(explicit)?explicit:n.matches('button')?'button':n.matches('a')?'link':'heading';
   const label=(n.innerText||'').replace(/\s+/g,' ').trim().slice(0,121);
   const ref=(n.getAttribute('aria-labelledby')||'').trim().split(/\s+/);
   const nodes=ref.length<=8 && ref[0]?ref.map(id=>document.getElementById(id)):[];
   const referenced=nodes.length && nodes.every(el=>el && el!==n && !el.closest('input,textarea,select,[contenteditable],[hidden],[inert]') && el.getClientRects().length && getComputedStyle(el).visibility==='visible')?nodes.map(el=>el.innerText).join(' '):'';
   let alias=referenced || n.getAttribute('aria-label') || n.querySelector('img[alt]')?.alt || n.getAttribute('title') || '';
   const graphics=n.querySelectorAll('svg,img,[role=img]');
   if(!referenced && !n.getAttribute('aria-label') && graphics.length===1 && role!=='heading'){
     const icon=graphics[0];
     const name=icon.getAttribute('aria-label') || icon.querySelector(':scope > title')?.textContent || icon.getAttribute('alt');
     if(name && !icon.closest('[aria-hidden="true" i],[hidden],[inert]') && icon.getClientRects().length &&
        getComputedStyle(icon).visibility==='visible' && !icon.matches('[role=none],[role=presentation]')){
       const range=document.createRange();
       range.selectNodeContents(n);
       range.setEndBefore(icon);
       const before=range.toString().trim();
       range.selectNodeContents(n);
       range.setStartAfter(icon);
       const after=range.toString().trim();
       if(!label || !before || !after) alias=before && label ? label+' '+name : name+' '+label;
     }
   }
   const anchor=role==='heading' && n.lastElementChild;
   if(!alias && label && anchor && anchor.matches('a[href][aria-label]') &&
      !(anchor.innerText||'').trim() && !anchor.nextSibling?.textContent.trim()){
     alias=label+' '+anchor.getAttribute('aria-label');
   }
   const controls=role==='heading'?n.querySelectorAll('button,[role=button],a[href],[role=link]'):[];
   const shown=Array.from(controls).filter(el=>el.getClientRects().length && getComputedStyle(el).visibility==='visible' && el.innerText?.trim());
   const child=shown.length===1 && shown[0];
   const nested=child && child.innerText?.replace(/\s+/g,' ').trim()===label;
   if(nested && !alias && controls.length===2 && controls[0]===child){
     const extra=controls[1];
     const name=extra.getAttribute('aria-label') || extra.getAttribute('title');
     if(name && !extra.innerText.trim() && extra.getClientRects().length &&
        getComputedStyle(extra).visibility==='visible' && !extra.closest('[hidden],[inert],[aria-hidden="true" i]')){
       alias=label+' '+name;
     }
   }
   if(role!=='heading'){
     controlState[items.length]=[n.tabIndex>=0 && !n.matches(':disabled'),n.matches(':disabled,[aria-disabled="true" i]'),!!n.querySelector('svg,img,i,[role=img]')];
   }
   const landmark=({navigation:'navigation',main:'main',header:'banner',footer:'contentinfo',aside:'complementary'})[group] || '';
   alias=alias.replace(/\s+/g,' ').trim();
   const row=[role,label,alias.slice(0,121),nested?(child.matches('button,[role=button]')?'button':'link'):'',landmark,!!(referenced||n.getAttribute('aria-label')),!!n.closest('[aria-hidden="true" i]')];
   // Compare destinations locally. Neither URLs nor destination fingerprints leave the page.
   if(n.matches('a[href]') && role==='link' && (alias||label) && alias.length<=120 && label.length<=120){
     const key=JSON.stringify([n.href,label,alias]);
     if(row[6]) suppressed.push([items.length,key,n.tabIndex>=0]);
     else exposedLinks.add(key);
   }
   bytes+=encoder.encode(JSON.stringify(row)).length+1;
   if(bytes>72000){cut=true; continue;}
   if(role==='heading'){
     const level=n.getAttribute('aria-level') ?? (n.matches('h1,h2,h3')?n.localName[1]:'');
     if(/^[1-6]$/.test(level)) headingLevels[items.length]=Number(level);
   }
   elementBoxes[items.length]=[rect.x,rect.y,rect.width,rect.height].map(Math.round);
   items.push(row);
 }
 const hiddenLinks=suppressed.filter(([i])=>i<items.length).map(([i,key,tab])=>[i,exposedLinks.has(key),tab]);
 return {url:location.href,total,items,elementBoxes,headingLevels,controlState,regions,cut,transparentButtons,hiddenLinks,lang:document.documentElement.lang,viewport:[innerWidth,innerHeight]}
}"""


def clean(label):
    if not isinstance(label, str):
        raise ValueError("Invalid browser label")
    label = " ".join(label.split())
    if re.search(
        r"(?i)@|https?://|(?:secret|password|token|session|api.key)\s*[:=]|\d{7,}|[\w-]{40,}",
        label,
    ):
        return ""
    return label if len(label) <= 120 else ""


def yaml_record(line):
    """Unquote a single YAML list key without interpreting tags or page content."""
    value = line.strip()
    if value.startswith("- '"):
        match = re.fullmatch(r"- '((?:[^']|'')*)'(:.*)?", value)
        if match:
            value = "- " + match[1].replace("''", "'") + (match[2] or "")
    return value


def inline_text(value):
    value = value.strip()
    if value.startswith('"'):
        try:
            value = json.loads(value)
        except ValueError:
            return ""
    elif value.startswith("'") and value.endswith("'"):
        value = value[1:-1].replace("''", "'")
    return value


def role_text(lines, index):
    """Only inline text or immediate text-format children, never sibling nodes."""
    row = yaml_record(lines[index])
    key, sep, tail = row.partition(":")
    if not sep:
        return ""
    if tail.strip():
        return inline_text(tail)
    depth = len(lines[index]) - len(lines[index].lstrip())
    parts = []
    for j in range(index + 1, min(index + 40, len(lines))):
        line = lines[j]
        indent = len(line) - len(line.lstrip())
        if indent <= depth:
            break
        if indent != depth + 2:
            continue
        child = yaml_record(line)
        if child.startswith("- /url:"):
            continue
        record = re.fullmatch(
            r"- (?:text|strong|code|emphasis|span|paragraph)(?: \[[^\]]+\])*: (.+)",
            child,
        )
        if record:
            parts.append(inline_text(record[1]))
        elif key.startswith("- heading") and child.startswith('- link "#"'):
            parts.append("#")
        elif not (key.startswith("- heading") and child.startswith('- link "')):
            return ""
    return " ".join(parts)


def snapshot_lines(text, url):
    """Only use the YAML body for the requested page, never tool logs."""
    if not isinstance(text, str) or len(text) > 500_000:
        return []
    match = re.search(r"(?m)^```yaml\n(.*?)^```", text, re.S)
    if not match or "- Page URL: " + url not in text[: match.start()].splitlines():
        return []
    return match[1].splitlines()


def control_records(lines):
    """Yield plain role records keyed by unique Playwright element refs."""
    counts = Counter()
    records = {}
    pattern = re.compile(
        r'- (button|link|heading)(?: ("(?:[^"\\]|\\.)*"))?((?: \[[^\]]+\])+):?'
    )
    for index, raw in enumerate(lines):
        line = yaml_record(raw)
        match = pattern.fullmatch(line)
        if not match:
            continue
        refs = re.findall(r"\[ref=(e[0-9]+)\]", match[3])
        if len(refs) != 1:
            continue
        ref = refs[0]
        counts[ref] += 1
        indent = len(raw) - len(raw.lstrip())
        records[ref] = (index, indent, match[1], match[2])
    return {k: v for k, v in records.items() if counts[k] == 1}


async def verify_graphic_controls(call, url, tree, *, neo_depths=None, dom=None):
    """The AI snapshot can omit a name repeated by a child. Ask the same
    provider for the control's own name at the child depth boundary."""

    lines = snapshot_lines(tree, url) if neo_depths is None else tree.splitlines()
    groups = {}
    wanted = set()
    if dom and dom.get("stable") is True:
        wanted = {
            tuple(box)
            for i, row in enumerate(dom["items"])
            if (row[1] or row[2])
            and (box := dom.get("elementBoxes", {}).get(str(i)))
            and isinstance(box, list)
            and all(type(x) is int for x in box)
        }
    for ref, (index, indent, role, name) in control_records(lines).items():
        if name is not None or indent % 2 or indent > 60:
            continue
        box = dom.get("_refBoxes", {}).get(ref) if dom else None
        leaf = not lines[index].rstrip().endswith(":") or index + 1 >= len(lines)
        requested = indent and isinstance(box, list) and tuple(box) in wanted
        if leaf:
            if requested:
                groups.setdefault(indent // 2, []).append(
                    (ref, index, role, None, indent)
                )
            continue
        child_index = index + 1
        child = lines[child_index]
        if role == "link" and yaml_record(child).startswith("- /url:"):
            if (
                child_index + 1 >= len(lines)
                or len(lines[child_index + 1]) - len(lines[child_index + 1].lstrip())
                <= indent
            ):
                if requested:
                    groups.setdefault(indent // 2, []).append(
                        (ref, index, role, None, indent)
                    )
                continue
            child = lines[child_index + 1]
        if len(child) - len(child.lstrip()) != indent + 2:
            continue
        graphic = re.match(r'- img ("(?:[^"\\]|\\.)*")(?=\s|:|$)', yaml_record(child))
        nested_heading = role == "heading" and yaml_record(child).startswith(
            ('- link "', '- button "')
        )
        if (
            not nested_heading
            and not graphic
            and not yaml_record(child).startswith(
                ("- paragraph ", "- generic ", "- strong ", "- code ", "- text:")
            )
        ):
            continue
        icon = clean(inline_text(graphic[1])) if graphic else None
        if icon or icon is None:
            groups.setdefault(indent // 2 + 1, []).append(
                (ref, index, role, icon, indent)
            )
            if (nested_heading or requested) and indent:
                groups.setdefault(indent // 2, []).append(
                    (ref, index, role, icon, indent)
                )
    confirmed = {}
    # Bound the cost independently of the size and shape of the page.
    limit = 8 if wanted else 4
    conflicts = set()
    for depth in sorted(groups, key=lambda d: -len(groups[d]))[:limit]:
        if all(index in confirmed for _, index, *_ in groups[depth]):
            continue
        if neo_depths is not None:
            records = control_records(neo_depths.get(str(depth), []))
        else:
            try:
                response = await asyncio.wait_for(
                    call("browser_snapshot", depth=depth), 5
                )
            except (ValueError, asyncio.TimeoutError, *_mcp_errors()):
                continue
            records = control_records(snapshot_lines(response, url))
        for ref, index, role, icon, original_indent in groups[depth]:
            record = records.get(ref)
            if not record:
                continue
            _, indent, kind, name = record
            if (
                name
                and kind == role
                and indent == original_indent
                and (own_name := clean(inline_text(name)))
                and (icon is None or own_name == icon)
            ):
                if index in confirmed and confirmed[index] != own_name:
                    conflicts.add(index)
                confirmed[index] = own_name
    return {i: name for i, name in confirmed.items() if i not in conflicts}


def parse_ax(text, provider, *, stats=None, confirmed=None):
    # Parse exact role/name records only. Never search the page text for labels.
    if not isinstance(text, str) or not text.strip() or len(text) > 500_000:
        raise ValueError("No usable accessibility snapshot")
    limited = bool(
        re.search(
            r"(?im)^(?:# cut:|.*?output omitted|(?:.*?\boutput )?truncated\b|.*?\[truncated\])",
            text,
        )
    )
    if provider == "playwright":
        match = re.search(r"(?m)^```yaml\n(.*?)^```", text, re.S)
        if not match:
            raise ValueError("Missing Playwright snapshot")
        text = match[1]
    prefix = r"uid=\d+_\d+\s+" if provider == "devtools" else r"-\s+"
    pattern = re.compile(prefix + r'(heading|link|button|tab)\s+("(?:[^"\\]|\\.)*")')
    bare = re.compile(prefix + r"(heading|link|button|tab)(?=\s*\[|:|$)")
    # DevTools omits the quoted name for an unnamed anchor with a URL.
    unnamed_link = re.compile(prefix + r'link\s+url="(?:[^"\\]|\\.)*"')
    publication_link = re.compile(
        "(" + prefix + r")doc-(backlink|biblioref|glossref|noteref)(?=\s|:|$)"
    )
    role_record = re.compile(prefix + r"(heading|link|button|tab)\b")
    landmark_pattern = re.compile(
        prefix + r"(navigation|main|banner|contentinfo|complementary)(?=\s|:|$)"
    )
    landmarks, stack = [], []
    heading_children = {}
    button_refs = {}
    heading_levels = {}
    verified_indices = set()
    graphic_children = Counter()
    graphic_record = re.compile(r'- img\s+("(?:[^"\\]|\\.)*")')

    specialized_links = Counter()
    heading_depth = None
    items = []
    unnamed = filtered = invalid = 0
    derived = Counter()
    lines = text.splitlines()
    for i, raw in enumerate(lines):
        line = raw.strip() if provider == "devtools" else yaml_record(raw)
        if not line:
            continue
        specialized = publication_link.match(line)
        if specialized:
            specialized_links["doc-" + specialized[2]] += 1
            line = specialized[1] + "link" + line[specialized.end() :]
        depth = len(raw) - len(raw.lstrip())
        while stack and stack[-1][0] >= depth:
            stack.pop()
        landmark = landmark_pattern.match(line)
        if landmark:
            stack.append((depth, landmark[1]))
        if heading_depth is not None and depth <= heading_depth:
            heading_depth = None
        if provider == "devtools" and unnamed_link.fullmatch(line):
            line = line.split("url=", 1)[0].rstrip()
        if provider == "devtools" and re.fullmatch(
            r'uid=\d+_\d+ heading level="[1-9]\d*"', line
        ):
            line = line.split(" level=")[0]
        match = pattern.match(line)
        if provider != "devtools" and (match or bare.match(line)):
            suffix = line[match.end() :] if match else line
            level = re.search(r"\[level=([1-6])\]", suffix.partition(":")[0])
            if level and line.startswith("- heading "):
                heading_levels[len(items)] = int(level[1])
        if match:
            try:
                name = clean(json.loads(match[2]))
            except ValueError:
                invalid += 1
                continue
            if not name:
                if match[2] == '""':
                    unnamed += 1
                else:
                    filtered += 1
            if (
                heading_depth is not None
                and depth == heading_depth + 2
                and match[1] in ("link", "button")
                and name
            ):
                heading_children[len(items)] = len(items) - 1
            heading_depth = depth if match[1] == "heading" else None
            landmarks.append(stack[-1][1] if stack else "")
            if name or match[2] == '""':
                refs = (
                    re.findall(r"^uid=(\d+_\d+) ", line)
                    if provider == "devtools"
                    else re.findall(r"\[ref=(e\d+)\]", line[match.end() :])
                )
                if len(refs) == 1:
                    button_refs[len(items)] = refs[0]
                elif not refs and provider in ("playwright", "neo"):
                    button_refs[len(items)] = f"line-{i}"
            items.append([match[1], name])
        else:
            record = bare.match(line.strip())
            if record:
                heading_depth = (
                    depth
                    if provider != "devtools"
                    and record[1] == "heading"
                    and line.endswith(":")
                    else None
                )
                value = role_text(lines, i) if provider != "devtools" else ""
                name = clean(value)
                icon = ""
                if (
                    not name
                    and record[1] in ("button", "link")
                    and line.endswith(":")
                    and i + 1 < len(lines)
                ):
                    child = lines[i + 1]
                    graphic = graphic_record.match(yaml_record(child))
                    if graphic and len(child) - len(child.lstrip()) == depth + 2:
                        try:
                            icon = clean(json.loads(graphic[1]))
                        except ValueError:
                            icon = ""
                if (
                    provider in ("playwright", "neo")
                    and confirmed
                    and confirmed.get(i)
                    and (not icon or confirmed[i] == icon)
                    and not name
                ):
                    name = confirmed[i]
                    verified_indices.add(len(items))

                elif name:
                    derived[record[1], name.casefold()] += 1
                elif value:
                    filtered += 1
                else:
                    unnamed += 1
                    if icon:
                        graphic_children[record[1], icon.casefold()] += 1
                landmarks.append(stack[-1][1] if stack else "")
                if (name or not value) and provider != "devtools":
                    refs = re.findall(r"\[ref=(e\d+)\]", line.partition(":")[0])
                    if len(refs) == 1:
                        button_refs[len(items)] = refs[0]
                    elif not refs:
                        button_refs[len(items)] = f"line-{i}"
                elif provider == "devtools" and not value:
                    button_refs[len(items)] = line.split()[0][4:]
                items.append([record[1], name])
            elif role_record.match(line.strip()):
                invalid += 1
    if stats is not None:
        stats.update(
            unnamed=unnamed,
            filtered=filtered,
            invalid=invalid,
            text_labels=sum(derived.values()),
            derived=derived,
            landmarks=landmarks,
            heading_levels=heading_levels,
            heading_children=heading_children,
            graphic_children=graphic_children,
            verified_indices=verified_indices,
            button_refs=button_refs,
            specialized_links=dict(specialized_links),
        )
    return items, limited


def doubled_label(name, label):
    """Recognize two full copies even with zero-width loading placeholders."""
    if not label:
        return False
    text = name.lstrip("\u200b ")
    return (
        text.startswith(label + " ")
        and text[len(label) + 1 :].lstrip("\u200b ") == label
    )


def separator_spacing(name):
    """Only join identical punctuation within a standalone separator."""
    return re.sub(r"(?<= )([:·•]) \1(?= )", r"\1\1", name)


def element_pairs(dom, refs, keys, records, located=None):
    """Associate browser references by exact, unique viewport rectangles.

    Bounds are temporary evidence within one stable capture, never click targets.
    """
    boxes = dom.get("elementBoxes", dom.get("buttonBoxes"))
    measured = dom.get("_refBoxes")
    if not isinstance(boxes, dict) or not isinstance(measured, dict):
        return {}

    def valid(box):
        return (
            isinstance(box, list)
            and len(box) == 4
            and all(type(n) is int and abs(n) <= 10_000_000 for n in box)
            and min(box[2:]) > 1
        )

    lookup = {}
    for idx, ref in refs.items():
        box = measured.get(ref)
        if valid(box):
            key = tuple(box)
            lookup[key] = None if key in lookup else idx
    counts = Counter(tuple(b) for b in boxes.values() if valid(b))
    freq = Counter(refs.values())
    pairs = {}
    for i, key in enumerate(keys):
        box = boxes.get(str(i))
        if not valid(box) or counts[tuple(box)] != 1:
            continue
        j = lookup.get(tuple(box))
        if j is None or freq[refs[j]] != 1:
            continue
        role, name = records[j]
        if located is not None and role == key[0]:
            located[i] = j
        if not key[1]:
            continue
        if role == key[0] and (
            name.lstrip("\u200b ") == key[1]
            or doubled_label(name, key[1])
            or separator_spacing(name) == separator_spacing(key[1])
            or re.fullmatch(r"[\ue000-\uf8ff] " + re.escape(key[1]), name)
            or re.fullmatch(re.escape(key[1]) + r" [\ue000-\uf8ff]", name)
        ):
            pairs[i] = j
    return pairs


def contextual_pairs(keys, records):
    """Require unique, reciprocal windows of same-role labels, never ordinal pairing."""
    result = {}

    def windows(seq, radius):
        found = {}
        for j in range(radius, len(seq) - radius):
            window = tuple(name for _, name in seq[j - radius : j + radius + 1])
            if not all(window) or window[radius] in (
                window[radius - 1],
                window[radius + 1],
            ):
                continue
            found[window] = None if window in found else seq[j][0]
        return found

    for role in ROLES:
        left = [(i, name) for i, (kind, name) in enumerate(keys) if kind == role]
        right = [(i, name) for i, (kind, name) in enumerate(records) if kind == role]
        for radius in (1, 2, 3):
            dom = windows(left, radius)
            ax = windows(right, radius)
            for window, i in dom.items():
                if i is not None and ax.get(window) is not None:
                    result.setdefault(i, (ax[window], radius))
    return result


def heading_pairs(keys, records):
    """Match repeated labels once per shared, unique preceding heading."""
    left, right = Counter(keys), Counter(records)
    common = {
        k for k in left if k[0] == "heading" and k[1] and left[k] == right[k] == 1
    }

    def index(seq):
        heading = None
        lookup = {}
        for i, key in enumerate(seq):
            if key[0] == "heading":
                if key in common:
                    heading = (key, i)
                elif key[1] and max(left[key], right[key]) == 1:
                    heading = None
            elif heading and key[1] and i - heading[1] <= 32:
                token = (heading[0], key)
                lookup[token] = None if token in lookup else (i, heading[1])
        return lookup

    dom, agent = index(keys), index(records)
    return {
        pair[0]: (agent[token][0], pair[1])
        for token, pair in dom.items()
        if pair and agent.get(token)
    }


def review_rows(rows, dom, ax, complete):
    """Explain uncertainty without changing collection status or awarding matches."""
    hidden_links = dom.get("hiddenLinks", [])
    if not isinstance(hidden_links, list) or len(hidden_links) > len(rows):
        raise ValueError("Invalid hidden link evidence")
    seen = set()
    for item in hidden_links:
        if not isinstance(item, list) or len(item) != 3:
            raise ValueError("Invalid hidden link evidence")
        i, equivalent, tab = item
        if (
            type(i) is not int
            or not 0 <= i < len(rows)
            or i in seen
            or rows[i]["role"] != "link"
            or rows[i]["status"] != "aria_hidden"
            or not isinstance(tab, bool)
            or not isinstance(equivalent, bool)
        ):
            raise ValueError("Invalid hidden link evidence")
        seen.add(i)
        rows[i].update(same_link_visible=equivalent, tab_stop=tab)
    suffixes = Counter()
    for role, name in ax:
        match = re.fullmatch(r"(?:[0-9] *){1,12} (.{12,})", name)
        if match:
            suffixes[role, match[1].casefold()] += 1
    counts = Counter()
    for row in rows:
        status = row["status"]
        if status in ("matched", "context_match", "alternate_name"):
            continue
        reason = {
            "excluded": "filtered_label",
            "nested_control": "heading_name",
            "ambiguous": "repeated_label",
            "aria_hidden": "hidden_control",
            "no_visible_text": "missing_text",
            "different_role": "role_disagreement",
            "not_matched": "unconfirmed_name",
        }[status]
        if row.get("duplicated_name"):
            reason = "duplicated_name"
        elif row.get("alternate_filtered"):
            reason = "filtered_alternate"
        elif row.get("named_graphic_candidates"):
            reason = "named_graphic"
        elif status == "aria_hidden" and row.get("tab_stop"):
            reason = "hidden_tab_stop"
        elif status == "aria_hidden" and row.get("same_link_visible") and complete:
            reason = "hidden_duplicate"
        elif (
            status == "not_matched"
            and row["label"]
            and row["alternate_agent_matches"] is None
            and suffixes[row["role"], row["label"].casefold()] == 1
        ):
            reason = "numeric_prefix"
        elif status == "nested_control" and "agent_child_index" in row:
            reason = "heading_child_observed"
        elif status == "nested_control" and "matched_control_index" in row:
            reason = "control_label_observed"
        row["review_reason"] = reason
        counts[reason] += 1
    return dict(counts)


def review_impact(rows, dom, located, ax):
    """Prioritize follow-up without silently upgrading a partial name match."""
    states = dom.get("controlState", {})
    actions = Counter()
    for index, row in enumerate(rows):
        reason = row.get("review_reason")
        if not reason:
            continue
        state = states.get(str(index)) if isinstance(states, dict) else None
        if (
            isinstance(state, list)
            and len(state) == 3
            and all(type(x) is bool for x in state)
        ):
            row.update(
                tab_candidate=state[0], disabled=state[1], contains_graphic=state[2]
            )
        ref = located.get(index)
        if ref is not None and reason not in (
            "filtered_label",
            "filtered_alternate",
            "hidden_control",
            "hidden_duplicate",
            "hidden_tab_stop",
        ):
            row.update(observed_index=ref, snapshot_name_present=bool(ax[ref][1]))
        if reason in ("filtered_label", "filtered_alternate"):
            action = "respect_filter"
        elif row["role"] == "heading":
            action = "inspect_heading"
        elif reason == "hidden_tab_stop":
            action = "check_keyboard_name"
        elif reason == "duplicated_name":
            action = "check_spoken_name"
        elif row.get("disabled"):
            action = "recheck_enabled_state"
        elif (
            reason == "missing_text"
            and row.get("tab_candidate")
            and row.get("snapshot_name_present") is False
        ):
            action = "check_keyboard_name"
        elif reason == "repeated_label":
            action = "verify_identity"
        elif (
            reason == "missing_text"
            and row.get("snapshot_name_present")
            and re.fullmatch(r"[\ue000-\uf8ff ]+", ax[ref][1])
        ):
            row["icon_font_only"] = True
            action = "check_spoken_name"
        else:
            action = "inspect_control"
        row["review_action"] = action
        actions[action] += 1
    return dict(actions)


def compare_views(page, provider, dom, snapshot, offset=0, *, requested=None):
    url = page["final_url"]
    if not isinstance(dom, dict) or dom.get("url") != url:
        raise ValueError("Different browser URL")
    items = dom.get("items")
    total = dom.get("total")
    if (
        not isinstance(items, list)
        or type(total) is not int
        or not 0 <= total <= 1000000
        or len(items) > 500
        or len(items) > max(total - offset, 0)
        or (
            len(items) < max(total - offset, 0)
            and not (dom.get("cut") is True and items)
        )
    ):
        raise ValueError("Invalid observation")
    zones, explicit, hidden = [], [], []
    nested = []
    visible = []
    excluded = []
    for row in items:
        if (
            not isinstance(row, list)
            or len(row) not in (3, 6, 7)
            or row[0] not in ROLES
        ):
            raise ValueError("Unexpected role")
        child = row[3] if len(row) >= 6 else ""
        if child not in ("", "button", "link") or (child and row[0] != "heading"):
            raise ValueError("Unexpected nested control")
        zone, aria = row[4:6] if len(row) >= 6 else ("", False)
        if zone not in (
            "",
            "navigation",
            "main",
            "banner",
            "contentinfo",
            "complementary",
        ) or not isinstance(aria, bool):
            raise ValueError("Invalid label context")
        marked = row[6] if len(row) == 7 else False
        if not isinstance(marked, bool):
            raise ValueError("Invalid accessibility visibility")
        hidden.append(marked)
        zones.append(zone)
        explicit.append(aria)
        nested.append(child)
        # The probe uses the 121st character as an overflow marker. Trimming
        # a clipped space must never turn a prefix into a complete label.
        label, alias = clean(row[1]), clean(row[2])
        visible.append(
            [
                row[0],
                label if len(row[1]) <= 120 else "",
                alias if len(row[2]) <= 120 else "",
            ]
        )
        excluded.append(bool(row[1] and not visible[-1][1]))
    stats = {}
    ax, limited = parse_ax(
        snapshot,
        provider,
        stats=stats,
        confirmed=dom.get("_verified_graphics")
        if provider in ("playwright", "neo")
        else None,
    )
    agent_levels = stats.pop("heading_levels")
    button_refs = stats.pop("button_refs")
    verified_indices = stats.pop("verified_indices")
    verified_names = Counter((ax[i][0], ax[i][1].casefold()) for i in verified_indices)
    if provider in ("playwright", "neo"):
        stats["depth_confirmed_names"] = len(verified_indices)
    derived = stats.pop("derived")
    landmarks = stats.pop("landmarks")
    children = stats.pop("heading_children")
    graphics = stats.pop("graphic_children")
    h = page["observations"]["html"]
    html = [["heading", clean(v)] for v in h.get("bridge_headings", h["heading"])]
    html.extend(["link", clean(x["label"])] for x in h["links"])
    html.extend(
        ["button", clean(x["label"])]
        for x in h["controls"]
        if x["tag"] == "button" or x["type"] == "button"
    )

    def counts(rows):
        return Counter((role, name.casefold()) for role, name, *_ in rows if name)

    eligible = [row for i, row in enumerate(visible) if not hidden[i]]
    source, agent, seen = counts(html), counts(ax), counts(eligible)
    aliases = counts((role, alias) for role, _, alias in eligible)
    keys = []
    for idx, (role, label, alias) in enumerate(visible):
        primary = role, label.casefold()
        alt = role, alias.casefold()
        prefer_alias = (
            alias
            and alt != primary
            and (explicit[idx] or (agent[alt] and not agent[primary]))
        )
        keys.append((role, "") if hidden[idx] else alt if prefer_alias else primary)
    candidates = Counter(keys)
    records = [(role, name.casefold()) for role, name in ax]
    level_pairs = {}
    located = {}
    bound_elements = {}
    sections = {}
    pairs = {}
    regions_by_key = {}
    zoned = Counter(zip(keys, zones))
    nested_dom = {
        i + 1
        for i, child in enumerate(nested[:-1])
        if child
        and not hidden[i]
        and not hidden[i + 1]
        and visible[i][1]
        and visible[i + 1][:2] == [child, visible[i][1]]
    }
    nested_keys = Counter(keys[i] for i in nested_dom)
    unique_children = {}
    if (
        not offset
        and total == len(items)
        and not limited
        and not stats["invalid"]
        and dom.get("stable") is True
        and (not requested or dom.get("viewport") == list(requested))
        and (
            not h["lang"]
            or not dom.get("lang")
            or h["lang"].lower() == str(dom["lang"]).lower()
        )
    ):
        bound_elements = element_pairs(dom, button_refs, keys, records, located)
        levels = dom.get("headingLevels", {})
        if isinstance(levels, dict):
            groups = {}
            incomplete = set()
            for seq, sequence in enumerate((keys, records)):
                for i, key in enumerate(sequence):
                    if key[0] != "heading" or not key[1]:
                        continue
                    level = levels.get(str(i)) if seq == 0 else agent_levels.get(i)
                    if type(level) is int and 1 <= level <= 6:
                        groups.setdefault((key, level), ([], []))[seq].append(i)
                    else:
                        incomplete.add(key)
            for (key, _), (visible_indices, agent_indices) in groups.items():
                if (
                    key not in incomplete
                    and len(visible_indices) == len(agent_indices) == 1
                ):
                    level_pairs[visible_indices[0]] = agent_indices[0]
        pairs = contextual_pairs(keys, records)
        sections = heading_pairs(keys, records)
        for child_index in children:
            child_key = records[child_index]
            if nested_keys[child_key] == 1:
                unique_children[child_key] = (
                    None if child_key in unique_children else child_index
                )
        for index, (record, zone) in enumerate(zip(records, landmarks)):
            ident = record, zone
            if zone and zoned[ident] == 1:
                regions_by_key[ident] = None if ident in regions_by_key else index
    rows = []
    for idx, (role, label, alias) in enumerate(visible):
        key = role, label.casefold()
        alt_key = role, alias.casefold()
        alternate = not hidden[idx] and keys[idx] != key
        others = (
            [r for r in ROLES if r != role and agent[r, label.casefold()]]
            if label and not agent[key]
            else []
        )
        status = (
            "aria_hidden"
            if hidden[idx]
            else "excluded"
            if excluded[idx]
            else "not_matched"
            if alternate and not agent[alt_key]
            else "alternate_name"
            if alternate
            and agent[alt_key] == 1
            and aliases[alt_key] == 1
            and not seen[alt_key]
            else "ambiguous"
            if alternate
            else "no_visible_text"
            if not label
            else "different_role"
            if others
            else "not_matched"
            if not agent[key]
            else "ambiguous"
            if agent[key] != 1 or seen[key] != 1 or candidates[key] != 1
            else "matched"
        )
        detail = {}
        if (
            status in ("different_role", "not_matched", "no_visible_text")
            and items[idx][2]
            and not alias
        ):
            detail["alternate_filtered"] = True
        if (
            status == "no_visible_text"
            and alias
            and graphics[alt_key]
            and graphics[alt_key] == aliases[alt_key]
        ):
            detail["named_graphic_candidates"] = graphics[alt_key]
        unequal = candidates[keys[idx]] != agent[keys[idx]]
        if status == "ambiguous" and (
            idx in bound_elements or (not unequal and candidates[keys[idx]] > 1)
        ):
            level_index = level_pairs.get(idx)
            ref_index = bound_elements.get(idx)
            section_index, heading_index = sections.get(idx, (None, None))
            if (
                section_index is not None
                and zones[idx]
                and landmarks[section_index] not in ("", zones[idx])
            ):
                section_index = None
            region_index = regions_by_key.get((keys[idx], zones[idx]))
            neighbor_index, radius = pairs.get(idx, (None, None))
            child_index = unique_children.get(keys[idx]) if idx in nested_dom else None
            if (
                len(
                    {
                        i
                        for i in (
                            ref_index,
                            level_index,
                            neighbor_index,
                            region_index,
                            child_index,
                            section_index,
                        )
                        if i is not None
                    }
                )
                > 1
            ):
                detail = dict(context_conflict=True)
            elif ref_index is not None:
                status = "context_match"
                detail = dict(agent_index=ref_index, reference_box_match=True)
                if unequal:
                    detail["group_size_differs"] = True
            elif level_index is not None:
                status = "context_match"
                detail = dict(
                    agent_index=level_index, heading_level=agent_levels[level_index]
                )
            elif child_index is not None:
                status = "context_match"
                detail = dict(agent_index=child_index, parent_role="heading")
            elif region_index is not None:
                status = "context_match"
                detail = dict(agent_index=region_index, landmark=zones[idx])
            elif section_index is not None:
                status = "context_match"
                detail = dict(
                    agent_index=section_index, preceding_heading=heading_index
                )
            elif (
                region_index is None
                and neighbor_index is not None
                and (not zones[idx] or landmarks[neighbor_index] in ("", zones[idx]))
            ):
                status = "context_match"
                detail = dict(agent_index=neighbor_index, context_radius=radius)
        # A font icon can contribute a private-use glyph to the browser name.
        # Require both the actual bounds and the entire remaining label.
        ref_index = bound_elements.get(idx)
        if ref_index is not None and records[ref_index] != keys[idx]:
            agent_name = records[ref_index][1]
            if (
                (
                    status in ("not_matched", "different_role")
                    or detail.get("reference_box_match")
                )
                and not explicit[idx]
                and not candidates[records[ref_index]]
                and label
                and not alternate
            ):
                if doubled_label(agent_name, key[1]):
                    # Locating the node does not resolve a name discrepancy.
                    status = "not_matched"
                    detail = dict(
                        duplicated_name=True,
                        observed_name=ax[ref_index][1],
                        observed_index=ref_index,
                    )
                else:
                    status = "context_match"
                    detail = dict(agent_index=ref_index, reference_box_match=True)
                    if separator_spacing(agent_name) == separator_spacing(key[1]):
                        detail["separator_spacing"] = True
                        detail["observed_name"] = ax[ref_index][1]
                    elif agent_name.startswith("\u200b"):
                        detail["zero_width_prefix"] = True
                    else:
                        detail["icon_affix"] = (
                            "prefix" if agent_name.endswith(key[1]) else "suffix"
                        )
            elif detail.get("reference_box_match"):
                status = "ambiguous"
                detail = {}
        if status == "different_role" and nested[idx] in others:
            status = "nested_control"
            detail = dict(nested_role=nested[idx])
        rows.append(
            dict(
                **detail,
                role=role,
                index=offset + idx,
                text_matches=derived[alt_key if alternate else key],
                other_agent_roles=others,
                alternate_name=alias if alternate and agent[alt_key] else None,
                alternate_html_matches=source[alt_key] if alternate else None,
                alternate_agent_matches=agent[alt_key] if alternate else None,
                label=label or None,
                html_matches=source[key] if label else None,
                agent_matches=agent[key] if label else None,
                status=status,
            )
        )

    # Never infer the accessible name of an unnamed parent from a child.
    for i in nested_dom:
        if (
            rows[i - 1]["status"] == "nested_control"
            and unique_children.get(keys[i]) is not None
        ):
            rows[i - 1]["agent_child_index"] = unique_children[keys[i]]
    # Distinct strategies must never assign the same agent node twice.
    assignments = Counter(
        row.get("agent_index") for row in rows if row["status"] == "context_match"
    )
    for row in rows:
        if row["status"] == "context_match" and assignments[row["agent_index"]] != 1:
            row["status"] = "ambiguous"
            for field in (
                "agent_index",
                "landmark",
                "context_radius",
                "parent_role",
                "preceding_heading",
                "reference_box_match",
                "group_size_differs",
                "icon_affix",
                "zero_width_prefix",
                "separator_spacing",
                "observed_name",
                "heading_level",
            ):
                row.pop(field, None)

    # Number examples only after matching. The ordinal is not identity evidence.
    heading = None
    groups = {}
    for i, (row, key) in enumerate(zip(rows, keys)):
        if row["role"] == "heading" and not hidden[i]:
            heading = i if row["label"] else None
        if row["role"] == "button" and key[1] and candidates[key] > 1:
            groups.setdefault((heading, key), []).append(row)
    for (heading, _), group in groups.items():
        for position, row in enumerate(group, 1):
            if row.get("reference_box_match"):
                row["button_location"] = dict(
                    preceding_heading=rows[heading]["label"]
                    if heading is not None
                    else None,
                    heading_index=rows[heading]["index"]
                    if heading is not None
                    else None,
                    occurrence=position,
                    total=len(group),
                )
    for row, key in zip(rows, keys):
        if (
            row["status"] == "context_match" and row["agent_index"] in verified_indices
        ) or (
            row["status"] in ("matched", "alternate_name")
            and verified_names[key] == 1
            and agent[key] == 1
        ):
            row["name_source"] = provider + "_depth_snapshot"
    for i in nested_dom:
        if rows[i - 1]["status"] == "nested_control" and rows[i]["status"] in (
            "matched",
            "alternate_name",
            "context_match",
        ):
            rows[i - 1]["matched_control_index"] = rows[i]["index"]

    def language(value):
        return (
            value
            if isinstance(value, str)
            and re.fullmatch(r"[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{1,8})*", value)
            else None
        )

    source_lang = language(h["lang"])
    browser_lang = language(dom.get("lang"))
    language_changed = bool(
        source_lang and browser_lang and source_lang.lower() != browser_lang.lower()
    )
    viewport = dom.get("viewport")
    if (
        not isinstance(viewport, list)
        or len(viewport) != 2
        or not all(type(v) is int and 0 <= v <= 100000 for v in viewport)
    ):
        viewport = None
    regions = dom.get("regions")
    if not (
        isinstance(regions, dict)
        and set(regions) == {"navigation", "main", "header", "footer", "aside", "other"}
        and all(type(n) is int and n >= 0 for n in regions.values())
        and sum(regions.values()) == total
    ):
        regions = None
    expected = list(requested) if requested is not None else None
    mismatch = expected is not None and viewport != expected
    end = offset + len(visible)
    reasons = [
        reason
        for reason, applies in (
            ("viewport_mismatch", mismatch),
            ("snapshot_truncated", limited),
            ("unstable_elements", dom.get("stable") is False),
            ("snapshot_parse_error", stats["invalid"]),
            ("language_changed", language_changed),
            ("offset", offset > 0),
            ("dom_limit", end < total),
            ("no_agent_roles", not ax),
            ("no_visible_elements", not visible),
            (
                "html_limit",
                h["link_total"] > len(h["links"])
                or h["control_total"] > len(h["controls"]),
            ),
        )
        if applies
    ]
    review = review_rows(rows, dom, ax, not reasons and dom.get("stable") is True)
    impact = review_impact(rows, dom, located, ax)
    unresolved = sum(
        x["status"] not in ("matched", "alternate_name", "context_match") for x in rows
    )
    advice = []
    if impact.get("check_keyboard_name"):
        advice.append(
            "Inspect keyboard stops with no visible label and no name in the corresponding snapshot row first. Confirm with a screen reader before changing labels."
        )
    if any(row.get("icon_font_only") for row in rows):
        advice.append(
            "Some icon controls have only a private-use glyph in the snapshot. Verify the spoken label and add a descriptive name if the action is unclear."
        )
    if impact.get("verify_identity"):
        advice.append(
            "Do not select these controls by name alone. Check the intended destination and state first."
        )
    if review.get("filtered_alternate"):
        advice.append(
            "An alternate label was filtered for privacy or length. Do not infer an incorrect role from the remaining text."
        )
    transparent = dom.get("transparentButtons")
    if type(transparent) is not int or not 0 <= transparent <= 1000000:
        transparent = None
    if transparent:
        advice.append(
            "Zero-opacity buttons are outside the displayed sample. Check focus and hover states. Snapshot-only names do not establish which DOM nodes they belong to."
        )
    extra = Counter(
        name
        for role, name in ax
        if role == "button"
        and name
        and not seen[role, name.casefold()]
        and not aliases[role, name.casefold()]
        and not derived[role, name.casefold()]
    )
    if any(row.get("icon_affix") for row in rows):
        advice.append(
            "A private-use glyph appears beside the displayed label in the browser name. The element was located by its bounds. Check how the icon sounds with assistive technology."
        )
    if verified_indices:
        advice.append(
            "The browser confirmed names in a second snapshot at a shallower depth. No name was inferred from an image alone."
        )
    if review.get("named_graphic"):
        advice.append(
            "An unnamed control may have a named image child. Verify the control name separately."
        )
    if review.get("hidden_tab_stop"):
        advice.append(
            "Verify keyboard focus on hidden links with nonnegative tab index first."
        )
    if review.get("hidden_duplicate"):
        advice.append(
            "Some hidden links repeat a displayed label and destination outside aria-hidden. Verify keyboard access separately."
        )
    if review.get("numeric_prefix"):
        advice.append(
            "A snapshot label adds a numeric prefix. Recheck dynamic counters before changing the label."
        )
    if any(hidden):
        advice.append(
            "Some displayed elements declare aria-hidden directly or through an ancestor. Check keyboard focus and verify that an equivalent accessible control exists."
        )
    if mismatch:
        advice.append(
            "The measured viewport does not match the request. Do not compare counts across layouts. Check browser zoom and viewport support."
        )
    if "dom_limit" in reasons:
        advice.append(
            "Request browser.next_offset to inspect remaining elements. Check for changes after reload."
        )
    if "language_changed" in reasons:
        advice.append("Compare the same language and region before changing labels.")
    if "unstable_elements" in reasons:
        advice.append(
            "The browser sample kept changing. Recheck after loading settles."
        )
    if "snapshot_truncated" in reasons or "snapshot_parse_error" in reasons:
        advice.append(
            "Inspect the provider snapshot before treating a missing record as evidence."
        )
    if review.get("duplicated_name"):
        advice.append(
            "A browser name repeats the displayed label twice on the same element. Verify the spoken name before editing the control or its loading indicator."
        )
    if review.get("repeated_label"):
        advice.append(
            "A repeated label does not identify a specific action. Verify its section and destination before targeting it. Do not treat repetition alone as a site defect."
        )
    if any(x["status"] == "context_match" for x in rows):
        advice.append(
            "Repeated names were paired by a unique reference rectangle, heading level, heading parent, preceding heading, landmark or surrounding labels within the same role. This does not verify link targets."
        )
    if any(x["status"] == "nested_control" for x in rows):
        advice.append(
            "The visible heading contains a control with the same text. Check the heading separately from its control."
        )
    if any(x["status"] == "different_role" for x in rows):
        advice.append(
            "An identical name occurs under another role. Check nested controls before changing markup."
        )
    advice.append(
        "Check accessible names and repeated labels in context. No click or crawler access was tested."
    )
    return dict(
        provider=provider,
        url=url,
        observed_at=now(),
        status="partial" if reasons else "observed",
        partial_reasons=reasons,
        comparison=dict(
            status="limited"
            if reasons or unresolved or stats["filtered"]
            else "matched",
            unresolved=unresolved,
            unresolved_controls=sum(
                x["role"] != "heading" and "review_reason" in x for x in rows
            ),
            unresolved_headings=sum(
                x["role"] == "heading" and "review_reason" in x for x in rows
            ),
            ambiguous=sum(x["status"] == "ambiguous" for x in rows),
            unresolved_by_role=dict(
                Counter(x["role"] for x in rows if "review_reason" in x)
            ),
            group_size_differences=sum(bool(x.get("group_size_differs")) for x in rows),
            reference_box_matches=sum(bool(r.get("reference_box_match")) for r in rows),
            review_reasons=review,
            review_actions=impact,
            aria_hidden=sum(hidden),
            excluded=sum(excluded),
        ),
        language_changed=language_changed,
        html=dict(
            lang=source_lang,
            snapshot=page["responses"][-1]["snapshot"],
            links=h["link_total"],
            controls=h["control_total"],
            heading_scope="H1-H3 and explicit heading roles"
            if "bridge_headings" in h
            else "H1",
            sampled_links=len(h["links"]),
            sampled_controls=len(h["controls"]),
        ),
        browser=dict(
            viewport=viewport,
            requested_viewport=expected,
            viewport_matched=not mismatch if expected is not None else None,
            regions=regions,
            sampled_roles=dict(Counter(x[0] for x in visible)),
            zero_opacity_buttons=transparent,
            stable=dom.get("stable") if type(dom.get("stable")) is bool else None,
            lang=browser_lang,
            total=total,
            offset=offset,
            sampled=len(visible),
            next_offset=end if end < total else None,
        ),
        agent=dict(
            parsed=len(ax),
            named=sum(bool(v) for _, v in ax) - stats["text_labels"],
            roles=dict(Counter(k for k, _ in ax)),
            truncated=limited,
            examples=ax[:8],
            snapshot_only_buttons=[
                dict(name=name, count=n) for name, n in extra.most_common(10)
            ]
            if not offset and end == total
            else [],
            **stats,
        ),
        counts=dict(Counter(x["status"] for x in rows)),
        evidence=rows,
        advice=" ".join(advice),
        write_allowed=False,
    )


@asynccontextmanager
async def transport(provider, setting, viewport=DEFAULT_VIEWPORT):
    from mcp import StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.client.streamable_http import streamable_http_client

    if provider == "neo":
        async with (
            httpx.AsyncClient(
                trust_env=False, follow_redirects=False, timeout=65
            ) as http,
            streamable_http_client(
                f"http://127.0.0.1:{setting}/mcp", http_client=http
            ) as streams,
        ):
            yield streams
        return
    size = f"{viewport[0]}x{viewport[1]}"
    flags = ["--headless", "--isolated"]
    if provider == "playwright":
        flags += [
            "--browser",
            "chrome",
            "--snapshot-mode",
            "none",
            "--viewport-size",
            size,
        ]
    else:
        flags += [
            "--no-usage-statistics",
            "--no-category-performance",
            "--viewport",
            size,
        ]
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMROOT",
            "LOCALAPPDATA",
            "PROGRAMFILES",
            "PROGRAMFILES(X86)",
            "APPDATA",
            "WINDIR",
        }
    }
    async with stdio_client(
        StdioServerParameters(
            command="node", args=[str(Path(setting).resolve()), *flags], env=env
        )
    ) as streams:
        yield streams


# Provider references stay inside this capture. Never accept selectors from the caller.
ELEMENT_RECT = """el=>{
 if(!el || !el.isConnected || el.ownerDocument!==document || !el.matches('button,[role=button],a[href],[role=link],h1,h2,h3,[role=heading],[role=tab]')) return null;
 const r=el.getBoundingClientRect();return [r.x,r.y,r.width,r.height].map(Math.round)
}"""


async def devtools_bounds(call, tab, url, tree, dom):

    controls = re.findall(
        r'(?m)^[ \t]*uid=([0-9]+_[0-9]+) (?:button|heading|link|tab) ("(?:[^"\\\n]|\\.)*")',
        tree,
    )
    freq = Counter(
        clean(label).casefold()
        for row in dom.get("items", [])
        for label in row[1:3]
        if label
    )
    names = []
    for ref, literal in controls:
        try:
            name = clean(json.loads(literal)).casefold()
        except ValueError:
            continue
        if name:
            names.append((ref, name))
    separators = {
        separator_spacing(name) for name in freq if name != separator_spacing(name)
    }
    doubled = {f"{name} {name}" for name in freq if name}
    seen = Counter(name for _, name in names)
    refs = [
        ref
        for ref, name in names
        if freq[name] > 1
        or seen[name] > 1
        or re.search(r"[\u200b\ue000-\uf8ff]", name)
        or name in doubled
        or name in separators
        or separator_spacing(name) != name
    ][:500]
    unnamed = re.findall(
        r'(?m)^[ \t]*uid=(\d+_\d+) (?:button|link|tab)(?: ""| url="[^"\n]*")?[ \t]*$',
        tree,
    )
    refs = list(dict.fromkeys(unnamed + refs))[:500]
    if not refs:
        return {}
    script = (
        "(...els)=>location.href==="
        + json.dumps(url)
        + "?els.map("
        + ELEMENT_RECT
        + "):[]"
    )
    try:
        raw = await asyncio.wait_for(
            call("evaluate_script", pageId=tab, args=refs, function=script), 6
        )
        values = json.JSONDecoder().raw_decode(raw.split("```json\n", 1)[1].lstrip())[0]
        if isinstance(values, list) and len(values) == len(refs):
            return dict(zip(refs, values))
    except (ValueError, IndexError, asyncio.TimeoutError, *_mcp_errors()):
        pass
    return {}


def playwright_bounds(tree, url=None):
    """Read only structural box annotations on a role's own line."""
    boxes = {}
    for i, raw in enumerate(
        snapshot_lines(tree, url) if url is not None else tree.splitlines()
    ):
        line = yaml_record(raw)
        m = re.fullmatch(
            r'- (?:button|link|heading|tab)(?: "(?:[^"\\]|\\.)*")?'
            r"((?: \[[^\]]+\])*) \[box=(-?\d+),(-?\d+),(\d+),(\d+)\](?::.*)?",
            line,
        )
        if not m or any(len(n) > 9 for n in m.groups()[1:]):
            continue
        refs = re.findall(r"\[ref=(e\d+)\]", m[1])
        if len(refs) > 1:
            continue
        key = refs[0] if refs else f"line-{i}"
        boxes[key] = list(map(int, m.groups()[1:])) if key not in boxes else None
    return boxes


async def playwright_pair(call, probe, url):
    raw = await call("browser_evaluate", function=probe)
    if not raw.startswith("### Result\n"):
        raise ValueError("Unexpected result")
    dom = json.JSONDecoder().raw_decode(raw[len("### Result\n") :].lstrip())[0]

    try:
        tree = await call("browser_snapshot", boxes=True)
    except (ValueError, *_mcp_errors()):
        tree = await call("browser_snapshot")
    if "- Page URL: " + url not in tree.splitlines():
        raise ValueError("Snapshot URL mismatch")
    if not snapshot_lines(tree, url) or re.search(
        r"(?im)^# cut:|output omitted|output truncated", tree
    ):
        tree = await call("browser_snapshot")
        if not snapshot_lines(tree, url):
            raise ValueError("Snapshot URL mismatch")
    dom["_refBoxes"] = playwright_bounds(tree, url) if dom.get("stable") is True else {}
    dom["_verified_graphics"] = (
        await verify_graphic_controls(call, url, tree, dom=dom)
        if dom.get("stable") is True
        else {}
    )
    return dom, tree


async def collect(client, provider, url, offset=0, viewport=DEFAULT_VIEWPORT):
    width, height = check_viewport(*viewport)
    if type(offset) is not int or not 0 <= offset <= 999999:
        raise ValueError("Invalid offset")

    async def call(name, **args):
        result = await client.call_tool(name, args)
        if (
            result.isError
            or not result.content
            or not hasattr(result.content[0], "text")
        ):
            raise ValueError(name)
        return result.content[0].text

    expected = json.dumps(url, ensure_ascii=True)
    probe = (
        """async () => {
      const measure = """
        + MEASURE
        + """;
      const sample = """
        + PROBE.replace("__OFFSET__", str(offset))
        + """;
      const wait = ms => new Promise(r=>setTimeout(r,ms));
      await wait(1000);
      let previous,dom,repeat=0;
      for (let i=0;i<6;i++) {
        if(location.href!=="""
        + expected
        + """) throw Error("Unexpected URL");
        dom=sample();
        const state=JSON.stringify(dom);
        repeat=previous===state?repeat+1:0;
        if(repeat>=2) return {...dom, stable:true,layout:await measure()};
        previous=state;
        if(i<5) await wait(500);
      }
      return {...dom,stable:false,layout:await measure()};
    }"""
    )
    if provider == "neo":
        code = (
            """const task=await neo.createTask('Crawlumo audit');
        try {const p=await task.newPage();await p.setViewportSize("""
            + json.dumps(dict(width=width, height=height))
            + """);await p.goto("""
            + expected
            + """);
        const dom=await p.evaluate("""
            + probe
            + """);
        let tree=await p.ariaSnapshot({mode:"full",maxTokens:60000,boxes:true,text:true});
        if(tree.includes("# cut:")) tree=await p.ariaSnapshot({maxTokens:30000,text:true});
        const depths={};
        dom._refBoxes={};
        if(dom.stable && !tree.includes("[box=") && typeof p.getByRef==="function"){
          const records=[...tree.matchAll(/^ *- (?:button|heading|link|tab)(?: ("(?:[^"\\\\\\n]|\\\\.)*"))?[^\\n]*?\\[ref=(e[0-9]+)\\]/gm)];
          const counts=new Map();
          // Neo can put one name after the reference and quote its sibling.
          const displayed=new Map();
          for(const [role,label,alias] of dom.items){
            for(const text of new Set([label,alias])){
              if(!text) continue;
              const key=JSON.stringify(text.toLowerCase());
              displayed.set(key,(displayed.get(key)||0)+1);
            }
          }
          for(const [,name] of records) counts.set(name?.toLowerCase(),(counts.get(name?.toLowerCase())||0)+1);
          const refs=records.filter(([,name])=>!name || counts.get(name.toLowerCase())>1 ||
            displayed.get(name.toLowerCase())>1 || /[\\ue000-\\uf8ff]/.test(name)).slice(0,256);
          for(let start=0;start<refs.length;start+=8){
            await Promise.all(refs.slice(start,start+8).map(async ([,,ref])=>{
              try {dom._refBoxes[ref]=await p.getByRef(ref).evaluate("""
            + ELEMENT_RECT
            + """);} catch {}
            }));
          }
        }
        if(dom.stable){
          const requests=new Map();
          for(const hit of tree.matchAll(/^( *)- (heading|button|link) (?:\\[[^\\]\\n]+\\] )*\\[ref=e\\d+\\][^\\n]*$/gm)){
            const depth=hit[1].length/2+1;
            if(Number.isInteger(depth) && depth<=31){
              requests.set(depth,(requests.get(depth)||0)+(hit[2]==="heading"?10:1));
              if(depth>1) requests.set(depth-1,(requests.get(depth-1)||0)+(hit[2]==="heading"?10:2));
            }
          }
          for(const [depth] of [...requests].sort((a,b)=>b[1]-a[1]).slice(0,8)){
            try{
              const view=await p.ariaSnapshot({mode:"full",depth,maxTokens:60000,text:true});
              if(!view.includes("# cut:")) depths[depth]=view.split("\\n").filter(x=>(x.startsWith(" ".repeat(2*depth-2)+"- ")||x.startsWith(" ".repeat(2*depth)+"- ")) && /^ *- '?(heading|button|link) /.test(x));
            } catch {}
          }
        }
        if(await p.evaluate(()=>location.href)!=="""
            + expected
            + """)throw Error('Navigation');
        return {dom,tree,depths};} finally {await task.close()}"""
        )
        data = json.loads(await call("run", code=code))
        if data["dom"].get("stable") is True:
            boxes = playwright_bounds(data["tree"])
            if boxes:
                data["dom"]["_refBoxes"] = boxes
        if data.get("depths") and data["dom"].get("stable") is True:
            data["dom"]["_verified_graphics"] = await verify_graphic_controls(
                call, url, data["tree"], neo_depths=data["depths"], dom=data["dom"]
            )
        return data["dom"], data["tree"]
    if provider == "playwright":
        await call("browser_navigate", url=url)
        for attempt in range(2):
            dom, tree = await playwright_pair(call, probe, url)
            # Late content can shift every control after the DOM stability window.
            # Repeat both reads together, never reuse references across snapshots.
            boxes = dom["_refBoxes"]
            measured = dom.get("elementBoxes", dom.get("buttonBoxes", {}))
            if attempt or not boxes or not measured:
                break
            positions = {
                tuple(box) for box in measured.values() if isinstance(box, list)
            }
            if all(
                isinstance(box, list) and tuple(box) in positions
                for box in boxes.values()
            ):
                break
        return dom, tree
    first = await call("new_page", url="about:blank")
    ids = re.findall(r"(?m)^(\d+): about:blank \[selected\]", first)
    if len(ids) != 1:
        raise ValueError("Expected a fresh page")
    tab = int(ids[0])
    if width < 600:
        # Chrome can clamp a narrow window even in headless mode.
        try:
            await call("emulate", pageId=tab, viewport=f"{width}x{height}x1")
        except ValueError:
            # Older servers still report the actual size via the DOM probe.
            pass
    await call("navigate_page", pageId=tab, type="url", url=url)
    raw = await call("evaluate_script", pageId=tab, function=probe)
    dom = json.JSONDecoder().raw_decode(raw.split("```json\n", 1)[1].lstrip())[0]
    tree = await call("take_snapshot", pageId=tab, verbose=True)
    if not re.search(
        r'(?m)^uid=\d+_\d+ RootWebArea .*url="' + re.escape(url) + r'"', tree
    ):
        raise ValueError("Unexpected DevTools URL")
    dom["_refBoxes"] = (
        await devtools_bounds(call, tab, url, tree, dom)
        if dom.get("stable") is True
        else {}
    )
    return dom, tree


async def run_bridge(
    page, provider, setting, offset=0, viewport=DEFAULT_VIEWPORT, *, retain_layout=False
):
    from mcp import ClientSession

    stage = "connection"

    async def run():
        nonlocal stage
        async with (
            transport(provider, setting, viewport) as streams,
            ClientSession(*streams[:2]) as client,
        ):
            stage = "provider_initialization"
            info = await client.initialize()
            if info.serverInfo.name != NAMES[provider]:
                raise ValueError("Unexpected MCP server")
            stage = "browser_capture"
            dom, tree = await collect(
                client, provider, page["final_url"], offset, viewport
            )
            stage = "comparison"
            result = compare_views(
                page, provider, dom, tree, offset, requested=viewport
            )
            layout = assess(dom.get("layout"), viewport)
            if layout and not retain_layout:
                layout.pop("fingerprints", None)
            result["layout"] = layout
            if re.fullmatch(r"[0-9][0-9a-zA-Z.-]{0,48}", info.serverInfo.version):
                result["provider_version"] = info.serverInfo.version
            return result

    try:
        return await asyncio.wait_for(run(), 70)
    except (TimeoutError, asyncio.TimeoutError):
        return dict(status="unavailable", provider=provider, reason="timeout")
    except Exception:
        return dict(status="unavailable", provider=provider, reason=stage)
