"""Bounded, read-only exploration of rendered content."""

import re

FORBIDDEN = re.compile(
    r"\b(?:buy|checkout|cart|order|pay|delete|remove|submit|send|subscribe|accept|reject|login|logout|sign|register|download|save|confirm|consent|cancel|purchase|\u043a\u0443\u043f\u0438\u0442\u044c|\u043e\u043f\u043b\u0430\u0442\u0430|\u0437\u0430\u043a\u0430\u0437\u0430\u0442\u044c|\u0443\u0434\u0430\u043b\u0438\u0442\u044c|\u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0434\u0438\u0442\u044c|\u043f\u0440\u0438\u043d\u044f\u0442\u044c|\u043e\u0442\u043f\u0440\u0430\u0432\u0438\u0442\u044c|\u0432\u043e\u0439\u0442\u0438)\b",
    re.I,
)
CONTROLS = r"""() => {
 const result=[];
 for(const e of document.querySelectorAll('details:not([open]) > summary,button[aria-expanded="false"][aria-controls]')){
   if(e.closest('dialog,[role="dialog"]') || e.closest('form,a,[inert],[hidden],[aria-hidden="true"],[contenteditable]') ||
      e.matches(':disabled,[aria-disabled="true"],[form],[formaction],[popovertarget]') ||
      e.querySelector('a,input,button,select,textarea') || !e.getClientRects().length ||
      getComputedStyle(e).visibility!=='visible')continue;
   const panel=e.tagName==='SUMMARY'?e.parentElement:document.getElementById(e.getAttribute('aria-controls'));
   if(!panel || panel.matches('form,dialog,[role=dialog]') || panel.querySelector('form,input,textarea,select'))continue;
   const label=(e.innerText || e.getAttribute('aria-label') || '').trim().replace(/\s+/g,' ');
   if(label.length>0 && label.length<=120)result.push({label,e,panel});
   if(result.length>200)return [];
 }
 return result
}"""


def validate(steps, expand):
    if type(steps) is not int or not 0 <= steps <= 10 or len(expand) > 4:
        raise ValueError("Use 0-10 scroll steps and up to four labels")
    if len(set(expand)) != len(expand) or any(
        not s.strip() or len(s) > 120 or FORBIDDEN.search(s) for s in expand
    ):
        raise ValueError("Use distinct non-transactional disclosure labels")


async def explore(page, steps, expand):
    from playwright.async_api import Error

    async def state():
        return await page.evaluate("""() => ({y:Math.round(scrollY),height:document.documentElement.scrollHeight,
            characters:document.body.innerText.length})""")

    async def settle():
        await page.wait_for_timeout(450)
        try:
            await page.wait_for_load_state("networkidle", timeout=1800)
        except Error:
            return False
        return True

    log = []
    for _ in range(steps):
        before = await state()
        await page.evaluate(
            "() => window.scrollBy({top: Math.max(1,innerHeight*0.88),behavior:'instant'})"
        )
        quiet = await settle()
        after = await state()
        excerpt = await page.evaluate("""() => {
            const lines=[];
            for (const node of document.querySelectorAll('h1,h2,h3,p,article,li,blockquote')){
                const rect=node.getBoundingClientRect();
                if(rect.bottom<=0 || rect.top>=innerHeight || !rect.width || !rect.height)continue;
                if(getComputedStyle(node).visibility!=='visible')continue;
                if(node.innerText)lines.push(node.innerText.slice(0,200));
                if(lines.length===3)break;
            }
            return lines.join(' ').slice(0,400)
        }""")
        log.append(
            dict(
                action="scroll",
                excerpt=excerpt,
                before=before,
                after=after,
                status="observed" if quiet else "busy",
            )
        )
        if before == after:
            break
    for label in expand:
        event = dict(action="expand", label=label, status="unavailable")
        log.append(event)
        try:
            options = await page.evaluate_handle(
                "label => (" + CONTROLS + ")().filter(c=>c.label===label)", label
            )
            count = await options.evaluate("a=>a.length")
            if count != 1:
                if count > 1:
                    event["status"] = "ambiguous"
                continue
            element = (await options.evaluate_handle("a=>a[0].e")).as_element()
            event["before"] = await state()
            await element.click(timeout=1800)
            quiet = await settle()
            result = await options.evaluate("""([{e,panel}])=>{
                const open=e.tagName==='SUMMARY'?panel.open:e.getAttribute('aria-expanded')==='true';
                return open && panel.isConnected && panel.getClientRects().length && getComputedStyle(panel).visibility==='visible'
                  ? panel.innerText.slice(0,400) : null
            }""")
            event["after"] = await state()
            event["status"] = (
                "expanded" if result is not None and quiet else "unconfirmed"
            )
            if result is not None:
                event["excerpt"] = result
        except Error:
            event["status"] = "unconfirmed"
    choices = await page.evaluate("() => (" + CONTROLS + ")().map(c=>c.label)")
    return log, [
        s for s in choices if choices.count(s) == 1 and not FORBIDDEN.search(s)
    ][:20]
