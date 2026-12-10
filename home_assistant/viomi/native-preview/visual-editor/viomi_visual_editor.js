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
  const FORMAT="viomi-visual-editor-v2";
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
  function identity(floor,imageSHA){
    guard(FLOOR.includes(floor)&&typeof imageSHA==="string"&&HEX.test(imageSHA),
      "Nieznana tożsamość prywatnego obrazu PNG");
    return {floor,image_sha256:imageSHA};
  }
  function fresh(floor,imageSHA){
    return {format:FORMAT,snapshot_only:true,navigation_actions_allowed:false,
      ...identity(floor,imageSHA),area_fraction:0.84,next_id:1,regions:[],pins:[]};
  }
  function valid(doc,expected){
    guard(exact(doc,["format","snapshot_only","navigation_actions_allowed","floor",
      "image_sha256","area_fraction","next_id","regions","pins"])&&
      doc.format===FORMAT&&doc.snapshot_only===true&&doc.navigation_actions_allowed===false,
      "To nie jest prywatny dokument wizualny");
    const id=identity(doc.floor,doc.image_sha256);
    if(expected)guard(id.floor===expected.floor&&
      id.image_sha256===expected.image_sha256,"Zmienił się obraz lub kondygnacja — import odrzucony");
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
    return valid(next,identity(doc.floor,doc.image_sha256));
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


/* Split actual existing diagnostic K/U pixel masks; never SLAM navigation.
 * Pure offline logic. All coordinates in full private source PNG pixels.
 * A cut is admitted only if it yields precisely two connected interiors.
 */
(function(root,factory){
  "use strict";
  const api=factory();
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.ViomiNativeSplit=api;
})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const FORMAT="viomi-native-candidate-split-v1";
  const SHA=/^[a-f0-9]{64}$/;
  const fail=reason=>{throw Error(reason);};
  const guard=(ok,reason)=>{if(!ok)fail(reason);};
  const validPoint=(p,w,h)=>Array.isArray(p)&&p.length===2&&
    p.every(x=>Number.isFinite(x))&&p[0]>=0&&p[0]<w&&p[1]>=0&&p[1]<h;
  const validName=x=>typeof x==="string"&&x.trim().length>0&&x.trim().length<=60&&
    !/[<>{}\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/u.test(x);
  function decodeLabels(rgba,w,h){
    guard(rgba instanceof Uint8Array||rgba instanceof Uint8ClampedArray,
      "Niepoprawne piksele maski");
    guard(Number.isSafeInteger(w)&&Number.isSafeInteger(h)&&
      w>0&&h>0&&w*h<=2000000&&rgba.length===w*h*4,
      "Maska ma nieprawidłowy rozmiar");
    const labels=new Uint16Array(w*h);
    for(let i=0;i<labels.length;i++){
      const red=rgba[i*4],green=rgba[i*4+1],blue=rgba[i*4+2],alpha=rgba[i*4+3];
      guard(alpha===255,"Maska wymaga nieprzezroczystego PNG");
      if(red===0&&green===0&&blue===0)continue;
      if(green===1&&blue===0){labels[i]=red+1;continue;}
      if(red===0&&green===2&&blue>=1&&blue<=24){labels[i]=257+blue;continue;}
      fail("Obraz nie jest kwalifikowaną maską K/U");
    }
    return labels;
  }
  function codeAt(labels,w,h,x,y){
    guard(labels instanceof Uint16Array&&labels.length===w*h,"Brak maski K/U");
    guard(validPoint([x,y],w,h),"Punkt poza mapą");
    const v=labels[Math.floor(y)*w+Math.floor(x)];
    if(v===0)return null;
    return v>=258?"U"+(v-257):"K"+(v-1);
  }
  function maskFor(labels,w,h,code){
    const m=/^([KU])([0-9]{1,3})$/.exec(code);
    guard(m&&((m[1]==="K"&&Number(m[2])<=255)||
      (m[1]==="U"&&Number(m[2])>=1&&Number(m[2])<=24)),
      "Niepoprawny kod obszaru");
    guard(labels instanceof Uint16Array&&labels.length===w*h&&w*h<=2000000,
      "Nieprawidłowy obraz obszarów");
    const v=m[1]==="K"?Number(m[2])+1:Number(m[2])+257;
    const mask=new Uint8Array(w*h);
    let count=0;
    for(let i=0;i<mask.length;i++)if(labels[i]===v){mask[i]=1;count++;}
    guard(count>=80,"Istniejąca maska obszaru jest zbyt mała");
    return mask;
  }
  function components(mask,w,h,barrier){
    const n=w*h,vis=new Uint8Array(n),out=[];
    for(let seed=0;seed<n;seed++){
      if(!mask[seed]||vis[seed]||(barrier&&barrier[seed]))continue;
      const queue=new Int32Array(n);
      let head=0,tail=1,sumX=0,sumY=0;
      const members=[];vis[seed]=1;queue[0]=seed;
      while(head<tail){
        const i=queue[head++],x=i%w,y=Math.floor(i/w);
        members.push(i);sumX+=x;sumY+=y;
        const neigh=[x?i-1:-1,x+1<w?i+1:-1,y?i-w:-1,y+1<h?i+w:-1];
        for(const j of neigh)if(j>=0&&mask[j]&&!vis[j]&&!(barrier&&barrier[j])){
          vis[j]=1;queue[tail++]=j;
        }
      }
      out.push({members,count:members.length,cx:sumX/members.length,
                cy:sumY/members.length});
      if(out.length>8)fail("Maska zawiera wiele niespójnych części");
    }
    return out;
  }
  function distanceToSegment(px,py,a,b){
    const dx=b[0]-a[0],dy=b[1]-a[1],t=Math.max(0,Math.min(1,
      ((px-a[0])*dx+(py-a[1])*dy)/(dx*dx+dy*dy)));
    return Math.hypot(px-(a[0]+t*dx),py-(a[1]+t*dy));
  }
  function split(mask,w,h,a,b){
    guard(mask instanceof Uint8Array&&mask.length===w*h&&w*h<=2000000,
      "Brak zweryfikowanej maski obszaru");
    guard(validPoint(a,w,h)&&validPoint(b,w,h),
      "Linia podziału wychodzi poza obraz");
    const dx=b[0]-a[0],dy=b[1]-a[1];
    guard(Math.abs(dy)>=Math.max(12,1.3*Math.abs(dx)),
      "Dla podziału K11 użyj linii biegnącej od góry do dołu");
    guard(components(mask,w,h,null).length===1,
      "Źródłowy obszar K/U nie jest spójny");
    const barrier=new Uint8Array(mask.length);
    let affected=0,total=0;
    for(let i=0;i<mask.length;i++)if(mask[i])total++;
    const xmin=Math.max(0,Math.floor(Math.min(a[0],b[0])-2));
    const xmax=Math.min(w-1,Math.ceil(Math.max(a[0],b[0])+2));
    const ymin=Math.max(0,Math.floor(Math.min(a[1],b[1])-2));
    const ymax=Math.min(h-1,Math.ceil(Math.max(a[1],b[1])+2));
    for(let y=ymin;y<=ymax;y++)for(let x=xmin;x<=xmax;x++){
      const index=y*w+x;
      if(mask[index]&&distanceToSegment(x+.5,y+.5,a,b)<=0.86){
        barrier[index]=1;affected++;
      }
    }
    guard(affected>=4&&affected<Math.min(10000,total*.12),
      "Linia nie przecina K11 albo usuwa zbyt dużą część maski");
    const c=components(mask,w,h,barrier);
    guard(c.length===2,"Linia musi rozdzielać K11 na dokładnie dwa spójne obszary");
    guard(c.every(v=>v.count>=Math.max(40,Math.floor(total*.04))),
      "Podział tworzy zbyt mały lub przypadkowy fragment");
    c.sort((a,b)=>a.cx-b.cx);
    guard(c[1].cx-c[0].cx>=5,"Nie udało się rozróżnić lewej i prawej części");
    const owner=new Uint8Array(mask.length);
    for(let i=0;i<2;i++)for(const px of c[i].members)owner[px]=i+1;
    // Restore every cut pixel to one of the two regions: no erased area.
    for(let i=0;i<barrier.length;i++)if(barrier[i]){
      const x=i%w,y=Math.floor(i/w);
      const lineX=a[0]+(b[0]-a[0])*(y-a[1])/(b[1]-a[1]);
      owner[i]=x+.5<lineX?1:2;
    }
    const stats=[0,0,0];
    for(let i=0;i<owner.length;i++){
      guard(Boolean(owner[i])===Boolean(mask[i]),"Podział zmienił oryginalną maskę");
      stats[owner[i]]++;
    }
    // A cut must not produce remote detached islands on either side.
    for(let k=1;k<=2;k++){
      const region=new Uint8Array(mask.length);
      for(let i=0;i<region.length;i++)if(owner[i]===k)region[i]=1;
      guard(components(region,w,h,null).length===1,
        "Podział utworzył niespójną część");
    }
    return {owner,left:stats[1],right:stats[2],cut:affected,total};
  }
  function plan({floor,imageSha,maskSha,code,rightName,a,b,result,w,h}){
    guard(floor==="parter"||floor==="pietro","Nieznana kondygnacja");
    guard(typeof imageSha==="string"&&SHA.test(imageSha)&&
          typeof maskSha==="string"&&SHA.test(maskSha),
          "Brak tożsamości prywatnej maski");
    guard(validName(rightName)&&validPoint(a,w,h)&&validPoint(b,w,h)&&
          /^K(?:0|[1-9][0-9]{0,2})$/.test(code)&&
          result&&result.total===result.left+result.right&&
          result.left>0&&result.right>0,
          "Niepoprawny projekt podziału");
    return {format:FORMAT,snapshot_only:true,navigation_actions_allowed:false,
      floor,image_sha256:imageSha,mask_sha256:maskSha,source_code:code,
      left_code:code,right_name:rightName.trim(),a:[...a],b:[...b],
      left_cells:result.left,right_cells:result.right,original_cells:result.total};
  }
  function verifyPlan(doc,{floor,imageSha,maskSha,labels,w,h}){
    guard(doc&&typeof doc==="object"&&!Array.isArray(doc)&&
      Object.keys(doc).sort().join("|")===
      ["format","snapshot_only","navigation_actions_allowed","floor",
       "image_sha256","mask_sha256","source_code","left_code","right_name",
       "a","b","left_cells","right_cells","original_cells"].sort().join("|"),
      "Nieznany format projektu podziału");
    guard(doc.format===FORMAT&&doc.snapshot_only===true&&
      doc.navigation_actions_allowed===false&&doc.floor===floor&&
      doc.image_sha256===imageSha&&doc.mask_sha256===maskSha&&
      doc.left_code===doc.source_code&&validName(doc.right_name),
      "Projekt dotyczy innej wersji maski lub zawiera niebezpieczne ustawienia");
    const s=split(maskFor(labels,w,h,doc.source_code),w,h,doc.a,doc.b);
    guard(s.left===doc.left_cells&&s.right===doc.right_cells&&
      s.total===doc.original_cells,
      "Wynik podziału różni się od zapisanego projektu");
    return s;
  }
  return Object.freeze({decodeLabels,codeAt,maskFor,split,plan,verifyPlan,FORMAT});
});


/* Read-only HA Media transport for a cross-browser private Viomi room split.
 * No writable endpoint, HA service call, robot command, or map edit.
 * The 1x1 PNG is fetched via authenticated media_source/resolve_media and
 * its tEXt payload is a UTF-8 JSON copy validated against the original mask.
 */
(function(root,factory){
  "use strict";
  const api=factory();
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
  else root.ViomiPrivatePlanMedia=api;
})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const NAMES=new Set(["ViomiFloor","ViomiSourceSHA256","ViomiMaskSHA256",
                       "ViomiPlanSHA256","ViomiPlanBase64"]);
  const SHA=/^[a-f0-9]{64}$/;
  const guard=(ok,msg)=>{if(!ok)throw Error(msg);};
  const get32=(bytes,p)=>((bytes[p]*0x1000000+bytes[p+1]*0x10000+
                          bytes[p+2]*256+bytes[p+3])>>>0);
  function crc32(bytes,start,end){
    let c=0xffffffff;
    for(let i=start;i<end;i++){
      c^=bytes[i];
      for(let j=0;j<8;j++)c=c&1?(c>>>1)^0xedb88320:c>>>1;
    }
    return(c^0xffffffff)>>>0;
  }
  function ascii(bytes,start,end){
    let result="";
    for(let i=start;i<end;i++){
      guard(bytes[i]<128,"Niepoprawne kodowanie metadanych");
      result+=String.fromCharCode(bytes[i]);
    }
    return result;
  }
  function read(bytes){
    guard(bytes instanceof Uint8Array&&bytes.length>80&&bytes.length<=12000,
      "Niepoprawny rozmiar prywatnego PNG");
    const magic=[137,80,78,71,13,10,26,10];
    guard(magic.every((v,i)=>bytes[i]===v),"Brak nagłówka PNG");
    let pos=8,header=false,ended=false,hasImage=false,seenChunks=0;
    const metadata={};
    while(pos<bytes.length){
      guard(++seenChunks<=30&&pos+12<=bytes.length,"Uszkodzony PNG projektu");
      const size=get32(bytes,pos),end=pos+12+size;
      guard(size<=8192&&end<=bytes.length,"Zbyt duży fragment PNG");
      guard(crc32(bytes,pos+4,pos+8+size)===get32(bytes,pos+8+size),
        "Niepoprawna suma CRC PNG projektu");
      const name=ascii(bytes,pos+4,pos+8);
      if(name==="IHDR"){
        guard(!header&&pos===8&&size===13&&get32(bytes,pos+8)===1&&
              get32(bytes,pos+12)===1&&
              bytes[pos+16]===8&&bytes[pos+17]===2&&
              bytes[pos+18]===0&&bytes[pos+19]===0&&
              bytes[pos+20]===0,"Nieznany format obrazu projektu");
        header=true;
      }else if(name==="IDAT"){
        guard(header&&!ended&&size>0,"Brak obrazka projektu");
        hasImage=true;
      }else if(name==="tEXt"){
        let zero=pos+8;
        while(zero<pos+8+size&&bytes[zero]!==0)zero++;
        guard(zero<pos+8+size,"Brak separatora metadanych");
        const key=ascii(bytes,pos+8,zero);
        if(NAMES.has(key)){
          guard(metadata[key]===undefined,"Powtórzony identyfikator projektu");
          metadata[key]=ascii(bytes,zero+1,pos+8+size);
        }
      }else if(name==="IEND"){
        guard(size===0&&end===bytes.length,"Dane za końcem PNG");
        ended=true;
      }
      pos=end;
    }
    guard(header&&hasImage&&ended,"Niekompletny prywatny PNG");
    guard(metadata.ViomiFloor==="parter"||metadata.ViomiFloor==="pietro",
          "Nieznana kondygnacja w zapisie");
    for(const key of ["ViomiSourceSHA256","ViomiMaskSHA256","ViomiPlanSHA256"])
      guard(SHA.test(metadata[key]||""),"Nieznana suma projektu");
    const base=metadata.ViomiPlanBase64;
    guard(typeof base==="string"&&base.length>0&&base.length<=6500&&
          /^[A-Za-z0-9_-]+$/.test(base),"Niepoprawny format JSON w PNG");
    const padded=base.replace(/-/g,"+").replace(/_/g,"/")+
      "=".repeat((4-base.length%4)%4);
    const binary=atob(padded),raw=new Uint8Array(binary.length);
    for(let i=0;i<binary.length;i++)raw[i]=binary.charCodeAt(i);
    guard(raw.length>0&&raw.length<=4096,"Projekt przekracza dozwolony rozmiar");
    const decoded=new TextDecoder("utf-8",{fatal:true}).decode(raw);
    return {metadata,raw,doc:JSON.parse(decoded)};
  }
  function verify(bytes,{floor,imageSha,maskSha,Native,Engine,labels,w,h}){
    const value=read(bytes),meta=value.metadata;
    guard(meta.ViomiFloor===floor&&meta.ViomiSourceSHA256===imageSha&&
      meta.ViomiMaskSHA256===maskSha&&Engine.sha256(value.raw)===
      meta.ViomiPlanSHA256,"Zapis HA dotyczy innej wersji źródłowej mapy");
    const split=Native.verifyPlan(value.doc,{floor,imageSha,maskSha,labels,w,h});
    return {doc:value.doc,split,sha256:meta.ViomiPlanSHA256};
  }
  return Object.freeze({read,verify});
});


/* Private historical dual-mask display. No map overlay, network or device actions. */
(function(root,factory){
  const api=factory();
  if(typeof module==="object"&&module.exports)module.exports=api;
  else root.ViomiDualMaskDisplay=api;
})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const FORMAT="viomi-private-dual-mask-display-v1";
  const MAX_PIXELS=2000000,MAX_FILE=5600000;
  const SHA=/^[a-f0-9]{64}$/;
  function need(ok){if(!ok)throw Error("Nieprawidłowy prywatny podgląd MRPT/3i");}
  function keys(value,expected){
    return value!==null&&typeof value==="object"&&!Array.isArray(value)&&
      Object.keys(value).sort().join(",")===expected.slice().sort().join(",");
  }
  function mask(value,hash){
    need(keys(value,["width","height","sha256","cells_base64"]));
    const {width:w,height:h}=value;
    need(Number.isInteger(w)&&Number.isInteger(h)&&w>0&&h>0&&
         w<=2048&&h<=2048&&w*h<=MAX_PIXELS&&
         typeof value.sha256==="string"&&SHA.test(value.sha256));
    const b64=value.cells_base64;
    need(typeof b64==="string"&&b64.length===4*Math.ceil(w*h/3)&&
         /^[A-Za-z0-9+/]+={0,2}$/.test(b64));
    let binary;
    try{binary=atob(b64);}catch(_){need(false);}
    need(binary.length===w*h);
    const cells=new Uint8Array(binary.length),counts=[0,0,0,0];
    for(let i=0;i<binary.length;i++){
      const n=binary.charCodeAt(i);need(n<=3);cells[i]=n;counts[n]++;
    }
    need(counts[1]>=8&&counts[2]>=8&&counts[3]>=5&&hash(cells)===value.sha256);
    return {w,h,cells,counts};
  }
  function parse(text,hash){
    need(typeof text==="string"&&text.length<=MAX_FILE&&typeof hash==="function");
    let value;
    try{value=JSON.parse(text);}catch(_){need(false);}
    need(keys(value,["format","preview_only","navigation_authorized",
                     "firmware_map_write_authorized","source_fingerprints","native","cloud"]));
    need(value.format===FORMAT&&value.preview_only===true&&
         value.navigation_authorized===false&&value.firmware_map_write_authorized===false&&
         Array.isArray(value.source_fingerprints)&&value.source_fingerprints.length===4&&
         value.source_fingerprints.every(s=>typeof s==="string"&&SHA.test(s)));
    return {native:mask(value.native,hash),cloud:mask(value.cloud,hash)};
  }
  const COLORS=[[0,0,0,0],[0,114,178,255],[230,159,0,255],[180,50,80,255]];
  function pixels(view){
    const rgba=new Uint8ClampedArray(view.cells.length*4);
    for(let i=0;i<view.cells.length;i++)rgba.set(COLORS[view.cells[i]],4*i);
    return rgba;
  }
  function draw(canvas,view){
    canvas.width=view.w;canvas.height=view.h;
    const ctx=canvas.getContext("2d");
    need(ctx);
    const image=ctx.createImageData(view.w,view.h);
    image.data.set(pixels(view));
    ctx.putImageData(image,0,0);
  }
  return Object.freeze({FORMAT,MAX_FILE,parse,pixels,draw});
});


/* Native archive workspace, client-side geometric preview ONLY.
 * No cloud, network, persistent edit or device API.
 */
(function(root,factory){
  const api=factory();
  if(typeof module==="object"&&module.exports)module.exports=api;
  else root.ViomiNativeWorkspace=api;
})(typeof globalThis!=="undefined"?globalThis:this,function(){
  "use strict";
  const FORMAT="viomi-private-native-workspace-v1",MAX_FILE=8*1024*1024;
  const MAX_PIXELS=2000000,MAX_POINTS=500000,SHA=/^[a-f0-9]{64}$/;
  // Private, ephemeral provenance: no room IDs, no persistent alias store.
  const verifiedWorkspaces=new WeakMap(),renameSources=new WeakMap();
  function need(ok,reason="unqualified_input"){if(!ok)throw Error(reason);}
  function keys(value,wanted){
    return value!==null&&typeof value==="object"&&!Array.isArray(value)&&
      Object.keys(value).sort().join(",")===wanted.slice().sort().join(",");
  }
  function crc(bytes,start,end){
    let n=0xffffffff;
    for(let i=start;i<end;i++){
      n^=bytes[i];for(let j=0;j<8;j++)n=(n>>>1)^((n&1)?0xedb88320:0);
    }
    return (n^0xffffffff)>>>0;
  }
  function ascii(bytes,start,end){
    let text="";
    for(let i=start;i<end;i++){need(bytes[i]<128);text+=String.fromCharCode(bytes[i]);}
    return text;
  }
  function dimensions(w,h){
    need(Number.isInteger(w)&&Number.isInteger(h)&&w>=2&&h>=2&&
         w<=2048&&h<=2048&&w*h<=MAX_PIXELS);
  }
  function validateMeta(meta,floor,w,h){
    need(keys(meta,["format","archive_label","archive_sha256","source_fingerprints",
      "width","height","room_count","pixels_sha256","preview_only",
      "navigation_authorized","firmware_map_write_authorized"]));
    dimensions(w,h);
    need(meta.format===FORMAT&&["parter","pietro"].includes(floor)&&meta.archive_label===floor&&
         meta.width===w&&meta.height===h&&Number.isInteger(meta.room_count)&&
         meta.room_count>=1&&meta.room_count<=64&&meta.preview_only===true&&
         meta.navigation_authorized===false&&meta.firmware_map_write_authorized===false&&
         [meta.archive_sha256,meta.pixels_sha256].every(s=>typeof s==="string"&&SHA.test(s))&&
         Array.isArray(meta.source_fingerprints)&&meta.source_fingerprints.length===3&&
         meta.source_fingerprints.every(s=>typeof s==="string"&&SHA.test(s)));
    return meta;
  }
  function metadata(bytes,floor){
    need(bytes instanceof Uint8Array&&bytes.length>=60&&bytes.length<=MAX_FILE&&
         bytes.slice(0,8).join(",")==="137,80,78,71,13,10,26,10");
    const v=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
    let pos=8,w=0,h=0,meta=null,idat=false,end=false;
    while(pos+12<=bytes.length){
      const size=v.getUint32(pos),next=pos+12+size;
      need(size<=MAX_FILE&&next<=bytes.length&&
           crc(bytes,pos+4,pos+8+size)===v.getUint32(pos+8+size));
      const tag=ascii(bytes,pos+4,pos+8);
      if(tag==="IHDR"){
        need(pos===8&&size===13);
        w=v.getUint32(pos+8);h=v.getUint32(pos+12);dimensions(w,h);
        need(bytes.slice(pos+16,pos+21).join(",")==="8,2,0,0,0");
      }else if(tag==="tEXt"){
        need(w&&h&&meta===null&&!idat&&size<=1024);
        const text=ascii(bytes,pos+8,pos+8+size),prefix="ViomiWorkspace\0";
        need(text.startsWith(prefix));
        meta=validateMeta(JSON.parse(text.slice(prefix.length)),floor,w,h);
      }else if(tag==="IDAT"){
        need(meta!==null&&!idat&&size>0);idat=true;
      }else if(tag==="IEND"){
        need(idat&&size===0&&next===bytes.length);end=true;
      }else need(false);
      pos=next;
      if(end)break;
    }
    need(end&&meta!==null);return meta;
  }
  function decode(meta,rgba,hash){
    const {width:w,height:h,room_count:n}=validateMeta(meta,meta.archive_label,meta.width,meta.height);
    need(rgba.length===w*h*4&&typeof hash==="function");
    const rgb=new Uint8Array(w*h*3),mid=new Uint8Array(w*h),
      strong=new Uint8Array(w*h),bg=new Uint8Array(w*h);
    const cm=new Uint32Array(n+1),cs=new Uint32Array(n+1);
    for(let i=0;i<mid.length;i++){
      const m=rgba[4*i],s=rgba[4*i+1],b=rgba[4*i+2];
      need(rgba[4*i+3]===255&&m<=n&&s<=n&&b<=4&&
           (!s||(s===m&&b===2))&&(!m||b===2||b===4));
      rgb.set([m,s,b],i*3);mid[i]=m;strong[i]=s;bg[i]=b;cm[m]++;cs[s]++;
    }
    need(hash(rgb)===meta.pixels_sha256&&mid.length-cm[0]<=MAX_POINTS);
    for(let k=1;k<=n;k++)need(cs[k]>0&&cs[k]<=cm[k]&&cs[k]/cm[k]>=.90);
    const work=Object.freeze({w,h,n,mid,strong,bg,floor:meta.archive_label});
    verifiedWorkspaces.set(work,Object.freeze({
      archiveLabel:meta.archive_label,archiveSHA256:meta.archive_sha256,
      fingerprints:Object.freeze(meta.source_fingerprints.slice()),
      pixelsSHA256:meta.pixels_sha256
    }));
    return work;
  }
  function decodePng(bytes,floor,rgba,hash){
    const meta=metadata(bytes,floor),work=decode(meta,rgba,hash);
    const provenance=verifiedWorkspaces.get(work);
    verifiedWorkspaces.set(work,Object.freeze({...provenance,pngSHA256:hash(bytes)}));
    return work;
  }
  function renamePreview(work,selected,name){
    need(verifiedWorkspaces.has(work),"unqualified_input");
    need(Number.isInteger(selected)&&selected>=1&&selected<=work.n,"room_not_eligible");
    // Match the conservative Python name policy without normalization.
    // 60 Unicode scalar values imply at most 240 UTF-8 bytes.
    need(typeof name==="string"&&name===name.trim()&&
         Array.from(name).length>=1&&Array.from(name).length<=60&&
         !/[\p{C}<>{}]/u.test(name),"invalid_name");
    const result=Object.freeze({
      format:"viomi-workspace-visual-name-preview-v1",selected,name,
      previewOnly:true,nativeDeltaVerified:false,
      liveMapIdentityVerified:false,navigationAuthorized:false,
      firmwareWriteAuthorized:false
    });
    renameSources.set(result,verifiedWorkspaces.get(work));
    return result;
  }
  function renameMatches(work,result){
    return verifiedWorkspaces.has(work)&&renameSources.has(result)&&
           renameSources.get(result)===verifiedWorkspaces.get(work);
  }
  function renameIntent(work,draft,mirror=false){
    need(renameMatches(work,draft)&&typeof mirror==="boolean","unqualified_input");
    const p=verifiedWorkspaces.get(work);
    need(typeof p.pngSHA256==="string"&&SHA.test(p.pngSHA256),"unqualified_input");
    return Object.freeze({
      format:"viomi-private-native-rename-intent-v1",
      archive_label:p.archiveLabel,archive_sha256:p.archiveSHA256,
      source_fingerprints:Object.freeze(p.fingerprints.slice()),
      workspace_png_sha256:p.pngSHA256,pixels_sha256:p.pixelsSHA256,
      room_count:work.n,room_ordinal:draft.selected,requested_name:draft.name,
      update_exact_plan_name_mirrors:mirror,preview_only:true,
      native_delta_verified:false,navigation_authorized:false,
      firmware_map_write_authorized:false
    });
  }
  function validateRenameResult(value,mirror){
    const wanted=["format","hypothetical_native_delta_verified",
      "all_non_name_room_fields_preserved","cleaning_plan_parameters_preserved",
      "source_files_unchanged","exact_plan_name_mirrors_previewed",
      "update_exact_plan_name_mirrors","firmware_map_write_authorized",
      "navigation_authorized","persistence_verified"];
    need(keys(value,wanted)&&typeof mirror==="boolean"&&
      value.format==="viomi-native-rename-service-result-v1"&&
      value.hypothetical_native_delta_verified===true&&
      value.all_non_name_room_fields_preserved===true&&
      value.cleaning_plan_parameters_preserved===true&&
      value.source_files_unchanged===true&&
      value.update_exact_plan_name_mirrors===mirror&&
      value.firmware_map_write_authorized===false&&
      value.navigation_authorized===false&&value.persistence_verified===false&&
      Number.isInteger(value.exact_plan_name_mirrors_previewed)&&
      value.exact_plan_name_mirrors_previewed>=0&&value.exact_plan_name_mirrors_previewed<=16384&&
      (mirror||value.exact_plan_name_mirrors_previewed===0),"unqualified_input");
    return Object.freeze({...value});
  }
  function line(a,b,w,h){
    need([a,b].every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isInteger)&&
         p[0]>=0&&p[0]<w&&p[1]>=0&&p[1]<h),"invalid_line");
    need(a[0]!==b[0]||a[1]!==b[1],"invalid_line");
    need(a[0]===b[0]||a[1]===b[1],"non_axis_aligned");
    const out=[];
    if(a[0]===b[0])for(let y=Math.min(a[1],b[1]);y<=Math.max(a[1],b[1]);y++)out.push(y*w+a[0]);
    else for(let x=Math.min(a[0],b[0]);x<=Math.max(a[0],b[0]);x++)out.push(a[1]*w+x);
    return out;
  }
  function components(mask,w,h,eight,reason){
    const labels=new Uint8Array(mask.length),sizes=[0],mins=[0];
    const queue=new Int32Array(mask.length);
    let group=0;
    for(let i=0;i<mask.length;i++){
      if(!mask[i]||labels[i])continue;
      need(++group<=3,reason);
      let head=0,tail=0,best=Infinity;
      queue[tail++]=i;labels[i]=group;
      while(head<tail){
        const p=queue[head++],x=p%w,y=Math.floor(p/w);
        best=Math.min(best,x*h+y);
        for(let dy=-1;dy<=1;dy++)for(let dx=-1;dx<=1;dx++){
          if((!dx&&!dy)||(!eight&&Math.abs(dx)+Math.abs(dy)!==1))continue;
          const nx=x+dx,ny=y+dy;if(nx<0||nx>=w||ny<0||ny>=h)continue;
          const q=ny*w+nx;if(mask[q]&&!labels[q]){labels[q]=group;queue[tail++]=q;}
        }
      }
      sizes[group]=tail;mins[group]=best;
    }
    if(group===2&&mins[1]>mins[2]){
      for(let i=0;i<labels.length;i++)if(labels[i])labels[i]=3-labels[i];
      [sizes[1],sizes[2]]=[sizes[2],sizes[1]];
    }
    return {labels,sizes,count:group};
  }
  function cutMask(source,selected,indices,w,h){
    const mask=new Uint8Array(source.length);
    let total=0;
    for(let i=0;i<mask.length;i++)if(source[i]===selected){mask[i]=1;total++;}
    need(total>=21&&total<=MAX_POINTS,"native_room_too_small");
    need(!mask[indices[0]]&&!mask[indices[indices.length-1]],"native_endpoint_inside");
    need(components(mask,w,h,false,"native_disconnected_source").count===1,
         "native_disconnected_source");
    let cut=0;const strip=new Uint8Array(mask.length);
    for(const i of indices)if(mask[i]){mask[i]=0;strip[i]=1;cut++;}
    need(cut>=5&&cut<=.20*total,"native_cut_size");
    const four=components(mask,w,h,false,"native_component_count"),
          eight=components(mask,w,h,true,"native_component_count");
    need(four.count===2&&eight.count===2,"native_component_count");
    need(four.labels.every((v,i)=>v===eight.labels[i]),"native_connectivity_disagrees");
    need(Math.min(four.sizes[1],four.sizes[2])>=Math.max(8,Math.ceil(.10*total)),
         "native_small_child");
    need(four.sizes[1]+four.sizes[2]+cut===total,"mask_integrity");
    return {...four,strip,total};
  }
  function split(work,selected,a,b){
    const {w,h,n,mid,strong}=work;
    dimensions(w,h);
    need(Number.isInteger(selected)&&selected>=1&&selected<=n,"room_not_eligible");
    const indices=line(a,b,w,h);
    need(indices.every(i=>(!mid[i]||mid[i]===selected)&&(!strong[i]||strong[i]===selected)),
         "crosses_other_native_room");
    const m=cutMask(mid,selected,indices,w,h),s=cutMask(strong,selected,indices,w,h);
    const matches=[];
    for(const swap of [false,true]){
      if(s.labels.every((v,i)=>!v||m.labels[i]===(swap?3-v:v))&&
         s.strip.every((v,i)=>!v||m.strip[i])){
        const ratios=[s.sizes[swap?2:1]/m.sizes[1],s.sizes[swap?1:2]/m.sizes[2]];
        if(ratios.every(x=>x>=.90&&x<=1))matches.push({swap,ratio:Math.min(...ratios)});
      }
    }
    need(matches.length===1,"child_threshold_instability");
    const {swap,ratio}=matches[0],out=new Uint8Array(strong.length);
    for(let i=0;i<out.length;i++)out[i]=s.strip[i]?3:s.labels[i]?(swap?3-s.labels[i]:s.labels[i]):0;
    need(out.every((v,i)=>Boolean(v)===(strong[i]===selected)),"mask_integrity");
    return {cells:out,stability:ratio,selected,previewOnly:true,
            navigationAuthorized:false,firmwareWriteAuthorized:false};
  }
  const PALETTE=[[197,217,234],[219,208,235],[195,224,210],[236,216,190],
                 [202,224,233],[232,205,208],[221,223,185],[207,204,238]];
  const BACK=[[248,249,250],[58,65,75],[231,236,240],[137,143,150],[211,216,222]];
  const PARTS=[[0,0,0],[0,114,178],[230,159,0],[180,50,80]];
  function pixels(work,selected,result,first){
    const {w,h,mid,strong,bg}=work,out=new Uint8ClampedArray(w*h*4);
    for(let i=0;i<mid.length;i++){
      const label=strong[i],part=result?.cells[i]||0;
      let rgb=part?PARTS[part]:label===selected&&label?[0,114,178]:
        label?PALETTE[(label-1)%PALETTE.length]:mid[i]?[175,191,209]:BACK[bg[i]];
      const x=i%w,y=Math.floor(i/w),j=((h-1-y)*w+x)*4;
      if(first&&Math.abs(x-first[0])+Math.abs(y-first[1])<=1)rgb=[180,50,80];
      out.set([...rgb,255],j);
    }
    return out;
  }
  function draw(canvas,work,selected,result,first){
    canvas.width=work.w;canvas.height=work.h;
    const ctx=canvas.getContext("2d");need(ctx);
    const image=ctx.createImageData(work.w,work.h);
    image.data.set(pixels(work,selected,result,first));ctx.putImageData(image,0,0);
  }
  const MESSAGES=Object.freeze({
    invalid_name:"Podaj od 1 do 60 znaków, bez znaków sterujących, nawiasów <>{} ani spacji na końcach.",
    invalid_line:"Wskaż dwa różne punkty w obrębie maski.",
    non_axis_aligned:"Linia musi być pionowa lub pozioma.",
    room_not_eligible:"Wybierz pokój.",
    crosses_other_native_room:"Linia przecina inny pokój.",
    native_room_too_small:"Za mało komórek w pokoju.",
    native_endpoint_inside:"Początek i koniec linii muszą być poza pokojem.",
    native_disconnected_source:"Maska źródłowa jest rozłączona.",
    native_cut_size:"Linia przecina za mało lub za dużo powierzchni pokoju.",
    native_component_count:"Linia nie tworzy dokładnie dwóch części.",
    native_connectivity_disagrees:"Spójność obu części jest niejednoznaczna.",
    native_small_child:"Jedna część jest za mała.",
    child_threshold_instability:"Podział nie jest stabilny przy obu progach MRPT.",
    mask_integrity:"Niezgodna powierzchnia maski."
  });
  return Object.freeze({FORMAT,metadata,decode,decodePng,renamePreview,renameMatches,renameIntent,validateRenameResult,split,pixels,draw,
    message:reason=>Object.hasOwn(MESSAGES,reason)?MESSAGES[reason]:"Nieprawidłowy prywatny podgląd MRPT."});
});


/* Viomi V8 visual editor card for Home Assistant.
 * Requires visual_editor_engine.js loaded first (installer concatenates both).
 * NEVER sends commands to the vacuum or enables navigation based on archived maps.
 */
(function(){
"use strict";
const Engine=globalThis.ViomiVisualEngine;
const Native=globalThis.ViomiNativeSplit;
const PlanMedia=globalThis.ViomiPrivatePlanMedia;
const Dual=globalThis.ViomiDualMaskDisplay;
const Workspace=globalThis.ViomiNativeWorkspace;
if(!Engine||!Native||!PlanMedia||!Dual||!Workspace)throw new Error("Viomi visual/native geometry engine not loaded");
const MEDIA="/media/local/viomi-native-preview/";
const SOURCE="media-source://media_source/local/viomi-native-preview/";
const FLOORS=["parter","pietro"];
const NS="http://www.w3.org/2000/svg";
const css=`
  :host{display:block;color:var(--primary-text-color,#202631);font:inherit}
  .editor{padding:16px;background:var(--card-background-color,#fff);border-radius:16px;box-shadow:0 2px 6px #0001}
  header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
  h3{margin:0;font-size:1.15rem}.help{font-size:.84rem;color:var(--secondary-text-color,#59636e)}
  .warning{background:var(--secondary-background-color,#f3f5f7);padding:10px;border-radius:8px;margin:12px 0}
  .tabs,.tools,.actions{display:flex;gap:7px;flex-wrap:wrap;margin:10px 0}
  button{font:inherit;cursor:pointer;border:1px solid var(--divider-color,#cbd5df);padding:7px 10px;
         color:inherit;background:var(--card-background-color,#fff);border-radius:8px}
  button.active{border:2px solid var(--primary-color,#1473e6)}
  button:disabled{opacity:.5;cursor:default}
  button[hidden]{display:none}
  .nativebar{padding:10px 12px;border:1px solid var(--divider-color,#aaa7);border-radius:8px;margin:10px 0}
  .nativebar input{max-width:260px}
  .dualgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
  .dualgrid[hidden]{display:none}
  .dualgrid canvas{display:block;width:100%;height:auto;max-height:300px;object-fit:contain;image-rendering:pixelated;background:#aaa2}
  .dualgrid figure{margin:0;min-width:0}
  .workspace-map{max-height:60vh;overflow:auto;background:#f8f9fa;border:1px solid var(--divider-color,#aaa7);margin:8px 0}
  .workspace-map[hidden]{display:none}
  .workspace-map canvas{display:block;width:100%;height:auto;image-rendering:pixelated;cursor:crosshair;touch-action:manipulation}
  canvas.native-preview{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:1;opacity:.92}
  svg.overlay{z-index:2}
  .layout{display:grid;grid-template-columns:minmax(0,2fr) minmax(230px,1fr);gap:14px}
  @media(max-width:760px){.layout{grid-template-columns:1fr}}
  .imagebox{position:relative;max-width:100%;user-select:none;touch-action:pan-y;
            border:1px solid var(--divider-color,#ccd2d8);border-radius:10px;overflow:hidden}
  .imagebox img{display:block;width:100%;height:auto;pointer-events:none}
  svg.overlay{position:absolute;top:0;left:0;width:100%;touch-action:none;overflow:visible}
  .region{fill:#20a4a033;stroke:#159895;stroke-width:2;vector-effect:non-scaling-stroke;cursor:pointer}
  .region.selected{fill:#efae433c;stroke:#d37717;stroke-width:3}
  .vertex{fill:#fff;stroke:#bb661b;stroke-width:2;cursor:grab;vector-effect:non-scaling-stroke}
  .pending{stroke:#d32f2f;stroke-width:3;fill:#d32f2f15;stroke-dasharray:10 6;vector-effect:non-scaling-stroke}
  .point{fill:#d32f2f}.pin{fill:#4f46e5}.pintext,.regionlabel{font:600 26px sans-serif;paint-order:stroke;stroke:#fff;stroke-width:5px;fill:#111827}
  .panel{border:1px solid var(--divider-color,#d7dde2);border-radius:10px;padding:12px;min-width:0}
  label{display:block;font-size:.85rem;margin:10px 0 4px}
  input,select{box-sizing:border-box;width:100%;max-width:100%;min-height:34px;
               border:1px solid var(--divider-color,#aebbc4);border-radius:7px;
               padding:6px;color:inherit;background:var(--card-background-color,#fff);font:inherit}
  input[type=range]{padding:0}.row{display:flex;gap:6px;flex-wrap:wrap}
  .row button{flex:1}.small{font-size:.83rem}
  .status{min-height:22px;margin:6px 0}.error{color:var(--error-color,#bb2929)}
  .good{color:var(--success-color,#177249)}
  .rows{max-height:220px;overflow:auto;list-style:none;padding:0}
  .rows li{display:flex;align-items:center;justify-content:space-between;gap:8px;border-top:1px solid #ccc5;padding:6px 0}
  .rows button{padding:4px 8px;max-width:100%;overflow:hidden;text-overflow:ellipsis}
  .footer{font-size:.8rem;margin-top:12px}
`;
const markup=`<style>${css}</style>
<div class="editor">
  <header><h3>Viomi — wizualny edytor map</h3><span class="help">Tylko kopie archiwalne</span></header>
  <div class="warning" role="note">Poprawki są wyłącznie wizualne. Nie zmieniają map SLAM, ścian robota, sprzątania pokoi ani potwierdzenia aktualnego piętra.</div>
  <div class="status" id="status" role="status">Otwieranie prywatnych map…</div>
  <button id="retry" hidden>Ponów odczyt map</button>
  <div class="tabs"><button data-floor="parter">Parter</button><button data-floor="pietro">Piętro</button></div>
  <section class="nativebar" aria-label="Dzielenie istniejących masek K/U">
    <strong>Podziel istniejący obszar K/U (diagnostyczny)</strong>
    <div class="help" id="native-status">Aby wybrać istniejący K11, wczytaj prywatną maskę tej kondygnacji.</div>
    <div class="row"><button id="native-load">Wczytaj oryginalne K/U</button>
      <button id="native-pick" disabled>Wybierz K/U na mapie</button>
      <button id="native-line" disabled>Rysuj linię podziału</button></div>
    <label for="native-name">Nazwa nowej prawej części</label>
    <input id="native-name" maxlength="60" value="Kuchnia" />
    <div class="row"><button id="native-save" disabled>Zapisz podział lokalnie</button>
      <button id="native-export" disabled>Eksportuj prywatny podział</button>
      <button id="native-cancel">Cofnij podział</button>
      <button id="native-load-shared" disabled>Wczytaj zapis HA</button></div>
    <div class="help">To podział oryginalnej maski diagnostycznej, a NIE pokój nawigacyjny robota.
       Zapis lokalny i opcjonalnie odczyt prywatnego projektu z HA; oryginalne archiwum i rejestr K/U pozostają nietknięte.</div>
  </section>
  <section class="nativebar" aria-label="Archiwalny podgląd MRPT i 3i">
    <strong>Porównanie podziału MRPT / 3iRobotix</strong>
    <div class="help">Wczytaj prywatny plik podglądu z audytu. Obie maski są osobnymi wycinkami w orientacji źródłowej; nie nakładają się na mapę HA. Niebieski i pomarańczowy to części, różowy to linia cięcia.</div>
    <div class="row"><button id="dual-import">Wczytaj podgląd podziału</button>
      <button id="dual-clear">Wyczyść podgląd</button></div>
    <input id="dual-file" type="file" accept=".json,application/json" hidden />
    <div class="help" id="dual-status" role="status">Brak wczytanego pliku.</div>
    <div class="dualgrid" id="dual-grid" hidden>
      <figure><figcaption>MRPT — maska natywna</figcaption><canvas id="dual-native" aria-label="Prywatny podgląd MRPT"></canvas></figure>
      <figure><figcaption>3i — maska eksportu</figcaption><canvas id="dual-cloud" aria-label="Prywatny podgląd 3i"></canvas></figure>
    </div>
    <div class="help">Tylko odczyt lokalnego pliku; suma SHA sprawdza jego maski, nie potwierdza aktualnej kondygnacji ani pochodzenia danych. Brak zapisu i sterowania robotem.</div>
  </section>
  <section class="nativebar" aria-label="Natywny podgląd edycji pokojów MRPT">
    <strong>Edytuj podgląd pokoju — MRPT (bez chmury)</strong>
    <div class="help">Prywatne archiwum, osobny widok. Nie jest to aktualna mapa nawigacyjna. Zmiany tylko w pamięci przeglądarki.</div>
    <label for="workspace-floor">Archiwum kondygnacji</label>
    <select id="workspace-floor"><option value="parter">Parter</option><option value="pietro">Piętro</option></select>
    <div class="row"><button id="workspace-load">Wczytaj natywne pokoje</button>
      <button id="workspace-clear">Zamknij podgląd</button></div>
    <div id="workspace-status" class="help" role="status">Brak wczytanego archiwum MRPT.</div>
    <div id="workspace-controls" hidden>
      <label for="workspace-room">Pokój (numer w podglądzie, nie ID robota)</label>
      <select id="workspace-room"></select>
      <label for="workspace-rename-name">Proponowana nazwa wybranego pokoju</label>
      <input id="workspace-rename-name" maxlength="60" autocomplete="off" placeholder="Np. Kuchnia" />
      <div class="row"><button id="workspace-rename-preview">Podgląd nazwy</button>
        <button id="workspace-rename-clear" disabled>Cofnij nazwę</button></div>
      <label class="help"><input id="workspace-rename-mirror" type="checkbox" style="width:auto;min-height:0" /> W podglądzie MRPT aktualizuj też identyczne stare nazwy w planach sprzątania</label>
      <div class="row"><button id="workspace-rename-validate" disabled>Sprawdź zmianę MRPT</button>
        <button id="workspace-rename-export" disabled>Eksportuj do walidacji MRPT</button></div>
      <div id="workspace-rename-validation" class="help" role="status">Nie sprawdzono zmiany katalogu MRPT.</div>
      <div class="help">Sprawdzenie wymaga lokalnej integracji walidatora HA i konta administratora. Nie zapisuje mapy ani nie steruje robotem.</div>
      <div class="help">Prywatny JSON do niezależnego walidatora offline; nie publikuj go. Eksport nie sprawdza jeszcze pliku MRPT.</div>
      <div class="help" id="workspace-rename-status" role="status">Brak propozycji nazwy.</div>
      <div class="help">Archiwalna maska nie zawiera oryginalnych nazw. Propozycja jest tylko etykietą wybranego pokoju, nie zweryfikowaną zmianą katalogu MRPT. Zmiana pokoju, rozpoczęcie podziału lub zamknięcie widoku usuwa propozycję.</div>
      <label for="workspace-axis">Kierunek linii</label>
      <select id="workspace-axis"><option value="vertical">Pionowa</option><option value="horizontal">Pozioma</option></select>
      <div class="row"><button id="workspace-cut">Narysuj linię</button><button id="workspace-reset">Cofnij podział</button></div>
      <div class="help">Kliknij pokój na mapie lub wybierz go z listy. Następnie kliknij dwa punkty poza jego maską. Drugi punkt dopasuje się do wybranego kierunku.</div>
      <div class="workspace-map"><canvas id="workspace-canvas" aria-label="Prywatna archiwalna maska natywnych pokojów MRPT"></canvas></div>
      <div class="help">Niebieski / pomarańczowy: części podziału; różowy: tymczasowa linia. Szare pola: granice, nieprzypisane lub niepewne komórki. Wyłącznie podgląd; żadnego zapisu do robota.</div>
    </div>
  </section>
  <div class="tools">
    <button data-tool="select">Wybierz</button>
    <button data-tool="draw">Rysuj pokój</button>
    <button data-tool="split">Podziel</button>
    <button data-tool="pin">Nazwij K/U</button>
    <button id="finish" disabled>Zamknij obrys</button><button id="cancel">Anuluj rysowanie</button>
  </div>
  <div class="layout">
    <div><div class="imagebox" id="imagebox"><img id="image" alt="Prywatna archiwalna mapa Viomi" />
      <canvas id="native-preview" class="native-preview" aria-hidden="true"></canvas>
      <svg class="overlay" id="overlay" viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-label="Edytowalne obrysy wizualne"></svg>
    </div><div class="help" id="identity">Edycja nie daje prawa do sterowania robotem.</div></div>
    <section class="panel">
      <strong>Wybrany obszar</strong>
      <label for="region-name">Nazwa</label><input id="region-name" maxlength="60" placeholder="Np. pokój" />
      <div class="row"><button id="rename">Zmień nazwę</button><button id="delete">Usuń obrys</button></div>
      <label for="merge-target">Połącz wizualnie z obszarem</label>
      <select id="merge-target"></select><button id="merge">Połącz</button>
      <p class="help">Podział działa dla pojedynczego wypukłego obrysu. Połączenie grupuje kształty, nie rozszerza mapy robota.</p>
      <strong>Oznacz obszar K/U</strong>
      <label for="pin-code">Kod</label><input id="pin-code" maxlength="4" placeholder="K10 lub U1" />
      <label for="pin-name">Nazwa</label><input id="pin-name" maxlength="60" placeholder="Własna nazwa" />
      <p class="help">Wybierz „Nazwij K/U”, a następnie kliknij miejsce podpisu na mapie. Nie modyfikuje to wbudowanej legendy obrazu.</p>
      <label for="fraction">Wysokość edytowanej części obrazu (bez legendy)</label>
      <input id="fraction" type="range" min="55" max="100" step="1" value="84" />
      <div id="fraction-text" class="help">84% obrazu</div>
      <strong>Moje obszary i etykiety</strong><ul class="rows" id="regions"></ul><ul class="rows" id="pins"></ul>
    </section>
  </div>
  <div class="actions"><button id="undo">Cofnij</button><button id="redo">Ponów</button>
    <button id="save">Zapisz w tej przeglądarce</button>
    <button id="export">Eksportuj prywatny JSON</button>
    <button id="import">Importuj JSON</button>
    <input id="import-file" type="file" accept=".json,application/json" hidden /></div>
  <div class="footer help">Zapis w przeglądarce jest lokalny dla tego urządzenia; eksport przenosi poprawki między urządzeniami. Nie publikuj pliku — może opisywać układ domu. Ten widok nie jest nawigacyjną mapą robota.</div>
</div>`;
const q=(root,id)=>root.getElementById(id);
function svgElement(name,attrs={},text){
  const n=document.createElementNS(NS,name);
  for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));
  if(text!==undefined)n.textContent=String(text);
  return n;
}
function polygonCentroid(poly){
  let x=0,y=0;
  for(const v of poly){x+=v[0];y+=v[1];}
  return [x/poly.length,y/poly.length];
}
class ViomiVisualEditor extends HTMLElement {
  static getConfigForm(){return {schema:[]};}
  constructor(){
    super();this.attachShadow({mode:"open"});this.shadowRoot.innerHTML=markup;
    this.$=id=>q(this.shadowRoot,id);
    this._ready=false;this._pending=false;this._attempted=false;this._generation=0;
    this._floor="parter";this._doc=null;this._data={};this._imageUrls={};
    this._tool="select";this._chosen=null;this._points=[];this._splitPoints=[];
    this._history={parter:[],pietro:[]};this._future={parter:[],pietro:[]};
    this._dirty={parter:false,pietro:false};this._drag=null;
    this._native={};this._nativeCode=null;this._nativeCut=[];
    this._nativePreview={parter:null,pietro:null};this._nativePlans={};
    this._nativeShared={parter:null,pietro:null};
    this._installHandlers();
  }
  setConfig(config){
    if(config&&Object.keys(config).some(k=>k!=="type"))throw Error("Edytor Viomi nie przyjmuje konfiguracji sterującej");
  }
  set hass(value){
    this._hass=value;
    if(this.isConnected&&!this._ready&&!this._pending&&!this._attempted)this.load();
  }
  getCardSize(){return 10;}
  connectedCallback(){if(this._hass&&!this._ready&&!this._pending&&!this._attempted)this.load();}
  disconnectedCallback(){
    ++this._generation;
    for(const url of Object.values(this._imageUrls))URL.revokeObjectURL(url);
    this._imageUrls={};this._ready=false;this._attempted=false;
    this.clearDual();
    this.clearWorkspace();
  }
  status(text,error=false){
    const e=this.$("status");e.textContent=text;e.className="status "+(error?"error":"");
  }
  // Home Assistant deliberately serves image/video/audio from /media/local,
  // not JSON manifests. Bind each visual edit to SHA-256 of the PNG bytes
  // actually displayed; this does not assert a native grid or active floor.
  async readMedia(filename){
    if(!this._hass||typeof filename!=="string"||
       !/^saved-(?:parter|pietro)-(?:named|native-(?:mask|plan)-[a-f0-9]{16}|native-workspace-v1)\.png$/.test(filename))
      throw Error("Nieznany prywatny obraz mapy");
    const id=SOURCE+filename, path=MEDIA+filename;
    const resolved=await this._hass.callWS({
      type:"media_source/resolve_media",media_content_id:id
    });
    const url=new URL(resolved.url,location.origin);
    if(url.origin!==location.origin||url.pathname!==path||
       url.username||url.password)
      throw Error("Niewłaściwy adres Mediów HA");
    const options={cache:"no-store",credentials:"same-origin",redirect:"error"};
    const response=typeof this._hass.fetchWithAuth==="function"?
      await this._hass.fetchWithAuth(url.pathname+url.search,options):
      await fetch(url.href,options);
    if(!response.ok||Number(response.headers.get("content-length"))>8*1024*1024)
      throw Error("Nie można pobrać obrazu "+filename+" (HTTP "+String(response.status||"?")+")");
    const blob=await response.blob();
    if(blob.size<1||blob.size>8*1024*1024)
      throw Error("Obraz ma niedozwolony rozmiar");
    const bytes=new Uint8Array(await blob.arrayBuffer());
    if(bytes.slice(0,8).join(",")!=="137,80,78,71,13,10,26,10")
      throw Error("To nie jest prawidłowy nagłówek PNG");
    return {url:URL.createObjectURL(blob),sha256:Engine.sha256(bytes),blob};
  }
  async load(){
    // Never retry on every hass state update: it caused the red loading blink.
    if(this._pending||this._attempted)return;
    const generation=++this._generation;
    this._pending=true;this._attempted=true;
    this.$("retry").hidden=true;
    this.status("Otwieranie dwóch prywatnych map PNG…");
    const fetched={};
    try{
      fetched.parter=await this.readMedia("saved-parter-named.png");
      fetched.pietro=await this.readMedia("saved-pietro-named.png");
      if(generation!==this._generation){
        Object.values(fetched).forEach(item=>URL.revokeObjectURL(item.url));
        return;
      }
      const data={floors:{
        parter:{image_sha256:fetched.parter.sha256},
        pietro:{image_sha256:fetched.pietro.sha256}
      }};
      for(const old of Object.values(this._imageUrls))URL.revokeObjectURL(old);
      this._data=data;
      this._imageUrls={parter:fetched.parter.url,pietro:fetched.pietro.url};
      this._ready=true;
      this.chooseFloor(this._floor);
    }catch(err){
      Object.values(fetched).forEach(item=>URL.revokeObjectURL(item.url));
      if(generation===this._generation){
        this.status("Nie udało się otworzyć obrazów: "+err.message,true);
        this.$("retry").hidden=false;
      }
    }finally{this._pending=false;}
  }
  storageKey(floor){
    const item=this._data.floors[floor];
    return "viomi-visual-editor-v2:"+floor+":"+item.image_sha256;
  }
  chooseFloor(floor){
    if(!this._ready||!FLOORS.includes(floor))return;
    this._floor=floor;this._chosen=null;this._points=[];this._splitPoints=[];this._tool="select";
    this._nativeCode=null;this._nativeCut=[];
    const item=this._data.floors[floor],expected=Engine.identity(floor,item.image_sha256);
    if(!this._data["local_"+floor]){
      let doc=Engine.fresh(floor,item.image_sha256);
      try{
        const saved=localStorage.getItem(this.storageKey(floor));
        if(saved)doc=Engine.importText(saved,expected);
      }catch(err){this.status("Lokalny zapis odrzucony: "+err.message,true);}
      this._data["local_"+floor]=doc;
    }
    this._doc=this._data["local_"+floor];
    this.$("image").src=this._imageUrls[floor];
    this.$("image").alt="Prywatna archiwalna mapa "+(floor==="parter"?"parteru":"piętra");
    this.$("identity").textContent="Archiwalny obraz — "+(floor==="parter"?"parter":"piętro")+
      " · poprawki przypisane do SHA obrazu · niepotwierdzona aktualna mapa";
    this.status("Mapy PNG wczytane. Poprawki są wyłącznie wizualne.");
    this.render();
  }
  nativeStatus(message,error=false){
    const target=this.$("native-status");
    target.textContent=message;
    target.className="help"+(error?" error":"");
  }
  nativeKey(floor){
    return "viomi-native-candidate-split-v1:"+floor+":"+
      this._data.floors[floor].image_sha256;
  }
  // Validate PNG metadata embedded by export_native_masks.py. /media/local
  // intentionally refuses JSON files, so the immutable identity travels in PNG.
  static nativePngMetadata(bytes){
    if(!(bytes instanceof Uint8Array)||bytes.length<60||bytes.length>8*1024*1024)
      throw Error("Niepoprawny prywatny plik PNG");
    const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
    const found={},valid=["ViomiSourceSHA256","ViomiGridSHA256","ViomiFloor"];
    const ascii=(start,end)=>{
      let value="";
      for(let i=start;i<end;i++)value+=String.fromCharCode(bytes[i]);
      return value;
    };
    let pos=8,limit=0;
    while(pos+12<=bytes.length&&limit++<100){
      const size=view.getUint32(pos),end=pos+12+size;
      if(size>8*1024*1024||end>bytes.length)throw Error("Uszkodzona struktura PNG");
      const tag=ascii(pos+4,pos+8);
      if(tag==="tEXt"){
        let zero=pos+8;
        while(zero<pos+8+size&&bytes[zero]!==0)zero++;
        const key=ascii(pos+8,zero);
        if(valid.includes(key)){
          if(found[key]||zero===pos+8+size||size>140)
            throw Error("Powtórzony lub niepoprawny znacznik maski");
          found[key]=ascii(zero+1,pos+8+size);
        }
      }
      pos=end;
      if(tag==="IEND")break;
    }
    if(!/^[a-f0-9]{64}$/.test(found.ViomiSourceSHA256||"")||
       !/^[a-f0-9]{64}$/.test(found.ViomiGridSHA256||"")||
       !["parter","pietro"].includes(found.ViomiFloor))
      throw Error("Brak powiązania maski z prywatną mapą");
    return found;
  }
  async loadNative(){
    if(!this._ready)return;
    const floor=this._floor,source=this._data.floors[floor].image_sha256;
    this.$("native-load").disabled=true;
    this.nativeStatus("Sprawdzam maskę istniejących K/U dla "+floor+"…");
    let fetched;
    try{
      const filename="saved-"+floor+"-native-mask-"+source.slice(0,16)+".png";
      fetched=await this.readMedia(filename);
      const bytes=new Uint8Array(await fetched.blob.arrayBuffer());
      const metadata=ViomiVisualEditor.nativePngMetadata(bytes);
      if(metadata.ViomiSourceSHA256!==source||metadata.ViomiFloor!==floor)
        throw Error("Maska jest z innej wersji obrazu lub kondygnacji");
      const image=new Image();
      image.src=fetched.url;
      await image.decode();
      const original=this.$("image");
      await original.decode();
      const w=image.naturalWidth,h=image.naturalHeight;
      if(w!==original.naturalWidth||h!==original.naturalHeight||w*h>2000000)
        throw Error("Maska nie pokrywa się z obrazem archiwalnym");
      const canvas=document.createElement("canvas");
      canvas.width=w;canvas.height=h;
      const ctx=canvas.getContext("2d",{willReadFrequently:true});
      if(!ctx)throw Error("Przeglądarka nie obsługuje odczytu maski");
      ctx.drawImage(image,0,0);
      const labels=Native.decodeLabels(ctx.getImageData(0,0,w,h).data,w,h);
      if(floor!==this._floor||source!==this._data.floors[floor].image_sha256)
        return;
      this._native[floor]={w,h,labels,maskSha:fetched.sha256};
      this._nativeCode=null;this._nativeCut=[];
      if(floor==="parter"){
        try{
          Native.maskFor(labels,w,h,"K11");
          this._nativeCode="K11";
          this.nativeStatus("Wczytano oryginalną diagnostyczną maskę parteru. "+
            "Zaznaczono K11. Wybierz „Rysuj linię podziału” i kliknij jej dwa końce.");
        }catch(_){
          this.nativeStatus("Wczytano maski K/U. Wybierz istniejący obszar na mapie.");
        }
      }else this.nativeStatus("Wczytano maskę piętra. Wybierz K/U na obrazie.");
      try{
        const saved=localStorage.getItem(this.nativeKey(floor));
        if(saved){
          if(saved.length>4096)throw Error("Zbyt duży plik");
          const doc=JSON.parse(saved);
          const parts=Native.verifyPlan(doc,{floor,imageSha:source,
            maskSha:fetched.sha256,labels,w,h});
          this._nativePlans[floor]=doc;
          this._nativePreview[floor]=parts;
          this._nativeCode=doc.source_code;
          this.$("native-name").value=doc.right_name;
          this.nativeStatus("Odtworzono prywatny podział "+doc.source_code+
            " / "+doc.right_name+" z zapisu przeglądarki.");
        }
      }catch(err){
        this.nativeStatus("Zapis odrzucony: "+err.message,true);
      }
      // Private HA PNG is an optional remote read: no new write endpoint
      // and no silent overwrite of a divergent browser-local project.
      await this.loadNativeShared(floor,source,this._native[floor]);
    }catch(err){
      this.nativeStatus("Nie można odczytać istniejących K/U: "+err.message+
        ". Maska musi zostać osobno wyeksportowana z archiwum do prywatnych Mediów HA.",true);
    }finally{
      if(fetched)URL.revokeObjectURL(fetched.url);
      this.$("native-load").disabled=false;
      this.render();
    }
  }
  async loadNativeShared(floor,source,mask){
    if(!mask||floor!==this._floor)return;
    const filename="saved-"+floor+"-native-plan-"+source.slice(0,16)+".png";
    let fetched;
    this._nativeShared[floor]=null;
    try{
      fetched=await this.readMedia(filename);
      const carrier=new Uint8Array(await fetched.blob.arrayBuffer());
      const verified=PlanMedia.verify(carrier,{
        floor,imageSha:source,maskSha:mask.maskSha,
        Native,Engine,labels:mask.labels,w:mask.w,h:mask.h
      });
      if(floor!==this._floor||source!==this._data.floors[floor].image_sha256)
        return;
      this._nativeShared[floor]=verified;
      const local=this._nativePlans[floor];
      if(!local||JSON.stringify(local)===JSON.stringify(verified.doc)){
        this._nativePlans[floor]=verified.doc;
        this._nativePreview[floor]=verified.split;
        this._nativeCode=verified.doc.source_code;
        this.$("native-name").value=verified.doc.right_name;
        this.nativeStatus("Odtworzono trwały prywatny plan "+verified.doc.source_code+
          " / "+verified.doc.right_name+" z HA. Zgodny z maską i mapą.");
      }else{
        this.nativeStatus("Uwaga: zapis w HA różni się od lokalnego. "+
          "Lokalny podział pozostał bez zmian. Użyj „Wczytaj zapis HA” tylko jeśli "+
          "chcesz zastąpić lokalny projekt.",true);
      }
    }catch(err){
      const reason=String(err?.message||err);
      // A new installation legitimately has no shared plan yet.
      if(!/404|not found|not_found|not exist|nie znalezion|does not exist/i.test(reason))
        this.nativeStatus("Odrzucono prywatny zapis z HA: "+reason,true);
    }finally{
      if(fetched)URL.revokeObjectURL(fetched.url);
      this.render();
    }
  }
  adoptNativeShared(){
    const floor=this._floor,source=this._data.floors?.[floor]?.image_sha256;
    const shared=this._nativeShared[floor],mask=this._native[floor];
    if(!source||!shared||!mask){this.nativeStatus("Nie ma planu HA do odtworzenia",true);return;}
    try{
      const split=Native.verifyPlan(shared.doc,{floor,imageSha:source,
        maskSha:mask.maskSha,labels:mask.labels,w:mask.w,h:mask.h});
      localStorage.setItem(this.nativeKey(floor),JSON.stringify(shared.doc));
      this._nativePlans[floor]=shared.doc;
      this._nativePreview[floor]=split;
      this._nativeCode=shared.doc.source_code;
      this.$("native-name").value=shared.doc.right_name;
      this.nativeStatus("Wczytano sprawdzony plan "+shared.doc.source_code+
        " / "+shared.doc.right_name+" z prywatnego zapisu HA.");
      this.render();
    }catch(err){
      this.nativeStatus("Plan HA nie może zastąpić lokalnego: "+err.message,true);
    }
  }
  nativePixel(p,mask){
    const fraction=this._doc.area_fraction;
    return [p[0]*mask.w/1000,p[1]*mask.h*fraction/1000];
  }
  clickNative(p){
    const floor=this._floor,mask=this._native[floor];
    if(!mask){this.nativeStatus("Najpierw wczytaj oryginalną maskę K/U",true);return;}
    const pixel=this.nativePixel(p,mask);
    if(this._tool==="native-select"){
      try{
        const code=Native.codeAt(mask.labels,mask.w,mask.h,...pixel);
        if(!code)throw Error("Kliknięto poza obszarem K/U");
        Native.maskFor(mask.labels,mask.w,mask.h,code);
        this._nativeCode=code;this._nativeCut=[];
        this._nativePreview[floor]=null;this._nativePlans[floor]=null;
        this.nativeStatus("Wybrano oryginalny obszar "+code+
          ". Kliknij „Rysuj linię podziału”, potem dwa końce granicy.");
      }catch(err){this.nativeStatus(err.message,true);}
    }else if(this._tool==="native-cut"){
      if(!this._nativeCode){this.nativeStatus("Najpierw wybierz K/U",true);return;}
      this._nativeCut.push(pixel);
      if(this._nativeCut.length===2){
        try{
          const args=this._nativeCut;
          const result=Native.split(Native.maskFor(mask.labels,mask.w,mask.h,
            this._nativeCode),mask.w,mask.h,args[0],args[1]);
          const plan=Native.plan({
            floor,imageSha:this._data.floors[floor].image_sha256,
            maskSha:mask.maskSha,code:this._nativeCode,
            rightName:this.$("native-name").value,
            a:args[0],b:args[1],result,w:mask.w,h:mask.h
          });
          this._nativePlans[floor]=plan;
          this._nativePreview[floor]=result;
          this.nativeStatus(this._nativeCode+" zachowano po lewej ("+result.left+
            " px); po prawej "+plan.right_name+" ("+result.right+
            " px). Sprawdź podgląd i zapisz lokalnie.");
          this._tool="native-select";
        }catch(err){
          this.nativeStatus("Nie przyjęto linii: "+err.message+
            ". Narysuj ją od górnej do dolnej granicy połączenia.",true);
          this._nativeCut=[];
        }
      }
    }
    this.render();
  }
  saveNative(){
    const floor=this._floor,mask=this._native[floor],old=this._nativePlans[floor];
    if(!mask||!old){this.nativeStatus("Nie ma zatwierdzonego podziału",true);return;}
    try{
      const updated={...old,right_name:this.$("native-name").value.trim()};
      Native.verifyPlan(updated,{floor,
        imageSha:this._data.floors[floor].image_sha256,
        maskSha:mask.maskSha,labels:mask.labels,w:mask.w,h:mask.h});
      localStorage.setItem(this.nativeKey(floor),JSON.stringify(updated));
      this._nativePlans[floor]=updated;
      this.nativeStatus("Zapisano "+updated.source_code+" / "+updated.right_name+
        " w tej przeglądarce. Nie zmieniono archiwum, HA ani robota.");
      this.render();
    }catch(err){this.nativeStatus("Odmowa zapisu: "+err.message,true);}
  }
  exportNative(){
    const floor=this._floor,doc=this._nativePlans[floor];
    if(!doc){this.nativeStatus("Brak projektu do eksportu",true);return;}
    const file=new Blob([JSON.stringify(doc,null,2)+"\n"],{type:"application/json"});
    const url=URL.createObjectURL(file),a=document.createElement("a");
    a.href=url;a.download="viomi-prywatny-podzial-"+floor+".json";a.click();
    URL.revokeObjectURL(url);
    this.nativeStatus("Wyeksportowano prywatny projekt. Nie publikuj go w GitHub.");
  }
  cancelNative(){
    const floor=this._floor;
    if(!this._ready||!this._data.floors?.[floor]){
      this.nativeStatus("Najpierw wczytaj mapę",true);return;
    }
    this._nativePlans[floor]=null;this._nativePreview[floor]=null;
    this._nativeCut=[];this._tool="select";
    localStorage.removeItem(this.nativeKey(floor));
    this.nativeStatus("Cofnięto tylko wizualny projekt podziału. Maska źródłowa jest nietknięta.");
    this.render();
  }
  renderNative(){
    const preview=this.$("native-preview"),mask=this._native[this._floor];
    const available=Boolean(mask),doc=this._nativePlans[this._floor];
    this.$("native-pick").disabled=!available;
    this.$("native-line").disabled=!available||!this._nativeCode;
    this.$("native-save").disabled=!Boolean(doc);
    this.$("native-export").disabled=!Boolean(doc);
    this.$("native-load-shared").disabled=!Boolean(this._nativeShared[this._floor]);
    const ctx=preview.getContext("2d");
    if(!ctx)return;
    if(!mask){ctx.clearRect(0,0,preview.width,preview.height);return;}
    if(preview.width!==mask.w||preview.height!==mask.h){
      preview.width=mask.w;preview.height=mask.h;
    }
    const image=ctx.createImageData(mask.w,mask.h),rgba=image.data;
    const split=this._nativePreview[this._floor];
    let owner=split?.owner||null;
    if(!owner&&this._nativeCode){
      try{owner=Native.maskFor(mask.labels,mask.w,mask.h,this._nativeCode);}
      catch(_){owner=null;}
    }
    if(owner){
      for(let i=0;i<owner.length;i++)if(owner[i]){
        const v=owner[i],j=i*4;
        rgba[j]=v===2?244:17;
        rgba[j+1]=v===2?149:156;
        rgba[j+2]=v===2?43:227;
        rgba[j+3]=v===2?142:70;
      }
    }
    ctx.putImageData(image,0,0);
    if(doc&&split){
      let sumX=0,sumY=0,count=0;
      for(let i=0;i<split.owner.length;i++)if(split.owner[i]===2){
        sumX+=i%mask.w;sumY+=Math.floor(i/mask.w);count++;
      }
      if(count){
        // The centroid of a concave kitchen can be in a wall; choose an
        // actual interior pixel nearest to it instead.
        const cx=sumX/count,cy=sumY/count;
        let x=cx,y=cy,best=Infinity;
        for(let i=0;i<split.owner.length;i++)if(split.owner[i]===2){
          const px=i%mask.w,py=Math.floor(i/mask.w);
          const d=(px-cx)**2+(py-cy)**2;
          if(d<best){best=d;x=px;y=py;}
        }
        ctx.font="bold 22px sans-serif";ctx.textAlign="center";
        ctx.lineWidth=5;ctx.strokeStyle="white";ctx.fillStyle="#151515";
        ctx.strokeText(doc.right_name,x,y);ctx.fillText(doc.right_name,x,y);
      }
    }
  }
  operation(edit){
    try{
      const next=edit(this._doc);
      Engine.valid(next,Engine.identity(this._doc.floor,this._doc.image_sha256));
      this._history[this._floor].push(this._doc);
      if(this._history[this._floor].length>40)this._history[this._floor].shift();
      this._future[this._floor]=[];this._doc=next;this._data["local_"+this._floor]=next;
      this._dirty[this._floor]=true;this.status("Zmiany niezapisane — użyj „Zapisz w tej przeglądarce”.");
      this.render();return true;
    }catch(err){this.status(err.message,true);return false;}
  }
  undo(){
    const a=this._history[this._floor];
    if(!a.length)return;
    this._future[this._floor].push(this._doc);
    this._doc=a.pop();this._data["local_"+this._floor]=this._doc;this._dirty[this._floor]=true;this.render();
  }
  redo(){
    const a=this._future[this._floor];
    if(!a.length)return;
    this._history[this._floor].push(this._doc);
    this._doc=a.pop();this._data["local_"+this._floor]=this._doc;this._dirty[this._floor]=true;this.render();
  }
  screenPoint(event){
    const rect=this.$("overlay").getBoundingClientRect();
    if(!rect.width||!rect.height)return null;
    const x=(event.clientX-rect.left)*1000/rect.width,y=(event.clientY-rect.top)*1000/rect.height;
    return x>=0&&x<=1000&&y>=0&&y<=1000?
      [Math.round(x*100)/100,Math.round(y*100)/100]:null;
  }
  onMap(event){
    if(!this._ready||this._drag)return;
    const p=this.screenPoint(event);if(!p)return;
    if(this._tool==="native-select"||this._tool==="native-cut"){
      this.clickNative(p);return;
    }
    if(this._tool==="draw"){
      if(this._points.length>=64){this.status("Maksymalnie 64 wierzchołki",true);return;}
      this._points.push(p);this.render();return;
    }
    if(this._tool==="split"){
      if(!this._chosen){this.status("Najpierw wybierz obszar",true);return;}
      this._splitPoints.push(p);
      if(this._splitPoints.length===2){
        const id=this._chosen;
        if(this.operation(d=>Engine.split(d,id,this._splitPoints[0],this._splitPoints[1])))
          this._chosen=null;
        this._splitPoints=[];
      }
      this.render();return;
    }
    if(this._tool==="pin"){
      const code=this.$("pin-code").value.trim().toUpperCase();
      const label=this.$("pin-name").value;
      this.operation(d=>Engine.labelPin(d,code,label,p));this._tool="select";this.render();return;
    }
    const elt=event.target.closest("[data-region]");
    this._chosen=elt?.getAttribute("data-region")||null;
    const region=this._doc.regions.find(x=>x.id===this._chosen);
    this.$("region-name").value=region?.name||"";
    this.render();
  }
  finish(){
    if(this._tool!=="draw"||this._points.length<3){this.status("Narysuj co najmniej trzy punkty",true);return;}
    const points=this._points.slice(),label=this.$("region-name").value||"Nowy obszar";
    if(this.operation(d=>Engine.add(d,points,label))){
      this._chosen="R"+(this._doc.next_id-1);this._points=[];this._tool="select";
    }
    this.render();
  }
  setTool(tool){
    if(!["select","draw","split","pin"].includes(tool))return;
    this._tool=tool;this._points=[];this._splitPoints=[];
    this.render();
    if(tool==="split"&&!this._chosen)this.status("Najpierw zaznacz obszar w trybie „Wybierz”.");
    else if(tool==="pin")this.status("Wpisz kod K/U i nazwę, następnie kliknij na mapie.");
  }
  save(){
    try{
      const json=JSON.stringify(Engine.valid(this._doc));
      localStorage.setItem(this.storageKey(this._floor),json);
      this._dirty[this._floor]=false;
      this.status("Zapisano tylko w lokalnej przeglądarce. Nie zmieniono map HA ani robota.");
    }catch(err){this.status("Nie udało się zapisać lokalnie: "+err.message,true);}
  }
  export(){
    const blob=new Blob([JSON.stringify(Engine.valid(this._doc),null,2)+"\n"],{type:"application/json"});
    const url=URL.createObjectURL(blob),a=document.createElement("a");
    a.href=url;a.download="viomi-edytor-"+this._floor+".json";a.click();
    URL.revokeObjectURL(url);
    this.status("Wyeksportowano prywatny plik. Nie publikuj go w repozytorium.");
  }
  async import(file){
    if(!file||file.size>120000){this.status("Plik jest za duży",true);return;}
    try{
      const expected=Engine.identity(this._doc.floor,this._doc.image_sha256);
      const doc=Engine.importText(await file.text(),expected);
      this.operation(()=>doc);
      this._chosen=null;this._points=[];this._splitPoints=[];this.render();
      this.status("Zaimportowano wizualne poprawki. Zapisz je lokalnie po sprawdzeniu.");
    }catch(err){this.status("Import odrzucony: "+err.message,true);}
  }
  clearDual(){
    this._dualRead=(this._dualRead||0)+1;
    this.$("dual-grid").hidden=true;
    for(const id of ["dual-native","dual-cloud"]){
      const canvas=this.$(id);canvas.width=1;canvas.height=1;
    }
    this.$("dual-file").value="";
    this.$("dual-status").textContent="Brak wczytanego pliku.";
  }
  async importDual(file){
    this.clearDual();
    const generation=this._dualRead;
    if(!file||file.size<1||file.size>Dual.MAX_FILE){
      this.$("dual-status").textContent="Nieprawidłowy rozmiar pliku.";return;
    }
    try{
      const data=Dual.parse(await file.text(),Engine.sha256);
      if(generation!==this._dualRead||!this.isConnected)return;
      Dual.draw(this.$("dual-native"),data.native);
      Dual.draw(this.$("dual-cloud"),data.cloud);
      this.$("dual-grid").hidden=false;
      this.$("dual-status").textContent="Wczytano prywatny podgląd archiwalny. Obie maski zgodne z sumami kontrolnymi.";
    }catch(_){
      if(generation!==this._dualRead)return;
      this.clearDual();
      this.$("dual-status").textContent="Odrzucono plik podglądu.";
    }
  }
  workspaceStatus(text){
    this.$("workspace-status").textContent=text;
  }
  clearWorkspace(){
    this._workspaceRead=(this._workspaceRead||0)+1;
    this._workspace=null;this._workspaceRoom=0;this._workspaceStart=null;
    this._workspaceCut=false;this._workspaceResult=null;
    this.clearWorkspaceRename();
    this.$("workspace-controls").hidden=true;
    const canvas=this.$("workspace-canvas");canvas.width=1;canvas.height=1;
    this.$("workspace-load").disabled=false;
    this.workspaceStatus("Brak wczytanego archiwum MRPT.");
  }
  async loadWorkspace(){
    this.clearWorkspace();
    const generation=this._workspaceRead,floor=this.$("workspace-floor").value;
    if(!["parter","pietro"].includes(floor))return;
    this.$("workspace-load").disabled=true;
    this.workspaceStatus("Odczytuję prywatne archiwum MRPT…");
    let fetched;
    try{
      fetched=await this.readMedia("saved-"+floor+"-native-workspace-v1.png");
      const bytes=new Uint8Array(await fetched.blob.arrayBuffer());
      const meta=Workspace.metadata(bytes,floor);
      const image=new Image();image.src=fetched.url;await image.decode();
      if(image.naturalWidth!==meta.width||image.naturalHeight!==meta.height)
        throw Error("unqualified_input");
      const canvas=document.createElement("canvas");
      canvas.width=meta.width;canvas.height=meta.height;
      const ctx=canvas.getContext("2d",{willReadFrequently:true});
      if(!ctx)throw Error("unqualified_input");
      ctx.drawImage(image,0,0);
      const data=Workspace.decodePng(bytes,floor,ctx.getImageData(0,0,meta.width,meta.height).data,Engine.sha256);
      if(generation!==this._workspaceRead||!this.isConnected||
         floor!==this.$("workspace-floor").value)return;
      this._workspace=data;this._workspaceRoom=1;
      this.refreshWorkspaceRoomLabels();
      this.$("workspace-controls").hidden=false;
      this.renderWorkspace();
      this.workspaceStatus("Wczytano "+data.n+" pokojów z archiwum "+(floor==="parter"?"parteru":"piętra")+". Wybierz pokój.");
    }catch(_){
      if(generation===this._workspaceRead){
        this.clearWorkspace();this.workspaceStatus("Brak poprawnego prywatnego pliku MRPT dla tej kondygnacji.");
      }
    }finally{
      if(fetched)URL.revokeObjectURL(fetched.url);
      if(generation===this._workspaceRead)this.$("workspace-load").disabled=false;
    }
  }
  renderWorkspace(){
    if(!this._workspace)return;
    Workspace.draw(this.$("workspace-canvas"),this._workspace,this._workspaceRoom,
                   this._workspaceResult,this._workspaceStart);
  }
  refreshWorkspaceRoomLabels(){
    const select=this.$("workspace-room");
    select.replaceChildren();
    const data=this._workspace,draft=this._workspaceRename;
    if(!data)return;
    for(let k=1;k<=data.n;k++){
      const label=Workspace.renameMatches(data,draft)&&draft.selected===k?
        "Pokój "+k+" · "+draft.name:"Pokój "+k;
      select.append(new Option(label,String(k)));
    }
    select.value=String(this._workspaceRoom);
  }
  resetWorkspaceRenameValidation(){
    this._workspaceRenameValidationGeneration=(this._workspaceRenameValidationGeneration||0)+1;
    this.$("workspace-rename-validation").textContent="Nie sprawdzono zmiany katalogu MRPT.";
    this.$("workspace-rename-validate").disabled=!this._workspaceRename||
      !this._workspace||this._workspaceRename.name!==this.$("workspace-rename-name").value;
  }
  clearWorkspaceRename(){
    this._workspaceRename=null;
    this.resetWorkspaceRenameValidation();
    this.$("workspace-rename-name").value="";
    this.$("workspace-rename-clear").disabled=true;
    this.$("workspace-rename-export").disabled=true;
    this.$("workspace-rename-mirror").checked=false;
    this.$("workspace-rename-status").textContent="Brak propozycji nazwy.";
    this.refreshWorkspaceRoomLabels();
  }
  previewWorkspaceRename(){
    if(!this._workspace)return;
    this._workspaceRename=null;
    this.resetWorkspaceRenameValidation();
    this.$("workspace-rename-clear").disabled=true;
    this.$("workspace-rename-export").disabled=true;
    try{
      const draft=Workspace.renamePreview(this._workspace,this._workspaceRoom,
                                          this.$("workspace-rename-name").value);
      this.resetWorkspaceCut();
      this._workspaceRename=draft;
      this.resetWorkspaceRenameValidation();
      this.$("workspace-rename-clear").disabled=false;
      this.$("workspace-rename-export").disabled=false;
      this.$("workspace-rename-status").textContent=
        "Podgląd pokoju "+draft.selected+": "+draft.name+
        ". Tylko etykieta — brak zapisu i walidacji zmiany MRPT.";
    }catch(err){
      this.$("workspace-rename-status").textContent=
        "Odrzucono propozycję: "+Workspace.message(err.message);
    }
    this.refreshWorkspaceRoomLabels();
  }
  async validateWorkspaceRename(){
    const work=this._workspace,draft=this._workspaceRename,
          mirror=this.$("workspace-rename-mirror").checked;
    if(!work||!draft||draft.selected!==this._workspaceRoom||
       draft.name!==this.$("workspace-rename-name").value||!this._hass)return;
    const generation=(this._workspaceRenameValidationGeneration||0)+1;
    this._workspaceRenameValidationGeneration=generation;
    this.$("workspace-rename-validate").disabled=true;
    this.$("workspace-rename-validation").textContent="Sprawdzam kopię MRPT…";
    const current=()=>this.isConnected&&generation===this._workspaceRenameValidationGeneration&&
      this._workspace===work&&this._workspaceRename===draft&&
      this._workspaceRoom===draft.selected&&
      this.$("workspace-rename-name").value===draft.name&&
      this.$("workspace-rename-mirror").checked===mirror;
    try{
      const intent=Workspace.renameIntent(work,draft,mirror);
      const response=await this._hass.callWS({
        type:"viomi_native_rename/validate",intent:JSON.stringify(intent)
      });
      if(!current())return;
      const verified=Workspace.validateRenameResult(response,mirror);
      this.$("workspace-rename-validation").textContent=
        "MRPT: hipotetyczna zmiana nazwy sprawdzona. Pozostałe pola i plany zachowane. "+
        "Kopie nazwy w planach: "+verified.exact_plan_name_mirrors_previewed+
        ". Nie zapisano mapy.";
    }catch(_){
      if(current())this.$("workspace-rename-validation").textContent=
        "Nie udało się potwierdzić zmiany. Sprawdź dostępność walidatora HA, konto administratora i aktualność archiwum.";
    }finally{
      if(current())this.$("workspace-rename-validate").disabled=false;
    }
  }
  exportWorkspaceRename(){
    try{
      const data=this._workspace,draft=this._workspaceRename;
      if(!data||!draft||draft.selected!==this._workspaceRoom||
         draft.name!==this.$("workspace-rename-name").value)throw Error("unqualified_input");
      const intent=Workspace.renameIntent(data,draft,this.$("workspace-rename-mirror").checked);
      const file=new Blob([JSON.stringify(intent,null,2)+"\n"],{type:"application/json"});
      const url=URL.createObjectURL(file),a=document.createElement("a");
      try{
        a.href=url;a.download="viomi-prywatna-propozycja-nazwy-"+data.floor+".json";a.click();
      }finally{URL.revokeObjectURL(url);}
      this.$("workspace-rename-status").textContent=
        "Wyeksportowano prywatną propozycję do walidacji offline. Nie zmieniono mapy.";
    }catch(_){
      this.$("workspace-rename-status").textContent=
        "Brak aktualnej propozycji. Wykonaj ponownie podgląd nazwy.";
    }
  }
  selectWorkspaceRoom(room){
    if(!this._workspace||!Number.isInteger(room)||room<1||room>this._workspace.n)return;
    const changed=this._workspaceRoom!==room;
    this._workspaceRoom=room;this.$("workspace-room").value=String(room);
    if(changed)this.clearWorkspaceRename();
    this.resetWorkspaceCut();
    this.workspaceStatus("Wybrano pokój "+room+". Możesz zaproponować nazwę lub narysować linię.");
  }
  resetWorkspaceCut(){
    this._workspaceStart=null;this._workspaceResult=null;this._workspaceCut=false;
    this.renderWorkspace();
  }
  workspacePoint(point){
    const data=this._workspace;
    if(!data||point.length!==2||!point.every(Number.isInteger)||
       point[0]<0||point[0]>=data.w||point[1]<0||point[1]>=data.h)return;
    if(!this._workspaceCut){
      const room=data.strong[point[1]*data.w+point[0]];
      if(room)this.selectWorkspaceRoom(room);
      else this.workspaceStatus("Wybierz wnętrze pokoju.");
      return;
    }
    if(!this._workspaceStart){
      this._workspaceStart=point;this.renderWorkspace();
      this.workspaceStatus("Wskaż drugi koniec linii poza pokojem.");
      return;
    }
    const a=this._workspaceStart;
    const b=this.$("workspace-axis").value==="horizontal"?[point[0],a[1]]:[a[0],point[1]];
    this._workspaceStart=null;this._workspaceCut=false;this._workspaceResult=null;
    try{
      this._workspaceResult=Workspace.split(data,this._workspaceRoom,a,b);
      const percentage=(100*this._workspaceResult.stability).toFixed(2);
      this.workspaceStatus("Poprawny podgląd: dwie części, stabilność "+percentage+"%. Nie zapisano mapy.");
    }catch(err){
      this.workspaceStatus("Podział odrzucony: "+Workspace.message(err.message));
    }
    this.renderWorkspace();
  }
  _installHandlers(){
    const root=this.shadowRoot;
    this.$("workspace-load").onclick=()=>this.loadWorkspace();
    this.$("workspace-clear").onclick=()=>this.clearWorkspace();
    this.$("workspace-floor").onchange=()=>this.clearWorkspace();
    this.$("workspace-room").onchange=e=>this.selectWorkspaceRoom(Number(e.target.value));
    this.$("workspace-rename-preview").onclick=()=>this.previewWorkspaceRename();
    this.$("workspace-rename-clear").onclick=()=>this.clearWorkspaceRename();
    this.$("workspace-rename-export").onclick=()=>this.exportWorkspaceRename();
    this.$("workspace-rename-validate").onclick=()=>this.validateWorkspaceRename();
    this.$("workspace-rename-name").oninput=()=>{
      this.$("workspace-rename-export").disabled=!this._workspaceRename||
        this._workspaceRename.name!==this.$("workspace-rename-name").value;
      this.resetWorkspaceRenameValidation();
    };
    this.$("workspace-rename-mirror").onchange=()=>this.resetWorkspaceRenameValidation();
    this.$("workspace-axis").onchange=()=>this.resetWorkspaceCut();
    this.$("workspace-reset").onclick=()=>{
      this.resetWorkspaceCut();this.workspaceStatus("Anulowano podział. Wybierz nową linię.");
    };
    this.$("workspace-cut").onclick=()=>{
      if(!this._workspace)return;
      this.clearWorkspaceRename();
      this.resetWorkspaceCut();this._workspaceCut=true;
      this.workspaceStatus("Wskaż pierwszy punkt poza wybranym pokojem.");
    };
    this.$("workspace-canvas").onclick=e=>{
      if(!this._workspace)return;
      const rect=e.currentTarget.getBoundingClientRect(),data=this._workspace;
      if(!rect.width||!rect.height)return;
      const x=Math.floor((e.clientX-rect.left)*data.w/rect.width),
            y=data.h-1-Math.floor((e.clientY-rect.top)*data.h/rect.height);
      this.workspacePoint([x,y]);
    };
    this.$("dual-import").onclick=()=>this.$("dual-file").click();
    this.$("dual-file").onchange=event=>this.importDual(event.target.files[0]);
    this.$("dual-clear").onclick=()=>this.clearDual();
    this.$("retry").onclick=()=>{this._attempted=false;this.load();};
    this.$("native-load").onclick=()=>this.loadNative();
    this.$("native-pick").onclick=()=>{
      this._tool="native-select";this._nativeCut=[];
      this.nativeStatus("Kliknij istniejący obszar K/U na obrazie.");this.render();
    };
    this.$("native-line").onclick=()=>{
      if(!this._nativeCode)return;
      this._tool="native-cut";this._nativeCut=[];
      this.nativeStatus("Kliknij dwa końce czerwonej linii oddzielającej K11 od kuchni.");this.render();
    };
    this.$("native-save").onclick=()=>this.saveNative();
    this.$("native-export").onclick=()=>this.exportNative();
    this.$("native-cancel").onclick=()=>this.cancelNative();
    this.$("native-load-shared").onclick=()=>this.adoptNativeShared();
    root.querySelectorAll("[data-floor]").forEach(b=>b.addEventListener("click",()=>this.chooseFloor(b.dataset.floor)));
    root.querySelectorAll("[data-tool]").forEach(b=>b.addEventListener("click",()=>this.setTool(b.dataset.tool)));
    this.$("overlay").addEventListener("click",e=>this.onMap(e));
    this.$("overlay").addEventListener("pointerdown",e=>{
      const h=e.target.closest("[data-vertex]");
      if(!h||this._tool!=="select")return;
      const p=+h.dataset.part,v=+h.dataset.vertex,id=h.dataset.region;
      this._drag={id,part:p,vertex:v,point:null};
      e.stopPropagation();
      this.$("overlay").setPointerCapture(e.pointerId);
    });
    this.$("overlay").addEventListener("pointermove",e=>{
      if(!this._drag)return;
      this._drag.point=this.screenPoint(e);
    });
    this.$("overlay").addEventListener("pointerup",e=>{
      if(!this._drag)return;
      const d=this._drag;this._drag=null;
      if(d.point)this.operation(doc=>Engine.moveVertex(doc,d.id,d.part,d.vertex,d.point));
      e.stopPropagation();this.render();
    });
    this.$("overlay").addEventListener("pointercancel",()=>{this._drag=null;this.render();});
    this.$("finish").onclick=()=>this.finish();
    this.$("cancel").onclick=()=>{
      this._points=[];this._splitPoints=[];this._nativeCut=[];
      this._tool="select";this.render();
    };
    this.$("rename").onclick=()=>{
      if(!this._chosen){this.status("Wybierz obrys na mapie",true);return;}
      this.operation(doc=>Engine.rename(doc,this._chosen,this.$("region-name").value));
    };
    this.$("delete").onclick=()=>{
      if(!this._chosen){this.status("Wybierz obrys",true);return;}
      if(this.operation(doc=>Engine.remove(doc,this._chosen)))this._chosen=null;
      this.render();
    };
    this.$("merge").onclick=()=>{
      const second=this.$("merge-target").value;
      if(!this._chosen||!second){this.status("Wybierz dwa obszary",true);return;}
      this.operation(doc=>Engine.merge(doc,this._chosen,second));
    };
    this.$("fraction").onchange=e=>this.operation(doc=>Engine.areaFraction(doc,Number(e.target.value)/100));
    this.$("undo").onclick=()=>this.undo();this.$("redo").onclick=()=>this.redo();
    this.$("save").onclick=()=>this.save();this.$("export").onclick=()=>this.export();
    this.$("import").onclick=()=>this.$("import-file").click();
    this.$("import-file").onchange=e=>{const file=e.target.files?.[0];if(file)this.import(file);e.target.value="";};
  }
  render(){
    if(!this._doc)return;
    const doc=this._doc,overlay=this.$("overlay");
    for(const b of this.shadowRoot.querySelectorAll("[data-floor]"))b.classList.toggle("active",b.dataset.floor===this._floor);
    for(const b of this.shadowRoot.querySelectorAll("[data-tool]"))b.classList.toggle("active",b.dataset.tool===this._tool);
    this.$("fraction").value=String(Math.round(doc.area_fraction*100));
    this.$("fraction-text").textContent=Math.round(doc.area_fraction*100)+"% obrazu";
    overlay.style.height=(100*doc.area_fraction)+"%";
    this.$("finish").disabled=this._points.length<3||this._tool!=="draw";
    this.$("undo").disabled=!this._history[this._floor].length;
    this.$("redo").disabled=!this._future[this._floor].length;
    overlay.replaceChildren();
    for(const r of doc.regions){
      for(let part=0;part<r.parts.length;part++){
        const pts=r.parts[part];
        const poly=svgElement("polygon",{"points":pts.map(p=>p.join(",")).join(" "),
          "class":"region"+(r.id===this._chosen?" selected":""),"data-region":r.id});
        overlay.append(poly);
        if(this._chosen===r.id&&this._tool==="select")pts.forEach((v,i)=>{
          const vertex=svgElement("circle",{cx:v[0],cy:v[1],r:12,"class":"vertex",
            "data-region":r.id,"data-part":part,"data-vertex":i});
          overlay.append(vertex);
        });
      }
      const c=polygonCentroid(r.parts[0]);
      overlay.append(svgElement("text",{x:c[0],y:c[1],class:"regionlabel",
         "text-anchor":"middle","pointer-events":"none"},r.name));
    }
    for(const p of doc.pins){
      overlay.append(svgElement("circle",{cx:p.at[0],cy:p.at[1],r:12,class:"pin","pointer-events":"none"}));
      overlay.append(svgElement("text",{x:p.at[0]+16,y:p.at[1]-14,class:"pintext","pointer-events":"none"},p.code+" · "+p.name));
    }
    if(this._points.length){
      overlay.append(svgElement("polyline",{points:this._points.map(p=>p.join(",")).join(" "),class:"pending"}));
      for(const p of this._points)overlay.append(svgElement("circle",{cx:p[0],cy:p[1],r:8,class:"point"}));
    }
    if(this._splitPoints.length){
      const p=this._splitPoints[0];
      overlay.append(svgElement("circle",{cx:p[0],cy:p[1],r:12,class:"point"}));
    }
    const native=this._native[this._floor],line=this._nativeCut;
    if(native&&line.length){
      const toSvg=p=>[p[0]*1000/native.w,
                         p[1]*1000/(native.h*doc.area_fraction)];
      if(line.length===1){
        const p=toSvg(line[0]);
        overlay.append(svgElement("circle",{cx:p[0],cy:p[1],r:10,class:"point"}));
      }else if(line.length===2){
        const a=toSvg(line[0]),b=toSvg(line[1]);
        overlay.append(svgElement("line",{x1:a[0],y1:a[1],x2:b[0],y2:b[1],
          "class":"pending","pointer-events":"none"}));
      }
    }
    this.renderNative();
    const region=this._doc.regions.find(r=>r.id===this._chosen);
    const select=this.$("merge-target");
    select.replaceChildren();
    select.append(new Option("Wybierz drugi obszar",""));
    for(const r of doc.regions.filter(r=>r.id!==this._chosen))select.append(new Option(r.name,r.id));
    this.$("rename").disabled=!region;
    this.$("delete").disabled=!region;
    this.$("merge").disabled=!region||doc.regions.length<2;
    const list=this.$("regions");list.replaceChildren();
    for(const r of doc.regions){
      const li=document.createElement("li"),button=document.createElement("button");
      button.textContent=r.id+" · "+r.name;button.onclick=()=>{
        this._chosen=r.id;this._tool="select";this.$("region-name").value=r.name;this.render();};
      li.append(button);list.append(li);
    }
    const pins=this.$("pins");pins.replaceChildren();
    for(const pin of doc.pins){
      const li=document.createElement("li"),button=document.createElement("button"),del=document.createElement("button");
      button.textContent=pin.code+" · "+pin.name;
      button.onclick=()=>{this.$("pin-code").value=pin.code;this.$("pin-name").value=pin.name;
        this._tool="pin";this.render();};
      del.textContent="Usuń";
      del.onclick=()=>this.operation(d=>Engine.dropPin(d,pin.code));
      li.append(button,del);pins.append(li);
    }
  }
}
if(!customElements.get("viomi-visual-editor"))customElements.define("viomi-visual-editor",ViomiVisualEditor);
})();
