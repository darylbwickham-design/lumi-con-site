// All dependencies travel inside the HTML. No network fallback.
const bytes = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const decode = s => new TextDecoder().decode(bytes(s));
async function moduleFrom(content) {
  const url = URL.createObjectURL(new Blob([bytes(content)], {type: 'text/javascript'}));
  try { return await import(url); } finally { URL.revokeObjectURL(url); }
}
self.onmessage = async ({data: {resources, file, library, hashes, rulesFile, refresh, localFeed}}) => {
  let compiler, rules, scanner;
  let ready=false;
  try {
    self.announce=step=>postMessage({step,fraction:null});
    const ooz=await moduleFrom(resources['ooz.mjs']);
    self.oodle=(data,n)=>ooz.decompressUnsafe(data,n);
    const yr=await moduleFrom(resources['yara_x_js.js']);
    await yr.default({module_or_path:bytes(resources['yara_x_js_bg.wasm'])});
    let checked=0,asset='';
    self.setAsset=(name,i,n)=>{
      asset=n?'Unreal · '+name.split('/').pop().slice(-64)+' · chunk '+i+' / '+n:'';
      if(asset)announce(asset);
    };
    self.compileRules=source=>{
      announce('Compiling YARA-X rules locally');
      compiler=new yr.Compiler();
      compiler.addSource(source);
      if(compiler.errors.length) throw new Error('Rule compilation failed');
      const diagnostics={};
      for(const warning of compiler.warnings){
        const key=/^warning\[(\w+)\]/.exec(warning)?.[1] || 'other';
        diagnostics[key]=(diagnostics[key]||0)+1;
      }
      rules=compiler.build();
      compiler.free();compiler=null;
      scanner=rules.scanner();
      ready=true;
      return JSON.stringify({compiler_warnings:diagnostics});
    };
    self.scanRules=(payload,timeout)=>{
      ++checked;
      if(!asset && (checked<135||checked%32===0||payload.length>8388608)) announce('YARA-X · file '+checked+' · '+(payload.length/1048576).toFixed(1)+' MiB');
      scanner.setTimeoutMs(payload.length>64*1024*1024?60000:timeout);
      const result=scanner.scan(payload);
      if(!result.valid || !Array.isArray(result.matches)) throw new Error('No valid YARA result');
      const hits=result.matches.filter(m=>!m.isPrivate).map(m=>({
        name:m.identifier, credits:Object.fromEntries((m.metadata||[]).filter(t=>['author','reference','license','source'].includes(t.identifier)).map(t=>[t.identifier,String(t.value).slice(0,400)]))
      }));
      return JSON.stringify({valid:true,hits,private:result.matches.length-hits.length});
    };
    const base = 'https://offline.invalid/';
    const getFeed=self.fetch.bind(self);
    self.fetch = async input => {
      const url = typeof input === 'string' ? input : input.url || String(input);
      const name = url.slice(base.length);
      if (!url.startsWith(base) || !['python_stdlib.zip','pyodide.asm.wasm'].includes(name))
        throw new Error('Network access disabled');
      return new Response(bytes(resources[name]), {headers: {'Content-Type':
        name.endsWith('wasm') ? 'application/wasm' : 'application/zip'}});
    };
    const [{loadPyodide}, asm] = await Promise.all([
      moduleFrom(resources['pyodide.mjs']), moduleFrom(resources['pyodide.asm.mjs'])]);
    const py = await loadPyodide({indexURL: base, packageBaseUrl: base,
      createPyodideModule: asm.default, lockFileContents: decode(resources['pyodide-lock.json'])});
    self.icedBinary = bytes(resources['iced.wasm']);
    const {Decoder, Instruction, FlowControl} = (await moduleFrom(resources['iced.mjs'])).default;
    self.decodeNative = (input, base, limit, points) => {
      let point=0;
      const decoder = new Decoder(64,input,0);
      const ins = new Instruction();
      const branches = [];
      let instructions=0, invalid=0, indirect=0;
      try {
        decoder.ip = BigInt(base);
        while (decoder.canDecode) {
          decoder.decodeOut(ins);
          instructions++;
          if(point<points.length && Number(ins.ip)===points[point] && !ins.isInvalid)point++;
          const flow=ins.flowControl;
          let record;
          if (ins.isInvalid) {invalid++;record=[Number(ins.ip),6,0];}
          else if(flow===FlowControl.Next) continue;
          else if (flow === FlowControl.Call && ins.isCallNear) {
            record=[Number(ins.ip),2,Number(ins.nearBranchTarget)];
          } else if (flow === FlowControl.IndirectCall || flow === FlowControl.IndirectBranch) {
            if(flow===FlowControl.IndirectCall) indirect++;
            record=ins.isIpRelMemoryOperand
              ? [Number(ins.ip),Number(flow===FlowControl.IndirectBranch),Number(ins.ipRelMemoryAddress)]
              : [Number(ins.ip),flow===FlowControl.IndirectCall?7:1,-1];
          } else if(flow===FlowControl.ConditionalBranch || flow===FlowControl.UnconditionalBranch) {
            record=[Number(ins.ip),flow===FlowControl.ConditionalBranch?3:4,Number(ins.nearBranchTarget)];
          } else record=[Number(ins.ip),flow===FlowControl.Return?5:6,0];
          if (branches.length>=limit) return JSON.stringify({error:'native branch evidence budget reached'});
          branches.push(record);
        }
        return JSON.stringify({instructions,invalid,indirect,branches,aligned:point===points.length});
      } finally {ins.free();decoder.free();}
    };
    for (const [name,value] of Object.entries(resources)) {
      if (name.endsWith('.py') || name.endsWith('.csv')) py.FS.writeFile(name,bytes(value));
    }
    self.selectedFile = file;
    self.reputationStatus = 'off';
    if (localFeed) {
      if(localFeed.size>8388608) throw new Error("Oversized reputation list");
      py.FS.writeFile("links.txt",new Uint8Array(await localFeed.arrayBuffer()));
      self.reputationStatus='local';
    } else if(refresh) {
      announce('Refreshing phishing URLs and threat domains');
      const download=async (url,path)=>{
        const response=await getFeed(url,{
          credentials:'omit',referrerPolicy:'no-referrer',redirect:'error',cache:'no-store',signal:AbortSignal.timeout(12000)});
        if(response.status!==200||!response.body)throw new Error();
        const stream=response.body.getReader(),parts=[];
        let size=0;
        for(;;){
          const {done,value}=await stream.read();
          if(done)break;
          if((size+=value.byteLength)>8388608){await stream.cancel();throw new Error()}
          parts.push(value);
        }
        py.FS.writeFile(path,new Uint8Array(await new Blob(parts).arrayBuffer()));
      };
      await Promise.allSettled([
        download('https://raw.githubusercontent.com/openphish/public_feed/refs/heads/main/feed.txt','links.txt'),
        download('https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/tif.mini-onlydomains.txt','domains.txt')
      ]);
      self.reputationStatus='refreshed';
      self.reputationTime=new Date().toISOString();
    }
    const reader = new FileReaderSync();
    if(library && library.size>8388608 || hashes && hashes.size>67108864 || rulesFile && rulesFile.size>67108864) throw new Error('Definition file too large');
    py.FS.writeFile('references.json',library?new Uint8Array(reader.readAsArrayBuffer(library)):bytes(resources['references.json']));
    const manifest=JSON.parse(decode(resources['manifest.json']));
    py.FS.writeFile('manifest.json',bytes(resources['manifest.json']));
    for(const m of manifest.sources){
      const custom=m.format==='hash'?hashes:rulesFile;
      const name=custom && m.format==='yara'?(/\.zip$/i.test(custom.name)?'custom.zip':'custom.yar'):m.file;
      const time=custom?custom.lastModified:m.mtime*1000;
      py.FS.writeFile(name,custom?new Uint8Array(reader.readAsArrayBuffer(custom)):bytes(resources[m.file]));
      py.FS.utime(name,time,time);
    }
    self.readSlice = (start, end) => new Uint8Array(reader.readAsArrayBuffer(file.slice(start,end)));
    let last = 0, previous = false;
    self.progress = (hashed, offset, size) => {
      const time = performance.now();
      if (hashed !== previous || time - last > 150) {
        postMessage({step: hashed ? asset||'Inspecting files and links' : 'Calculating fingerprint',
                     fraction: hashed ? null : offset/size});
        previous = hashed;
        last = time;
      }
    };
    postMessage({report: py.runPython(decode(resources['reader.py']))});
  } catch (e) {
    console.error(e);
    postMessage({error:ready?'Scan incomplete. The local reader could not process this file.':'Scan incomplete. Could not prepare the offline definitions. Check your selected files or reset to the bundled set.'});
  } finally {
    scanner?.free();rules?.free();compiler?.free();
  }
};
