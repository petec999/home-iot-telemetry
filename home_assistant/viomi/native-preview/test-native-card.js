// Synthetic Home Assistant state and images. Run inside an isolated browser page
// after loading the transformed household viomi-room-map.js.
async function testViomiNativeCard(full){
  const assert = (ok) => {if(!ok) throw Error("Assertion failed: "+new Error().stack);};
  assert.equal = (a,b) => {if(a!==b)throw Error("Expected "+JSON.stringify(b)+", got "+JSON.stringify(a));};
    await (() => {
      const now = Math.floor(Date.now()/1000);
      const map='image.salon_mi_robot_vacuum_mop_p_live_map', vac='vacuum.viomi_v8_local', status='input_text.viomi_floor_status';
      window.report={v:2, a:'parter',i:123,g:123,u:456,h:'a'.repeat(64),b:0,p:0,k:'',z:now-2,t:now,r:1,c:0,m:''};
      const coords=[[0,0],[1,0],[0,1]].map(([x,y])=>({vacuum:{x,y},map:{x,y}}));
      const cp={rooms:{10:{number:10,x0:0,y0:0,x1:1,y1:1}},calibration_points:coords,entity_picture:'/cloud.png'};
      const ca=document.createElement('canvas');ca.width=ca.height=4;
      const raw=Uint8Array.from(atob(ca.toDataURL().split(',')[1]),c=>c.charCodeAt(0));
      window.rawPNG=Array.from(raw);
      const make=(n,hash)=>({map_id:n,geometry:hash.repeat(64),layout:JSON.stringify([[[10,0,0,20,20]],coords.map(p=>[p.vacuum.x,p.vacuum.y,p.map.x,p.map.y])])});
      const v={state:'docked',attributes:{charging:'on',battery_level:40,supported_features:256,has_map:'on'}};
      window.walls={revision:1,profiles:{},tx:null,map:{identity:make(123,'e'),image_state:'map1',rows:[]},areas:{}};
      window.hold=null;window.requests=[];window.services=[];window.mediaCalls=[];window.mode='ok';
      const hass=window.mockHass={states:{[vac]:v,[map]:{state:'unavailable',attributes:{}},[status]:{state:JSON.stringify(report)}},connection:{}, async callWS(msg){
        if(msg.type==='media_source/resolve_media'){
          window.mediaCalls.push(msg.media_content_id);
          if(window.mode==='slow'){await new Promise(r=>window.hold=r);}
          const name=msg.media_content_id.split('/').pop();
          return {url:window.mode==='foreign'?'https://wrong.invalid/'+name:'/media/local/viomi-native-preview/'+name+'?authSig=fixture'};
        }
        if(msg.type==='xiaomi_viomi/walls/get')return structuredClone(walls);
        if(msg.type==='xiaomi_viomi/map_profiles/get')return {profiles:{},revision:0};
        throw Error('fixture read unavailable');
      },async fetchWithAuth(url,options){
        if(!url.startsWith('/media/local/viomi-native-preview/')||options.cache!=='no-store') throw Error('invalid media request');
        return new Response(window.mode==='badpng'?'bogus':raw,{headers:{'Content-Type':'image/png'}});
      },async callService(d,s,p){
        services.push([d,s,p]);
        if(d==='input_text')requests.push(JSON.parse(p.value));
      }};
      window.confirm=()=>true;
      const c=window.card=document.createElement('viomi-room-map');
      c.setConfig({entity:vac,map_entity:map});
      document.body.append(c);
      window.update=(r={},cloud=null)=>{Object.assign(report,r);hass.states[status]={state:JSON.stringify(report)};
        if(cloud!==null)hass.states[map]={state:cloud?'map1':'unavailable', attributes:cloud?cp:{}};
        c.hass=hass;};
      update();
    })();
    const wait = async condition => {
      const deadline = Date.now()+5000;
      while (!condition()) { if(Date.now()>deadline) throw Error("Timeout: "+condition); await new Promise(r=>setTimeout(r,16)); }
    };
    const act = f=>f();
    const sent=()=>act(()=>window.services.filter(([d])=>d==='vacuum'));
    await wait(()=>card._nativePreview?.ready.startsWith('parter-'));
    assert(await act(()=>!card.confirmMapBtn.disabled && card.wholeStart.disabled));
    await act(()=>card.confirmMapBtn.click());
    assert.equal(await act(()=>requests[0].h),'a'.repeat(64));
    assert.equal(await act(()=>requests[0].i),123);
    await act(()=>update({r:0,k:requests[0].id}));
    await wait(()=>!card.wholeStart.disabled && card._nativePreview.ready);
    await act(()=>card.runWhole());
    assert.equal((await sent())[0][2].command,'viomi_start_profile');
    assert(await act(()=>!card._cloudGate() && getComputedStyle(card.img.parentElement).display==='none'));
    await act(async()=>{await card.run();await card.runZone();await card._vaStart?.();});
    assert.equal((await sent()).length,1);
    if(full){
      await act(async()=>{update({},true);await card._vwFetch(true);});
      await wait(()=>!!card._cloudGate());
      assert(await act(()=>getComputedStyle(card.img.parentElement).display!=='none'));
      await act(async()=>{card.roomsEl.firstElementChild.click();await card.run();});
      assert.equal((await sent()).at(-1)[2].command,'viomi_clean_rooms_profile_checked');
      const count=(await sent()).length;
      await act(async()=>{walls.map.identity.map_id=456;await card._vwFetch(true);await card.run();});
      assert.equal((await sent()).length,count);
      assert(await act(()=>!card._cloudGate() && getComputedStyle(card.img.parentElement).display==='none'));
      await act(async()=>{walls.map.identity.map_id=123;walls.profiles.parter={walls:[],identity:{...walls.map.identity,geometry:'c'.repeat(64)}};await card._vwFetch(true);});
      assert(await act(()=>!card._cloudGate()));
      await act(async()=>{walls.profiles={};await card._vwFetch(true);});
      await wait(()=>!!card._cloudGate());
      await act(()=>{card._cloudRead.at=Date.now()-31000;card.renderRooms();});
      assert(await act(()=>!card._cloudGate()));
      await act(async()=>{walls.map.image_state='old';await card._vwFetch(true);});
      assert(await act(()=>!card._cloudGate()));
      await act(async()=>{walls.map.image_state='map1';await card._vwFetch(true);});
      await wait(()=>!!card._cloudGate());
      await act(()=>{card.cal=[];card.renderRooms();});
      assert(await act(()=>!card._cloudGate()));
      await act(()=>update({},false));
      assert(await act(()=>!card._cloudGate()));
    }
    await act(()=>update({g:999,r:1}));
    assert(await act(()=>!card._nativePreview.image && card.confirmMapBtn.disabled));
    await act(()=>update({g:123}));
    await wait(()=>!!card._nativePreview.ready);
    await act(()=>{window.mode='slow';update({a:'pietro',i:456,h:'b'.repeat(64),r:1});});
    await wait(()=>typeof hold==='function');
    assert(await act(()=>!card._nativePreview.image && card.confirmMapBtn.disabled));
    await act(()=>{window.mode='ok';update({a:'parter',i:123,h:'c'.repeat(64)});hold();});
    await wait(()=>card._nativePreview.ready.includes('c'.repeat(64)));
    assert.equal(await act(()=>card._nativePreview.box.querySelectorAll('img').length),1);
    await act(()=>{window.mode='badpng';update({h:'d'.repeat(64)});});
    await wait(()=>card._nativePreview.note.textContent.includes('Nie udało'));
    assert(await act(()=>card.confirmMapBtn.disabled&&!card._nativePreview.image));
    await act(()=>{window.mode='foreign';update({h:'f'.repeat(64)});});
    await wait(()=>card._nativePreview.note.textContent.includes('Nie udało'));
    await act(()=>{window.mode='ok';update({a:'',c:1,u:0,i:888,h:'e'.repeat(64)});});
    await wait(()=>card._nativePreview.ready.startsWith('candidate-'));
    await act(()=>card._nativeSave.click());
    assert(await act(()=>requests.at(-1).op==='save' && requests.at(-1).i===888 && requests.at(-1).h==='e'.repeat(64)));
    await act(()=>{update({k:requests.at(-1).id,t:Math.floor(Date.now()/1000)-76});});
    assert(await act(()=>!card._nativePreview.image&&card.wholeStart.disabled));
    await act(()=>{update({v:1,t:Math.floor(Date.now()/1000)});});
    assert(await act(()=>!card._nativePreview.image&&card.wholeStart.disabled));
    
    return ('PASS native preview, proof, no-cloud, races, failed fetch, candidate, expiry, legacy'+(full?', matched/mismatched cloud and room cleaning':''));
}
