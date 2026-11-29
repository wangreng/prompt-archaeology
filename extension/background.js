const allowed={'https://claude.ai':'claude','https://chatgpt.com':'chatgpt','https://gemini.google.com':'gemini'};
let queue=Promise.resolve();
async function process(message,sender){
 const origin=new URL(sender.url||'about:blank').origin;
 if(!sender.tab||allowed[origin]!==message.platform)throw Error('Unsupported source');
 const platform=message.platform;
 const stored=await chrome.storage.local.get(['pairingToken','status']);
 const status=stored.status||{};const old=status[platform]||{count:0};
 if(message.error){status[platform]={...old,error:'Source API unavailable; refresh the chat or use a file export.'};}
 else{
  if(!stored.pairingToken)throw Error('Pair the extension with the local app first.');
  const s=message.snapshot;if(!s||s.platform!==platform)throw Error('Invalid capture');
  const response=await fetch('http://127.0.0.1:8000/api/ingest',{method:'POST',headers:{'Content-Type':'application/json','Authorization':'Bearer '+stored.pairingToken},body:JSON.stringify(s),redirect:'error'});
  if(!response.ok)throw Error('Local app rejected sync ('+response.status+'). Check pairing and server status.');
  const result=await response.json();
  status[platform]={lastSync:new Date().toISOString(),count:old.count+(result.status==='imported'?1:0),error:''};
 }
 await chrome.storage.local.set({status});
 return {ok:true};
}
chrome.runtime.onMessage.addListener((message,sender,reply)=>{
 if(message.kind!=='capture')return;
 queue=queue.catch(()=>{}).then(()=>process(message,sender)).then(reply,async error=>{
  const {status={}}=await chrome.storage.local.get('status');
  const platform=message.platform;
  if(['claude','chatgpt','gemini'].includes(platform)){status[platform]={...status[platform],error:error.message};await chrome.storage.local.set({status});}
  reply({ok:false});
 });
 return true;
});
