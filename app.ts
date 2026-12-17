declare const __TAURI__: {core:{invoke:(cmd:string,args:object)=>Promise<State>}}
type Meeting = {id:string,title:string,started:string,duration:number,status:string}
type Detail = Meeting & {notes:string,folder:string,url:string,lines:[number,string,string][],verify_notes:boolean}
type Folder = {id:string,name:string,visibility:string,audience:string}
type State = {items:Meeting[],active:string|null,connected:boolean,connecting:boolean,
  backend:string,folders:Folder[],detail:Detail|null,audio?:string,message:string}
const el = (id:string) => document.getElementById(id)!
const node = (tag:string,text:string,cls='') => {
  const n = document.createElement(tag)
  n.textContent = text
  n.className = cls
  return n
}
let timer = 0
function toast(message:string) {
  clearTimeout(timer)
  el('toast').textContent = message
  el('toast').hidden = false
  timer = window.setTimeout(()=>el('toast').hidden=true,5000)
}
function library(items:Meeting[]) {
  const rows = el('rows')
  rows.replaceChildren()
  if(!items.length){
    rows.innerHTML='<div class="empty"><img src="oats.svg" alt=""><strong>Your first meeting</strong>Start a new meeting to take notes. You choose when recording begins.</div>'
    return
  }
  let last = ''
  for(const m of items) {
    const d = new Date(m.started)
    const day = d.toLocaleDateString('en-US',{weekday:'long',month:'long',day:'numeric',year:'numeric'})
    if(day !== last) rows.append(node('h2',day))
    last=day
    const row = node('button','','item')
    const synced = m.status==='Synced'
    row.append(node('time',d.toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit'})),
      node('strong',m.title),node('small',m.duration ? Math.ceil(m.duration/60)+' min' : '—'),
      node('span',synced?'✓  Synced':m.status,synced?'synced':m.status==='Queued'?'pending':'muted'))
    row.onclick=()=>send('open',{id:m.id})
    rows.append(row)
  }
}
const title = el('title') as HTMLInputElement
const notes = el('notes') as HTMLTextAreaElement
const folder = el('folder') as HTMLSelectElement
let lastMessage='', saved='', showing='', live='', folderHash='', transcript='', panel=true
const stamp=(seconds:number)=>[Math.floor(seconds/60),Math.floor(seconds%60)].map(n=>String(n).padStart(2,'0')).join(':')
function edit(){
  el('saved').textContent='Saving…'
  send('edit',{id:showing,title:title.value,notes:notes.value,folder:folder.value})
}
title.oninput=notes.oninput=edit
folder.onchange=()=>{
  if(!folder.value || window.confirm('Add this note to '+folder.selectedOptions[0].text+'? Everyone with access to this folder will be able to read it.'))edit()
  else folder.value=folder.dataset.previous||''
  folder.dataset.previous=folder.value
}
document.querySelectorAll<HTMLButtonElement>('[data-prefix]').forEach(b=>{
  b.onmousedown=e=>e.preventDefault()
  b.onclick=()=>{
    const from=notes.value.lastIndexOf('\n',notes.selectionStart-1)+1
    const end=notes.selectionEnd
    const prefix=b.dataset.prefix!
    const text=notes.value.slice(from,end).split('\n').map(line=>line.startsWith(prefix)?line.slice(prefix.length):prefix+line.replace(/^(## |- (\[.\] )?)/,'')).join('\n')
    notes.focus()
    notes.setRangeText(text,from,end,'end')
    edit()
  }
})
notes.onkeydown=e=>{
  if(e.key!=='Enter'||e.shiftKey)return
  const start=notes.selectionStart
  const line=notes.value.slice(0,start).split('\n').pop()!
  const prefix=line.match(/^- (\[[ x]\] )?/)?.[0]
  if(prefix){
    e.preventDefault()
    if(line===prefix)notes.setRangeText('',start-prefix.length,start,'end')
    else notes.setRangeText('\n'+prefix.replace('[x]','[ ]'),start,notes.selectionEnd,'end')
    edit()
  }
}
function draw(s:State){
  const m=s.detail
  const active=s.items.find(row=>row.id===s.active)
  el('connect').textContent=s.connecting?'Check browser…':s.connected?'✓ Granola connected':'Connect Granola'
  if(s.message && s.message!==lastMessage && !m)toast(s.message)
  lastMessage=s.message
  ;(el('connect') as HTMLButtonElement).disabled=s.connecting||s.connected
  if(s.active && !live) toast('Recording started. Make sure everyone consents.')
  live=s.active||''
  el('indicator').hidden=!active
  if(active) el('indicator').textContent=active.status+'  '+stamp(active.duration)
  el('meeting').hidden=!m
  el('library').hidden=!!m
  if(!m){showing='';return}
  const editable=['Draft','Recording','Paused'].includes(m.status)
  const changed=showing!==m.id
  if(changed){
    showing=m.id
    title.value=m.title==='Untitled meeting'?'':m.title
    notes.value=m.notes
    el('saved').textContent='Saved locally'
    if(m.status==='Draft'||m.status==='Recording')title.focus()
  }
  title.readOnly=notes.readOnly=!editable
  document.querySelectorAll<HTMLElement>('[data-prefix]').forEach(b=>b.hidden=!editable)
  el('date').textContent=new Date(m.started).toLocaleString('en-US',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})
  el('record').hidden=!!active || !editable
  el('pause').hidden=el('stop').hidden=m.id!==live
  el('pause').textContent=m.status==='Paused'?'Resume':'Pause'
  el('clock').hidden=live===m.id
  el('clock').textContent=stamp(m.duration)
  el('status').textContent=live===m.id?'':m.status==='Queued'&&!s.connected?'Queued · Connect Granola':m.status
  el('link').hidden=!m.url
  el('confirm').hidden=!m.verify_notes
  const warn=[s.audio,s.message].filter(Boolean).join(' · ')
  el('warning').hidden=!warn
  el('warning').textContent=warn
  const key=JSON.stringify(s.folders)
  if(changed || folderHash!==key){
    folderHash=key
    folder.replaceChildren(new Option('No folder · Private',''))
    for(const f of s.folders)folder.add(new Option(f.name+' · '+f.visibility+' · '+f.audience,f.id))
    if(m.folder && !s.folders.some(f=>f.id===m.folder))folder.add(new Option('Selected folder',m.folder))
    folder.value=m.folder
    folder.dataset.previous=m.folder
  }
  folder.disabled=!editable||!s.connected
  el('backend').textContent=live===m.id||m.status==='Transcribing'?s.backend:''
  const lines=el('lines')
  const hash=JSON.stringify(m.lines)
  if(changed||transcript!==hash){
    const bottom=changed||lines.scrollHeight-lines.scrollTop-lines.clientHeight<60
    transcript=hash
    lines.replaceChildren()
    if(!m.lines.length)lines.append(node('p',editable?'Speech will appear here as you record.':'No transcript yet.','muted'))
    for(const [t,who,text] of m.lines)lines.append(node('b',who,who.toLowerCase()),node('time',stamp(t)),node('p',text))
    if(bottom)lines.scrollTop=lines.scrollHeight
  }
}
el('panel').onclick=()=>{
  panel=!panel
  document.querySelector('aside')!.hidden=!panel
  el('panel').textContent=panel?'Hide transcript':'Show transcript'
}
for(const [id,op] of Object.entries({back:'home',home:'home',record:'record',pause:'pause',stop:'stop',link:'link',yes:'confirm',no:'retry'}))
  el(id).onclick=()=>send(op)
el('indicator').onclick=()=>send('open',{id:live})
async function send(op:string,data:object={}){
  try {
    const s=await __TAURI__.core.invoke('request',{message:{op,...data}})
    if(op==='edit'){el('saved').textContent='Saved locally';return}
    draw(s)
    const hash=JSON.stringify(s.items)
    if(hash!==saved){library(s.items);saved=hash}
  } catch(error){toast(String(error))}
}
el('create').onclick=()=>send('new')
el('connect').onclick=()=>send('connect')
send('poll')
setInterval(()=>send('poll'),800)
