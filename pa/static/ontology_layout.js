/* Independent deterministic circle packing; no runtime libraries or randomness. */
(function(root){
  function pack(items,width=1000){
    width=Math.max(280,width);const placed=[],gap=20,max=Math.min(170,(width-48)/2);
    const sorted=[...items].sort((a,b)=>b.count-a.count||a.id.localeCompare(b.id));
    for(const item of sorted){
      const r=Math.min(max,76+15*Math.sqrt(Math.max(0,item.count||0)));
      let position=null;
      for(let y=r+24;y<20000&&!position;y+=12){
        const candidates=[];
        for(let x=r+24;x<=width-r-24;x+=12)candidates.push(x);
        if(!candidates.length)candidates.push(width/2);
        candidates.sort((a,b)=>Math.abs(a-width/2)-Math.abs(b-width/2)||a-b);
        for(const x of candidates){
          if(placed.every(p=>Math.hypot(x-p.x,y-p.y)>=r+p.r+gap)){position={x,y};break;}
        }
      }
      if(!position)throw new Error('Layout capacity exceeded');
      placed.push({...item,...position,r});
    }
    // Fill horizontal room by spreading centers, never shrinking circles or
    // collision gaps. A single column stays centered at its readable node size.
    let spread=Infinity;
    for(let i=0;i<placed.length;i++)for(let j=i+1;j<placed.length;j++){
      const a=placed[i],b=placed[j],distance=Math.abs(a.x-b.x);
      if(distance>0)spread=Math.min(spread,(width-48-a.r-b.r)/distance);
    }
    if(!Number.isFinite(spread))spread=1;
    spread=Math.max(1,spread);
    for(const n of placed)n.x*=spread;
    if(placed.length){
      const left=Math.min(...placed.map(n=>n.x-n.r)),right=Math.max(...placed.map(n=>n.x+n.r));
      const shiftX=(width-left-right)/2;
      for(const n of placed)n.x+=shiftX;
    }
    const natural=placed.length?Math.max(...placed.map(p=>p.y+p.r))+24:320;
    const height=Math.max(520,natural),shift=(height-natural)/2;
    return {width,height,nodes:placed.map(n=>({...n,y:n.y+shift}))};
  }
  function blobPath(r,seed){
    let h=0;for(const c of seed)h=(h*31+c.charCodeAt(0))>>>0;
    const points=Array.from({length:12},(_,i)=>{const a=i*Math.PI/6;const radius=r*(.92+.055*Math.sin(i*2.3+h));return [Math.cos(a)*radius,Math.sin(a)*radius];});
    const mid=(a,b)=>[(a[0]+b[0])/2,(a[1]+b[1])/2];
    const start=mid(points[11],points[0]);let d='M '+start[0]+' '+start[1];
    for(let i=0;i<12;i++){const end=mid(points[i],points[(i+1)%12]);d+=' Q '+points[i][0]+' '+points[i][1]+' '+end[0]+' '+end[1];}
    return d+' Z';
  }
  function lines(text,max=22){
    const words=String(text).split(/\s+/),result=[];let line='';
    for(const word of words){
      const pieces=word.length>max?word.match(new RegExp('.{1,'+max+'}','gu')):[word];
      for(const piece of pieces){if(line.length+piece.length+1>max){result.push(line);line=piece;}else line+=(line?' ':'')+piece;}
    }
    if(line)result.push(line);return result.filter(Boolean);
  }
  const api={pack,blobPath,lines};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.OntologyLayout=api;
})(typeof window==='undefined'?globalThis:window);
