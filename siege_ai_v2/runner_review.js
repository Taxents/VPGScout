var showPlayerRuns,clearRunner
function mountRunners(){
 const anonymous=!tr&&!!solo
 const report=anonymous?solo.runners:data.player_log?.runners
 if(!report?.clips?.length||report.schema!==1||report.action_eligible!==false||report.match_id!==data.match_id)return
 if(anonymous){
   if(report.samples!==solo.frames.length||report.start!==solo.start||report.fps!==solo.fps||report.layout!==solo.layout)return
   const cuts=new Set([...(solo.cuts||[]),...(fallback?.cuts||[])])
   for(const r of report.clips){
     if(![0,1].includes(r.side)||![1,-1].includes(r.direction)||r.first<0||r.last>=report.samples||
        r.last-r.first!==6||r.geometry.length!==7||r.runner_uid||r.initial_uid||r.final_uid)return
     for(const [j,g] of r.geometry.entries()){
       const i=r.first+j
       if(g.length!==3||j&&cuts.has(i))return
       for(const [h,key] of [r.runner,r.initial,r.final].entries()){
         const at=solo.frames[i][h?1-r.side:r.side].filter(p=>p[2]===key&&p[3]>=180)
         if(at.length!==1)return
         const [x,y]=at[0]
         if(Math.hypot(Math.min(105,Math.max(0,(x-14)*105/194))-g[h][0],
                       Math.min(68,Math.max(0,(y-11)*68/106))-g[h][1])>.002)return
       }
     }
   }
 }else if(!tr||report.track_key!==data.track_key||report.control_key!==data.control?.control_key)return
 const kind=el('runnerKind'),pick=el('runnerPick'),rows=report.clips
 const name=(uid,fallback)=>uid?(data.players.find(p=>p.uid===uid)?.name||fallback)+' ?':fallback
 const club=r=>anonymous?(discSide(r.side)?'Disc':'Triangle'):data.clubs[r.team==='HOME'?0:1]
 const clear=()=>{active=null;draw()}
 let active=null,subset=[],person=[]
 clearRunner=()=>{active=null}
 const away=r=>r.ball_samples===r.geometry.length&&r.closest_ball_m>=5
 const filters=[['All runs',rows],['Away from ball throughout',rows.filter(away)],
  ['Nearest player changed',rows.filter(r=>r.initial!==r.final)],
  ...Object.keys(report.counts).map(key=>[key,rows.filter(r=>r.kind===key)])].filter(([,group])=>group.length)
 for(const [key,group] of filters)kind.add(new Option(key+' ('+group.length+')',key))
 el('runnerPanel').hidden=false
 el('runnerCount').textContent=rows.length+' clips · '+report.eligible_windows+' overlapping one-second windows checked'
 function show(jump){
   const r=subset[pick.selectedIndex]
   if(!r)return
   const gap=pair=>pair[0]+' to '+pair[1]+' m'
   const first=name(r.initial_uid,'First opponent'),second=name(r.final_uid,'Second opponent')
   const text=[name(r.runner_uid,club(r)+' runner')+' advanced '+r.advance_m+' m',first+' · '+gap(r.initial_gap_m)]
   if(r.initial!==r.final)text.push(second+' · '+gap(r.final_gap_m))
   const amount=n=>Math.abs(n)+' m '+(n>0?'closer':n<0?'farther':'change')
   text.push('Change in distance to '+(r.initial===r.final?'opponent':'second opponent')+' from runner movement '+amount(r.runner_closing_m)+', from opponent movement '+amount(r.defender_closing_m))
   const n=r.geometry.length
   if(anonymous)text.push('Estimated direction · '+(r.direction===1?'right':'left')+' · Anonymous shapes only')
   else{
   text.push(r.ball_samples?'Ball seen '+r.ball_samples+'/'+n+' · Closest observed '+r.closest_ball_m+' m':'Ball unavailable')
   const [own,other]=r.control_samples
   text.push('Control samples · Runner’s team '+own+' · Opposition '+other+' · Unknown '+(n-own-other))
   }
   el('runnerEvidence').textContent=text.join(' · ')
   el('runnerNote').textContent='White ring shows the runner. Gold marks the nearest visible opponent at the start.'+
     (r.initial===r.final?'':' Teal marks the nearest at the end.')+' At least '+r.defenders_min+' opponents tracked. Proximity does not establish a marking assignment or fault.'
   if(jump){
     stop();focus=0;clearLane?.()
     if(anonymous){soloFocus=null;el('soloMode').checked=true}
     active=r;move(r.first)
   }
 }
 function populate(group,jump){
   subset=group
   pick.replaceChildren()
   for(const r of group)pick.add(new Option(fmt(timeline.start+r.first/timeline.fps)+' · '+club(r)+' · '+r.kind))
   show(jump)
 }
 kind.onchange=()=>populate(kind.value==='person'?person:filters[kind.selectedIndex][1],true)
 pick.onchange=el('runnerShow').onclick=()=>show(true)
 el('runnerPlay').onclick=()=>{show(true);replaySpan({start:active.first,end:active.last})}
 el('runnerClear').onclick=clear
 showPlayerRuns=p=>{
   const linked=rows.filter(r=>p.uid&&[r.runner_uid,r.initial_uid,r.final_uid].includes(p.uid))
   const button=el('logRuns')
   button.hidden=!linked.length
   button.textContent='Review '+linked.length+' runner clips'
   button.onclick=()=>{
     person=linked
     if(kind.lastElementChild?.value==='person')kind.lastElementChild.remove()
     kind.add(new Option(p.name+' · Candidate','person'))
     kind.value='person'
     populate(person,true)
     el('pitch').scrollIntoView({block:'center'})
   }
 }
 populate(rows,false)
 return alpha=>{
   if(!active||index<active.first||index>active.last||anonymous&&soloFocus)return
   const j=index-active.first,points=active.geometry[j],next=active.geometry[j+1]
   const u=next&&el(anonymous?'soloFill':'smooth').checked?alpha:0
   const xy=points.map((p,h)=>p.map((v,k)=>{
     const value=v+u*((next?.[h]?.[k]??v)-v)
     return anonymous?(k?16+value*512/68:24+value*792/105):value*8
   }))
   ctx.save()
   for(const h of active.initial===active.final?[1,0]:[1,2,0]){
     ctx.strokeStyle=['#ffffff','#ffbf6a','#55efd9'][h]
     ctx.lineWidth=2.5
     if(h){
       ctx.beginPath();ctx.moveTo(...xy[0]);ctx.lineTo(...xy[h]);ctx.stroke()
     }
     ctx.beginPath();ctx.arc(...xy[h],17,0,Math.PI*2);ctx.stroke()
   }
   ctx.restore()
 }
}
