/* Viomi V8 visual-only geometry and private annotation editor.
 * Portable, deterministic; no Home Assistant controls, robot commands, or network.
 * Region shapes are NOT verified robot room masks.
 */
(function(root,factory){
  "use strict";
  const api=factory();
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.ViomiVisualEngine=api;
})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const FORMAT="viomi-visual-editor-v1";
  const FLOOR=["parter","pietro"];
  const HEX=/^[a-f0-9]{64}$/;
  const CODE=/^(?:K(?:0|[1-9][0-9]{0,2})|U(?:[1-9]|1[0-9]|2[0-4]))$/;
  const MAX_REGIONS=80,MAX_PARTS=80,MAX_PINS=88,MAX_VERTICES=64;
  const fail=(why)=>{throw new Error(why);};
  const guard=(ok,why)=>{if(!ok)fail(why);};
  const plain=x=>x!==null&&typeof x==="object"&&!Array.isArray(x)&&
      (Object.getPrototypeOf(x)===Object.prototype||Object.getPrototypeOf(x)===null);
  const finite=x=>typeof x==="number"&&Number.isFinite(x);
  const exact=(obj,keys)=>plain(obj)&&Object.keys(obj).sort().join("|")===keys.slice().sort().join("|");
  const clone=obj=>JSON.parse(JSON.stringify(obj));
  function name(value){
    guard(typeof value==="string","Nazwa musi być tekstem");
    const result=value.trim().replace(/\s+/gu," ");
    guard(result.length>=1&&result.length<=60&&!/[<>{}\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/u.test(result),"Niedozwolona nazwa");
    return result;
  }
  function point(p){
    guard(Array.isArray(p)&&p.length===2&&p.every(v=>finite(v)&&v>=0&&v<=1000),"Punkt poza mapą");
    return p;
  }
  const cross=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
  const area=p=>p.reduce((sum,v,i)=>sum+v[0]*p[(i+1)%p.length][1]-p[(i+1)%p.length][0]*v[1],0)/2;
  const equals=(a,b,eps=1e-6)=>Math.abs(a[0]-b[0])<=eps&&Math.abs(a[1]-b[1])<=eps;
  function onSegment(a,b,p){
    return Math.abs(cross(a,b,p))<1e-7&&p[0]>=Math.min(a[0],b[0])-1e-7&&
      p[0]<=Math.max(a[0],b[0])+1e-7&&p[1]>=Math.min(a[1],b[1])-1e-7&&
      p[1]<=Math.max(a[1],b[1])+1e-7;
  }
  function intersects(a,b,c,d){
    const u=cross(a,b,c),v=cross(a,b,d),w=cross(c,d,a),z=cross(c,d,b);
    if((u>0&&v<0||u<0&&v>0)&&(w>0&&z<0||w<0&&z>0))return true;
    return onSegment(a,b,c)||onSegment(a,b,d)||onSegment(c,d,a)||onSegment(c,d,b);
  }
  function polygon(poly){
    guard(Array.isArray(poly)&&poly.length>=3&&poly.length<=MAX_VERTICES,"Nieprawidłowa liczba wierzchołków");
    poly.forEach(point);
    guard(Math.abs(area(poly))>=30,"Obszar jest za mały");
    for(let i=0;i<poly.length;i++){
      const a=poly[i],b=poly[(i+1)%poly.length];
      guard(!equals(a,b),"Powtórzony wierzchołek");
      for(let j=i+1;j<poly.length;j++){
        if(j===i+1||(i===0&&j===poly.length-1))continue;
        guard(!intersects(a,b,poly[j],poly[(j+1)%poly.length]),"Obrys się przecina");
      }
    }
    return poly;
  }
  function convex(poly){
    let sign=0;
    for(let i=0;i<poly.length;i++){
      const c=cross(poly[i],poly[(i+1)%poly.length],poly[(i+2)%poly.length]);
      if(Math.abs(c)<1e-8)continue;
      if(sign&&sign*c<0)return false;
      sign=Math.sign(c);
    }
    return !!sign;
  }
  function identity(floor,mapId,grid){
    guard(FLOOR.includes(floor)&&Number.isSafeInteger(mapId)&&mapId>0&&mapId<=0xffffffff&&
      typeof grid==="string"&&HEX.test(grid),"Niezgodna tożsamość prywatnej mapy");
    return {floor,map_id:mapId,grid_sha256:grid};
  }
  function fresh(floor,mapId,grid){
    return {format:FORMAT,snapshot_only:true,navigation_actions_allowed:false,
      ...identity(floor,mapId,grid),area_fraction:0.84,next_id:1,regions:[],pins:[]};
  }
  function valid(doc,expected){
    guard(exact(doc,["format","snapshot_only","navigation_actions_allowed","floor",
      "map_id","grid_sha256","area_fraction","next_id","regions","pins"])&&
      doc.format===FORMAT&&doc.snapshot_only===true&&doc.navigation_actions_allowed===false,
      "To nie jest prywatny dokument wizualny");
    const id=identity(doc.floor,doc.map_id,doc.grid_sha256);
    if(expected)guard(id.floor===expected.floor&&id.map_id===expected.map_id&&
      id.grid_sha256===expected.grid_sha256,"Zmieniła się mapa lub kondygnacja — import odrzucony");
    guard(finite(doc.area_fraction)&&doc.area_fraction>=0.55&&doc.area_fraction<=1&&
      Number.isSafeInteger(doc.next_id)&&doc.next_id>=1&&doc.next_id<=100000&&
      Array.isArray(doc.regions)&&doc.regions.length<=MAX_REGIONS&&
      Array.isArray(doc.pins)&&doc.pins.length<=MAX_PINS,
      "Przekroczono limity edytora");
    const seen=new Set(),pins=new Set();
    let parts=0;
    for(const r of doc.regions){
      guard(exact(r,["id","name","parts"])&&/^R[1-9][0-9]{0,5}$/.test(r.id)&&
        !seen.has(r.id)&&r.name===name(r.name)&&Array.isArray(r.parts)&&
        r.parts.length>=1&&r.parts.length<=MAX_PARTS,"Niespójny obszar");
      seen.add(r.id);parts+=r.parts.length;
      r.parts.forEach(polygon);
    }
    guard(parts<=MAX_PARTS,"Za dużo podobszarów");
    for(const pin of doc.pins){
      guard(exact(pin,["code","name","at"])&&typeof pin.code==="string"&&CODE.test(pin.code)&&
        !pins.has(pin.code)&&pin.name===name(pin.name),"Nieprawidłowa etykieta K/U");
      point(pin.at);pins.add(pin.code);
    }
    guard(!seen.has("R"+doc.next_id),"Kolizja numeru kolejnego obszaru");
    return doc;
  }
  function changed(doc,doEdit){
    const next=clone(valid(doc));
    doEdit(next);
    return valid(next,identity(doc.floor,doc.map_id,doc.grid_sha256));
  }
  function add(doc,poly,label){
    return changed(doc,d=>{
      guard(d.regions.length<MAX_REGIONS,"Zbyt wiele obszarów");
      d.regions.push({id:"R"+d.next_id++,name:name(label),parts:[polygon(poly)]});
    });
  }
  function rename(doc,id,label){
    return changed(doc,d=>{
      const r=d.regions.find(x=>x.id===id);
      guard(!!r,"Wybierz obszar");
      r.name=name(label);
    });
  }
  function remove(doc,id){
    return changed(doc,d=>{guard(d.regions.some(r=>r.id===id),"Nieznany obszar");
      d.regions=d.regions.filter(r=>r.id!==id);});
  }
  function moveVertex(doc,id,part,vertex,to){
    return changed(doc,d=>{
      const r=d.regions.find(x=>x.id===id);
      guard(!!r&&Number.isSafeInteger(part)&&Number.isSafeInteger(vertex)&&
        !!r.parts[part]&&!!r.parts[part][vertex],"Nieznany wierzchołek");
      r.parts[part][vertex]=point(to);
      polygon(r.parts[part]);
    });
  }
  function clip(poly,a,b,keepPositive){
    const inside=p=>keepPositive?cross(a,b,p)>=-1e-9:cross(a,b,p)<=1e-9;
    const out=[];
    const push=p=>{const safe=p.map(n=>Math.max(0,Math.min(1000,Math.round(n*1e6)/1e6)));
      if(!out.length||!equals(out[out.length-1],safe))out.push(safe);};
    for(let i=0;i<poly.length;i++){
      const s=poly[i],e=poly[(i+1)%poly.length],si=inside(s),ei=inside(e);
      if(si)push(s);
      if(si!==ei){
        const ds=cross(a,b,s),de=cross(a,b,e);
        const t=ds/(ds-de);
        push([s[0]+t*(e[0]-s[0]),s[1]+t*(e[1]-s[1])]);
      }
    }
    if(out.length>1&&equals(out[0],out[out.length-1]))out.pop();
    return out;
  }
  function split(doc,id,a,b){
    return changed(doc,d=>{
      point(a);point(b);guard(!equals(a,b),"Linia podziału ma zerową długość");
      const idx=d.regions.findIndex(r=>r.id===id);
      guard(idx>=0,"Wybierz istniejący obszar");
      const r=d.regions[idx];
      guard(r.parts.length===1&&convex(r.parts[0]),
        "Automatyczny podział wymaga jednego wypukłego obszaru. Wklęsły obrys narysuj ponownie.");
      guard(d.regions.length<MAX_REGIONS,"Za dużo obszarów");
      const one=clip(r.parts[0],a,b,true),two=clip(r.parts[0],a,b,false);
      polygon(one);polygon(two);
      const lost=Math.abs(Math.abs(area(one))+Math.abs(area(two))-Math.abs(area(r.parts[0])));
      guard(lost<1,"Podział nie zachowuje geometrii");
      const label=r.name.slice(0,56);
      d.regions.splice(idx,1,{id:"R"+d.next_id++,name:name(label+" A"),parts:[one]},
                            {id:"R"+d.next_id++,name:name(label+" B"),parts:[two]});
    });
  }
  function merge(doc,first,second){
    return changed(doc,d=>{
      guard(first!==second,"Wybierz dwa różne obszary");
      const a=d.regions.find(r=>r.id===first),b=d.regions.find(r=>r.id===second);
      guard(!!a&&!!b&&a.parts.length+b.parts.length<=MAX_PARTS,"Nie można połączyć obszarów");
      // A MultiPolygon is a VISUAL GROUP, not a geometric union of robot masks.
      a.parts.push(...b.parts);
      d.regions=d.regions.filter(r=>r.id!==second);
    });
  }
  function labelPin(doc,code,label,at){
    return changed(doc,d=>{
      guard(typeof code==="string"&&CODE.test(code),"Oczekiwano K10 lub U1");
      point(at);
      const p=d.pins.find(x=>x.code===code);
      if(p){p.name=name(label);p.at=at;}
      else {guard(d.pins.length<MAX_PINS,"Za dużo etykiet");d.pins.push({code,name:name(label),at});}
    });
  }
  function dropPin(doc,code){
    return changed(doc,d=>{guard(d.pins.some(p=>p.code===code),"Nieznana etykieta");
      d.pins=d.pins.filter(p=>p.code!==code);});
  }
  function areaFraction(doc,value){
    return changed(doc,d=>{guard(finite(value)&&value>=0.55&&value<=1,"Błędna wysokość obrazu");d.area_fraction=value;});
  }
  function importText(source,expected){
    guard(typeof source==="string"&&source.length<=120000,"Za duży plik");
    let parsed;
    try{parsed=JSON.parse(source);}catch(_){fail("Nieprawidłowy JSON");}
    return valid(parsed,expected);
  }
  // Pure fallback: local HTTP Home Assistant origins do not always expose
  // crypto.subtle. Verify immutable PNG identity in every browser.
  function sha256(bytes){
    guard(bytes instanceof Uint8Array && bytes.length<=8*1024*1024,
      "Nieprawidłowy obraz do kontroli SHA-256");
    const b=Array.from(bytes),bitlen=BigInt(b.length)*8n;
    b.push(128);while(b.length%64!==56)b.push(0);
    for(let i=7;i>=0;i--)b.push(Number((bitlen>>BigInt(i*8))&255n));
    const primes=[];
    for(let n=2;primes.length<64;n++)if(primes.every(p=>n%p!==0))primes.push(n);
    const frac=n=>Math.floor((n-Math.floor(n))*4294967296)>>>0;
    const H=primes.slice(0,8).map(n=>frac(Math.sqrt(n)));
    const K=primes.map(n=>frac(Math.cbrt(n)));
    const rr=(n,j)=>(n>>>j)|(n<<(32-j));
    for(let chunk=0;chunk<b.length;chunk+=64){
      const w=new Array(64).fill(0);
      for(let i=0;i<16;i++)
        w[i]=((b[chunk+4*i]<<24)|(b[chunk+4*i+1]<<16)|
              (b[chunk+4*i+2]<<8)|b[chunk+4*i+3])>>>0;
      for(let i=16;i<64;i++){
        const a=w[i-15],z=w[i-2];
        w[i]=(w[i-16]+(rr(a,7)^rr(a,18)^(a>>>3))+w[i-7]+
              (rr(z,17)^rr(z,19)^(z>>>10)))>>>0;
      }
      let [a,c,d,e,f,g,h,j]=H;
      for(let i=0;i<64;i++){
        const t1=(j+(rr(f,6)^rr(f,11)^rr(f,25))+
                  ((f&g)^(~f&h))+K[i]+w[i])>>>0;
        const t2=((rr(a,2)^rr(a,13)^rr(a,22))+
                  ((a&c)^(a&d)^(c&d)))>>>0;
        j=h;h=g;g=f;f=(e+t1)>>>0;e=d;d=c;c=a;
        a=(t1+t2)>>>0;
      }
      const updated=[a,c,d,e,f,g,h,j];
      for(let i=0;i<8;i++)H[i]=(H[i]+updated[i])>>>0;
    }
    return H.map(x=>x.toString(16).padStart(8,"0")).join("");
  }
  return Object.freeze({FORMAT,fresh,valid,identity,name,point,polygon,area,
    add,rename,remove,moveVertex,split,merge,labelPin,dropPin,areaFraction,importText,sha256});
});
