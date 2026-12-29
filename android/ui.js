const tabs=$('tabs'),panel=$('panel')
let current='chat',dirty=false,saving=false
const pages=new Map()
window.pluginVisible=id=>active&&!leaving&&current===id&&!document.hidden
window.pluginDark=()=>localStorage.pluginTheme==='dark'
function resumePage(switched=false){
 if(window.pluginVisible(current))pages.get(current)?.contentWindow.resumePlugin?.(switched)
}
const roomVisibility=window.roomVisibility
window.roomVisibility=v=>{roomVisibility(v);if(v)resumePage()}

// adjustResize changes the WebView height. Keep the newest bubble above the composer.
let fullHeight=innerHeight,screenWidth=innerWidth
function fitChat(){
 if(screenWidth!==innerWidth){screenWidth=innerWidth;fullHeight=innerHeight}
 const height=window.visualViewport?.height||innerHeight
 fullHeight=Math.max(fullHeight,innerHeight)
 const composing=document.activeElement===input||document.body.classList.contains('typing')
 const typing=current==='chat'&&composing&&fullHeight-height>100
 document.body.classList.toggle('typing',typing)
 document.body.style.height=typing?height+'px':''
 if(typing)bottom()
}
window.addEventListener('resize',fitChat)
window.visualViewport?.addEventListener('resize',fitChat)
input.addEventListener('focus',()=>{fitChat();bottom()})
new ResizeObserver(()=>{
 if(current==='chat'&&document.activeElement===input)bottom()
}).observe(feed)
window.fishView=(name,args,post)=>{
 if(post?name!=='manage':!['state','day','recall/status'].includes(name))throw Error('当前仅支持本人私聊')
 return api('view/'+name+(post||!args?'':'?'+new URLSearchParams(args)),post?JSON.stringify(args):undefined)
}
const menu=[
 ['chat','聊天','M4 4h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1h-9l-6 4v-4H3V5z M8 10h8'],
 ['tide','潮汐','M2 8q2.5-4 5 0t5 0t5 0t5 0M2 13q2.5-4 5 0t5 0t5 0t5 0M2 18q2.5-4 5 0t5 0t5 0t5 0'],
 ['recall','潮笺','M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14'],
 ['prefs','设置','M3 7h3m6 0h9M3 17h9m6 0h3M6 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0M12 17a3 3 0 1 0 6 0 3 3 0 1 0-6 0']
]
function el(tag,box,text){const e=document.createElement(tag);if(text)e.textContent=text;box.append(e);return e}
if(token){
 tabs.hidden=false
 for(const [id,title,path] of menu){
  const b=el('button',tabs);b.dataset.id=id
  b.innerHTML='<svg viewBox="0 0 24 24"><path d="'+path+'"/></svg>'+title
  b.onclick=()=>tab(id)
 }
 tabs.firstChild.setAttribute('aria-current','page')
}
function tab(id){
 if(saving||id===current||dirty&&!confirm('更改尚未保存，放弃并离开？'))return
 dirty=false;current=id
 for(const b of tabs.children)if(b.dataset.id===id)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')
 document.body.classList.toggle('away',id!=='chat')
 panel.querySelector('#prefs')?.remove()
 for(const [key,page] of pages)page.hidden=key!==id
 panel.hidden=id==='chat';panel.scrollTop=0
 fitChat()
 if(id==='chat'){bottom();return}
 if(id==='prefs'){settingsPage();return}
 if(pages.has(id)){resumePage(true);return}
 const frame=document.createElement('iframe')
 frame.title=id==='tide'?'潮汐':'潮笺';frame.src='views/'+id+'/index.html'
 pages.set(id,frame);panel.append(frame)
}
const quickClose=window.closeSheet
window.openFishChat=()=>{if(token){quickClose();tab('chat');if(current==='chat')bottom()}}
window.closeSheet=()=>{
 if(quickClose())return true
 if(current==='chat')return false
 const dialog=pages.get(current)?.contentDocument?.querySelector('dialog[open]')
 if(dialog)dialog.close();else tab('chat')
 return true
}
async function settingsPage(){
 const form=el('form',panel);form.id='prefs'
 el('h2',form,'私聊设置')
 const intro=el('p',form,'正在读取服务器配置…');intro.className='note'
 let data
 try{data=await api('preferences')}catch{intro.textContent='暂时无法读取';el('button',form,'重试').onclick=e=>{e.preventDefault();form.remove();settingsPage()};return}
 if(!form.isConnected)return
 intro.textContent='按北京时间运行。心境、梦境和日记使用 DeepSeek，开启向量检索后会将相关文字发给千问。'
 const groups={},items={}
 for(const [k,title] of Object.entries({card:'大肥鱼的角色卡',schedule:'作息与休息',outreach:'主动联系',analysis:'感受与梦境',mood:'心境与压力',binding:'对话中的状态',companion:'日记',memory:'对话记忆',embedding:'千问向量检索',tools:'潮笺工具'})){
  const box=groups[k]=el('details',form);el('summary',box,title)
 }
 const card=el('textarea',groups.card);card.value=data.persona;card.maxLength=data.personaLimit||5500;card.required=true
 el('p',groups.outreach,'允许时段内才会尝试联系。间隔同时从你的上次发言和她上次主动联系算起，达到时间也可能保持安静。').className='note'
 for(const [key,o] of Object.entries(data.options)){
  const label=el('label',groups[o.group],key==='contact_gap'?'最短间隔（分钟）':o.label)
  const i=items[key]=el('input',label);i.name=key
  if(typeof o.value==='boolean'){i.type='checkbox';i.checked=o.value}
  else{
   i.type=typeof o.value==='string'?'time':'number';i.value=o.value;i.required=true
   if(i.type==='number'){i.min=o.min??0;i.max=o.max??10000;i.step=o.step??(key==='threshold'?0.01:1)}
  }
 }
 const action=(box,title,fn)=>{const b=el('button',box,title);b.type='button';b.onclick=fn;return b}
 const check=action(groups.embedding,'测试向量连接',async()=>{
  if(dirty){alert('请先保存设置');return}
  check.disabled=true
  try{
   const {dimensions}=await api('vector','',AbortSignal.timeout(30000))
   result.textContent=dimensions?'连接正常，返回 '+dimensions+' 维向量':'检索未开启或模型尚未就绪'
  }catch{result.textContent='连接失败，请检查服务配置或稍后再试'}
  finally{check.disabled=false}
 })
 const result=el('p',groups.embedding,'测试会向千问发送一句固定短语，不读取私聊。');result.className='note'
 const diary=action(groups.companion,'整理今天的日记',async()=>{
  if(dirty){alert('请先保存设置');return}
  if(!confirm('用今天最近 60 条私聊整理日记？已有日记会保留，今天后续消息不会自动追加。'))return
  diary.disabled=true
  try{alert((await api('diary','',AbortSignal.timeout(65000))).message)}catch{alert('未确认生成结果，请稍后去潮汐查看')}finally{diary.disabled=false}
 })
 el('p',groups.companion,'自动整理在次日进行，按日期保存，不覆盖已有日记。').className='note'
 const section=title=>{const box=el('details',form);el('summary',box,title);return box}
 const style=section('页面风格')
 const theme=el('input',el('label',style,'潮汐和潮笺深色模式'))
 theme.type='checkbox';theme.checked=window.pluginDark()
 theme.oninput=e=>{
  e.stopPropagation()
  localStorage.pluginTheme=theme.checked?'dark':'light'
  for(const page of pages.values())page.contentWindow.updateTheme?.()
 }
 const notifications=section('通知与登录')
 const toggle=el('input',el('label',notifications,'后台消息提醒'))
 toggle.type='checkbox';toggle.checked=localStorage.alerts!=='off'
 toggle.oninput=e=>{e.stopPropagation();localStorage.alerts=toggle.checked?'on':'off';notify()}
   el('p',notifications,'开启后，离开应用也会接收消息。若想在屏幕顶部看到新消息，请在系统中允许横幅或悬浮通知。').className='note'
   action(notifications,'系统通知与横幅设置',()=>window.FishAlerts?.settings())
 action(notifications,'退出并切换访问码',()=>{
  if(!dirty||confirm('放弃未保存的修改？'))logout()
 }).id='end'
 const dock=el('div',form);dock.className='row'
 const tip=el('span',dock,'风格和通知即时生效');tip.className='grow'
 const save=el('button',dock,'保存修改');save.id='save';save.disabled=true
 form.oninput=()=>{dirty=true;save.disabled=false;tip.textContent='有未保存的修改'}
 form.onsubmit=async e=>{
  e.preventDefault();if(saving)return
  if(!card.value.trim()){groups.card.open=true;tip.textContent='角色卡不能为空';return}
  if(items.autoDiary.checked&&!items.companion_diary_enabled.checked){groups.companion.open=true;tip.textContent='自动整理需要开启日记阅读';return}
  if(items.bedtime.value===items.wake.value||items.contact_start.value===items.contact_end.value){tip.textContent='开始和结束时间不能相同';return}
  const patch={}
  for(const [k,i] of Object.entries(items)){
   const val=i.type==='checkbox'?i.checked:i.type==='number'?i.valueAsNumber:i.value
   if(val!==data.options[k].value)patch[k]=val
  }
  if(card.value!==data.persona)patch.persona=card.value
  saving=true;form.inert=true;tip.textContent='正在保存…'
  try{
   data=await api('preferences',JSON.stringify(patch),AbortSignal.timeout(45000))
   card.value=data.persona;dirty=false;save.disabled=true;tip.textContent='已保存到服务器'
  }catch(e){tip.textContent=e.message==='400'?'请检查设置范围':'未确认保存，请重试'}
  finally{form.inert=false;saving=false}
 }
}
