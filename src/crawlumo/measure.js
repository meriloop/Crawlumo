async function measureLayout(navigation = false) {
 const root=document.documentElement, body=document.body;
 if(!body || !root.clientWidth) return null;
 const all=(q,n=document)=>Array.from(n.querySelectorAll(q));
 const meta=all('meta[name="viewport" i]').map(n=>n.content.toLowerCase());
 const config=meta.join(',');
 const width=root.clientWidth;
 const scroller=document.scrollingElement||root;
 const scroll=scroller.scrollWidth;
 const clip=["hidden","clip"].includes(getComputedStyle(root).overflowX)||
   (getComputedStyle(root).overflowX==="visible" && ["hidden","clip"].includes(getComputedStyle(body).overflowX));
 const bodyWidth=body.scrollWidth;
 const visible=n=>{
   const r=n.getBoundingClientRect();
   return r.width>1 && r.height>1 && (!n.checkVisibility || n.checkVisibility({opacityProperty:true,visibilityProperty:true}))
     && r.right>0 && r.left<width && !n.closest('[hidden],[inert]');
 };
 const main=document.querySelector('main,[role=main],article')||body;
 const text=n=>(n.innerText||'').replace(/\s+/g,' ').trim();
 const headings=all('h1,[role=heading][aria-level="1"]').filter(visible);
 const robots=all('meta[name="robots" i],meta[name="googlebot" i]').map(n=>n.content).join(',');
 const paragraphs=all('p,li',main).filter(n=>visible(n)&&text(n).length>=20);
 const controls=all('button,[role=button],input:not([type=hidden]),select,textarea,summary,a[href]').filter(n=>
   visible(n) && !n.matches(':disabled,[aria-disabled=true]') &&
   !(n.matches('a[href]:not([role=button])') && n.closest('p,li') && getComputedStyle(n).display==='inline'));
 let small=0, tiny=0, example=null, fontExample=null;
 for(const [i,n] of controls.entries()){
   const r=n.getBoundingClientRect();
   if(Math.min(r.width,r.height)<24){
      tiny++;
      if(!example)example=[i,Math.floor(r.width),Math.floor(r.height)];
   }
 }
 for(const [i,n] of paragraphs.entries()){
   const size=parseFloat(getComputedStyle(n).fontSize);
   if(size<12){small++; if(!fontExample)fontExample=[i,Math.floor(size*10)/10];}
 }
 const digest=async s=>{
   if(!s || !globalThis.crypto?.subtle)return null;
   const data=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(s));
   return Array.from(new Uint8Array(data),x=>x.toString(16).padStart(2,'0')).join('');
 };
 const content=text(main), h1=headings.map(text).filter(Boolean).join('\n');
 const scale=config.match(/(?:^|[,;\s])maximum-scale\s*=\s*([\d.]+)/);
 const locked=/(?:^|[,;\s])user-scalable\s*=\s*(?:0|no)\b/.test(config) || !!(scale && Number(scale[1])>0 && Number(scale[1])<2);
 const metrics = {width,scroll,bodyWidth,clip,meta:meta.length,
   flexible:/\bwidth\s*=\s*device-width\b/.test(config) || (!/\bwidth\s*=/.test(config) && /\binitial-scale\s*=\s*1(?:\.0+)?(?:[,;\s]|$)/.test(config)),
   locked,controls:controls.length,tiny,example,paragraphs:paragraphs.length,small,fontExample,
   characters:content.length,headings:headings.length,
   noindex:/(?:^|[,\s])(?:noindex|none)(?:$|[,\s])/i.test(robots),
  };
 if (navigation) {
   const blocked = /^(just a moment|access denied|forbidden|verify you are human|robot check|security check|please wait|404|page not found|403|attention required)/i.test(document.title.trim()) || !!document.querySelector("#challenge-running,#challenge-form");
   const resources = performance.getEntriesByType("resource");
   const httpErrors = resources.filter(entry => entry.responseStatus >= 400).length;
   return {httpErrors, metrics, ready:document.readyState==="complete", blocked,
     height:root.clientHeight,
     missingStyles:all('link[rel~="stylesheet" i]').filter(n=>!n.disabled && !n.sheet && matchMedia(n.media||"all").matches).length,
     brokenImages:all("img").filter(n=>visible(n)&&n.currentSrc&&n.complete&&!n.naturalWidth).length};
 }
 return {...metrics,
   description:await digest(document.querySelector('meta[name="description" i]')?.content?.trim()),
   title:await digest(document.title.trim()),heading:await digest(h1),main:await digest(content)};
}
