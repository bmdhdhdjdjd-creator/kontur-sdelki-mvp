const steps=document.querySelectorAll('.guide button[aria-controls]');
for(const step of steps){
  step.addEventListener('click',()=>{
    for(const item of steps){
      item.setAttribute('aria-pressed',String(item===step));
      document.getElementById(item.getAttribute('aria-controls')).hidden=item!==step;
    }
  });
}
