// Only same-origin pages inside our tab shell inherit the main-frame bridge.
(() => {
  if (window.yomioriDesktop || window.parent === window) return;
  try {
    const host = window.parent;
    if (host.location.origin !== location.origin || !host.yomioriTabs || !host.yomioriDesktop) return;
    window.yomioriDesktop = Object.fromEntries(
      Object.entries(host.yomioriDesktop).filter(([key]) => key !== 'onBeforeQuit')
    );
  } catch (_) { /* External frames receive no desktop capabilities. */ }
})();
