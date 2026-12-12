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
