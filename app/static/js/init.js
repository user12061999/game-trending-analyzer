/* Page bootstrap (runs after all other scripts) */
document.addEventListener('DOMContentLoaded', () => {
  lucide.createIcons();
  switchCategory('market', 'overview');
  initSegmentFilters();
  const alertTuningEnd = document.getElementById('alertTuningEnd');
  if (alertTuningEnd) {
    const today = new Date();
    const localDate = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
    alertTuningEnd.max = localDate;
    if (!alertTuningEnd.value) alertTuningEnd.value = localDate;
    ['alertEnableBreakout', 'alertThreshold', 'alertCooldownDays', 'alertEnableSustained',
      'alertSustainedGain', 'alertSustainedWindow'].forEach(id => {
      document.getElementById(id)?.addEventListener('input', resetAlertTuning);
    });
  }
  document.getElementById('targetDate').addEventListener('change', () => {
    loadOverview();
    loadPCRankings();
    loadMobileRankings();
    if (currentTabId === 'breakouts') loadBreakoutRadar();
    if (currentTabId === 'movers') loadMoversMatrix();
    if (currentTabId === 'report') loadMarketReport();
  });
});
