// Keep the select as the source of truth and as a fallback without JavaScript.
export function decorate(select, label) {
  const wrap = document.createElement('div');
  wrap.className = 'choice';
  select.replaceWith(wrap);
  const trigger = document.createElement('button');
  trigger.type = 'button';
  trigger.className = 'choice-button';
  trigger.setAttribute('aria-haspopup','dialog');
  select.tabIndex = -1;
  for (const label of select.labels ?? []) label.onclick = e => { e.preventDefault(); trigger.click(); };
  select.setAttribute('aria-hidden','true');
  wrap.append(select,trigger);
  const sync = () => {
    trigger.textContent = select.selectedOptions[0].text;
    trigger.dataset.state = select.value;
    trigger.setAttribute('aria-label', label + ' — ' + trigger.textContent);
  };
  select.addEventListener('change',sync);
  sync();
  trigger.onclick = () => {
    if (select.disabled) return;
    const menu = document.createElement('dialog');
    menu.className = 'choice-menu';
    menu.setAttribute('aria-label',label);
    const caption = document.createElement('strong');
    caption.textContent = label;
    menu.append(caption);
    for (const option of select.options) {
      const item = document.createElement('button');
      item.type = 'button';
      item.textContent = option.text;
      item.dataset.state = option.value;
      item.setAttribute('aria-pressed',option.selected);
      item.autofocus = option.selected;
      item.onclick = () => {
        menu.close();
        if (!select.disabled && select.value !== option.value) {
          select.value = option.value;
          select.dispatchEvent(new Event('change',{bubbles:true}));
        }
      };
      menu.append(item);
    }
    menu.onkeydown = event => {
      if (!['ArrowDown','ArrowUp'].includes(event.key)) return;
      event.preventDefault();
      const items = [...menu.querySelectorAll('button')];
      items[(items.indexOf(document.activeElement)+(event.key==='ArrowDown'?1:-1)+items.length)%items.length].focus();
    };
    menu.onclick = e => {
      const r = menu.getBoundingClientRect();
      if(e.clientX<r.left || e.clientX>r.right || e.clientY<r.top || e.clientY>r.bottom) menu.close();
    };
    menu.onclose = () => menu.remove();
    document.body.append(menu);
    menu.showModal();
    if (innerWidth>650) {
      const r = trigger.getBoundingClientRect();
      const h = menu.offsetHeight;
      menu.style.left = Math.max(10,Math.min(r.right-menu.offsetWidth,innerWidth-menu.offsetWidth-10))+'px';
      menu.style.top = Math.max(10,Math.min(innerHeight-h-10,r.bottom+h+12<innerHeight?r.bottom+6:r.top-h-6))+'px';
    }
  };
}

export function entry(title, result) {
  const row=document.createElement('div');
  row.className='deal-row';
  for(const text of [title,result]){
    const field=document.createElement('span');
    field.textContent=text;
    row.append(field);
  }
  return row;
}

export function confirmChange(title, description, action){
  return new Promise(resolve=>{
    const modal=document.createElement('dialog');
    modal.className='confirm-change';
    modal.setAttribute('aria-labelledby','confirm-heading');
    const heading=document.createElement('h2');
    heading.id='confirm-heading';
    heading.textContent=title;
    const text=document.createElement('p');
    text.textContent=description;
    const buttons=document.createElement('div');
    const cancel=document.createElement('button');
    const accept=document.createElement('button');
    cancel.autofocus=true;
    cancel.textContent='Отмена';
    accept.textContent=action;
    cancel.onclick=()=>modal.close();
    accept.onclick=()=>modal.close('yes');
    buttons.append(cancel,accept);
    modal.append(heading,text,buttons);
    modal.onclose=()=>{modal.remove();resolve(modal.returnValue==='yes');};
    document.body.append(modal);
    modal.showModal();
  });
}
