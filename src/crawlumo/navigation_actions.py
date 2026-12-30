"""Bounded interaction with public content in a disposable browser context."""

PROBE = r"""({kind,label,step,address}) => {
 if(location.href!==address) return {state:"changed_address"};
 const norm=s=>(s||"").trim().replace(/\s+/g," ").toLowerCase();
 const nodes=Array.from(document.querySelectorAll("a[href],h1,h2,h3,button,summary")).slice(0,4000);
 const options=[];
 for(const el of nodes){
   if(el.closest('[inert],[hidden],[aria-hidden=true],dialog,[role=dialog]') || el.matches(':disabled'))continue;
   if(!label&&el.matches("button,summary"))continue;
   const r=el.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
   if(r.width<4||r.height<4||x<0||x>=innerWidth||getComputedStyle(el).visibility!=="visible")continue;
   if(getComputedStyle(el).position==="fixed" && (y<0||y>=innerHeight))continue;
   if(el.checkVisibility && !el.checkVisibility({opacityProperty:true,visibilityProperty:true}))continue;
   let clipped=false;
   for(let parent=el.parentElement;parent&&parent!==document.body;parent=parent.parentElement){
     const pr=parent.getBoundingClientRect(), style=getComputedStyle(parent);
     if((style.position==="fixed"&&(y<0||y>=innerHeight)) ||
        (["hidden","clip"].includes(style.overflowY)&&(y<pr.top||y>pr.bottom)) ||
        (["hidden","clip"].includes(style.overflowX)&&(x<pr.left||x>pr.right))){
       clipped=true;break;
     }
   }
   if(clipped)continue;
   let type="other";
   if(el.tagName==="A"){
     let u;try{u=new URL(el.href)}catch{continue}
     if(u.origin===location.origin){
       if(/(^|\/)products\/[^/]/.test(u.pathname))type="product";
       else if(/(^|\/)pricing\/?$/.test(u.pathname))type="pricing";
       else if((kind==="auto"||kind==="internal_link") && u.href!==location.href &&
               norm(el.innerText||el.getAttribute("aria-label"))) type="internal_link";
     }
   }else if(el.matches("h1,h2,h3"))type="heading";
   if(label){
     if(![norm(el.innerText),norm(el.getAttribute("aria-label"))].includes(norm(label)))continue;
     type="label";
   }else if(kind!=="auto" ? kind!==type : type==="other")continue;
   const inView=y>=0&&y<innerHeight;
   const top=inView?document.elementFromPoint(x,y):null;
   const hit=!!top&&el.contains(top);
   // Some product cards place a full-size link above a pointer-transparent heading.
   if(!hit && !label && kind==="auto" && type==="heading" && top &&
      getComputedStyle(el).pointerEvents==="none"){
     const card=el.closest("article,section"), link=top.closest("a[href]");
     if(card && link && card.contains(link) && link.origin===location.origin &&
        !link.closest("dialog,[role=dialog],[inert]")){
       if(link.closest("[aria-hidden=true]")){
         for(const candidate of card.querySelectorAll("a[href]")){
           if(candidate.origin!==location.origin || candidate.closest("[aria-hidden=true],[hidden],[inert]") ||
              !norm(candidate.innerText||candidate.getAttribute("aria-label")))continue;
           const cr=candidate.getBoundingClientRect();
           if(cr.width>3&&cr.height>3&&candidate.contains(document.elementFromPoint(cr.x+cr.width/2,cr.y+cr.height/2))){
             options.push({el:candidate,type:"card_link",inView:true,top:candidate,hit:true,priority:99});
             break;
           }
         }
         continue;
       }
       const b=link.getBoundingClientRect(),cx=b.x+b.width/2,cy=b.y+b.height/2;
       if(b.width>=4&&b.height>=4&&link.contains(document.elementFromPoint(cx,cy)))
         options.push({el:link,type:"card_link",inView:true,top,hit:true,priority:99});
     }
   }
   const priority=(type==="heading"?100:type==="internal_link"?200:0)+(hit?0:inView?1:2)+(el.closest("main,article")?0:0.5);
   options.push({el,type,inView,top,hit,priority});
 }
 options.sort((a,b)=>a.priority-b.priority);
 if(!options.length)return {state:"not_found"};
 const {el,type,inView,top,hit}=options[0];
 const result={target:type,state:hit?"reachable":inView?"covered":"offscreen",y:Math.round(scrollY)};
 if(hit)return result;
 if(step==="scroll"){
   el.scrollIntoView({block:"center",inline:"nearest",behavior:"instant"});
   result.scrolled=Math.round(scrollY)!==result.y;
 }
 if(step!=="dismiss")return result;
 const blocker=top||document.elementFromPoint(innerWidth/2,innerHeight/2);
 for(let box=blocker;box&&box!==document.body;box=box.parentElement){
   const rect=box.getBoundingClientRect();
   if(!box.matches('dialog[open],[role=dialog],[aria-modal=true]') &&
      !(getComputedStyle(box).position==="fixed" && rect.width>=innerWidth*.5 && rect.height>=innerHeight*.3))continue;
   if(box.contains(el))continue;
   if(!top && !(rect.width>=innerWidth*.85&&rect.height>=innerHeight*.85))continue;
   if(/captcha|verify your|sign in|log in|password|cookie|consent|privacy choices|age verification|paywall|payment|purchase|delete account/i.test(box.innerText))return result;
   const buttons=[...box.querySelectorAll("button")].filter(b=>{
     if(b.form||b.closest('a,form,[contenteditable],[inert]')||b.matches(':disabled,[form],[formaction],[aria-disabled=true],[popovertarget],[type=submit],[type=reset]'))return false;
     const names=[norm(b.innerText),norm(b.getAttribute("aria-label")),norm(b.title)].filter(Boolean);
     if(!names.some(n=>/^(close|dismiss)( modal| popup| dialog)?$/.test(n)) ||
       !names.every(n=>/^(close|dismiss)( modal| popup| dialog)?$|^[×x✕]$/.test(n)))return false;
     const br=b.getBoundingClientRect();
     return br.width>1&&br.height>1&&b.contains(document.elementFromPoint(br.left+br.width/2,br.top+br.height/2));
   });
   if(buttons.length===1){
     buttons[0].click();
     result.close_attempted=true;
     return result;
   }
 }
 return result;
}"""


def settle_requests(page, pending, previous):
    """Allow new requests to finish without waiting for unrelated background work."""
    initial = pending - previous
    if not initial:
        return None
    for tick in range(1, 26):
        page.wait_for_timeout(100)
        if not pending - previous:
            break
    return dict(
        initial=len(initial), remaining=len(pending - previous), wait_ms=tick * 100
    )


def explore_target(page, kind, label, *, pending=None):
    from playwright.sync_api import Error

    args = dict(kind=kind, label=label, address=page.url)
    log = []
    previous = set(pending or ())
    try:
        for step in ("inspect", "scroll", "dismiss", "verify"):
            state = page.evaluate(PROBE, dict(args, step=step))
            log.append(dict(step=step, **state))
            if not label and state.get("target"):
                args["kind"] = state["target"]
            if state["state"] in {"reachable", "changed_address"}:
                break
            if state["state"] == "not_found" and step == "inspect":
                page.evaluate(
                    "() => window.scrollBy({top:innerHeight*0.8,behavior:'instant'})"
                )
                log[-1]["discovery_scroll"] = True
            if state.get("close_attempted") and state["state"] == "offscreen":
                page.wait_for_timeout(500)
                again = page.evaluate(PROBE, dict(args, step="scroll"))
                log.append(dict(step="recenter", **again))
            if step != "verify":
                page.wait_for_timeout(700 if step == "dismiss" else 400)
        if (
            pending
            and log[-1]["state"] == "reachable"
            and any(
                event.get("scrolled")
                or event.get("discovery_scroll")
                or event.get("close_attempted")
                for event in log
            )
        ):
            wait = settle_requests(page, pending, previous)
            if wait:
                verified = page.evaluate(PROBE, dict(args, step="verify"))
                log.append(dict(step="settle", requests=wait, **verified))
    except Error:
        return dict(state="interaction_error", events=log)
    return dict(state=log[-1]["state"], events=log)


def retry_reason(result):
    final = result["final"]
    after = result.get("after_actions", final)
    if (
        "unexpected_url" in after["reasons"]
        or "possible_error_page" in after["reasons"]
    ):
        return None
    if result.get("status") in (401, 403, 429) or set(final["reasons"]) & {
        "possible_error_page",
        "unexpected_url",
    }:
        return None
    net = after["network"]
    if any(
        key.endswith((" 401", " 403", " 429")) for key in net.get("http_errors", {})
    ):
        return None
    if result.get("error") == "timeout" or result.get("status") in (502, 503, 504):
        return "transient_navigation"
    if final["complete"]:
        if not after["complete"] and "pending" in after["reasons"]:
            return "unfinished_after_actions"
        return None
    if "pending" in final["reasons"] or "load_timeout" in final["reasons"]:
        return "unfinished_load"
    if any("ERR_TIMED_OUT" in key for key in net.get("transport_errors", {})):
        return "transport_timeout"
    return None
