/* Jumbo: only public app resources are cached. Never cache GitHub sync requests. */
const SHELL='jumbo-shell-v17', DATA='jumbo-public-data-v1', IMAGES='jumbo-images-v1', FONTS='jumbo-fonts-v1';
const base=new URL(self.registration.scope);
const local=p=>new URL(p,base).href;
const appFiles=['index.html','manifest.json','icon.svg','icon-192.png','icon-512.png','nba.html'];
const upstreamNBA='https://djuliann.github.io/Gunluk-NBA-Guncelleme/nba-data.json';
const dataFiles=['nba-data.json','nba-scores.json','fenerbahce-data.json','news-data.json','live-data.json'];
const imageHosts=new Set(['a.espncdn.com','cdn.nba.com','ssl.gstatic.com','media-cdn.cortextech.io','media-cdn.incrowdsports.com','a.espn.com','cdn.espn.com']);
function publicImage(u){return u.protocol==='https:'&&(imageHosts.has(u.hostname)||u.origin===base.origin&&u.pathname.startsWith(base.pathname));}
async function boundedFetch(request,ms=6000){
  const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),ms);
  try{return await fetch(request,{signal:controller.signal});}finally{clearTimeout(timer);}
}
async function store(cache,key,response){try{await cache.put(key,response.clone());}catch(_){}}
async function networkFirst(request,cacheName,key,ms){
  const c=await caches.open(cacheName);
  try{const r=await boundedFetch(request,ms);if(r.ok){await store(c,key,r);return r;}}catch(_){}
  const old=await c.match(key);if(old)return old;
  return new Response('Offline',{status:503,headers:{'Content-Type':'text/plain'}});
}
async function imageCache(request){
  const c=await caches.open(IMAGES),old=await c.match(request);
  if(old)return old;
  try{
    const r=await boundedFetch(request,8000);
    if(r.ok||r.type==='opaque'){
      await store(c,request,r);
      const keys=await c.keys();
      if(keys.length>180)await Promise.all(keys.slice(0,keys.length-180).map(k=>c.delete(k)));
    }
    return r;
  }catch(_){return new Response('',{status:503});}
}
self.addEventListener('install',event=>event.waitUntil((async()=>{
  const c=await caches.open(SHELL);
  // Index is required; ancillary files and generated JSON may not exist yet.
  await c.add(new Request(local('index.html'),{cache:'reload'}));
  await Promise.allSettled(appFiles.filter(p=>p!=='index.html').map(p=>c.add(new Request(local(p),{cache:'reload'}))));
  await Promise.allSettled(dataFiles.map(p=>networkFirst(new Request(local(p),{cache:'no-store'}),DATA,local(p),5000)));
  await self.skipWaiting();
})()));
self.addEventListener('activate',event=>event.waitUntil((async()=>{
  for(const k of await caches.keys())if(/^jumbo-shell-v\d+$/.test(k)&&k!==SHELL)await caches.delete(k);
  await self.clients.claim();
})()));
self.addEventListener('fetch',event=>{
  const r=event.request;if(r.method!=='GET'||r.headers.has('Authorization'))return;
  const u=new URL(r.url);
  const same=u.origin===base.origin&&u.pathname.startsWith(base.pathname);
  const p=same?u.pathname.slice(base.pathname.length):'';
  if(same&&dataFiles.includes(p)){event.respondWith(networkFirst(r,DATA,local(p),5500));return;}
  if(u.origin+u.pathname===upstreamNBA){event.respondWith(networkFirst(r,DATA,upstreamNBA,5500));return;}
  if(same&&r.mode==='navigate'&&(p===''||p==='index.html'||p==='nba.html')){
    event.respondWith(networkFirst(r,SHELL,local(p==='nba.html'?'nba.html':'index.html'),4000));return;
  }
  if(r.destination==='image'&&publicImage(u)){event.respondWith(imageCache(r));return;}
  if(same&&appFiles.includes(p)){event.respondWith(networkFirst(r,SHELL,local(p),4000));return;}
  if((u.hostname==='fonts.googleapis.com'||u.hostname==='fonts.gstatic.com')&&(r.destination==='style'||r.destination==='font')){
    event.respondWith((async()=>{const c=await caches.open(FONTS),old=await c.match(r);if(old)return old;const res=await boundedFetch(r,4500);if(res.ok||res.type==='opaque')await store(c,r,res);return res;})());return;
  }
});
self.addEventListener('message',event=>{
  const msg=event.data||{};
  if(msg.type==='IMAGE_FAILED'&&typeof msg.url==='string'){
    event.waitUntil((async()=>{try{const u=new URL(msg.url);if(publicImage(u))await (await caches.open(IMAGES)).delete(u.href);}catch(_){}})());
  }
  if(msg.type==='WARM_IMAGES'&&Array.isArray(msg.urls)){
    event.waitUntil((async()=>{
      const urls=[...new Set(msg.urls)].slice(0,60);
      for(let i=0;i<urls.length;i+=6)await Promise.allSettled(urls.slice(i,i+6).map(async v=>{
        if(typeof v!=='string')return;const u=new URL(v);if(!publicImage(u))return;
        await imageCache(new Request(u.href,{mode:u.origin===base.origin?'same-origin':'no-cors',credentials:'omit'}));
      }));
    })());
  }
});
