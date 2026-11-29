window.addEventListener('message',event=>{
 if(event.source!==window||event.origin!==location.origin||event.data?.type!=='PA_CAPTURE')return;
 chrome.runtime.sendMessage({kind:'capture',platform:event.data.platform,snapshot:event.data.snapshot,error:event.data.error}).catch(()=>{});
});
chrome.runtime.onMessage.addListener(message=>{
 if(message.kind==='sync-now')window.postMessage({type:'PA_SYNC_NOW'},location.origin);
});
