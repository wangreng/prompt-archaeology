async function render(){
 const {status={}}=await chrome.storage.local.get('status');const box=document.querySelector('#status');box.replaceChildren();
 for(const platform of ['claude','chatgpt','gemini']){
  const row=document.createElement('div');row.className='status-row';const title=document.createElement('strong');title.textContent=platform;
  const detail=document.createElement('span');const s=status[platform]||{};
  detail.textContent=s.error||((s.lastSync?new Date(s.lastSync).toLocaleString():'Not synced')+' · '+(s.count||0)+' revisions imported');
  row.append(title,detail);box.append(row);
 }
}
document.querySelector('#pair').onclick=async()=>{
 const field=document.querySelector('#token');const pairingToken=field.value.trim();
 if(pairingToken.length<32){document.querySelector('#message').textContent='Paste the complete local pairing token.';return;}
 await chrome.storage.local.set({pairingToken});field.value='';document.querySelector('#message').textContent='Paired locally. Open a supported chat to sync.';
};
document.querySelector('#sync').onclick=async()=>{
 const tabs=await chrome.tabs.query({url:['https://claude.ai/*','https://chatgpt.com/*','https://gemini.google.com/*']});
 await Promise.all(tabs.map(t=>chrome.tabs.sendMessage(t.id,{kind:'sync-now'}).catch(()=>{})));
 document.querySelector('#message').textContent='Sync requested for '+tabs.length+' open chat tabs.';
};
chrome.storage.onChanged.addListener(render);render();
