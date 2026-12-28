/* Page bootstrap (runs after all other scripts) */
document.addEventListener('DOMContentLoaded', () => {
  lucide.createIcons();
  switchCategory('market', 'overview');
  initSegmentFilters();
  document.getElementById('targetDate').addEventListener('change', () => {
    loadOverview();
    loadPCRankings();
    loadMobileRankings();
    if (currentTabId === 'breakouts') loadBreakoutRadar();
    if (currentTabId === 'movers') loadMoversMatrix();
    if (currentTabId === 'report') loadMarketReport();
  });
});
