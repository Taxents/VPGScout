// The shortlist and direct links address immutable fixture-local moment IDs.
// The UI can select a candidate. It cannot turn a candidate into a player grade.
(()=>{
 const tactics=data.tactics||{},moments=tactics.moments||[],byId=new Map(data.players.map(p=>[p.uid,p]))
 const teams=[m.home_team,m.away_team],mapped=[0,1].includes(tactics.orientation)
 const source={handle:'exact overhead name',broadcast:'broadcast caption',shirt:'shirt name',
  text:'on-screen text',joint:'name and marker',controller:'controller marker',
  calibrated:'calibrated marker colour',nickname:'short name',nickname_marker:'marker learned from a short name'}
 const sideFor=e=>mapped&&e.side!=null?e.side^tactics.orientation:null
 const clubFor=e=>e.kind==='finish'?teams[e.scoring]:e.side==null?'Both teams':mapped?teams[sideFor(e)]:e.side?'Coral':'Mint'
 const selectedPlayer=()=>byId.get(Number($('roster').value))
 const playerName=e=>byId.get(e.person?.uid)?.username
 const clock=e=>e.clock==null?stamp(e.start):String(Math.floor(e.clock/60)).padStart(2,'0')+':'+String(e.clock%60).padStart(2,'0')
 const make=(tag,label)=>{const box=document.createElement(tag);box.textContent=label??'';return box}
 const typeFor=kind=>kind+'Mode'
 const phaseOrder=['Goals','On the ball','Off the ball','Transition','Defending','Link-up','Aerial ball','Restarts','Team shape']
 let scope='',rows=[],current=null,results=[],overview=true,lastId=null
 __SHEET__
 function setStats(box,stats){
  $(box).replaceChildren()
  for(const [label,value] of Object.entries(stats)){
   if(value==null)continue
   const c=make('div');c.append(make('small',label),make('strong',value));$(box).append(c)
  }
 }
 function filterLineup(explicit){
  const q=$('query').value.toLowerCase().trim(),old=Number($('roster').value)
  const list=data.players.filter(p=>[p.uid,p.username,p.club,...(data.lobby[p.uid]||[]).map(entry=>entry.alias)].some(v=>String(v||'').toLowerCase().includes(q)))
  $('roster').replaceChildren(...list.map(p=>new Option(p.username+' · '+p.position,p.uid)))
  $('roster').disabled=!list.length
  if(list.some(p=>p.uid===(explicit||old)))$('roster').value=String(explicit||old)
 }
 function summary(){
  const p=selectedPlayer(),personal=scope==='player',side=['home','away'].indexOf(scope)
  const q=side>=0&&mapped?tactics.teams.find(v=>v.side===(side^tactics.orientation)):null
  const diagrams=(data.diagrams||[]).filter(s=>s.side===side&&s.shape)
  const shapes=[...new Set(diagrams.map(s=>s.shape))].join(' / ')
  const count=rows.length
  $('playerDetails').hidden=$('playerEvidence').hidden=!personal||!p
  if(!personal||!p)$('stats').replaceChildren()
  $('overview').replaceChildren()
  if(personal){
   $('subject').textContent=p?.username||'No matching player'
   if(!p){$('name').textContent='Use a fixture participant, club or VPG ID.';return}
   const lobby=[...new Set((data.lobby[p.uid]||[]).map(a=>a.role))].join(' / ')
   const setup=[...new Set((data.diagrams||[]).flatMap(d=>d.positions.filter(a=>a.candidate===p.uid&&['badge','exact'].includes(a.match)).map(a=>a.lane)))].join(' / ')
   $('name').textContent=p.club+' · '+p.position+(lobby?' · '+lobby+' in lobby':setup?' · '+setup+' in setup':'')+' · VPG '+p.uid
   setStats('historical',{'Current role index':p.vpg_index,'Role profile':p.playstyle_tag,'Graded games':p.total_apps,'Confidence':p.confidence_tier})
   const clips=tactics.profiles?.[p.uid]?.counts?.observed??0
   const reported=p.grade_only?{'VPG rating':p.rating,'Actions':'Unavailable'}:p.reported?{'VPG rating':p.rating,Goals:p.goals,Assists:p.assists,Passes:p.passes,Tackles:p.tackles,Shots:p.shots,Saves:p.saves}:{'VPG stats':p.evidence||'Unavailable'}
   setStats('stats',{...reported,'Candidate actions':clips})
  }else if(side>=0){
   const team=data.players.filter(p=>p.club===teams[side])
   $('subject').textContent=teams[side]
   $('name').textContent=team.filter(p=>p.reported&&!p.grade_only).length+' of '+team.length+' with action data'+(shapes?' · Setup '+shapes:'')
   setStats('overview',{'Team moments':mapped?count:null,'Tracked exchanges':q?.transfer_count,'Combinations':q?.chains,'Longest chain':q?.longest? q.longest+' passes':null,'Unresolved plays':q?.loss?.unknown})
  }else{
   $('subject').textContent='Both teams'
   $('name').textContent='Observed play · Numbers cover supported sequences only'
   const sum=fn=>tactics.teams?.reduce((total,team)=>total+fn(team),0)
   setStats('overview',{'Video moments':count,'Team exchanges':sum(v=>v.transfer_count),
     'Changes of side':sum(v=>v.loss.lost),'Unresolved plays':sum(v=>v.loss.unknown),
     'Ball flights':moments.filter(e=>e.kind==='flight').length})
  }
 }
 function resetStage(){
  selectedAction=null;stopAt=freezeAt=null;marks=[];pending=null;$('instruction').value='';pause()
  $('connected').hidden=$('refocus').hidden=true
  $('replayMoment').disabled=true;$('momentClock').textContent=$('proof').textContent=''
  $('scene').textContent='Match overview';$('cue').textContent='Choose a sequence to inspect the relevant positions.'
  seek(Math.max(0,F.findIndex(f=>f.live&&f.ball&&f.ball[2]!==7)))
  if(attached)V.pause()
 }
 function cancelMoment(){
  if(!current)return
  $('moments').querySelector('[aria-current=true]')?.removeAttribute('aria-current')
  current=null;$('connected').hidden=$('refocus').hidden=true
  $('steps').replaceChildren();$('stepNote').textContent=''
  $('momentClock').textContent=$('proof').textContent=''
  $('scene').textContent='Sequence review'
  $('replayMoment').disabled=true
 }
 function playWindow(e){
  let a=e.start,b=e.end-1
  while(a>Math.max(0,e.start-2*H)&&!F[a].cut&&F[a-1].live&&!F[a-1].stop)a--
  while(b<Math.min(end,e.end+2*H-1)&&!F[b+1].cut&&F[b+1].live&&!F[b+1].stop)b++
  return [a,b]
 }
 function showMoment(e,autoplay=false,scroll=false){
  if(!e)return
  const [a,b]=playWindow(e)
  pause();marks=[];pending=null;$('instruction').value='';stopAt=freezeAt=null
  $('moments').querySelector('[aria-current=true]')?.removeAttribute('aria-current')
  const active=$('moment-'+e.id)
  active?.setAttribute('aria-current','true')
  if(scroll&&active)$('moments').scrollTop=active.offsetTop-$('moments').firstChild.offsetTop
  current=e
  lastId=e.id
  selectedAction={...e,review_end:e.end,windowStart:a,windowEnd:b,observation:true}
  $('scene').textContent=e.title
  $('momentClock').textContent=e.clock==null?'VOD '+clock(e):'Game ~'+clock(e)
  $('cue').textContent=e.detail
  const person=playerName(e)
  $('refocus').hidden=!(person&&mapped)
  $('refocus').textContent=scope==='player'?'See team context':'See player'
  $('refocus').onclick=()=>start(scope==='player'?(sideFor(e)?'away':'home'):'player',e.person?.uid,e.id)
  const joint=e.related??e.later_goal
  $('connected').hidden=!Number.isInteger(joint)
  $('connected').textContent=e.kind==='finish'?'Review earlier play':'Follow to goal'
  $('connected').onclick=()=>{
   if(Number.isInteger(joint))start(rows.some(n=>n.id===joint)?scope:'match',selectedPlayer()?.uid,joint)
  }
  $('proof').textContent=person?'Possible '+person+' · '+(source[e.person.source]||'visual cue')+(e.context?' near the action':'')+' · Check the source before attribution.':e.kind==='flight'?'Flight height is estimated. A change of direction alone cannot identify a touch.':clubFor(e)+(e.kind==='combination'?' · The marker follows each control.':' · Individual identity unresolved.')
  const record=person&&tactics.details?.[e.person.uid]?.actions.find(r=>r.id===e.id)
  const steps=[...(e.steps||[])]
  if(record){
   const proof=record.proof,dt=proof.offset
   const when=dt===0?'at the action':(Math.abs(dt)/H).toFixed(2)+' s '+(dt<0?'before':'after')+' the action'
   $('proof').textContent='Possible '+person+' · '+(source[proof.cue]||'visual cue')+' '+when+' · '+proof.readings+' readings on this track. Check the original footage.'
   const cueAt=record.at+dt
   if(dt&&cueAt>=a&&cueAt<=b)steps.push({at:cueAt,label:'Identity cue',note:'Nearest supporting '+(source[proof.cue]||'cue')+' '+when+'. The identity is provisional.'})
   if(record.partner&&byId.has(record.partner)){
    $('proof').textContent+=' Possible next teammate · '+byId.get(record.partner).username+' ('+(source[record.partnerCue]||'visual cue')+').'
   }
  }
  if(e.positionUid){
   const u=byId.get(e.positionUid)
   $('proof').textContent='Possible '+u.username+' · '+(source[e.positionCue]||'visual cue')+' on the selected frame. Highlighted at another player’s control.'
   $('refocus').hidden=false
   $('refocus').textContent='See player'
   $('refocus').onclick=()=>start('player',e.positionUid)
  }
  $('replayMoment').disabled=false
  if(e.kind==='finish')$('proof').textContent=teams[e.scoring]+' · Score change verified · Finish time estimated · Scorer unconfirmed'
  if(e.kind==='shape')$('proof').textContent=clubFor(e)+' · Positions at one real control near the typical shape'
  if(['throw_in','corner'].includes(e.kind))$('proof').textContent='Restart inferred from the setup and ball path · Taker unconfirmed'
  const spell=data.control?.spells[e.spell]
  const at=e.at??Math.min(e.end-1,Math.max(e.start,spell?.last??e.start))
  $('steps').replaceChildren();$('stepNote').textContent=''
  for(const s of steps){
   const btn=make('button',s.label)
   const fact=e.separation?.find(p=>p.at===s.at)
   if(fact){
    btn.append(make('span',' · '+fact.gap+' m'))
    btn.classList.toggle('tight',fact.tight)
    btn.classList.add('separation')
   }
   btn.title=s.note
   btn.onclick=()=>{
    pause();freezeAt=null;stopAt=b;seek(s.at)
    $('stepNote').textContent=s.note
    for (const n of $('steps').children)n.setAttribute('aria-pressed',String(n===btn))
   }
   $('steps').append(btn)
  }
  seek(autoplay?a:at)
  stopAt=b
  if(autoplay){freezeAt=$('freeze').checked?at:null;play()}
 }
 function route(){
  const prefix=scope==='player'?'u'+($('roster').value||''):scope
  const recruit=$('recruit')
  if(recruit){
   const person=current?.positionUid&&!overview?byId.get(current.positionUid):scope==='player'?selectedPlayer():null
   const role=person?.position
   const group=({RB:'FB',LB:'FB',RM:'WM',LM:'WM',LWB:'WB',RWB:'WB',CF:'FW',RF:'FW',LF:'FW',RW:'W',LW:'W'})[role]||role
   recruit.hash=person?'p'+person.uid+(group?'/'+encodeURIComponent(group):''):''
   recruit.textContent=person?'Scouting profile':'Scouting directory'
  }
  const hash='#'+prefix+(!overview&&current?'/m'+current.id+(current.positionUid?'/p'+current.positionUid:''):'')
  if(location.hash!==hash)history.replaceState(null,'',hash)
 }
 function drawResults(preferred){
  if(overview)return
  cancelMoment()
  const phase=$('phase').value,q=$('findMoment').value.toLowerCase().trim()
  results=rows.filter(e=>(!phase||e.phase===phase||e.tags?.includes(phase))&&(!q||[e.title,e.detail,clubFor(e),playerName(e),clock(e),stamp(e.start),...(e.tags||[])].join(' ').toLowerCase().includes(q)))
  if($('order').value==='key')results.sort((a,b)=>b.priority-a.priority||a.start-b.start)
  $('tally').textContent=results.length===rows.length?results.length:results.length+' of '+rows.length
  const frag=document.createDocumentFragment()
  results.forEach(e=>{
   const btn=make('button'),box=make('span'),cue=playerName(e)
   btn.id='moment-'+e.id
   const t=make('time',clock(e))
   t.title=(e.clock!=null?'Approximate match clock · ':'')+'VOD '+stamp(e.start)
   box.append(make('strong',e.title),make('small',e.phase+(scope==='player'?'':cue?' · '+cue+'?':' · '+clubFor(e))))
   btn.append(t,box)
   btn.onclick=()=>{showMoment(e,true);route();if(matchMedia('(max-width:790px)').matches)$('stage').scrollIntoView({block:'nearest'})}
   frag.append(btn)
  })
  $('moments').replaceChildren(frag)
  $('nothing').hidden=!!results.length
  if(results.length){
   const chosen=results.find(e=>e.id===preferred)||results[0]
   showMoment(chosen,false,true)
  }else{
   resetStage()
   const personal=scope==='player',p=selectedPlayer(),hasFilter=!!rows.length
   $('nothing').textContent=hasFilter?'No sequences match these filters.':personal&&!p?'No players found.':personal?'No sequence could be linked to this player with enough supporting evidence.':scope!=='match'&&!mapped?'Team colours could not be tied to the fixture with enough confidence.':'No tactical index is available for this report. Use the sequence checks below.'
   const action=make('button',hasFilter?'Clear filters':personal&&!p?'Clear search':personal&&mapped?'View team play':'View match patterns')
   action.onclick=()=>{
    if(hasFilter){$('findMoment').value=$('phase').value='';drawResults();return}
    if(personal&&!p){$('query').value='';start('player');return}
    if(personal&&mapped){start(teams.indexOf(p.club)===1?'away':'home');return}
    if(scope!=='match'&&moments.length){start('match');return}
    $('analysisTools').open=true;$('events').focus();choose()
   }
   $('nothing').append(action)
  }
  route()
 }
 function changeView(report,preferred,push=false){
  if(push&&overview!==report)history.pushState(null,'',location.hash)
  overview=report
  document.body.classList.toggle('viewSummary',report)
  $('scoutTab').setAttribute('aria-pressed',String(report))
  $('playsTab').setAttribute('aria-pressed',String(!report))
  $('playsTab').textContent='Sequences · '+rows.length
  $('scoutingSheet').hidden=!report
  $('workbench').hidden=report
  $('sampleHint').textContent=report?(scope==='player'?'Candidate links only · Video observations do not change the VPG rating.':'Observed examples only · Distances are estimates.'):'Select a play to inspect its evidence and source time.'
  if(report){
   pause();cancelMoment();selectedAction=null;stopAt=freezeAt=null
   $('moments').replaceChildren();$('tally').textContent=rows.length
   $('steps').replaceChildren();$('proof').textContent=$('stepNote').textContent=''
   for(const el of document.querySelectorAll('main>details:not(#playerDetails)'))el.open=false
   renderSheet()
   route()
  }else{
   $('playerDetails').open=false
   drawResults(preferred)
  }
 }
 function openClip(e){
  if(!e)return
  $('phase').value=$('findMoment').value=''
  if(rows.some(r=>r.id===e.id))changeView(false,e.id,true)
  else start('match',undefined,e.id)
  $('playsTab').focus({preventScroll:true})
  if($('stage').getBoundingClientRect().top<40||innerWidth<790)$('reportTabs').scrollIntoView({block:'start'})
 }
 function start(mode,id,preferred,fromQuery=false){
  scope=mode
  const side=['home','away'].indexOf(scope)
  if(!fromQuery)$('query').value=side>=0?teams[side]:''
  filterLineup(id)
  if(side>=0){
   const members=data.players.filter(p=>p.club===teams[side])
   $('roster').replaceChildren(...members.map(p=>new Option(p.username+' · '+p.position,p.uid)))
   $('roster').disabled=!members.length
  }
  profile()
  for(const key of ['player','home','away','match'])$(typeFor(key)).setAttribute('aria-pressed',String(key===scope))
  const uid=selectedPlayer()?.uid
  rows=moments.filter(e=>scope==='player'?!!uid&&e.person?.uid===uid:scope==='match'||e.kind==='finish'||sideFor(e)===side)
  lastId=null
  $('findMoment').value=''
  $('phase').replaceChildren(new Option('All phases',''),...phaseOrder.flatMap(k=>{
   const n=rows.filter(e=>e.phase===k).length
   return n?[new Option(k+' ('+n+')',k)]:[]
  }))
  const tags=rows.flatMap(e=>e.tags||[])
  if(tags.length){
   const group=make('optgroup')
   group.label='At control and release'
   for(const key of [...new Set(tags)].sort())group.append(new Option(key+' ('+tags.filter(k=>k===key).length+')',key))
   $('phase').append(group)
  }
  summary();changeView(!rows.some(e=>e.id===preferred),preferred)
 }
 function init(){
  const parsed=/^#(u(\d+)|home|away|match)(?:\/m(\d+)(?:\/p(\d+))?)?$/.exec(location.hash)
  const id=Number(parsed?.[2]),pref=Number(parsed?.[3])
  if(parsed?.[2]&&!byId.has(id)){$('query').value=String(id);start('player',id,pref,true)}
  else start(parsed?.[2]?'player':parsed?.[1]||'match',id,pref)
  if(parsed?.[1]==='match'&&parsed[4]&&current?.id===pref){
   const uid=Number(parsed[4]),person=byId.get(uid)
   const view=tactics.details?.[uid]?.positions.find(r=>r.id===pref)
   if(!person||!view||view.slot==null||view.carrierSlot!==current.slot||view.at<current.start||view.at>=current.end)return
   const a=Math.max(view.first,current.start),b=Math.min(view.last+1,current.end)
   const detail=(view.phase==='support'?'Teammate':'Opponent')+' gained control '+view.separation+' m from the marked player. The gold marker follows the candidate only over the linked readings.'
   const linked={...current,title:'Off-ball position',person:null,positionUid:uid,positionCue:view.cue,
     at:view.at,clock:view.clock,detail,focus:[[a,b,view.slot,0],[a,b,view.carrierSlot,1]],
     steps:[{at:view.at,label:'First control',note:detail}],separation:[]}
   showMoment(linked);route()
  }
 }
 $('homeMode').textContent=m.home_team;$('awayMode').textContent=m.away_team
 $('scoutTab').onclick=()=>{if(!overview)changeView(true)}
 $('playsTab').onclick=()=>{if(overview)changeView(false,lastId,true)}
 $('trackingRate').textContent=rate(quality.complete)+' of active play tracked including estimates'
 const names=mapped?[teams[tactics.orientation],teams[tactics.orientation^1]]:['Mint team','Coral team']
 $('teamKey').textContent=mapped?names[0]+' in mint · '+names[1]+' in coral. Team colours are inferred from the footage.':'Team colours are unassigned.'
 for(const [label,colour] of [[names[0],'#75e5c7'],[names[1],'#ff948b'],['Ball','#fff'],['Focus','#ffd37c']]){
  const item=make('span'),icon=make('i')
  icon.style.background=colour;item.append(icon,document.createTextNode(label));$('legend').append(item)
 }
 $('legend').append(make('span','Hollow = estimated · ? = weak'))
 for(const mode of ['player','home','away','match'])$(typeFor(mode)).onclick=()=>{
  const uid=selectedPlayer()?.uid
  start(mode,mode==='player'?uid:undefined)
 }
 $('query').oninput=()=>start('player',undefined,undefined,true)
 $('roster').onchange=()=>start('player',Number($('roster').value),undefined,true)
 $('phase').onchange=()=>drawResults(current?.id)
 $('order').onchange=()=>drawResults(current?.id)
 $('findMoment').oninput=()=>drawResults(current?.id)
 $('moments').onkeydown=ev=>{
  if(!['ArrowDown','ArrowUp'].includes(ev.key)||!results.length)return
  ev.preventDefault()
  const i=results.indexOf(current)+(ev.key==='ArrowDown'?1:-1)
  const item=results[Math.max(0,Math.min(results.length-1,i))]
  showMoment(item);$('moment-'+item.id).focus();route()
 }
 $('replayMoment').onclick=()=>showMoment(current,true)
 const clearStep=()=>{
  $('stepNote').textContent=''
  for(const n of $('steps').children)n.removeAttribute('aria-pressed')
 }
 $('play').addEventListener('click',clearStep)
 $('seek').addEventListener('input',()=>{
  clearStep()
  if(current&&(t<selectedAction.windowStart||t>selectedAction.windowEnd)){
   cancelMoment();selectedAction=null;$('scene').textContent='Match timeline';$('cue').textContent='';route();draw(t)
  }
 })
 for(const id of ['analysisTools','playerDetails','reviewBox']){
  $(id).addEventListener('click',ev=>{
   if(ev.target.closest('button')&&current&&!selectedAction?.observation){cancelMoment();route()}
  })
 }
 $('events').addEventListener('change',()=>{cancelMoment();route()})
 $('inspect').addEventListener('click',()=>{cancelMoment();selectedAction=null;$('cue').textContent='Weak tracking interval';route();draw(t)})
 window.addEventListener('hashchange',init)
 init()
})()
