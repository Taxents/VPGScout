function controllerProfile(){
 const panel=$('controllerPanel')
 panel.hidden=true
 $('markerProof').replaceChildren()
 const uid=Number($('roster').value),meta=data.nameplates
 if(!uid||!meta)return
 const candidates=meta.controller_leads.filter(r=>r.uid===uid)
 const extensions=meta.context.filter(r=>r.uid===uid)
 const evidence=[...candidates,...extensions].sort((a,b)=>a.start-b.start)
 if(!evidence.length)return
 const spells=s=>data.actions.spells.filter(e=>e.slot===s.slot&&e.start>=s.start&&e.end<=s.end)
 const movements=s=>data.actions.movement.filter(e=>e.observed&&e.slot===s.slot&&e.start>=s.start&&e.end<=s.end)
 const checks=meta.comparison[uid]?.agreed||0
 const groups=[
  ['All leads',evidence],
  ['Possible control',evidence.filter(s=>spells(s).length)],
  ['Off-ball window',evidence.filter(s=>movements(s).length)],
  ['Near a name read',extensions],
  ['Marker only',candidates]
 ].filter(g=>g[1].length)
 const filter=$('controllerFilter'),list=$('controllerRuns')
 filter.replaceChildren(...groups.map(([label,rows],i)=>new Option(label+' ('+rows.length+')',i)))
 panel.hidden=false
 $('controllerSummary').textContent=candidates.length+' marker leads · '+extensions.length+' short continuations · '+checks+' matching held-out name windows for the marker. Same-source check only. No individual statistics.'
 const item=()=>groups[filter.selectedIndex][1][list.selectedIndex]
 function explain(){
  const s=item()
  $('markerProof').replaceChildren()
  const ticks=s.training||[s.anchor]
  const label=document.createElement('small')
  label.textContent=s.training?'Name evidence from other passages':'Nearby name evidence'
  $('markerProof').append(label)
  for(const t of new Set([ticks[0],ticks.at(-1)])){
   const a=document.createElement('a')
   a.href='https://www.twitch.tv/videos/'+data.vod+'?t='+Math.floor(data.start+t/H)+'s'
   a.target='_blank';a.rel='noopener';a.textContent=time(data.start+t/H)
   $('markerProof').append(a)
  }
 }
 filter.onchange=()=>{
  list.replaceChildren(...groups[filter.selectedIndex][1].map(s=>new Option(time(data.start+s.start/H)+' · '+((s.end-s.start)/H).toFixed(1)+' s · '+(s.training?'marker':'continuation'),s.start)))
  explain()
 }
 list.onchange=explain
 filter.onchange()
 $('reviewController').onclick=()=>{
  const s=item()
  pause();selectedAction={...s,target:s.slot,review_end:s.end};marks=[];pending=null;$('instruction').value=''
  const spell=spells(s).find(e=>e.reviewable)
  if(spell){$('interval').value=String(spell.start);$('interval').onchange()}
  $('cue').textContent=slotName(s.slot)+' · '+s.ticks.length+' marker observations. '+(s.training?'Identity inferred from other passages.':'Continuation of a nearby name read.')+' Check the source. No named credit.'
  seek(s.start);freezeAt=null;stopAt=s.end-1;play()
 }
}
