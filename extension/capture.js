/* Same-origin API patterns adapted from credited MIT exporters. Session tokens remain transient here. */
(()=>{
'use strict';
const platform=({'claude.ai':'claude','chatgpt.com':'chatgpt','gemini.google.com':'gemini'})[location.hostname];
if(!platform)return;
const currentId=()=>location.pathname.match(platform==='claude'?/\/chat\/([^/]+)/:platform==='chatgpt'?/\/c\/([^/]+)/:/\/app\/([^/]+)/)?.[1];
const get=async(url,options={})=>{const r=await fetch(url,{credentials:'include',...options});if(!r.ok)throw Error('Source API unavailable');return r;};
let busy=false,timer,lastURL=location.href;
function emit(data){window.postMessage({type:'PA_CAPTURE',platform,...data},location.origin);}
async function capture(){
 const id=currentId();if(!id||busy)return;
 if(document.querySelector('[data-is-streaming="true"],button[aria-label*="Stop"],button[aria-label*="stop"],.stop-button')){schedule();return;}
 busy=true;
 try{
  let result;
  if(platform==='chatgpt'){
   const session=await(await get('/api/auth/session')).json();
   if(!session.accessToken)throw Error('No logged-in session');
   const raw=await(await get('/backend-api/conversation/'+encodeURIComponent(id),{headers:{Authorization:'Bearer '+session.accessToken}})).json();
   result=PAParsers.chatgpt(raw,id);
  }else if(platform==='claude'){
   const orgs=await(await get('/api/organizations')).json();
   let raw;
   for(const org of orgs){try{raw=await(await get('/api/organizations/'+encodeURIComponent(org.uuid)+'/chat_conversations/'+encodeURIComponent(id)+'?tree=true&rendering_mode=messages&render_all_tools=true')).json();break;}catch{}}
   if(!raw)throw Error('Conversation unavailable');
   result=PAParsers.claude(raw,id);
  }else{
   const wiz=window.WIZ_global_data||{};const html=()=>document.documentElement.innerHTML;
   const at=wiz.SNlM0e||html().match(/"SNlM0e":"([^"]+)"/)?.[1];
   if(!at)throw Error('Gemini session unavailable');
   const params=new URLSearchParams({rpcids:'hNvQHb','source-path':'/app',bl:wiz.cfb2h||'', 'f.sid':wiz.FdrFJe||'',hl:'en',rt:'c'});
   const body=new URLSearchParams({'f.req':JSON.stringify([[['hNvQHb',JSON.stringify(['c_'+id.replace(/^c_/,''),1000,null,1,[0],[4],null,1]),null,'generic']]]),at});
   const response=await get('/_/BardChatUi/data/batchexecute?'+params,{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded;charset=UTF-8','X-Same-Domain':'1'},body});
   result=PAParsers.gemini(PAParsers.rpc(await response.text(),'hNvQHb'),id,document.title);
  }
  // Do not attach source cookies, auth/session responses, raw RPC or session tokens.
  if(currentId()===id)emit({snapshot:result});
 }catch{emit({error:'Source API could not be read. Refresh the signed-in chat; use a file export if the API format changed.'});}
 finally{busy=false;}
}
function schedule(){clearTimeout(timer);timer=setTimeout(capture,3000);}
new MutationObserver(schedule).observe(document.documentElement,{childList:true,subtree:true,characterData:true});
setInterval(()=>{if(location.href!==lastURL){lastURL=location.href;schedule();}},1000);
window.addEventListener('message',event=>{if(event.source===window&&event.origin===location.origin&&event.data?.type==='PA_SYNC_NOW')capture();});
schedule();
})();
