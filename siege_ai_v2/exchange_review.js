function mountExchanges(){
 const review=data.exchange_review,control=data.control
 if(!timeline||!review||!control||review.schema!==1||review.action_eligible!==false||
    review.match_id!==data.match_id||review.control_key!==control.control_key||
    (review.track_key??null)!==(data.track_key??null)||review.samples!==timeline.frames.length||
    review.fps!==timeline.fps||review.start!==timeline.start)return
 const type=el('exchangeType'),pick=el('exchangePick'),rows=review.episodes,approaches=review.approaches||[]
 const club=s=>data.clubs[s==='HOME'?0:1],time=i=>fmt(review.start+i/review.fps)
 const groups=[
   ['camera','Camera changes',rows.filter(r=>r.event!=null)],
   ['new','Additional boundaries',rows.filter(r=>r.source==='adjacent'&&!r.overlaps?.length)],
   ['same','Overlapping evidence',rows.filter(r=>r.source==='adjacent'&&r.overlaps?.length)],
   ['trace','Tracked contacts',rows.filter(r=>r.trace?.action_eligible===false)],
   ['brief','Brief opposing contacts',review.interruptions||[]],
   ['approach','Approaches and proximity',approaches]
 ].filter(g=>g[2].length)
 if(!groups.length)return
 const who=p=>{
   const player=p.candidate_uid&&data.players.find(q=>q.uid===p.candidate_uid)
   return club(p.team)+(player?' · '+player.name+' ?':' · Unidentified opponent')
 }
 const selected=()=>groups[type.selectedIndex][2][pick.selectedIndex]
 function button(box,label,action){
   const b=node('button',label)
   b.onclick=action;box.append(b)
 }
 function seek(i,k=0){stop();focus=k;move(i)}
 function play(a,b,k=0){focus=k;replaySpan({start:a,end:b})}
 function render(jump){
   const r=selected(),buttons=el('exchangeButtons'),times=el('exchangeTimes')
   buttons.replaceChildren();times.replaceChildren()
   if(type.value==='brief'){
     if(jump)seek(r.contacts[0])
     button(buttons,'Play sequence',()=>play(...r.play))
     button(buttons,'Before · '+time(r.first),()=>seek(r.first))
     button(buttons,'After · '+time(r.last),()=>seek(r.last))
     for(const tick of r.contacts)button(times,'Possible contact · '+club(r.opponent)+' · '+time(tick),()=>seek(tick))
     el('exchangeReason').textContent=club(r.team)+' had control before and after a possible '+club(r.opponent)+' touch.'
     el('exchangeLinks').textContent=r.missing+' missing ball samples · A deflection or brief change of control is possible. No turnover counted.'
     return
   }
   if(type.value==='approach'){
     const marker=r.marker||0
     if(jump)seek(r.first,marker)
     button(buttons,'Play movement',()=>play(r.first,r.last,marker))
     el('exchangeReason').textContent=who(r)+' · '+r.kind+' · Distance to controlled ball '+r.distance_before_m+' m to '+r.distance_after_m+' m'
     el('exchangeLinks').textContent=r.samples.length+' observed samples · Movement along the initial approach line · Opponent '+r.opponent_step_m+' m · Ball '+r.ball_step_m+' m'
     const c=r.collection
     if(c){
       const end=c.samples[1]
       el('exchangeLinks').textContent+=' · '+c.kind+(c.distance_m!=null?' ('+c.distance_m+' m)':'')+'. Identity and cause unconfirmed.'
       button(buttons,'Play through collection',()=>play(r.first,end))
       if(c.switch!=null)button(buttons,'Track switch · '+time(c.switch),()=>seek(c.switch))
       button(buttons,'Collection · '+time(c.samples[0]),()=>seek(c.samples[0]))
     }
     return
   }
   if(jump)seek(r.first)
   if(r.event!=null&&openChange)button(buttons,'Review contact',()=>openChange(r.event))
   if(r.play)button(buttons,'Play buildup',()=>play(...r.play))
   button(buttons,'Before · '+time(r.first),()=>seek(r.first))
   button(buttons,'After · '+time(r.last),()=>seek(r.last))
   const detail=[r.status==='possible change'?'Possible change':'Unresolved',r.context]
   if(r.reason&&r.status==='unresolved')detail.push(r.reason)
   if(r.missing)detail.push(r.missing+' missing ball samples')
   if(r.overlaps?.length)detail.push('Related camera review '+r.overlaps.map(id=>'#'+(id+1)).join(', '))
   el('exchangeReason').textContent=detail.join(' · ')
   const evidence=[]
   function related(key,target,label){
     const group=groups.find(g=>g[0]===key)
     if(!target||!group||!group[2].includes(target))return
     button(times,label,()=>{
       type.value=key
       filter(false)
       pick.selectedIndex=group[2].indexOf(target)
       render(true)
     })
   }
   for(const id of r.overlaps||[]){
     related('camera',rows.find(q=>q.event===id),'Open camera proposal #'+(id+1))
   }
   if(r.event!=null){
     for(const q of rows.filter(q=>q.overlaps?.includes(r.event))){
       related('same',q,(q.trace?'Open tracked contacts':'Open related boundary')+' · '+time(q.first))
     }
   }
   for(const [tick,side] of r.contacts_between||[]){
     button(times,'Possible contact · '+club(side)+' · '+time(tick),()=>seek(tick))
   }
   if(r.trace?.action_eligible===false){
     const {prior,collector,movement}=r.trace
     function contact(p,label){
       if(!p)return
       const player=p.candidate_uid&&data.players.find(q=>q.uid===p.candidate_uid)
       const name=player?player.name+' ?':'Track '+p.track_id
       button(times,label+' · '+club(p.team)+' · '+name,()=>seek(p.samples[0],p.marker||0))
     }
     contact(prior,'Prior control')
     if(movement&&collector){
       evidence.push('Camera player moved '+movement.displacement_m+' m alongside the radar ball for '+movement.samples+' observations · Largest gap '+movement.max_gap_m+' m')
       button(times,'Movement starts · '+time(movement.first),()=>seek(movement.first))
       button(times,'Play through collection',()=>play(movement.first,collector.samples[1]))
     }
     contact(collector,'Collection')
     evidence.push('Two contact observations per listed track. Cause and responsibility unconfirmed.')
   }
   if(r.travel_to!=null)evidence.push('Ball travel to '+time(r.travel_to))
   if(r.second_contact!=null)evidence.push('Second control observation '+time(r.second_contact))
   else evidence.push(r.arrival!=null?'Single control observation':'No matched pair of control spans')
   if(r.nearby.length)evidence.push('Opponent nearby in '+r.nearby.length+' contact samples')
   el('exchangeLinks').textContent=evidence.join(' · ')
   for(const idx of r.approaches||[]){
     const p=approaches[idx]
     button(times,p.kind+' · '+who(p)+(p.collection?' · '+p.collection.kind:''),()=>play(p.first,p.collection?.samples[1]??p.last,p.marker||0))
   }
   for(const o of r.outcomes){
     const label='+'+o.seconds+' s · '+(o.team?club(o.team):o.gap)
     if(o.team)button(times,label,()=>seek(o.sample))
     else times.append(node('small',label))
   }
 }
 function filter(jump){
   pick.replaceChildren()
   for(const r of groups[type.selectedIndex][2]){
     const prefix=r.event!=null?'#'+(r.event+1)+' · ':''
     pick.add(new Option(r.contacts?time(r.contacts[0])+' · '+club(r.opponent)+' touch?':prefix+time(r.first)+' · '+(r.kind||club(r.previous_team)+' to '+club(r.team))))
   }
   render(jump)
 }
 el('exchangeReview').hidden=false
 el('exchangeTotals').textContent=rows.filter(r=>r.event!=null).length+' camera proposals · '+rows.filter(r=>r.source==='adjacent'&&!r.overlaps?.length).length+' separate leads'
 for(const [key,label,items] of groups)type.add(new Option(label+' ('+items.length+')',key))
 type.onchange=()=>filter(true)
 pick.onchange=()=>render(true)
 filter(false)
}
