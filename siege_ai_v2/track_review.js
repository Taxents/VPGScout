// Corrections stay separate from the model's proposals. Track signs distinguish
// independent opponent triangle IDs from broadcast team colour IDs.
let checks=[],undoStack=[],rangeStart=null,rangeEnd=null,editingTrack=null
const eligible=k=>team.filter(p=>p.side===(k>0?tr.side:1-tr.side)&&Number.isSafeInteger(p.uid)&&p.uid>0)
const decisionText=w=>w.uid===null?'Link rejected':'Checked as '+eligible(w.track).find(p=>p.uid===w.uid).name
const stamp=i=>fmt(tr.start+i/tr.fps)+' (#'+i+')'
function segmentAt(k,i){
 const f=tr.frames[i]
 return k>0?f.team.find(p=>p[0]===k)?.[3]:f.other.find(p=>p[2]===-k)?.[2]
}
function validateChecks(doc){
 if(!doc||doc.schema!==1||doc.match_id!==data.match_id||doc.track_key!==data.track_key||
    !Array.isArray(doc.checks)||doc.checks.length>2000)throw Error('Different fixture, roster or tracking run, or invalid file.')
 const validated=[]
 for(const item of doc.checks){
   const {track,start,end,uid}=item
   if(![track,start,end].every(Number.isSafeInteger)||start<0||start>end||end>=tr.frames.length||
     !(track>0?slots.some(s=>s.symbol===track):triangles.some(s=>s.track===-track)))
     throw Error('Choose a visible track and an ordered range.')
   const segment=segmentAt(track,start)
   if(!segment||segment!==segmentAt(track,end))throw Error('Both marks must be sightings in one segment.')
   if(uid!==null&&eligible(track).filter(p=>p.uid===uid).length!==1)
     throw Error('Choose a unique player from this side of the match lineup.')
   if(validated.some(w=>w.start<=end&&start<=w.end&&(w.track===track||(uid!==null&&w.uid===uid))))
     throw Error('A track or player already has a check here. Remove the overlap first.')
   validated.push({track,start,end,uid})
 }
 return validated
}
const documentFor=items=>({schema:1,match_id:data.match_id,track_key:data.track_key,checks:items})
function renderChecks(){
 el('decisions').replaceChildren()
 for(const w of checks){
   const row=node('nav',''),jump=node('button',stamp(w.start)+' – '+stamp(w.end))
   const remove=node('button','Remove')
   const role=w.track>0?slots.find(s=>s.symbol===w.track):triangles.find(s=>s.track===-w.track)
   jump.onclick=()=>{stop();focus=w.track;move(w.start);el('jumpRadar').click()}
   remove.onclick=()=>applyChecks(checks.filter(c=>c!==w))
   row.append(jump,node('span',role.role+' · '+decisionText(w)),remove)
   el('decisions').append(row)
 }
 el('undo').disabled=!undoStack.length
 el('exportTrack').disabled=!checks.length
}
function applyChecks(items){
 const next=validateChecks(documentFor(items))
 undoStack.push(checks)
 if(undoStack.length>100)undoStack.shift()
 checks=next;rangeStart=rangeEnd=null
 el('editNote').textContent=checks.length+(checks.length===1?' check':' checks')+' in this viewer. Export to keep them.'
 renderChecks();draw()
}
function updateReview(seen){
 if(!data.track_key)return
 if(editingTrack!==focus){
   rangeStart=rangeEnd=null;editingTrack=focus
   const picker=el('person')
   picker.replaceChildren(new Option('Choose a player…',''),new Option('Reject suggested link','reject'))
   if(focus)for(const p of eligible(focus))picker.add(new Option(p.name+' · '+p.role+' · '+p.uid,p.uid))
 }
 el('markStart').disabled=el('markEnd').disabled=!seen
 el('bind').disabled=rangeStart===null||rangeEnd===null
 el('person').disabled=!focus
 el('range').textContent=focus?(focus>0?data.labels[focus]:'Triangle '+(-focus))+
   ' · '+(rangeStart===null?'Start unset':stamp(rangeStart))+' – '+(rangeEnd===null?'End unset':stamp(rangeEnd)):
   'Select a position with a visible track.'
}
if(tr&&data.track_key){
 el('corrections').hidden=false
 renderChecks()
 el('jumpRadar').onclick=()=>el('pitch').scrollIntoView({block:'center'})
 el('markStart').onclick=()=>{stop();rangeStart=index;rangeEnd=null;draw()}
 el('markEnd').onclick=()=>{stop();rangeEnd=index;draw()}
 el('bind').onclick=()=>{
   const value=el('person').value
   if(!value){el('editNote').textContent='Choose a name or reject the link.';return}
   try{applyChecks([...checks,{track:focus,start:rangeStart,end:rangeEnd,uid:value==='reject'?null:Number(value)}])}
   catch(e){el('editNote').textContent=e.message}
 }
 el('undo').onclick=()=>{
   if(!undoStack.length)return
   checks=undoStack.pop();renderChecks();draw()
   el('editNote').textContent='Last change undone.'
 }
 el('exportTrack').onclick=()=>{
   const url=URL.createObjectURL(new Blob([JSON.stringify(documentFor(checks))],{type:'application/json'}))
   const link=node('a','');link.href=url;link.download='lineup-'+data.match_id+'-checks.json'
   link.click();setTimeout(()=>URL.revokeObjectURL(url),2000)
 }
 el('importTrack').onchange=async e=>{
   const file=e.target.files[0];e.target.value=''
   if(!file)return
   try{
     if(file.size>500000)throw Error('File is too large for this review.')
     const incoming=validateChecks(JSON.parse(await file.text()))
     if(checks.length)throw Error('Remove existing checks before importing a full file. Undo restores removed checks.')
     applyChecks(incoming)
   }catch(err){el('editNote').textContent=err.message}
 }
}
