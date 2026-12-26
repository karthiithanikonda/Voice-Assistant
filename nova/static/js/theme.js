// Runs before the page is drawn, so that the saved colours do not flash.
document.documentElement.dataset.theme = localStorage.getItem('nova-theme') === 'light' ? 'light' : 'dark';
