(() => {
  'use strict';
  const form = document.getElementById('infoForm');
  if (!form || !desktopBridgeState.enabled) return;
  const $ = id => document.getElementById(id);
  const t = text => window.JETTI18n?.translate(text) || text;
  const box = document.createElement('section');
  box.className = 'jett-match-presets';
  box.setAttribute('aria-label', '赛前模板');
  box.innerHTML = `<div class="jett-preset-heading"><label for="matchPreset">赛前模板</label></div>
    <select id="matchPreset" aria-describedby="matchPresetHint"><option value="">正在读取模板…</option></select>
    <p id="matchPresetHint">模板保存赛制、时长、点位设置和常用队标引用，比赛名称与名单每场独立填写。</p>
    <details><summary>我的模板</summary><div class="jett-preset-editor"><label for="matchPresetName">模板名称</label><input id="matchPresetName" type="text" maxlength="60" placeholder="例如：周末四队轮转" autocomplete="off">
    <div class="jett-preset-actions"><button type="button" id="saveMatchPreset" class="secondary">保存为新模板</button><button type="button" id="updateMatchPreset" class="secondary" hidden>保存修改</button><button type="button" id="deleteMatchPreset" class="secondary" hidden>删除模板</button></div></div></details>
    <p id="matchPresetStatus" role="status" aria-live="polite"></p>`;
  form.prepend(box);
  const style = document.createElement('style');
  style.textContent = `.jett-match-presets{padding:18px;border:1px solid var(--border,#d8e2e8);background:var(--panel,#fff);border-radius:14px;margin-bottom:24px;text-align:left}.jett-preset-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:10px}.jett-preset-heading label{margin:0}.jett-match-presets p{font-size:12px;color:var(--muted,#6b7c8c);line-height:1.6}.jett-match-presets p{margin:9px 0 0}.jett-match-presets select{width:100%}.jett-match-presets summary{cursor:pointer;font-size:13px;margin-top:14px;color:var(--accent,#0f766e)}.jett-preset-editor{padding-top:14px}.jett-preset-actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}.jett-preset-actions button{font-size:12px;padding:8px 12px;min-height:36px}.jett-match-presets [hidden]{display:none!important}#matchPresetStatus.error{color:#b42318}@media(max-width:520px){.jett-preset-heading{align-items:start;flex-direction:column;gap:4px}}`;
  document.head.append(style);
  let templates = [], loaded = false, loading = false, busy = false, mode = '', chosenByMode = {};
  function status(message, error = false) { $('matchPresetStatus').textContent = t(message); $('matchPresetStatus').classList.toggle('error', error); }
  function selection() { return templates.find(item => item.id === $('matchPreset').value); }
  function management() {
    const item = selection(), custom = item && !item.builtin;
    $('updateMatchPreset').hidden = !custom; $('deleteMatchPreset').hidden = !custom;
    $('matchPresetName').value = custom ? item.name : '';
  }
  function render(selected = '') {
    const select = $('matchPreset'); select.replaceChildren(new Option(t('自定义本场设置'), ''));
    for (const item of templates.filter(item => item.conditions.systemType === state.type)) {
      const option = new Option(item.builtin ? t(item.name) : item.name, item.id);
      option.dataset.jettPreserve = ''; select.append(option);
    }
    select.value = selected; management();
  }
  function apply(item) {
    if (!item) return;
    const c = item.conditions;
    $('matchQuarters').value = c.matchQuarters; $('periodDuration').value = c.periodDurationMinutes;
    $('videoDurationOnly').checked=c.durationSource==='video'; updateDurationChoice();
    $('pickupTotalDuration').value = c.matchDurationMinutes; $('recordShotPoints').checked = c.recordShotPoints;
    state.teamCount = c.teamCount; state.info = null;
    document.querySelectorAll('#teamCountSegment button').forEach(b => b.classList.toggle('active', Number(b.dataset.count) === c.teamCount));
    status('已应用模板，可继续调整本场设置。');
    if (c.teamLogoProfiles && desktopBridgeState.project?.path) {
      desktopApi('/api/project/team-branding', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({project:desktopBridgeState.project.path,action:'template',profiles:c.teamLogoProfiles})})
        .then(()=>window.JETTTeamBranding?.refresh()).catch(error=>status(error.message,true));
    }
  }
  function syncMode() {
    if (!loaded || mode === state.type) return;
    mode = state.type;
    const id = chosenByMode[mode] || templates.find(item => item.builtin && item.conditions.systemType === mode)?.id || '';
    render(id); apply(selection());
  }
  async function load() {
    if (loaded || loading || !desktopBridgeState.token) return;
    loading = true;
    try { const result = await desktopApi('/api/match/templates'); templates = result.templates; loaded = true; syncMode(); }
    catch (error) { status(error.message, true); $('matchPreset').replaceChildren(new Option(t('自定义本场设置'), '')); }
    finally { loading = false; }
  }
  async function conditions() {
    const quarters = Number($('matchQuarters').value), duration = Number($('periodDuration').value);
    const result = {durationSource:$('videoDurationOnly').checked?'video':'configured', systemType: state.type, matchQuarters: quarters, periodDurationMinutes: duration,
      matchDurationMinutes: state.type === 'pickup' ? Number($('pickupTotalDuration').value) : quarters * duration,
      teamCount: state.teamCount, recordShotPoints: $('recordShotPoints').checked};
    if (desktopBridgeState.project?.path) {
      const branding = await desktopApi('/api/project/team-branding');
      if (branding.project === desktopBridgeState.project.path) {
        const profiles = {};
        for (const [key,team] of Object.entries(branding.teams)) {
          const saved = branding.library.find(p=>team.data_url && p.data_url===team.data_url);
          if (saved) profiles[key]=saved.id;
        }
        if (Object.keys(profiles).length) result.teamLogoProfiles=profiles;
      }
    }
    return result;
  }
  async function mutate(action, update = false) {
    if (busy || !loaded) return;
    busy = true; box.setAttribute('aria-busy', 'true');
    const actionMode = state.type, before = new Set(templates.map(item => item.id)), old = selection();
    for (const b of box.querySelectorAll('button,select,input')) b.disabled = true;
    try {
      const body = {action, id: action === 'delete' || update ? old?.id : '', name: $('matchPresetName').value.trim(), conditions: await conditions()};
      const result = await desktopApi('/api/match/templates', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      templates = result.templates;
      const id = action === 'delete' ? '' : update ? old.id : templates.find(item => !before.has(item.id))?.id || '';
      chosenByMode[actionMode] = id; render(state.type === actionMode ? id : chosenByMode[state.type] || '');
      status(action === 'delete' ? '模板已删除，本场设置保持不变。' : '模板已保存，下次可直接选择。');
    } catch (error) { status(error.message, true); }
    finally { busy = false; box.removeAttribute('aria-busy'); for (const b of box.querySelectorAll('button,select,input')) b.disabled = false; }
  }
  $('matchPreset').addEventListener('change', () => { chosenByMode[state.type] = $('matchPreset').value; management(); apply(selection()); });
  $('saveMatchPreset').onclick = () => mutate('save');
  $('updateMatchPreset').onclick = () => mutate('save', true);
  $('deleteMatchPreset').onclick = () => mutate('delete');
  // A manual edit is a per-match change until the user explicitly saves a template.
  for (const id of ['matchQuarters','periodDuration','pickupTotalDuration','recordShotPoints','videoDurationOnly']) $(id).addEventListener('input', () => status('本场设置已调整；保存模板后可在下次复用。'));
  window.addEventListener('jett:match-type', syncMode);
  window.addEventListener('jett:project', load);
  document.addEventListener('jett:settings', () => { if (loaded) render($('matchPreset').value); });
  load();
})();
