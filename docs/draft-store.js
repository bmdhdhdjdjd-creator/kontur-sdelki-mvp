// The non-exportable key is local to this browser profile. It does not isolate same-origin scripts.
function result(request) {
  return new Promise((resolve,reject)=>{
    request.onsuccess=()=>resolve(request.result);
    request.onerror=()=>reject(request.error);
  });
}
async function profileKey() {
  const opening=indexedDB.open('kontur-demo-keys',1);
  opening.onupgradeneeded=()=>opening.result.createObjectStore('keys');
  const db=await result(opening);
  try {
    const candidate=await crypto.subtle.generateKey({name:'AES-GCM',length:256},false,['encrypt','decrypt']);
    const tx=db.transaction('keys','readwrite');
    const store=tx.objectStore('keys');
    const existing=await result(store.get('demo'));
    if(existing)return existing;
    await result(store.add(candidate,'demo'));
    await new Promise((resolve,reject)=>{
      tx.oncomplete=resolve;
      tx.onabort=()=>reject(tx.error);
    });
    return candidate;
  } finally {db.close();}
}
const encode=bytes=>{
  let text='';
  for(let i=0;i<bytes.length;i+=8192)text+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(text);
};
const decode=text=>Uint8Array.from(atob(text),c=>c.charCodeAt(0));
export async function openDraft(storageKey){
  const key=await profileKey();
  const raw=localStorage.getItem(storageKey);
  let stored=raw?JSON.parse(raw):null;
  if(stored?.encrypted){
    const data=await crypto.subtle.decrypt({name:'AES-GCM',iv:decode(stored.iv)},key,decode(stored.encrypted));
    stored=JSON.parse(new TextDecoder().decode(data));
  }
  let revision=0;
  async function save(state){
    const current=++revision;
    const iv=crypto.getRandomValues(new Uint8Array(12));
    const buffer=await crypto.subtle.encrypt({name:'AES-GCM',iv},key,new TextEncoder().encode(JSON.stringify(state)));
    if(current===revision)localStorage.setItem(storageKey,JSON.stringify({iv:encode(iv),encrypted:encode(new Uint8Array(buffer))}));
  }
  if(raw && !JSON.parse(raw).encrypted)await save(stored);
  return {stored,save};
}
