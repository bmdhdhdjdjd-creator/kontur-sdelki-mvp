const draft = document.querySelector('#draft');
const story = draft.querySelector('#story');
const status = draft.querySelector('[role="status"]');
draft.addEventListener('input', () => {
  status.textContent = '';
  story.setCustomValidity('');
});
draft.addEventListener('submit', event => {
  event.preventDefault();
  if (!story.value.trim()) {
    story.setCustomValidity('Опишите ситуацию.');
    story.reportValidity();
    return;
  }
  const lines = ['Сообщение о возможном мошенничестве', '', story.value.trim(), ''];
  for (const field of draft.querySelectorAll('input')) {
    if (field.value.trim()) lines.push(field.value.trim());
  }
  const file = new Blob(['\uFEFF', lines.join('\n')], {type: 'text/plain;charset=utf-8'});
  const link = document.createElement('a');
  link.href = URL.createObjectURL(file);
  link.download = 'Обращение.txt';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  status.textContent = 'Черновик создан. Для отправки перейдите на сайт МВД.';
});

let installPrompt;
window.addEventListener('beforeinstallprompt', event => {
  event.preventDefault();
  installPrompt = event;
});
window.addEventListener('appinstalled', () => {
  installPrompt = null;
  document.getElementById('install').hidden = true;
});

for (const button of document.querySelectorAll('[data-info]')) {
  const dialog = document.getElementById(button.dataset.info);
  button.addEventListener('click', async () => {
    if (button.id === 'install' && installPrompt) {
      const prompt = installPrompt;
      installPrompt = null;
      try {
        await prompt.prompt();
        return;
      } catch {
        // Fall back to platform-specific instructions.
      }
    }
    dialog.showModal();
  });
  dialog.querySelector('button').addEventListener('click', () => dialog.close());
}
const jump=document.querySelector('.jump');
document.addEventListener('click',e=>{
  if(!jump.contains(e.target)||e.target.closest('a'))jump.open=false;
});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&jump.open){jump.open=false;jump.querySelector('summary').focus();}
});
