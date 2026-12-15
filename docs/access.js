(() => {
  const root=document.documentElement;
  const key='kontur-contrast';
  function apply(enabled){
    root.classList.toggle('contrast',enabled);
    document.querySelectorAll('.vision').forEach(button=>{
      button.setAttribute('aria-pressed',String(enabled));
      button.title=enabled?'Обычная версия':'Версия для слабовидящих';
    });
  }
  try{apply(localStorage.getItem(key)==='on');}catch{}
  document.addEventListener('DOMContentLoaded',()=>{
    apply(root.classList.contains('contrast'));
    document.querySelectorAll('.vision').forEach(button=>{
      button.onclick=()=>{
        const next=!root.classList.contains('contrast');
        apply(next);
        try{localStorage.setItem(key,next?'on':'off');}catch{}
      };
    });
  });
  window.addEventListener('storage',e=>{if(e.key===key)apply(e.newValue==='on');});
})();
