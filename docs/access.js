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

(() => {
  const root=document.documentElement;
  const key='kontur-theme';
  function theme(dark){
    root.classList.toggle('dark',dark);
    document.querySelectorAll('.theme-switch').forEach(b=>{
      b.title=dark?'Светлая тема':'Тёмная тема';
      b.setAttribute('aria-pressed',String(dark));
    });
  }
  try{theme(localStorage.getItem(key)==='dark');}catch{}
  document.addEventListener('DOMContentLoaded',()=>{
    for(const vision of document.querySelectorAll('.vision')){
      const b=document.createElement('button');
      b.type='button';
      b.className='theme-switch';
      b.setAttribute('aria-label','Тёмная тема');
      b.innerHTML='<svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11Z"/><path d="M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5m13 13L20 20M4 20l1.5-1.5m13-13L20 4M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0Z"/></svg>';
      vision.before(b);
      b.onclick=()=>{
        const dark=!root.classList.contains('dark');
        theme(dark);
        try{localStorage.setItem(key,dark?'dark':'light');}catch{}
      };
    }
    theme(root.classList.contains('dark'));
  });
  window.addEventListener('storage',e=>{if(e.key===key)theme(e.newValue==='dark');});
})();
