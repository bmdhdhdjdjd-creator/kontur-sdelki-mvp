if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('./sw.js', {updateViaCache: 'none'}).catch(() => {
    console.warn('Автономная версия недоступна');
  });
}
