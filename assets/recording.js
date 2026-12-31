(() => {
  'use strict';
  function ready() {
    const M = window.JETTRecordModel, table = document.getElementById('eventTable');
    if (!M || !table || document.getElementById('jettEventList')) return;
    const video = document.getElementById('videoPlayer');
    const link = document.createElement('link'); link.rel = 'stylesheet'; link.href = '/assets/recording.css'; document.head.append(link);
    const translate = text => window.JETTI18n ? window.JETTI18n.translate(text) : text;
    const element = (tag, text, id) => { const node = document.createElement(tag); if (text) node.textContent = text; if (id) node.id = id; return node; };
    const button = (text, action, id) => { const node = element('button', text, id); node.type = 'button'; node.addEventListener('click', action); return node; };
    const status = element('p', '', 'jettRecordFeedback'); status.setAttribute('role', 'status'); document.getElementById('jettDesktopVideoPicker').after(status);
    const message = (text, error = false) => { status.textContent = translate(text); status.dataset.error = String(error); };
    const guard = action => async () => { try { await action(); } catch (error) { message(error.message, true); } };
    function details(id, title, node, open = false) {
      const wrapper = element('details', '', id); wrapper.className = 'jett-record-panel'; wrapper.open = open;
      wrapper.append(element('summary', title)); node.before(wrapper); wrapper.append(node); return wrapper;
    }
    const picker=document.getElementById('jettDesktopVideoPicker');
    const source=element('section','','jettVideoSource');source.className='jett-video-source jett-record-controls';source.setAttribute('aria-label','录像素材');
    const file=element('div');file.className='jett-video-file';
    file.append(picker.querySelector('label[for="jettDesktopVideoChoice"]'),document.getElementById('jettDesktopVideoChoice'));
    source.append(file,document.getElementById('jettDesktopUseVideo'));
    const speed=picker.querySelector('.jett-speed-control');
    if(speed){
      speed.title=translate('播放速度');
      source.append(document.getElementById('jettPlaybackSpeedLabel'),speed);
    }
    picker.prepend(source);
    const selections=element('div','','jettVideoSelections');selections.className='jett-video-selection-row';picker.append(selections);
    const checkboxes=[...document.querySelectorAll('input[id^="showTeam"]')];
    if(checkboxes.length){
      const teams=element('div','','jettTeamChoices');teams.className='jett-team-options jett-record-controls';teams.setAttribute('role','group');teams.setAttribute('aria-label','显示队伍');teams.append(element('strong','显示队伍'));
      for(const checkbox of checkboxes){
        const oldParent=checkbox.parentElement,label=document.querySelector('label[for="'+checkbox.id+'"]');if(!label)continue;
        label.className='jett-team-chip';label.prepend(checkbox);teams.append(label);
        checkbox.addEventListener('change',()=>video.focus({preventScroll:true}));
        if(!oldParent.children.length)oldParent.remove();
      }
      selections.append(teams);
    }
    const manual=document.querySelector('.event-section');if(manual)manual.hidden=true;
    const quarters=document.querySelector('.quarter-selection');
    const oldPeriodButtons=[...quarters?.children||[]].filter(node=>node.matches('button[onclick^="selectQuarter("]'));
    let refreshPeriod=()=>{};
    if(oldPeriodButtons.length){
      const group=element('div');group.className='jett-period-options';group.append(element('strong','节次'));
      const list=element('div','','jettQuarterList');list.className='jett-period-compact jett-record-controls';list.setAttribute('role','group');list.setAttribute('aria-label','比赛节次');group.append(list);selections.append(group);
      function placePeriods(){const slot=document.querySelector('#jettOfficialClock .jett-clock-period-selector'),official=window.JETTGameClock?.enabled();group.querySelector('strong').hidden=Boolean(slot&&official);(slot&&official?slot:selections).append(group);}placePeriods();document.addEventListener('jett:clock-mode',placePeriods);
      const normal=oldPeriodButtons.slice(0,4);for(const [i,b]of normal.entries()){b.dataset.period=i+1;list.append(b);b.addEventListener('click',()=>{saveDataToLocalStorage();refreshPeriod();});}oldPeriodButtons.slice(4).forEach(b=>b.remove());
      const custom=button('自定义',()=>{input.value=currentQuarter>4?currentQuarter:5;error.textContent='';periodDialog.showModal();input.focus();input.select();},'jettCustomPeriod');list.append(custom);
      const periodDialog=element('dialog','','jettPeriodDialog');periodDialog.className='jett-record-dialog';periodDialog.innerHTML='<form><h2>自定义节次</h2><label>节次<input type="number" name="period" min="1" step="1" required></label><p>输入要记录的节次，例如 5、16 或 30。</p><p class="jett-editor-error" role="status"></p><div class="jett-record-actions"><button type="button">取消</button><button type="submit">确定</button></div></form>';document.body.append(periodDialog);
      const input=periodDialog.querySelector('input'),error=periodDialog.querySelector('.jett-editor-error');periodDialog.querySelector('[type=button]').onclick=()=>periodDialog.close();periodDialog.addEventListener('keydown',e=>e.stopPropagation());periodDialog.addEventListener('keyup',e=>e.stopPropagation());
      refreshPeriod=()=>{const n=Number(currentQuarter)||1;for(const b of normal){const on=Number(b.dataset.period)===n;b.classList.toggle('active',on);b.setAttribute('aria-pressed',String(on));}const label=n>4?translate('自定义')+' · '+translate('第{n}节').replace('{n}',n):'自定义';if(custom.textContent!==translate(label))custom.textContent=translate(label);custom.setAttribute('aria-pressed',String(n>4));custom.classList.toggle('active',n>4);};
      periodDialog.querySelector('form').onsubmit=e=>{e.preventDefault();const n=Number(input.value);if(!Number.isSafeInteger(n)||n<1){error.textContent=translate('请输入有效的正整数节次。');return;}const meta=JSON.parse(localStorage.getItem(gameID+'_meta')||'{}');meta.matchQuarters=Math.max(Number(meta.matchQuarters)||4,n);localStorage.setItem(gameID+'_meta',JSON.stringify(meta));selectQuarter(n);saveDataToLocalStorage();refreshPeriod();periodDialog.close();video.focus({preventScroll:true});};
      list.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();e.stopPropagation();const all=[...list.children],i=all.indexOf(document.activeElement),next=e.key==='Home'?0:e.key==='End'?4:Math.max(0,Math.min(4,i+(e.key==='ArrowRight'?1:-1)));all[next].focus();});
      document.addEventListener('jett:period',refreshPeriod);document.addEventListener('jett:settings',refreshPeriod);window.addEventListener('load',refreshPeriod,{once:true});refreshPeriod();
      if(!quarters.children.length)quarters.remove();
    }
    const eventFold = details('jettEventList', '事件列表', table);
    const eventSummary = eventFold.querySelector('summary');
    const eventEditor = element('dialog', '', 'jettEventEditor'); eventEditor.className = 'jett-record-dialog';
    eventEditor.innerHTML = `<form><h2>编辑事件</h2><div class="jett-record-grid">
      <label>球队<select name="team"></select></label><label>球员<select name="player"></select></label>
      <label>节次<input name="period" type="number" min="1" step="1" required></label>
      <label>分钟<input name="minutes" type="number" min="0" step="1" required></label>
      <label>秒<input name="seconds" type="number" min="0" max="59" step="1" required></label>
      <label>事件<select name="event"></select></label><label>事件详情<select name="info"></select><input name="anchor" type="number" min="0" step="any" hidden></label>
      <label>关联球员<select name="object"></select></label>
      <div class="wide jett-shot-editor"><strong>投篮位置</strong><p>点击球场修改投篮位置，标记会跟随点击位置移动。</p><div id="jettEditCourt" tabindex="0" role="button" aria-label="点击球场选择投篮位置"></div><button type="button" id="jettClearShotPoint">清除投篮位置</button><input name="x" type="hidden"><input name="y" type="hidden"></div>
      <label class="wide">说明<input name="description" type="text"></label></div>
      <p>修改后会同步更新比分、投篮点和导出数据。</p><p class="jett-editor-error" role="status"></p>
      <div class="jett-record-actions"><button type="button" class="cancel">取消</button><button type="submit">保存修改</button></div></form>`;
    document.body.append(eventEditor);
    eventEditor.addEventListener("keydown", event => event.stopPropagation());
    const form = eventEditor.querySelector('form'), fields = form.elements;
    const court = document.getElementById('jettEditCourt');
    const svg = document.querySelector('.shot-chart-overlay svg').cloneNode(true);
    svg.querySelectorAll('[id]').forEach(node => node.removeAttribute('id'));
    svg.querySelectorAll('g:not(.shot-court-brand)').forEach(node => node.remove());
    const marker = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    marker.setAttribute('r', '2.6'); marker.classList.add('jett-edit-shot-marker');
    svg.append(marker); court.append(svg);
    function displayPoint() {
      marker.hidden = fields.x.value === '' || fields.y.value === '';
      marker.style.display = marker.hidden ? 'none' : '';
      if (!marker.hidden) { marker.setAttribute('cx', fields.x.value); marker.setAttribute('cy', fields.y.value); }
    }
    function setPoint(x, y) {
      fields.x.value = Math.max(0, Math.min(100, x)).toFixed(1);
      fields.y.value = Math.max(0, Math.min(100, y)).toFixed(1); displayPoint();
    }
    court.onclick = event => {
      const rect = svg.getBoundingClientRect();
      setPoint((event.clientX - rect.left) / rect.width * 100, (event.clientY - rect.top) / rect.height * 100);
    };
    court.addEventListener('keydown', event => {
      const moves = { ArrowLeft: [-1,0], ArrowRight: [1,0], ArrowUp: [0,-1], ArrowDown: [0,1] };
      if (!moves[event.key]) return; event.preventDefault();
      const [dx,dy] = moves[event.key]; setPoint(fields.x.value === '' ? 50 : Number(fields.x.value)+dx, fields.y.value === '' ? 50 : Number(fields.y.value)+dy);
    });
    document.getElementById('jettClearShotPoint').onclick = () => { fields.x.value = fields.y.value = ''; displayPoint(); };
    let editing = null;
    const selectOptions = (select, values, selected, preserve = false) => {
      select.replaceChildren(); for (const value of [...new Set(values)]) { const option = element('option', value || '无'); option.value = value; if (preserve && value && !/^Team [ABCDEF]$/.test(value)) option.setAttribute('data-preserve', ''); select.append(option); }
      select.value = selected;
    };
    function playersFor(team) { const key = Object.keys(M.names()).find(key => M.names()[key] === team); return (M.roster()[key] || []).map(player => player.name); }
    function playerChoices() {
      const original = editing.original;
      const names = playersFor(fields.team.value);
      if (fields.team.value === original[0] && original[1] && !names.includes(original[1])) names.push(original[1]);
      selectOptions(fields.player, ['', ...names], fields.player.value || original[1], true);
      selectOptions(fields.object, ['', ...Object.values(M.roster()).flat().map(player => player.name), original[5]], fields.object.value || original[5], true);
    }
    function infoChoices() {
      const type = fields.event.value, timer = ['计时开始', '计时结束'].includes(type);
      fields.info.hidden = timer; fields.anchor.hidden = !timer; fields.anchor.required = timer;
      const options = M.options()[type] || [];
      selectOptions(fields.info, [...options, ...(type === editing.original[3] ? [editing.original[4]] : []), ...(!options.length ? [''] : [])], type === editing.original[3] ? editing.original[4] : options[0] || '');
      fields.object.disabled = !M.targets().includes(type);
      if (fields.object.disabled) fields.object.value = '';
    }
    fields.team.addEventListener('change', playerChoices); fields.event.addEventListener('change', infoChoices);
    eventEditor.querySelector('.cancel').onclick = () => eventEditor.close();
    function edit(index) {
      const row = M.events()[index]; if (!row) return;
      editing = { index, original: row };
      const match = String(row[2]).match(/^(\d+)\s*-\s*(\d+)\s*:\s*(\d+)$/); if (!match) { message('事件时间格式无效。', true); return; }
      selectOptions(fields.team, [...Object.values(M.names()), row[0]], row[0], true);
      fields.player.value = ''; fields.object.value = ''; playerChoices();
      selectOptions(fields.event, [...Object.keys(M.options()), [row[3]]], row[3]);
      fields.period.value = match[1]; fields.minutes.value = match[2]; fields.seconds.value = match[3]; fields.anchor.value = Number(row[4]) || 0;
      infoChoices(); fields.object.value = row[5];
      const point = String(row[6] || '').match(/投篮点[:：]\s*([0-9.]+)\s*,\s*([0-9.]+)/);
      fields.x.value = point ? point[1] : ''; fields.y.value = point ? point[2] : '';
      displayPoint();
      fields.description.value = String(row[6] || '').replace(/投篮点[:：]\s*([0-9.]+)\s*,\s*([0-9.]+)/, '').trim().replace(/^[,，;；\s]+/, '');
      eventEditor.querySelector('.jett-editor-error').textContent = ''; eventEditor.showModal();
    }
    form.onsubmit = async event => {
      event.preventDefault(); const submit = form.querySelector('[type=submit]'); submit.disabled = true;
      try {
        if (M.events()[editing.index] !== editing.original) throw new Error('事件已变更，请重新打开编辑。');
        const timer = ['计时开始', '计时结束'].includes(fields.event.value);
        if (!timer && (!fields.team.value || (!fields.player.value && fields.event.value !== '换人'))) throw new Error('请先选择队伍、球员和事件。');
        if ((fields.x.value === '') !== (fields.y.value === '')) throw new Error('请同时填写投篮位置 X 和 Y。');
        let description = fields.description.value;
        if (fields.x.value !== '') description = '投篮点:' + Number(fields.x.value) + ',' + Number(fields.y.value) + (description ? ' ' + description : '');
        const stamp = Number(fields.period.value) + ' - ' + Number(fields.minutes.value) + ' : ' + Number(fields.seconds.value);
        M.update(editing.index, [fields.team.value, fields.player.value, stamp, fields.event.value,
          timer ? String(Number(fields.anchor.value)) : fields.info.value, M.targets().includes(fields.event.value) ? fields.object.value : '', description]);
        await window.JETTDesktopBridge.sync(false); eventEditor.close(); message('事件修改已保存。');
      } catch (error) { eventEditor.querySelector('.jett-editor-error').textContent = translate(error.message); }
      finally { submit.disabled = false; }
    };
    function enhanceRows() {
      const count = M.events().length;
      const title = '事件列表 · ' + count;
      const countLabel=document.getElementById('jettEventCount')||eventSummary;
      if (countLabel.textContent !== title) countLabel.textContent = title;
      for (const row of [...table.rows].slice(1)) {
        const time = row.cells[2]; if (!time) continue;
        if (!time.querySelector('.jett-event-time')) {
          const text = time.textContent;
          const jump = button(text, guard(async () => { const target = M.target(Number(row.dataset.eventIndex)); await M.seek(target); message('已定位到视频画面。'); }));
          jump.className = 'jett-event-time'; jump.title = '点击时间定位视频'; time.replaceChildren(jump);
        }
        if (!row.querySelector('.jett-event-edit')) {
          const action = row.cells[7] || row.insertCell();
          const editButton = button('编辑', () => edit(Number(row.dataset.eventIndex))); editButton.className = 'jett-event-edit'; action.prepend(editButton);
        }
      }
    }
    if (table.rows[0].cells.length === 7) table.rows[0].append(element('th', '操作'));
    let rowRefreshQueued=false;
    new MutationObserver(changes=>{
      const relevant=changes.some(c=>['TABLE','TBODY','TR'].includes(c.target.tagName)||(c.target.tagName==='TD'&&c.target.cellIndex===2));
      if(relevant&&!rowRefreshQueued){rowRefreshQueued=true;requestAnimationFrame(()=>{rowRefreshQueued=false;enhanceRows();});}
    }).observe(table,{childList:true,subtree:true});enhanceRows();
    if (new URLSearchParams(location.search).get('screen') === 'friendly') {
      for (const team of ['A', 'B']) {
        const rosterTable = document.getElementById('team' + team + 'Table');
        const rotate = button('一键轮换', guard(async () => { M.rotate(team); await window.JETTDesktopBridge.sync(false); message('轮换已保存。'); }), 'jettRotate' + team);
        rotate.className = 'jett-rotate'; rosterTable.before(rotate);
      }
    }

    // Review annotations use an independent sidecar; they never become events.
    let notes = [], noteProject = '', notesReady = false, saving = false;
    const reviewPanel = element('div', '', 'jettReviewPanel'); reviewPanel.className = 'jett-review-compact';document.getElementById('jettPlayerTools').append(reviewPanel);
    const point = button('标记漏镜头', guard(async () => {
      if (!video.currentSrc || video.readyState < 1) throw new Error('请先选择视频。');
      const clock=M.clock();await saveNotes([...notes,{id:crypto.randomUUID(),period:clock.period,video:clock.video,start:clock.start,end:clock.start,note:''}]);video.focus();
    }), 'jettReviewPoint');point.disabled=true;point.title='点击即可保存当前视频时间';reviewPanel.append(point);
    const reviewFold = element('details', '', 'jettReviewList'); reviewFold.append(element('summary', '漏镜头标注'), element('div', '', 'jettReviewRows')); reviewPanel.append(reviewFold);
    const noteEditor = element('dialog', '', 'jettReviewEditor'); noteEditor.className = 'jett-record-dialog';
    noteEditor.innerHTML = `<form><h2>漏镜头标注</h2><div class="jett-record-grid"><label>开始时间（秒）<input name="start" type="number" min="0" step="any" required></label><label>结束时间（秒）<input name="end" type="number" min="0" step="any" required></label><label class="wide">备注<textarea name="note" rows="3"></textarea></label></div><p class="jett-editor-error" role="status"></p><div class="jett-record-actions"><button type="button" class="cancel">取消</button><button type="submit">保存标注</button></div></form>`;
    document.body.append(noteEditor); noteEditor.addEventListener("keydown", event => event.stopPropagation()); const noteForm = noteEditor.querySelector('form'); let editingNote = null;
    noteEditor.querySelector('.cancel').onclick = () => noteEditor.close();
    function openNote(note) { editingNote = { ...note }; noteForm.elements.start.value = note.start.toFixed(2); noteForm.elements.end.value = note.end.toFixed(2); noteForm.elements.note.value = note.note; noteEditor.querySelector('.jett-editor-error').textContent = ''; noteEditor.showModal(); }
    function format(seconds) { return Math.floor(seconds / 60) + ':' + Math.floor(seconds % 60).toString().padStart(2, '0'); }
    function renderNotes() {
      reviewFold.querySelector('summary').textContent = '漏镜头标注 · ' + notes.length;
      const rows = document.getElementById('jettReviewRows'); rows.replaceChildren();
      for (const note of notes) {
        const row = element('div'); row.className = 'jett-review-row';
        const jump = button(('第' + note.period + '节') + ' · ' + format(note.start) + (note.end===note.start?'':'–' + format(note.end)), guard(async () => { await M.seek({ period: note.period, start: note.start, video: note.video }); message('已定位到视频画面。'); }));
        const text = element('span', note.note || note.video); text.setAttribute('data-jett-preserve', '');
        const editButton = button('编辑', () => openNote(note)), remove = button('删除', guard(() => saveNotes(notes.filter(item => item.id !== note.id))));
        editButton.disabled = remove.disabled = saving; row.append(jump, text, editButton, remove); rows.append(row);
      }
    }
    async function saveNotes(updated) {
      saving = true; point.disabled = true; renderNotes();
      try {
        const saved = await M.request('/api/project/review-notes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ project: noteProject, notes: updated }) });
        notes = saved.notes; renderNotes(); message('标注已保存。');
      } finally { saving = false; point.disabled = !notesReady; renderNotes(); }
    }
    noteForm.onsubmit = async event => {
      event.preventDefault(); const submit = noteForm.querySelector('[type=submit]'); submit.disabled = true;
      try {
        const note = { ...editingNote, start: Number(noteForm.elements.start.value), end: Number(noteForm.elements.end.value), note: noteForm.elements.note.value };
        if (note.end < note.start) throw new Error('结束时间不能早于开始时间。');
        const updated = notes.filter(item => item.id !== note.id); updated.push(note); await saveNotes(updated); noteEditor.close();
      } catch (error) { noteEditor.querySelector('.jett-editor-error').textContent = translate(error.message); }
      finally { submit.disabled = false; }
    };
    M.request('/api/project/review-notes').then(data => { notes = data.notes; noteProject = data.project; notesReady = true; point.disabled = false; renderNotes(); }).catch(error => message(error.message, true));
    window.JETTRecording = { edit, refreshPeriod, get notes() { return notes; } };
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ready); else ready();
})();
