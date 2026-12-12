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
