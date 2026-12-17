// A snapshot is self-contained. Links retain their pinned match revisions.
;(()=>{
 const fixtures=data.fixtures,video=data.videos||{},subjects=new Map(),peers=new Map()
 const slots={left:null,right:null},labels=data.fields.map(k=>k.replace('_made',''))
 const older=(a,b)=>b.date.localeCompare(a.date)||b.id-a.id
 const number=n=>n==null?'–':n.toLocaleString('en-GB',{maximumFractionDigits:2})
 const single=(n,noun)=>number(n)+' '+(n===1?noun:noun.endsWith('match')?noun+'es':noun==='entry'?'entries':noun==='opportunity'?'opportunities':noun+'s')
 const storeKey='siege.shortlist.v1'
 const help={
  GK:'Under pressure, does the first pass give a teammate time to turn?',
  CB:'When a defender steps out, who covers the central lane and who protects the runner?',
  CDM:'After an intervention, can the player secure the ball and find the next outlet?',
  FB:'After supporting the wide player, can the fullback recover the inside lane?',
  WB:'When the opposing wide player steps out, does the runner go in behind?',
  WM:'When the flank opens, does the player run beyond the line or keep offering to feet?',
  W:'After drawing the fullback wide, can the winger connect with the inside runner?',
  ST:'Can the forward hold up a direct ball until support arrives?',
  FW:'When the forward drops to link play, does a teammate take over the run in behind?',
  CM:'When the first passing lane closes, does the player offer another angle?',
  CAM:'Can the player turn between the lines or release a third runner under pressure?'
 }
 function el(root,tag,text,klass=''){
  const e=document.createElement(tag);e.className=klass;e.textContent=text??'';root.append(e);return e
 }
 function action(root,label,fn,klass=''){
  const e=el(root,'button',label,klass);e.onclick=fn;return e
 }
 function link(root,text,href,cls=''){
  const a=el(root,'a',text,cls);a.href=href;return a
 }
 function reportUrl(f,fragment){
  return '../scouting-evidence/'+f.id+'/history/'+f.report+'/index.html#'+fragment
 }
 function add(key,title,alias,row){
  const player=key[0]==='p'
  if(!subjects.has(key))subjects.set(key,{key,title,player,aliases:new Set(),rows:[],roles:new Map()})
  const s=subjects.get(key)
  s.aliases.add(alias);s.rows.push(row)
  if(player){
   if(!s.roles.has(row.role))s.roles.set(row.role,[])
   s.roles.get(row.role).push(row)
  }
  for(const a of row.clip?.aliases||[])s.aliases.add(a)
 }
 for(const f of Object.values(fixtures).sort(older)){
  f.clubs.forEach((slug,i)=>add('c'+slug,f.names[i],f.names[i],{
   f,i,clip:video[f.id]?.clubs[i],fragment:i?'away':'home'
  }))
 }
 for(const [uid,name,id,i,role,stats,status] of data.players.sort((a,b)=>older(fixtures[a[2]],fixtures[b[2]]))){
  const f=fixtures[id]
  const position=role||'Unknown'
  const [listed,grade]=f.lineup?.[uid]||[null,null]
  add('p'+uid,name,name,{f,i,role:position,listed,grade,stats,status,clip:video[id]?.players[uid],fragment:'u'+uid})
  if(stats){
   if(!peers.has(position))peers.set(position,labels.map(()=>({n:0,sum:0})))
   stats.forEach((n,j)=>{if(Number.isFinite(n)){const v=peers.get(position)[j];v.n++;v.sum+=n}})
  }
 }
 const playCount=r=>r.clip?.sample?.observed??r.clip?.count??0
 function profile(rows){
  const reports=rows.filter(r=>r.f.report)
  const metrics=labels.map((label,j)=>{
   const a=rows.map(r=>r.stats?.[j]).filter(Number.isFinite).sort((a,b)=>a-b),n=a.length
   const total=a.reduce((s,v)=>s+v,0)
   const peersForRole=peers.get(rows[0]?.role)?.[j]
   const peerN=(peersForRole?.n||0)-n
   return {label,n,total,mean:n?total/n:null,median:n?(a[(n-1)>>1]+a[n>>1])/2:null,
    benchmark:peerN>=20?(peersForRole.sum-total)/peerN:null,peerN}
  })
  return {rows,metrics,reports,n:rows.filter(r=>r.stats).length,
   count:reports.reduce((acc,r)=>acc+playCount(r),0),latest:reports[0]?.f.date||''}
 }
 for(const s of subjects.values()){
  s.keywords=[s.title,s.key.slice(1),...s.aliases,...new Set(s.rows.map(r=>r.f.names[r.i]))].join(' ').toLowerCase()
  s.overview=profile(s.rows)
  for(const [role,rows] of s.roles){
   const view=profile(rows)
   view.record=data.roles?.[s.key.slice(1)]?.[role]
   s.roles.set(role,view)
  }
  const sorted=[...s.roles].sort((a,b)=>b[1].n-a[1].n||b[1].rows.length-a[1].rows.length)
  s.primary=sorted[0]?.[0]
 }
 const people=[...subjects.values()].filter(s=>s.player)
 const videos=Object.values(video)
 const patterns=new Set()
 for(const v of videos)for(const club of v.clubs)for(const title of Object.keys(club.plays||{}))patterns.add(title)
 const questionGroup=el($('pattern'),'optgroup')
 questionGroup.label='Role situations'
 const playsGroup=el($('pattern'),'optgroup')
 playsGroup.label='Play labels'
 for(const title of [...patterns].sort())playsGroup.append(new Option(title,title))
 const selectedQuestion=()=>$('pattern').value.startsWith('?')?$('pattern').value.slice(1):''
 const selectedPlay=()=>selectedQuestion()?'':$('pattern').value
 function questionsFor(v){
  if(v.questions)return v.questions
  const {actions,positions}=videoExamples(v)
  v.questions=new Map(roleSituations(v.rows[0].role,actions,positions).map(q=>{
   q.games=new Set(q.known.map(a=>a.r.f.id)).size
   q.repeats=new Set(q.known.filter(q.event).map(a=>a.r.f.id)).size
   return [q.label,q]
  }))
  return v.questions
 }
 function questionChoices(){
  const role=$('roleFilter').value,was=$('pattern').value
  const options=new Set()
  if(role)for(const person of people){
   const v=person.roles.get(role)
   if(v?.reports.length)for(const label of questionsFor(v).keys())options.add(label)
  }
  questionGroup.replaceChildren()
  questionGroup.hidden=!options.size
  for(const name of [...options].sort())questionGroup.append(new Option(name,'?'+name))
  if([...$('pattern').options].some(opt=>opt.value===was))$('pattern').value=was
  else $('pattern').value=''
 }
 $('pattern').hidden=!patterns.size&&!videos.length
 const examples=(view,title)=>view.reports.reduce((n,r)=>n+(r.clip?.plays?.[title]?.count||0),0)
 const games=(view,title)=>view.reports.filter(r=>title?r.clip?.plays?.[title]?.count:r.clip?.count).length
 $('stamp').textContent=number(people.length)+' players · '+number(subjects.size-people.length)+' teams · '+single(videos.length,'video report')+' · '+data.observed.slice(0,10)
 $('method').textContent=number(Object.keys(fixtures).length)+' completed fixtures · '+number(data.players.length)+' linked appearances · '+number(data.players.filter(r=>r[5]).length)+' with reported stats · '+number(videos.reduce((s,v)=>s+v.moments,0))+' indexed video moments. Recorded '+data.observed.slice(0,19).replace('T',' ')+' UTC.'
 $('limitations').textContent=data.sample==='fixture-role-v3'?'Withheld from action averages · '+Object.entries(data.withheld).map(([k,v])=>number(v)+' '+k).join(' · ')+'. Grade-only rows have no reliably populated action fields. Role means exclude the selected account.':'Legacy snapshot. The reporting and role rules were different when these records were captured.'
 $('audit').textContent=data.audit.length?data.audit.filter(a=>a.correct).length+' of '+data.audit.length+' first forecasts matched the subsequently reported formation.':'No earlier forecasts have a matching result yet.'
 for(const a of data.audit)el($('results'),'p',a.club+' #'+a.id+' · '+a.asof+' · '+a.predicted+' forecast · '+a.actual+' reported · '+a.model)
 for(const role of [...peers.keys()].sort())$('roleFilter').add(new Option(role,role))
 let notes=new Map(),type='all',results=[],shown=0
 const drafts=new Map()
 function readNotes(input){
  if(!Array.isArray(input)||input.length>5000)throw Error('Bad shortlist')
  const entries=new Map()
  for(const pair of input){
   if(!Array.isArray(pair)||pair.length!==2)throw Error('Bad entry')
   const [key,v]=pair
   if(typeof key!=='string'||!['p','c'].includes(key[0])||typeof v?.note!=='string'||v.note.length>32000)throw Error('Bad note')
   entries.set(key,{name:String(v.name??''),role:typeof v.role==='string'?v.role:undefined,note:v.note,
        snapshot:String(v.snapshot||''),question:String(v.question||'')})
  }
  return entries
 }
 try{notes=readNotes(JSON.parse(localStorage.getItem(storeKey)||'[]'))}catch{$('message').textContent='Saved notes could not be read. Export this session before closing.'}
 function shortlist(){
  $('list').replaceChildren()
  for(const [k,v] of notes)if(subjects.has(k))$('list').add(new Option(subjects.get(k).title+(v.role?' · '+v.role:''),k))
  $('open').disabled=!$('list').length
  if(!$('list').length)$('list').add(new Option('Shortlist empty',''))
  $('save').disabled=!notes.size
 }
 function persist(text){
  shortlist()
  try{localStorage.setItem(storeKey,JSON.stringify([...notes]));$('message').textContent=text}
  catch{$('message').textContent='Storage unavailable. Export notes before closing.'}
 }
 $('import').onclick=()=>$('load').click()
 $('load').onchange=async()=>{
  const file=$('load').files[0];if(!file)return
  try{
   if(file.size>5e6)throw Error('Too large')
   const incoming=readNotes(JSON.parse(await file.text()))
   let count=0
   for(const [k,v] of incoming)if(!notes.has(k)&&subjects.has(k)){notes.set(k,v);count++}
   persist('Imported '+single(count,'entry')+'. Existing notes were preserved.')
  }catch{$('message').textContent='Could not read this shortlist. Choose a Siege Studio JSON export under 5 MB.'}
  $('load').value=''
 }
 $('save').onclick=()=>{
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify([...notes])],{type:'application/json'}))
  a.download='siege-shortlist.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
 }
 function updateTypes(k){
  type=k
  for(const name of ['all','people','clubs'])$(name).setAttribute('aria-pressed',String(name===type))
  const club=type==='clubs'
  $('roleFilter').disabled=$('minimum').disabled=club
  for(const opt of $('video').options){
   opt.disabled=club&&['contact','text','position','outcome'].includes(opt.value)
   if(opt.disabled&&opt.selected)$('video').value=''
  }
  if(club){$('roleFilter').value='';$('minimum').value='0'}
  sortChoices()
 }
 function sortChoices(){
  questionChoices()
  const old=$('sort').value
  $('sort').replaceChildren(new Option('Video first','video'),new Option('Name','name'),new Option('Sample size','size'))
  if($('roleFilter').value)$('sort').add(new Option('VPG grade','grade'))
  if($('roleFilter').value)labels.forEach((label,i)=>{
   if(peers.get($('roleFilter').value)?.[i].n)$('sort').add(new Option(label[0].toUpperCase()+label.slice(1)+' / game',String(i)))
  })
  if([...$('sort').options].some(opt=>opt.value===old))$('sort').value=old
 }
 function search(){
  const q=$('search').value.toLowerCase().trim(),role=$('roleFilter').value,min=Number($('minimum').value)
  const question=selectedQuestion()
  if(question)$('video').value=''
  else $('response').value='measured'
  $('video').hidden=!!question
  $('response').hidden=!question
  $('questionHint').hidden=!question
  const response=$('response').value
  const mode=$('video').value,sort=$('sort').value,metric=/^\d+$/.test(sort)?+sort:null
  const field=sort==='grade'?'grade':metric!==null?labels[metric]:null
  $('fieldCoverage').hidden=!field
  if(!field)$('band').value=''
  const band=$('band').value
  if(field)$('fieldRule').textContent=(field==='grade'?'VPG grades':field[0].toUpperCase()+field.slice(1))+
   (band.startsWith('keep-')?' · 6+ reports. Still in this quarter after removing any one game.':
    band?' · 5+ per player and 10+ peers.':' · Sample filter uses reports with this field.')
  const listing=[],pattern=selectedPlay()
  const eligible=v=>(field?(v.record?.metrics?.[field]?.n||0)>=Math.max(1,min):v.n>=min)&&(!mode||v.reports.length)
   &&(mode!=='moments'||v.count)&&(!pattern||examples(v,pattern))
   &&(mode!=='repeat'||games(v,pattern)>=2)
   &&(mode!=='position'||v.reports.some(r=>r.clip?.detail?.positions?.length))
   &&(mode!=='text'||v.reports.some(r=>r.clip?.detail?.actions.some(a=>a.proof.textAt&&(!pattern||a.title===pattern||a.tags?.includes(pattern)))))
   &&(mode!=='contact'||v.reports.some(r=>r.clip?.detail?.actions.some(a=>a.proof.offset===0&&(!pattern||a.title===pattern||a.tags?.includes(pattern)))))
   &&(mode!=='outcome'||v.reports.filter(r=>r.clip?.detail?.actions.some(a=>a.group==='control'&&a.outcome!=='unclear'&&(!pattern||a.title===pattern||a.tags?.includes(pattern)))).length>=2)
  for(const s of subjects.values()){
   if(type==='clubs'&&s.player||type==='people'&&!s.player||!s.player&&(role||min))continue
   if(q&&(/^\d+$/.test(q)?s.key!=='p'+q:!s.keywords.includes(q)))continue
   // Apply sample, action and VOD requirements to the same registered role.
   const candidateRole=role||(s.player&&(pattern||min||mode)?
     [...s.roles].filter(([,v])=>eligible(v)).sort((a,b)=>examples(b[1],pattern)-examples(a[1],pattern)||b[1].n-a[1].n)[0]?.[0]:s.primary)
   if(s.player&&(role||pattern||min||mode)&&!candidateRole)continue
   const view=candidateRole?s.roles.get(candidateRole):s.overview
   if(!view||!eligible(view))continue
   const situation=question&&view.reports.length?questionsFor(view).get(question):null
   if(question&&(!situation||!(response==='repeated'?situation.repeats>=2:
        response==='observed'?situation.n>0:response==='different'?situation.known.length>situation.n:
        response==='unclear'?situation.rows.length>situation.known.length:situation.known.length>0)))continue
   const stat=field?view.record?.metrics?.[field]:null
   const pct=stat?.rank?.percentile
   if(band&&(pct==null||band==='upper'&&pct<75||band==='lower'&&pct>25))continue
   if(band.startsWith('keep-')&&stat?.rank?.stable!==band.slice(5))continue
   listing.push({s,view,candidateRole,field,stat,situation,match:!q?0:s.title.toLowerCase()===q||[...s.aliases].some(a=>a.toLowerCase()===q)?2:s.title.toLowerCase().startsWith(q)?1:0})
  }
  listing.sort((a,b)=>{
   const left=a.view,right=b.view
   const size=x=>x.s.player?x.view.n:x.view.rows.length
   const score=question&&sort==='video'?b.situation.games-a.situation.games||b.situation.known.length-a.situation.known.length:
    field?b.stat.total/b.stat.n-a.stat.total/a.stat.n||b.stat.n-a.stat.n:
    sort==='size'?size(b)-size(a):sort==='video'?(pattern?games(right,pattern)-games(left,pattern)||examples(right,pattern)-examples(left,pattern):0)||right.latest.localeCompare(left.latest)||right.count-left.count:0
   return b.match-a.match||score||a.s.title.localeCompare(b.s.title)||a.s.key.localeCompare(b.s.key)
  })
  results=listing;shown=0
  if(question)$('questionHint').textContent=listing.length?'Provisional · '+listing[0].situation.unit+'. Counts use measured matches.':'No evidence meets these filters. Try another response.'
  $('matches').replaceChildren()
  $('matches').scrollTop=0
  $('info').textContent=single(results.length,'result')
  $('second').disabled=!results.length
  if(!results.length)el($('matches'),'p','No matches. Check the ID or clear the filters.')
  appendRows()
 }
 function markSelection(){
  for(const n of $('matches').children)n.setAttribute('aria-current',String(n.dataset.key===slots.left?.key&&n.dataset.key!==undefined))
 }
 function appendRows(){
  $('more')?.remove()
  const pattern=selectedPlay()
  const frag=document.createDocumentFragment()
  for(const {s,view,candidateRole:role,stat,field,situation:q} of results.slice(shown,shown+36)){
   const r=el(frag,'div','','result');r.dataset.key=s.key
   const btn=action(r,'',()=>select('left',s.key,role,true))
   const label=s.player?s.title+' · '+(role||s.primary):s.title
   el(btn,'strong',label)
   const count=stat?single(stat.n,'report'):s.player?single(view.n,'action report'):single(view.rows.length,'fixture')
   const extra=stat?number(stat.total/stat.n)+' '+(field==='grade'?'VPG':field)+(stat.rank?' · P'+stat.rank.percentile:'')+' · ':''
   const more=pattern?' · '+single(examples(view,pattern),'example')+' in '+single(games(view,pattern),'match'):view.count?' · '+single(view.count,s.player?'action':'moment'):''
   if(q){
    if(stat)el(btn,'small',extra+count)
    el(btn,'small',(q.games?q.repeats+' of '+single(q.games,'measured match'):'No measured match')+' · '+single(view.reports.length,'VOD'))
    el(btn,'small',(q.known.length?q.n+' of '+q.known.length+' examples':'No measured example')+' · '+(q.rows.length-q.known.length)+' unmeasured','badge')
   }else el(btn,'small',extra+count+(view.reports.length?' · '+single(view.reports.length,'VOD'):'')+more,view.count?'badge':'')
   const plus=action(r,'+',()=>select('right',s.key,role,true))
   plus.title='Compare '+s.title;plus.setAttribute('aria-label',plus.title)
   shown++
  }
  $('matches').append(frag)
  if(shown<results.length)action($('matches'),'Show next '+Math.min(36,results.length-shown),appendRows).id='more'
  markSelection()
 }

 function fixture(root,{f,i,role,stats,status,fragment,listed,grade}){
  const line=el(root,'p','','fixture'),scores=f.score?.every(Number.isFinite)
  const score=scores?' '+f.score[i]+'–'+f.score[1-i]+' ':' vs '
  el(line,'span',f.date.slice(0,10)+' · '+f.names[i]+score+f.names[1-i]+' · '+(listed||role||f.forms[i]||'Unknown'))
  if(f.report)link(line,' · View report',reportUrl(f,fragment))
  const detail=role?stats?stats.map(x=>x??'–').join(' / '):status||'Stats unavailable':f.league||''
  el(line,'small','#'+f.id+(Number.isFinite(grade)?' · VPG '+number(grade):'')+(detail?' · '+detail:''))
  const team=f.coverage?.[i]
  if(role&&team)el(line,'small',[f.league,f.forms[i],team.populated+'/'+team.listed+' with actions',
    team.submitted==null?'':team.submitted?'Team submitted':'No team submission recorded'].filter(Boolean).join(' · '))
 }
 function appearances(root,rows,player){
  const section=el(root,'details')
  el(section,'summary','Supporting fixtures ('+rows.length+')')
  section.ontoggle=()=>{
   if(!section.open||section.children.length>1)return
   if(player)el(section,'small',labels.join(' / '))
   rows.forEach(r=>fixture(section,r))
  }
 }
 // __PLAYER_LIBRARY__
 function profileStats(root,s,v,role){
  el(root,'h3','Actions per report')
  if(!v.n){el(root,'p',v.rows.some(r=>r.status==='grade only')?'VPG grades are available. All action counters were blank or zero, so action rates are withheld.':'No eligible action reports for this role. The fixture list shows which records were withheld.','muted');return}
  const table=el(root,'table'),head=table.insertRow()
  for(const label of ['Metric','Mean','Median',role+' peers','N'])el(head,'th',label)
  table.setAttribute('aria-label',s.title+' in '+role)
  for(const {label,n,mean,median,benchmark,peerN} of v.metrics){
   if(!n&&benchmark==null)continue
   const line=table.insertRow()
   el(line,'td',label);el(line,'td',number(mean),'mean');el(line,'td',number(median))
   el(line,'td',number(benchmark)).title=single(peerN,'report')+' from others in this role'
   el(line,'td',n)
  }
  el(root,'p','Peer means exclude this player. N counts valid reports for that metric.','sub')
  if(v.n<5)el(root,'p','Small sample. Check the individual fixtures.','warning')
  const absent={}
  for(const r of v.rows)if(!r.stats)absent[r.status||'unreported']=(absent[r.status||'unreported']||0)+1
  if(Object.keys(absent).length)el(root,'p','Held back · '+Object.entries(absent).map(([k,n])=>n+' '+k).join(' · '),'warning')
 }
 function clubStats(root,s,v){
  const shapes=new Map()
  for(const {f,i} of v.rows){
   const key=f.forms[i]||'Unreported'
   shapes.set(key,(shapes.get(key)||0)+1)
  }
  el(root,'h3','Reported shapes')
  const a=el(root,'table')
  for(const [shape,n] of [...shapes].sort((a,b)=>b[1]-a[1])){
   const tr=a.insertRow()
   el(tr,'td',shape);el(tr,'td',single(n,'fixture'),'mean')
  }
  const games=data.upcoming.filter(f=>f.clubs.includes(s.key.slice(1)))
  const lineup=el(root,'details')
  el(lineup,'summary','Find players from this team')
  lineup.ontoggle=()=>{
   if(!lineup.open||lineup.children.length>1)return
   const members=[]
   for(const p of people){
    const rows=p.rows.filter(r=>r.f.clubs[r.i]===s.key.slice(1))
    if(rows.length)members.push({p,rows})
   }
   members.sort((a,b)=>older(a.rows[0].f,b.rows[0].f)||b.rows.length-a.rows.length)
   el(lineup,'small','Latest recorded appearance here. A player may have moved since.')
   const roster=el(lineup,'div','','roster')
   for(const {p,rows} of members){
    const r=rows[0]
    const btn=action(roster,p.title,()=>select('left',p.key,r.role,true))
    el(btn,'small',r.role+' · '+r.f.date.slice(0,10))
   }
  }
  el(root,'h3','Upcoming opponents')
  if(!games.length)el(root,'p','No scheduled fixture in this snapshot.','muted')
  for(const f of games){
   const i=f.clubs.indexOf(s.key.slice(1)),p=f.predictions[i]
   const d=el(root,'details')
   el(d,'summary',f.date.slice(0,16).replace('T',' ')+' UTC vs '+f.names[1-i]+' · '+(p?p.shape+' in '+p.hits+'/'+p.n:'No forecast'))
   el(d,'p',p?'Strict majority of the last eight available formations, minimum three. This describes the selected team.':'Insufficient history or no majority.')
   if(p)for(const id of p.ids){
    const row=fixtures[id],j=row.clubs.indexOf(s.key.slice(1))
    fixture(d,{f:row,i:j,fragment:j?'away':'home'})
   }
   const opp='c'+f.clubs[1-i]
   if(subjects.has(opp))action(d,'Compare opponent',()=>select('right',opp,null,true))
  }
 }
 function formatClock(e,feed){
  if(e.clock!=null)return String(Math.floor(e.clock/60)).padStart(2,'0')+':'+String(e.clock%60).padStart(2,'0')
  return 'VOD '+new Date((feed.start+e.start/feed.fps)*1000).toISOString().slice(11,19)
 }
 function videoSample(root,v){
  const samples=v.reports.map(r=>r.clip?.sample).filter(Boolean)
  if(!samples.length)return
  const total=k=>samples.reduce((n,r)=>n+r[k],0)
  const box=el(root,'div','','videoSample')
  el(box,'strong',single(total('observed'),'distinct action')+(samples.length===1?' in ':' across ')+single(samples.length,'match'))
  if(total('controls')){
   el(box,'span',total('controls')+' controls · '+total('teammate')+' to teammates · '+total('opponent')+' to opponents · '+total('unclear')+' unclear')
   if(total('tight'))el(box,'span','Opponent within 3 m · '+total('kept')+' to teammates, '+total('under_change')+' to opponents and '+total('under_unclear')+' unclear')
   if(total('directed'))el(box,'span',total('advanced')+' of '+total('directed')+' measured exchanges advanced at least 6 m')
  }
  if(total('support')+total('defence'))el(box,'span',total('support')+' in support · '+total('defence')+' defending or recovering')
  el(box,'small','Possible links in this role. One play can appear in several searches.')
 }
 function shapeSample(root,clip){
  const rows=clip?.structure
  if(!rows?.attack?.width&&!rows?.defend?.width)return
  const box=el(root,'div','','videoSample')
  el(box,'strong','Typical outfield spacing')
  for(const [name,r] of [['With ball',rows.attack],['Defending',rows.defend]]){
   if(!r?.width)continue
   el(box,'span',name+' · '+r.width+' m wide, '+r.length+' m long · '+r.n+'/'+r.eligible+' views')
  }
 }
 function matchScores(root,f){
  const cues=f.scoreChanges
  if(!cues?.length)return
  const feed=video[f.id],measured=cues.filter(c=>c.moment!=null).length
  const box=el(root,'details','','scoreLinks')
  box.dataset.fixture=f.id
  el(box,'summary','Score changes · '+measured+' of '+cues.length+' with a replay')
  el(box,'small',f.names.join(' v ')+' · home score first. No individual credit.')
  const links=el(box,'div','','evidencePicks')
  for(const c of cues){
   const score=c.score.join('–')
   if(c.moment!=null)link(links,score+' · replay ↗',reportUrl(f,'match/m'+c.moment))
   else{
    const start=Math.floor(feed.start+Math.max(0,c.read/feed.fps-25))
    const a=link(links,score+' · source only ↗','https://www.twitch.tv/videos/'+feed.vod+'?t='+start+'s','sourceOnly')
    a.target='_blank';a.rel='noopener noreferrer'
   }
  }
  if(measured<cues.length)el(box,'small','Source only opens 25 seconds before the scoreboard reading, where available. The finish time is uncertain.','caption')
 }
 function footage(root,s,v){
  const header=el(root,'h3','Video evidence')
  el(header,'small',single(v.reports.length,'match'))
  for(const r of v.reports)if(s.player&&r.clip?.withdrawn)
   el(root,'p','Personal video attribution withdrawn · '+r.f.date.slice(0,10)+' vs '+r.f.names[1-r.i]+'. The lineup and VPG record remain available.','warning')
  if(!v.reports.length){
   el(root,'p',s.player?'No match video is linked for this role.':'No analysed match video is linked to this team.','muted')
   if(s.player){
    const alternatives=[...s.roles].filter(([,w])=>w.reports.length)
    for(const [name,w] of alternatives)action(root,name+' · '+w.reports.length+' with footage',()=>select(root.closest('article').id,s.key,name))
   }
   return
  }
  const captions={nickname:'Short name',nickname_marker:'Short name used to learn marker colour',calibrated:'Marker colour',controller:'Controller marker',handle:'Overhead name',
                 joint:'Name and marker',text:'Screen text',shirt:'Shirt name',broadcast:'Broadcast caption'}
  const pattern=selectedPlay()
  if(s.player){videoSample(root,v);playerVideo(root,s,v)}
  if(pattern&&games(v,pattern)>1)el(root,'p',pattern+' · '+single(examples(v,pattern),'example')+' in '+single(games(v,pattern),'match'),'repeat')
  const sorted=[...v.reports].sort((a,b)=>Number(!!b.clip?.plays?.[pattern])-Number(!!a.clip?.plays?.[pattern]))
  for(const [j,row] of sorted.entries()){
   const {f,i,clip,fragment}=row
   const text=f.date.slice(0,10)+' · '+f.names[i]+' vs '+f.names[1-i]
   const group=j===0?el(root,'div'):el(root,'details')
   if(j===0)el(group,'p',text,'sub')
   else el(group,'summary',text)
   const url=reportUrl(f,fragment)
   if(clip){
    if(!s.player)shapeSample(group,clip)
    matchScores(group,f)
    const positions=(clip.positions||[]).length?clip.positions.join(' / ')+' in lobby':
      (clip.setup||[]).length?clip.setup.join(' / ')+' on setup screen':(clip.shapes||[]).length?clip.shapes.join(' / ')+' in setup':''
    if(positions)el(group,'small',positions)
    if(clip.count){
     const phaseCounts=Object.entries(clip.phases).map(([k,n])=>k+' '+n)
     el(group,'p',(s.player?'Play labels · ':'')+phaseCounts.join(' · '),'sub')
     if(s.player&&!clip.sample)el(group,'p','Possible name links. Verify each play in the footage.','caption')
     const selected=clip.plays?.[pattern]
     const show=selected?[selected.example,...clip.top.filter(e=>e.id!==selected.example.id)].slice(0,3):clip.top
     for(const e of show){
      const a=link(group,'',url+'/m'+e.id,'clip')
      if(selected?.example.id===e.id)a.classList.add('selectedPlay')
      el(a,'time',formatClock(e,video[f.id]))
      el(a,'strong',(selected?.example.id===e.id&&e.title!==pattern?pattern+' · ':'')+e.title+' ↗')
      el(a,'small',e.detail)
      if(s.player)el(a,'small',captions[e.cue]||'Visual cue','caption')
     }
    }else el(group,'p',s.player?'No supported personal sequence. Use the team view for context.':'No supported play could be assigned to this team.','muted')
   }
   link(group,clip?.count?(s.player?'Open action map':'Open team shape')+' · '+single(playCount(row),s.player?(clip.sample?'distinct action':'candidate'):'moment')+' ↗':'Open match report ↗',url,'more')
  }
 }
 function saveNote(root,s,role){
  const box=el(root,'div','','note')
  el(box,'h3','What to check')
  const question=s.player?help[role]||'Which role can be verified from the footage?':'Does the starting shape change when the first press is beaten?'
  el(box,'p',question)
  const note=el(box,'textarea',drafts.get(s.key)??notes.get(s.key)?.note??'')
  note.placeholder='Add a timestamp or a trial question';note.maxLength=32000
  note.setAttribute('aria-label','Scouting notes for '+s.title)
  note.oninput=()=>drafts.set(s.key,note.value)
  const tools=el(box,'div','','row')
  const saved=action(tools,notes.has(s.key)?'Update shortlist':'Save to shortlist',()=>{
   notes.set(s.key,{name:s.title,role,question,note:note.value,snapshot:data.checksum})
   drafts.delete(s.key);persist('Saved '+s.title+' to this browser. Export a copy to move it.')
   saved.textContent='Update shortlist';remove.hidden=false;$('list').value=s.key
  },'save')
  const remove=action(tools,'Remove',()=>{
   notes.delete(s.key);drafts.set(s.key,note.value);persist('Removed '+s.title+' from the shortlist.')
   remove.hidden=true;saved.textContent='Save to shortlist'
  })
  remove.hidden=!notes.has(s.key)
 }
 function select(side,key,requested,scroll=false){
  const s=subjects.get(key)
  if(!s)return
  const root=$(side)
  root.hidden=false;root.replaceChildren()
  const role=s.roles.has(requested)?requested:s.primary
  const v=role?s.roles.get(role):s.overview
  slots[side]={key,role}
  const head=el(root,'div','','bar')
  el(head,'h2',s.title)
  if(requested&&role!==requested)el(root,'p','The requested role is unavailable in this snapshot. Showing '+role+'.','warning')
  const controls=el(head,'div','','row')
  if(s.player){
   const roles=el(controls,'select')
   roles.setAttribute('aria-label','Position group for '+s.title)
   for(const [r,a] of s.roles)roles.add(new Option(r+' · '+a.n+'/'+a.rows.length,r))
   roles.value=role;roles.onchange=()=>select(side,key,roles.value)
  }
  if(side==='right')action(controls,'Close',()=>{root.hidden=true;root.replaceChildren();slots.right=null;compareState()})
  const days=v.rows.map(r=>r.f.date.slice(0,10))
  const info=s.player?'VPG '+s.key.slice(1)+' · '+v.n+' of '+v.rows.length+' with action data at '+role+' · '+single(new Set(v.rows.map(r=>r.f.clubs[r.i])).size,'club'):single(v.rows.length,'completed fixture')+' · '+single(v.reports.length,'analysed VOD')
  el(root,'p',info,'summary')
  el(root,'div',days.at(-1)+' – '+days[0]+(s.player?' · Latest in this role at '+v.rows[0].f.names[v.rows[0].i]:''),'sub')
  const aliases=[...s.aliases].filter(x=>x.toLowerCase()!==s.title.toLowerCase())
  if(aliases.length)el(root,'small','Also listed as '+aliases.join(', '))
  if(s.player)playerHeading(root,s,v,role)
  const columns=el(root,'div','','profile')
  const summary=el(columns,'div')
  if(s.player)profileStats(summary,s,v,role)
  else clubStats(summary,s,v)
  appearances(summary,v.rows,s.player)
  if(s.player)roleExplorer(summary,s,v,role)
  footage(el(columns,'div'),s,v)
  saveNote(root,s,role)
  markSelection();compareState()
  if(scroll&&matchMedia('(max-width:1210px)').matches)root.scrollIntoView({block:'start'})
 }
 function compareState(){
  const {left,right}=slots
  if(!left)return
  const warn=right&&left.role!==right.role?'Different roles or subject types. Compare the responsibilities and samples before interpreting the numbers.':''
  $('compareNote').textContent=warn
  compareContext(left,right)
  const describe=q=>encodeURIComponent(q.key)+(q.role?'/'+encodeURIComponent(q.role):'')
  const hash='#'+describe(left)+(right?'|'+describe(right):'')
  if(location.hash!==hash)history.replaceState(null,'',hash)
 }
 function fromLink(){
  const state=location.hash.slice(1).split('|').map(p=>p.split('/').map(k=>{try{return decodeURIComponent(k)}catch{return ''}}))
  const [a,b]=state
  if(subjects.has(a[0]))select('left',...a)
  else if(a[0]){
   slots.left=slots.right=null
   $('left').replaceChildren();$('right').hidden=$('commonContext').hidden=$('sharedVideo').hidden=true
   $('compareNote').textContent=''
   el($('left'),'p','This account or club is unavailable in this snapshot. Search by VPG ID or refresh the directory.','warning')
   markSelection();return
  }else if(results[0])select('left',results[0].s.key)
  if(b&&subjects.has(b[0]))select('right',...b)
  else if(slots.right){slots.right=null;$('right').hidden=true;$('right').replaceChildren();compareState()}
 }
 function first(side){if(results.length)select(side,results[0].s.key,results[0].candidateRole,true)}
 $('search').oninput=search
 $('search').onkeydown=ev=>{if(ev.key==='Enter'){ev.preventDefault();first(ev.shiftKey?'right':'left')}}
 for(const id of ['all','people','clubs'])$(id).onclick=()=>{updateTypes(id);search()}
 $('roleFilter').onchange=()=>{if($('roleFilter').value)updateTypes('people');else sortChoices();search()}
 for(const id of ['sort','video','minimum','pattern','band','response'])$(id).onchange=search
 $('second').onclick=()=>first('right')
 $('reset').onclick=()=>{
  $('roleFilter').value=$('search').value=$('video').value=$('pattern').value=''
  $('minimum').value='0';$('sort').value='video';updateTypes('all');search();$('search').focus()
 }
 $('open').onclick=()=>select('right',$('list').value,notes.get($('list').value)?.role,true)
 window.addEventListener('hashchange',fromLink)
 shortlist();sortChoices();search();fromLink()
})()
