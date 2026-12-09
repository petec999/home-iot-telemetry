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
