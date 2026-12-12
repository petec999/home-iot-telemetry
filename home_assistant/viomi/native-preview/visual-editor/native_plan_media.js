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
