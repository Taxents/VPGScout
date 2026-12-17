if(data.actions){
 const spells=data.actions.spells.filter(s=>s.reviewable)
 const windows=(data.actions.context?.cases??[]).filter(r=>r.reviewable).map(r=>({
  slot:r.slot,start:r.start-12,end:r.start+13,target:r.carrier,kind:r.kind
 }))
 const key=s=>s.kind?'movement-'+s.start+'-'+s.slot:s.start
 const intervals=[...new Map([...spells,...windows].map(s=>[key(s),s])).values()]
 function overlaps(map,s,uid){
  return intervals.some(r=>{
   const assigned=map.get(key(r))?.uid
   return assigned&&key(r)!==key(s)&&(r.slot===s.slot||uid===assigned)&&r.start<s.end&&r.end>s.start
  })
 }
 const teams=[data.match.home_team,data.match.away_team]
 const steps=[],current=new Map(),history=[]
 const outcomes=[],latest=new Map()
 const verdict=s=>outcomes[latest.get(s.start)]?.verdict??'unknown'
 const spell=()=>intervals[$('interval').selectedIndex]
 const note=msg=>$('reviewNote').textContent=msg
 const draft=()=>({revision:data.revision,fixture:data.id,mint:$('mintClub').value,
                   mapping_evidence:$('mappingProof').value.trim(),steps,outcomes})
 refreshDraft=()=>{
  const box=$('draftHistory');box.replaceChildren()
  const uid=Number($('roster').value)
  const owned=spells.filter(s=>intervals.some(r=>r.slot===s.slot&&r.start<=s.start&&r.end>=s.end&&current.get(key(r))?.uid===uid))
  if(!owned.length)return
  const summary=document.createElement('small')
  const unresolved=owned.filter(s=>verdict(s)==='unknown').length
  const losses=owned.filter(s=>verdict(s)==='loss').length
  const resolved=losses+owned.filter(s=>verdict(s)==='retained').length
  const n=resolved+unresolved
  const rate=n?(unresolved?'Range '+(100*losses/n).toFixed(1)+'–'+(100*(losses+unresolved)/n).toFixed(1):'Rate '+(100*losses/n).toFixed(1))+' per 100 reviewed possessions':'No eligible possessions'
  summary.textContent='Draft only · '+losses+' losses / '+resolved+' resolved · '+unresolved+' unresolved · '+(owned.length-n)+' excluded · '+rate+' · '+(data.quality.live/360).toFixed(1)+' active fixture minutes. Player minutes unknown.'
  box.append(summary)
  for(const s of owned){
   const btn=document.createElement('button')
   btn.textContent=stamp(s.start)+' · '+verdict(s)
   btn.onclick=()=>{
    $('interval').value=String(s.start);actors();$('reviewInterval').click()
   }
   box.append(btn)
  }
 }
 $('reviewBox').hidden=!intervals.length
 $('mintClub').replaceChildren(new Option('Identify the mint team',''),...teams.map(k=>new Option(k,k)))
 $('interval').replaceChildren(...intervals.map(s=>new Option(stamp(s.start)+' · '+slotName(s.slot)+' · '+(s.kind??s.outcome),key(s))))
 function actors(){
  const s=spell();if(!s)return
  const mint=$('mintClub').value
  const club=mint&&teams.find(k=>(k===mint)===(s.slot<11))
  $('actor').replaceChildren(new Option('Choose participant',''),...data.players.filter(p=>p.club===club).map(p=>new Option(p.username,p.uid)))
  const saved=current.get(key(s))
  $('outcome').disabled=$('saveOutcome').disabled=!!s.kind
  $('outcome').value=s.kind?'unknown':verdict(s)
  if(saved?.uid)$('actor').value=String(saved.uid)
  const suggestion=data.nameplates?.intervals.find(r=>r.slot===s.slot&&r.start<=s.start&&s.end<=r.end)
  const player=data.players.find(p=>p.uid===suggestion?.uid)
  note((saved?.uid?'Draft VPG '+saved.uid:'Unassigned')+' · '+steps.length+' recorded changes'+
   (player?' · Nameplate candidate '+player.username+' ('+player.club+'). Check footage before choosing.':''))
  refreshDraft()
 }
 $('interval').onchange=$('mintClub').onchange=actors
 $('reviewInterval').onclick=()=>{
  const s=spell();if(!s)return
  pause();selectedAction={...s,target:s.target??s.slot,review_end:s.review_end??s.end};marks=[];pending=null
  $('cue').textContent='Identity check · '+slotName(s.slot)+' · '+(s.end-s.start)+' direct observations. Check the original footage.'
  seek(s.start);freezeAt=null;stopAt=selectedAction.review_end-1;play()
 }
 function evidence(){
  const author=$('reviewer').value.trim(),reason=$('justification').value.trim()
  if(!author||!reason||!draft().mapping_evidence||!draft().mint){note('Enter the reviewer, side evidence and reason.');return}
  return {author,reason}
 }
 $('saveReview').onclick=()=>{
  const s=spell(),proof=evidence(),uid=Number($('actor').value)
  if(!proof||!s)return
  if(!uid){note('Choose a lineup participant.');return}
  const prior=current.get(key(s))
  if(overlaps(current,s,uid)){note('Overlapping identity. Undo the earlier assignment first.');return}
  if(prior?.uid===uid){note('Already assigned.');return}
  history.push({start:key(s),prior})
  const index=steps.push({...proof,action:'assign',slot:s.slot,start:s.start,end:s.end,uid,previous:prior?.index??null})-1
  current.set(key(s),{uid,index})
  $('mappingProof').disabled=$('mintClub').disabled=true
  $('justification').value='';actors()
 }
 $('undoReview').onclick=()=>{
  const proof=evidence();if(!proof)return
  if(!history.length){note('No earlier change to undo.');return}
  const {start,prior}=history.pop()
  const index=steps.push({...proof,action:'undo',previous:current.get(start).index})-1
  current.set(start,{uid:prior?.uid??null,index})
  $('interval').value=String(start);$('justification').value='';actors()
 }
 $('saveOutcome').onclick=()=>{
  const s=spell(),proof=evidence();if(!s||!proof||s.kind)return
  const value=$('outcome').value
  if(value===verdict(s)){note('Outcome unchanged.');return}
  const index=outcomes.push({...proof,start:s.start,verdict:value,previous:latest.get(s.start)??null})-1
  latest.set(s.start,index)
  $('mappingProof').disabled=$('mintClub').disabled=true
  $('justification').value='';actors();note('Recorded '+value+' for the selected control. Identity is reviewed separately.')
 }
 $('resumeReview').onchange=async()=>{
  const input=$('resumeReview'),file=input.files[0];input.value=''
  if(!file)return
  try{
   const doc=JSON.parse(await file.text())
   if(steps.length||outcomes.length){note('Open a fresh report to resume a different draft.');return}
   if(doc.fixture!==data.id||doc.revision!==data.revision||!teams.includes(doc.mint)||!doc.mapping_evidence.trim())throw Error()
   const assigned=new Map(),stack=[],judged=new Map()
   for(const [i,r] of doc.steps.entries()){
    if(!r.author.trim()||!r.reason.trim())throw Error()
    if(r.action==='undo'){
     const last=stack.pop()
     if(!last||assigned.get(last.start).index!==r.previous)throw Error()
     assigned.set(last.start,{index:i,uid:last.prior?.uid??null})
    }else{
     const s=intervals.find(s=>s.start===r.start&&s.slot===r.slot&&s.end===r.end)
     const prior=s&&assigned.get(key(s))
     if(!s||r.action!=='assign'||(prior?.index??null)!==r.previous||
      !data.players.some(p=>p.uid===r.uid&&(p.club===doc.mint)===(s.slot<11)))throw Error()
     if(overlaps(assigned,s,r.uid))throw Error()
     stack.push({start:key(s),prior});assigned.set(key(s),{uid:r.uid,index:i})
    }
   }
   for(const [i,r] of (doc.outcomes??[]).entries()){
    if(!r.author.trim()||!r.reason.trim()||!spells.some(s=>s.start===r.start)||
     !['unknown','excluded','retained','loss'].includes(r.verdict)||(judged.get(r.start)??null)!==r.previous)throw Error()
    judged.set(r.start,i)
   }
   steps.push(...doc.steps);outcomes.push(...(doc.outcomes??[]));history.push(...stack)
   assigned.forEach((v,k)=>current.set(k,v));judged.forEach((v,k)=>latest.set(k,v))
   $('mintClub').value=doc.mint;$('mappingProof').value=doc.mapping_evidence
   $('mappingProof').disabled=$('mintClub').disabled=true
   actors();note('Restored '+steps.length+' identity decisions and '+outcomes.length+' outcome decisions.')
  }catch{note('Review rejected. Check the fixture, tracking revision, lineup and decision history.')}
 }
 $('exportReview').onclick=()=>{
  if(!steps.length&&!outcomes.length){note('No changes to export.');return}
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify(draft())],{type:'application/json'}))
  a.download='scout-review-'+data.id+'-'+data.revision.slice(0,12)+'.json'
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
 }
 actors()
}
