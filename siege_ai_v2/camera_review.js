const byScreen=new Map()
for(const path of data.camera_tracks||[]){
 for(const [i,x,y,h] of path.reads){
   if(!byScreen.has(i))byScreen.set(i,[])
   byScreen.get(i).push({path,x,y,h})
 }
}
function drawScreen(){
 const box=el('cameraView')
 box.hidden=!byScreen.size||focus<=0
 if(box.hidden)return
 const g=el('screenMap').getContext('2d')
 g.fillStyle='#0b111c';g.fillRect(0,0,960,540)
 g.textAlign='center';g.font='600 28px Segoe UI'
 let selected
 for(const {path,x,y,h} of byScreen.get(index)||[]){
   const k=path.symbol
   const active=k===focus
   if(active)selected=path
   g.globalAlpha=active?1:.52
   g.strokeStyle=tint[k];g.fillStyle=tint[k];g.lineWidth=active?6:3
   g.strokeRect(x-h*.29,y-h,h*.58,h)
   const slot=slots.find(s=>s.symbol===k)
   g.fillText(slot?.role||data.labels[k],Math.max(32,Math.min(x,928)),Math.max(30,y-h-10))
 }
 g.globalAlpha=1
 el('cameraRead').textContent='Camera positions · '+(!selected?'Selected colour unseen':
   data.labels[focus]+' · '+(selected.checked?'Position checked against radar':'Colour only')+
   (selected.contacts.includes(index)?' · Possible touch':''))
}
if(data.control){
 const report=data.control
 const decisions=reviewedContacts
 let editing=null
 const sidePlayers=side=>team.filter(p=>p.side===(side==='HOME'?0:1)&&Number.isSafeInteger(p.uid)&&p.uid>0&&team.filter(q=>q.uid===p.uid).length===1)
 function reviewed(){
   const entries=[...decisions.values()].sort((a,b)=>a.event-b.event)
   const gains=entries.filter(d=>d.outcome==='gain')
   const teams=['HOME','AWAY'].map(side=>({
     side,won:gains.filter(d=>d.team===side).map(d=>d.event),
     lost:gains.filter(d=>d.previous_team===side).map(d=>d.event)
   }))
   const players=team.map(p=>({
     vpg_user_id:p.uid,won:gains.filter(d=>d.collector===p.uid).map(d=>d.event),
     last_touch:gains.filter(d=>d.lastPlayer===p.uid).map(d=>d.event),
     ...(gains.some(d=>d.challenger===p.uid)?{challenges:gains.filter(d=>d.challenger===p.uid).map(d=>d.event)}:{})
   })).filter(p=>p.won.length||p.last_touch.length||p.challenges?.length)
   return {entries,teams,players}
 }
 function playerChanges(confirmed){
   const links=new Map()
   const append=(uid,id,label)=>{
     if(!links.has(uid))links.set(uid,[])
     links.get(uid).push({id,label})
   }
   for(const p of confirmed){
     for(const id of p.won)append(p.vpg_user_id,id,journal?'Collected':'Won')
     for(const id of p.challenges||[])append(p.vpg_user_id,id,'Challenge')
     for(const id of p.last_touch)append(p.vpg_user_id,id,'Last touch')
   }
   for(const p of data.review_players||[]){
     if(!p.exchanges||p.tentative)continue
     for(const id of p.exchanges.gains)if(!decisions.has(id))append(p.vpg_user_id,id,'Possible win')
     for(const id of p.exchanges.losses)if(!decisions.has(id))append(p.vpg_user_id,id,'Possible last touch')
   }
   el('playerChanges').hidden=!links.size
   for(const p of team){
     const box=el('possession-'+p.uid)
     box.replaceChildren()
     for(const {id,label} of (links.get(p.uid)||[]).sort((a,b)=>a.id-b.id)){
       const e=report.events[id]
       const show=node('button',label+' · '+fmt(e.vod_s))
       show.onclick=()=>{
         el('controlFilter').value=''
         listControl()
         const row=el('exchange-'+id)
         row.scrollIntoView({block:'center'})
         row.querySelector('button').focus({preventScroll:true})
         row.classList.add('selected')
       }
       box.append(show)
     }
   }
 }
 const enablePlayers=()=>{el('challenger').disabled=el('lastPlayer').disabled=el('collector').disabled=el('verifyChoice').value!=='gain'}
 el('verifyChoice').onchange=enablePlayers
 function editEvent(e){
   editing=e
   const current=decisions.get(e.event)
   el('verifyControl').hidden=false
   el('verifyTitle').textContent=fmt(e.vod_s)+' · '+club(e.previous_team)+' last controller · '+club(e.team)+' collector'
   el('verifyChoice').value=current?.outcome||''
   for(const [id,side,label] of [['lastPlayer',e.previous_team,'Last player'],['collector',e.team,'Collector'],['challenger',e.team,'Challenger']]){
     const select=el(id)
     select.replaceChildren(new Option(label+' unknown',''))
     for(const p of sidePlayers(side))select.add(new Option(p.role+' · '+p.name,p.uid))
     select.value=current?.[id]||''
   }
   if(journal){
     el('revisionReason').value=''
     const preview=()=>{
       const uid=id=>el('verifyChoice').value==='gain'&&el(id).value?Number(el(id).value):null
       const draft=journal.convert({event:e.event,outcome:el('verifyChoice').value,
          lastPlayer:uid('lastPlayer'),collector:uid('collector'),challenger:uid('challenger')},0,'')
       el('revisionPreview').textContent=(data.player_log?'Player log and lineup':'Lineup')+' · Before · '+journal.describe(journal.active(e.event))+' · After · '+journal.describe(draft)
     }
     for(const id of ['verifyChoice','lastPlayer','collector','challenger'])el(id).onchange=()=>{enablePlayers();preview()}
     preview()
   }
   enablePlayers()
   el('verifyControl').scrollIntoView({block:'center'})
 }
 function checked(item){
   const e=report.events[item.event]
   if(!Number.isSafeInteger(item.event)||!e||item.vod_s!==e.vod_s||
       !['gain','retained','restart','loose','unclear'].includes(item.outcome))
     throw Error('Invalid event or decision.')
   item={challenger:null,...item}
   for(const [id,side] of [['lastPlayer',e.previous_team],['collector',e.team],['challenger',e.team]]){
     if(item[id]!==null&&(item.outcome!=='gain'||sidePlayers(side).filter(p=>p.uid===item[id]).length!==1))
       throw Error('Player does not match the fixture lineup and side.')
   }
   return {event:e.event,vod_s:e.vod_s,team:e.team,previous_team:e.previous_team,outcome:item.outcome,
      lastPlayer:item.lastPlayer,collector:item.collector,challenger:item.challenger}
 }
 const journal=contactHistory(report,decisions,checked,listControl)
 openChange=id=>editEvent(report.events[id])
 if(journal)el('controlNote').textContent='Changes stay local to this report. Export for a portable copy.'
 el('keepDecision').onclick=async()=>{
   if(!editing)return
   const outcome=el('verifyChoice').value
   const uid=id=>outcome==='gain'&&el(id).value?Number(el(id).value):null
   try{
     const record=outcome?checked({event:editing.event,vod_s:editing.vod_s,
       outcome,lastPlayer:uid('lastPlayer'),collector:uid('collector'),challenger:uid('challenger')}):{event:editing.event}
     if(journal){await journal.apply(record,el('revisionReason').value);return}
     if(outcome)decisions.set(editing.event,record)
     else decisions.delete(editing.event)
     el('verifyControl').hidden=true
     el('controlNote').textContent='Review updated locally. Export to keep changes.'
     listControl()
   }catch(err){el('controlNote').textContent=err.message}
 }
 el('exportControl').onclick=()=>{
   const {entries,teams,players}=reviewed()
   const doc={schema:1,match_id:data.match_id,vod:data.vod,control_key:report.control_key,
     decisions:entries,confirmed:{teams,players},revisions:journal?.document()}
   const link=node('a','')
   const url=URL.createObjectURL(new Blob([JSON.stringify(doc)],{type:'application/json'}))
   link.href=url;link.download='possession-'+data.match_id+'-review.json';link.click()
   setTimeout(()=>URL.revokeObjectURL(url),2000)
 }
 el('importControl').onchange=async input=>{
   const file=input.target.files[0];input.target.value=''
   if(!file)return
   try{
     if(file.size>6000000)throw Error('Review file too large.')
     const doc=JSON.parse(await file.text())
     if(doc.schema!==1||doc.match_id!==data.match_id||doc.vod!==data.vod||doc.control_key!==report.control_key||
        !Array.isArray(doc.decisions)||doc.decisions.length>report.events.length)
       throw Error('Different fixture, control evidence or file format.')
     const rows=doc.decisions.map(checked)
     if(new Set(rows.map(r=>r.event)).size!==rows.length)throw Error('Duplicate event.')
     if(journal){
       await journal.importDoc(doc,rows)
       return
     }
     if(decisions.size)throw Error('Export current decisions and reopen the viewer before importing.')
     for(const r of rows)decisions.set(r.event,r)
     el('verifyControl').hidden=true
     el('controlNote').textContent='Imported '+rows.length+(rows.length===1?' decision.':' decisions.')
     listControl()
   }catch(err){el('controlNote').textContent=err.message}
 }
 el('controlLedger').hidden=false
 const club=side=>data.clubs[side==='HOME'?0:1]
 el('controlTotals').textContent=['HOME','AWAY'].map(side=>{
   const t=report.totals[side]
   return club(side)+' · '+t.gains+' possible wins ('+t.anonymous_gains+' unnamed) · '+t.losses+' possible losses'
 }).join('   /   ')
 if(report.sequence_totals){
   const summary=el('sequenceTotals')
   summary.hidden=false
   summary.textContent='Additional likely changes · '+['HOME','AWAY'].map(side=>{
     const t=report.sequence_totals[side]
     return club(side)+' · '+t.gains+' possible wins ('+t.anonymous_gains+' unnamed) · '+t.losses+' possible losses'
   }).join(' / ')+' · Gaps add no control time. Hidden touches with only an outlet are excluded.'
 }
 for(const kind of ['sequence','outlet']){
   if(!report.events.some(e=>e[kind]))el('controlFilter').querySelector('[value="'+kind+'"]').remove()
 }
 const sec=report.seconds
 const unknown=['unassigned','unsettled','missing'].reduce((s,k)=>s+(sec[k]||0),0)
 el('controlCoverage').textContent='Observed control · '+club('HOME')+' '+(sec.HOME||0).toFixed(1)+' s · '+
    club('AWAY')+' '+(sec.AWAY||0).toFixed(1)+' s · Unresolved '+unknown.toFixed(1)+' s · Excluded or stationary '+
    ((sec.excluded||0)+(sec.stationary||0)).toFixed(1)+' s'
 function participant(side,actor,event,key){
   const cell=node('td',club(side))
   const eligible=!data.player_log||data.player_log.contacts?.[event]?.[key]===actor?.vpg_user_id
   const player=eligible&&actor?.vpg_user_id&&team.find(p=>p.uid===actor.vpg_user_id)
   if(actor)cell.append(node('small',player?player.name+'? · '+actor.role:data.labels[actor.symbol]+' marker'))
   return cell
 }
 function listControl(){
   const {teams,players}=reviewed()
   playerChanges(players)
   el('verifiedTotals').textContent=decisions.size+' of '+report.events.length+' reviewed · '+
      teams.map(p=>club(p.side)+' · '+p.won.length+' confirmed wins · '+p.lost.length+' losses').join(' / ')
   const byPlayer=players.map(p=>team.find(t=>t.uid===p.vpg_user_id).name+
       ' · '+p.won.length+' collections · '+p.last_touch.length+' last touches · '+(p.challenges?.length||0)+' challenges')
   if(byPlayer.length)el('verifiedTotals').append(node('small',byPlayer.join(' / ')))
   el('exportControl').disabled=!decisions.size&&!journal?.document().history.length
   const filter=el('controlFilter').value
   const body=el('controlRows')
   body.replaceChildren()
   for(const e of report.events){
     const indicator=e.reason&&e.indicator_samples
     if((filter==='sequence'&&!e.sequence)||(filter==='outlet'&&!e.outlet)||
        (filter==='held'&&(!e.reason||e.sequence))||(filter==='supported'&&e.reason)||
        (filter==='occluded'&&!e.occluded_exchange)||(filter==='indicator'&&!indicator)||(filter==='open'&&decisions.has(e.event)))continue
     const actor=e.sequence||e
     const row=node('tr',''),cell=node('td','')
     row.id='exchange-'+e.event
     if(timeline){
       const play=node('button',fmt(e.vod_s))
       play.onclick=()=>{
         focus=actor.gains?.symbol||actor.losses?.symbol||0
         replaySpan({start:Math.max(0,(actor.last_contact??e.first)-Math.round(timeline.fps)),end:Math.min(timeline.frames.length-1,(actor.first_contact??e.last)+Math.round(2*timeline.fps))})
         el('pitch').scrollIntoView({block:'center'})
       }
       cell.append(play)
     }else cell.textContent=fmt(e.vod_s)
     if(data.vod){
       const link=node('a','Footage ↗')
       link.href=href(Math.max(0,e.vod_s-4));link.target='_blank';link.rel='noopener'
       cell.append(node('br',''),link)
     }
     const reason=node('td',e.sequence?.method||e.outlet?.method||e.reason||'Movement with the ball')
     if(e.sequence){
       const s=e.sequence
       reason.append(node('small','Additional estimate · '+s.prior_contacts.length+' / '+s.new_contacts.length+
         ' contacts · '+(s.missing_samples/report.fps).toFixed(2)+' s unseen · '+e.reason))
     }
     if(e.outlet)reason.append(node('small','Review only · No win or loss counted'))
     if(e.next_control){
       const n=e.next_control
       reason.append(node('small','Next observed control · '+club(n.team)+' after '+n.delay_s+' s'+
         (n.missing||n.intervening.length?' · Gap or intervening contact':'')))
     }
     if(e.response){
       const r=e.response
       const more=node('details','')
       more.append(node('summary',r.paths.length+' roles · '+r.seconds+' s after '+r.phase))
       for(const p of r.paths){
         const btn=node('button',p.role+' · '+Math.abs(p.advance)+'% '+(p.advance===0?'level':p.advance>0?'forward':'back'))
         btn.onclick=()=>{
           focus=p.symbol
           replaySpan({start:p.first,end:p.last})
           el('pitch').scrollIntoView({block:'center'})
         }
         more.append(btn)
       }
       more.append(node('small','Along the pitch, relative to the attacking direction. Only visible tracks are shown.'))
       reason.append(more)
     }
     const issue=data.interruptions?.[e.event]
     if(issue&&timeline){
       const {first,last,kind}=issue
       const label=kind==='missing'?(last-first-1)+' missing samples':kind==='jump'?'Ball position jumped':kind
       const inspect=node('button',label+' · '+(timeline.start+first/timeline.fps).toFixed(2)+' s')
       inspect.className='inspectBreak'
       inspect.onclick=()=>{
         focus=0
         replaySpan({start:Math.max(0,first-Math.round(timeline.fps)),end:last+Math.round(timeline.fps)})
         el('pitch').scrollIntoView({block:'center'})
       }
       reason.append(node('br',''),inspect)
     }
     if(indicator)reason.append(node('small','Selection indicator · '+e.indicator_samples.join(' / ')+' samples'))
     if(e.occluded_exchange){
       const gap=e.occluded_exchange
       const seconds=((gap.gap_end-gap.gap_start+1)/report.fps).toFixed(2)
       reason.append(node('small','Contested gap · Ball unseen for '+seconds+' s · Contacts on both sides'))
     }
     if(e.context?.nearby?.length){
       reason.append(node('small','Opponent nearby in '+e.context.nearby.length+' samples'))
     }
     if(!e.reason){
       const count=i=>report.spans[i].samples.length
       reason.append(node('small',count(e.before_span)+' / '+count(e.after_span)+' samples'))
     }
     const decision=decisions.get(e.event)
     if(decision){
       const who=id=>team.find(p=>p.uid===id)?.name||'unknown'
       reason.append(node('small',decision.outcome==='gain'?'Reviewed · Last touch by '+who(decision.lastPlayer)+
         (journal?' · Collected by ':' · Won by ')+who(decision.collector)+(decision.challenger?' · Challenged by '+who(decision.challenger):''):'Reviewed · '+decision.outcome))
     }
     const review=node('button',decision?.outcome||'Review')
     review.onclick=()=>editEvent(e)
     reason.append(node('br',''),review)
     row.append(cell,participant(e.previous_team,actor.losses,e.event,'losses'),participant(e.team,actor.gains,e.event,'gains'),reason)
     body.append(row)
   }
 }
 el('controlFilter').onchange=listControl
 listControl()
}
