/* Adapted branch/model extraction and Gemini RPC parsing patterns; see THIRD_PARTY_NOTICES.md. */
(function(root){
'use strict';
const iso=(v)=>{if(v===null||v===undefined||v==='')throw Error('Missing source timestamp');const d=new Date(typeof v==='number'?(v<1e12?v*1000:v):v);if(!Number.isFinite(+d))throw Error('Invalid source timestamp');return d.toISOString();};
const text=(v)=>typeof v==='string'?v:Array.isArray(v)?v.map(x=>typeof x==='string'?x:(x?.type==='text'?x.text:'')).filter(Boolean).join('\n'):'';
function envelope(platform,id,title,messages,created,updated,model){
 if(!id||!messages.some(m=>m.sender==='human'&&m.text.trim()))throw Error('No user messages');
 return {platform,id:String(id),updated_at:iso(updated),conversation:{uuid:platform+':'+id,platform,name:title||'Untitled conversation',created_at:iso(created),updated_at:iso(updated),model:model||'unknown',chat_messages:messages}};
}
function chatgpt(data,id){
 const map=data.mapping||{};let node=map[data.current_node];if(!node)throw Error('Active branch unavailable');
 const chain=[],seen=new Set();
 while(node){const key=node.id||Object.keys(map).find(k=>map[k]===node);if(seen.has(key))throw Error('Cyclic branch');seen.add(key);chain.push(node);if(!node.parent)break;if(!map[node.parent])throw Error('Broken branch');node=map[node.parent];}
 chain.reverse();
 const messages=chain.flatMap(n=>{const m=n.message;const role=m?.author?.role;if(!['user','assistant'].includes(role))return [];const body=text(m.content?.parts);if(!body)return [];return [{source_id:n.id||Object.keys(map).find(k=>map[k]===n),sender:role==='user'?'human':'assistant',text:body,created_at:iso(m.create_time??data.create_time),model:m.metadata?.model_slug||undefined}];});
 const model=[...messages].reverse().find(m=>m.model)?.model;
 return envelope('chatgpt',id||data.conversation_id||data.id,data.title,messages,data.create_time,data.update_time||messages.at(-1)?.created_at,model);
}
function claude(data,id){
 let messages=data.chat_messages||[];
 if(data.current_leaf_message_uuid){
  const map=new Map(messages.map(m=>[m.uuid,m]));let node=map.get(data.current_leaf_message_uuid);const chain=[],seen=new Set();if(!node)throw Error('Active branch unavailable');
  while(node){if(seen.has(node.uuid))throw Error('Cyclic branch');seen.add(node.uuid);chain.push(node);if(!node.parent_message_uuid)break;node=map.get(node.parent_message_uuid);if(!node)throw Error('Broken branch');}messages=chain.reverse();
 }
 const result=messages.filter(m=>['human','user','assistant'].includes(m.sender)).map(m=>({sender:m.sender==='user'?'human':m.sender,text:m.text||text(m.content),created_at:iso(m.created_at||data.created_at),model:m.model||undefined}));
 return envelope('claude',id||data.uuid,data.name,result,data.created_at,data.updated_at||result.at(-1)?.created_at,data.model||[...result].reverse().find(m=>m.model)?.model);
}
function rpc(textValue,rpcId){
 const body=String(textValue).replace(/^\s*\)\]\}'[^\n]*\n/,'');const bytes=new TextEncoder().encode(body);const decode=new TextDecoder();let pos=0,frames=[];
 while(pos<bytes.length){
  while(bytes[pos]===10||bytes[pos]===13||bytes[pos]===32)pos++;
  if(pos>=bytes.length)break;
  let end=pos;while(end<bytes.length&&bytes[end]!==10)end++;
  const header=decode.decode(bytes.slice(pos,end));const size=Number(header);
  if(!Number.isInteger(size)||size<0){try{frames.push(JSON.parse(decode.decode(bytes.slice(pos))));}catch{}break;}
  pos=end+1;try{frames.push(JSON.parse(decode.decode(bytes.slice(pos,pos+size))));}catch{throw Error('Invalid Gemini frame');}pos+=size;
 }
 for(const frame of frames)for(const part of frame||[]){
  if((part[0]==='wrb.fr'?part[1]:part[0])===rpcId)return typeof part[2]==='string'?JSON.parse(part[2]):part[2];
 }
 throw Error('Gemini response format changed');
}
function gemini(data,id,title){
 const turns=[];
 const user=t=>{const x=t?.[2]?.[0];return typeof x==='string'?x:typeof x?.[0]==='string'?x[0]:typeof x?.[0]?.[0]==='string'?x[0][0]:'';};
 const answer=t=>{const c=t?.[3]?.[0]?.[0];const x=c?.[1];return typeof x==='string'?x:typeof x?.[0]==='string'?x[0]:'';};
 function walk(n){if(!Array.isArray(n))return;if(user(n)){turns.push(n);return;}for(const x of n)walk(x);}
 walk(data);
 const messages=turns.flatMap(t=>{const created_at=iso(t?.[4]?.[0]);return [{sender:'human',text:user(t),created_at},...(answer(t)?[{sender:'assistant',text:answer(t),created_at}]:[])];});
 messages.sort((a,b)=>a.created_at.localeCompare(b.created_at));
 return envelope('gemini',id.replace(/^c_/,''),title,messages,messages[0]?.created_at,messages.at(-1)?.created_at,'unknown');
}
const api={chatgpt,claude,gemini,rpc};root.PAParsers=api;if(typeof module!=='undefined')module.exports=api;
})(globalThis);
