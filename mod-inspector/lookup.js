'use strict';
const el=id=>document.getElementById(id);
const known='a78f9132b30e3ed24bf86b0f6d95d4429f6f45df2b6a03ca795935f5f9a2cd5a';
function compare(){
  const expected=el('expected').value.trim().toLowerCase();
  const actual=el('digest').textContent;
  el('comparison').textContent=!expected?'':!/^[a-f0-9]{64}$/.test(expected)?'Enter a valid SHA-256.':!actual?'Choose a file first.':expected===actual?'Fingerprints match. This confirms file identity only.':'Fingerprints differ. Check the file and version before installing.';
}
el('expected').oninput=compare;
el('file').onchange=async()=>{
  const file=el('file').files[0];
  if(!file)return;
  el('file').disabled=true;
  el('meter').value=0;
  el('digest').textContent=el('detail').textContent='';
  compare();
  try{
    if(!file.size || file.size>4294967296)throw Error();
    el('status').textContent='Calculating SHA-256 locally…';
    const hash=await hashwasm.createSHA256();
    hash.init();
    for(let i=0;i<file.size;i+=4194304){
      const block=new Uint8Array(await file.slice(i,i+4194304).arrayBuffer());
      if(block.length!==Math.min(file.size-i,4194304))throw Error();
      hash.update(block);
      el('meter').value=(i+block.length)/file.size;
    }
    const id=hash.digest();
    el('digest').textContent=id;
    el('status').textContent=id===known?'Overtime 8.2.1 · Review required':'No matching report';
    el('detail').textContent=id===known?'The December 2026 scan found zero matches across 11,873 YARA rules and 3,076 hash indicators. Two DLL control-flow gaps remain.':'This file has no assessment in the local index. No deep scan was run.';
  }catch{
    el('status').textContent='Check incomplete';
    el('detail').textContent='Choose a readable, nonempty file up to 4 GiB.';
  }finally{el('file').disabled=false;compare()}
};
