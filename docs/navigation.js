// Preserve old bookmarks, including direct registration and news links.
const siteRoot = 'https://kontur-cabinet-production.up.railway.app/';
if (location.pathname.startsWith('/kontur-sdelki-mvp/')) {
  const path = location.pathname.endsWith('news.html') ? 'news.html' : '';
  location.replace(siteRoot + path + location.hash);
} else if (['#register', '#login'].includes(location.hash)) {
  location.replace('./cabinet' + location.hash);
}
