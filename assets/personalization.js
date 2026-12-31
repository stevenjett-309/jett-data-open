window.JETT_VISUAL_CATALOG = {
  "styles": [
    {
      "id": "classic",
      "label": "经典战报",
      "description": "保留现有 JETT 排版",
      "palette": {
        "page": "#f7f7f5",
        "paper": "#ffffff",
        "ink": "#111111",
        "muted": "#777777",
        "line": "#dddddd",
        "accent": "#ff5a1f",
        "secondary": "#3466d8",
        "soft": "#fff0e9"
      }
    },
    {
      "id": "arena",
      "label": "黑白竞技",
      "description": "硬朗线条 · 斜切标题 · 黑白对比",
      "palette": {
        "page": "#f0f0ed",
        "paper": "#ffffff",
        "ink": "#111111",
        "muted": "#56565a",
        "line": "#252525",
        "accent": "#111111",
        "secondary": "#0875e8",
        "soft": "#eeeeec"
      }
    },
    {
      "id": "candy",
      "label": "紫色糖果",
      "description": "粉紫格纹 · 圆润卡片 · 星星装饰",
      "palette": {
        "page": "#e9def7",
        "paper": "#fffaff",
        "ink": "#452863",
        "muted": "#78618e",
        "line": "#b5a0d0",
        "accent": "#7850aa",
        "secondary": "#bf418c",
        "soft": "#f0e4fb"
      }
    },
    {
      "id": "neon",
      "label": "深色霓虹",
      "description": "深蓝网格 · 青色光线 · 高对比数据",
      "palette": {
        "page": "#080f1e",
        "paper": "#111e32",
        "ink": "#eefaff",
        "muted": "#afc3d4",
        "line": "#365369",
        "accent": "#4ee8d1",
        "secondary": "#ff81c5",
        "soft": "#20334c"
      }
    },
    {
      "id": "clean",
      "label": "清爽蓝白",
      "description": "留白 · 细线 · 蓝色指标",
      "palette": {
        "page": "#edf4fc",
        "paper": "#ffffff",
        "ink": "#162f4b",
        "muted": "#5a7290",
        "line": "#bed3e9",
        "accent": "#2465b5",
        "secondary": "#7663b8",
        "soft": "#e7f0fc"
      }
    }
  ],
  "kinds": {
    "match_report": "全场数据表",
    "team_report": "球队数据图",
    "player_card": "球员数据卡",
    "highlight_cover": "集锦封面"
  }
}
;
(() => {
 'use strict';
 const C=window.JETT_VISUAL_CATALOG,styles=C.styles,kinds=C.kinds;
 const appearanceDefaults={preset:'default',accent:'#0f766e',background:'#f5f7fa',surface:'#ffffff'};
 const chartDefaults={style:'classic',city:'',overrides:Object.fromEntries(Object.keys(kinds).map(k=>[k,'inherit']))};
 const presets={default:appearanceDefaults,blue:{accent:'#2465b5',background:'#eef4fc',surface:'#ffffff'},purple:{accent:'#7850aa',background:'#f5effb',surface:'#fffaff'},mono:{accent:'#222222',background:'#f1f1ef',surface:'#ffffff'}};
 let cityCatalog=[];
 const t=s=>window.JETTI18n?.translate(s)||s;
 const mix=(hex,dark)=>'#'+hex.slice(1).match(/../g).map(v=>Math.round(parseInt(v,16)*(1-dark)+13*dark).toString(16).padStart(2,'0')).join('');
 const foreground=hex=>{const [r,g,b]=hex.slice(1).match(/../g).map(v=>parseInt(v,16)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);return .2126*r+.7152*g+.0722*b>.179?'#172b3a':'#f4f7ff';};
 function palette(a){return a.preset==='custom'?a:{...appearanceDefaults,...presets[a.preset||'default']};}
 function normalized(p){return {appearance:{...appearanceDefaults,...p.appearance},charts:{...chartDefaults,...p.charts,overrides:{...chartDefaults.overrides,...p.charts?.overrides}}};}
 function apply(p){const n=normalized(p),a=palette(n.appearance),root=document.documentElement,dark=root.dataset.jettTheme==='dark';root.dataset.jettPalette=n.appearance.preset;root.dataset.jettChartStyle=n.charts.style;
  const bg=dark?mix(a.background,.92):a.background,surface=dark?mix(a.surface,.87):a.surface;
  root.dataset.uiContrast=foreground(surface)==='#f4f7ff'?'light':'dark';
  for(const [k,v]of Object.entries({accent:a.accent,background:bg,surface,text:foreground(bg),'surface-text':foreground(surface),'accent-text':foreground(a.accent),soft:dark?mix(a.accent,.76):a.accent+'14',line:dark?'#536174':'#cbd5e1'}))root.style.setProperty('--jett-color-'+k,v);
  const s=styles.find(s=>s.id===n.charts.style)||styles[0];for(const [k,v]of Object.entries(s.palette))root.style.setProperty('--jett-chart-'+k,v);
 }
 function pageSample(id,label){
  const p=presets[id];
  return `<button type="button" data-palette="${id}" style="--swatch:${p.accent}">
    <svg viewBox="0 0 120 66" aria-hidden="true" fill="${p.accent}">
      <rect width="120" height="66" fill="${p.background}"/>
      <path fill="${p.surface}" d="M0 0h27v66H0z"/>
      <path d="M5 8h16l-4 4H9zm5 6h6l-4 4H6z"/>
      <rect x="4" y="22" width="19" height="7" rx="2" opacity=".16"/>
      <path stroke="${p.accent}" stroke-width="2" d="M7 25.5h10"/>
      <path stroke="#94a3b8" stroke-width="2" d="M7 35h13m-13 9h10m-10 9h14"/>
      <rect x="33" y="8" width="24" height="4" rx="1" fill="#293445"/>
      <rect x="90" y="6" width="23" height="8" rx="2"/>
      <rect x="33" y="19" width="80" height="25" rx="3" fill="#1b2331"/>
      <path stroke="white" stroke-width="2" d="M39 26h22"/>
      <rect x="39" y="32" width="17" height="7" rx="2"/>
      <text x="78" y="35" fill="white" data-jett-preserve>52 : 53</text>
      <rect x="33" y="49" width="80" height="20" rx="3" fill="${p.surface}"/>
      <path stroke="#a1aec0" stroke-width="2" d="M39 54h17m-17 7h13M69 54h12M69 61h12"/>
      <path stroke="${p.accent}" stroke-width="2" d="M95 54h12M95 61h12"/>
    </svg><span><i></i>${label}</span>
  </button>`;
 }
 function chartSample(s){
  const p=s.palette;
  return `<button type="button" data-chart-style="${s.id}" title="${s.description}" aria-pressed="false">
    <div aria-hidden="true" data-jett-preserve class="style-mini style-mini-${s.id}" style="--mini-page:${p.page};--mini-ink:${p.ink};--mini-accent:${p.accent};--mini-second:${p.secondary}">
      <div>52 <b>:</b> 53</div>
      <div class="mini-chart"><i></i><i></i><i></i><i></i><i></i></div>
    </div><span>${s.label}</span>
  </button>`;
 }
 function mount(dialog,draft,applyDraft){
  dialog.querySelector('#settingsAppearance').insertAdjacentHTML('beforeend',`
    <div class="jett-personalization">
      <div class="settings-heading">
        <h3 title="即时预览，保存后沿用。深色模式会自动调整背景与文字。">个性化页面颜色</h3>
        <button type="button" class="settings-reset" id="jettResetColors">恢复默认页面颜色</button>
      </div>
      <div class="jett-palette-presets">
        ${[['default','默认青绿'],['blue','清爽蓝'],['purple','柔和紫'],['mono','黑白灰']].map(([id,label])=>pageSample(id,label)).join('')}
      </div>
      <div class="jett-color-inputs">
        ${[['accent','主题颜色'],['background','页面背景'],['surface','卡片背景']].map(([id,label])=>`
          <label for="jettColor_${id}">${label}
            <span><input type="color" id="jettColor_${id}"><output data-jett-preserve for="jettColor_${id}"></output></span>
          </label>`).join('')}
      </div>
    </div>`);
  dialog.querySelector('#settingsCharts').innerHTML=`
    <div class="settings-heading">
      <h3 title="选择默认风格，也可为不同数据图片单独指定。统计数值和 CSV 保持一致。">个性化数据图表</h3>
      <button type="button" class="settings-reset" id="jettResetCharts">恢复经典图表风格</button>
    </div>
    <div class="jett-style-gallery">${styles.map(chartSample).join('')}</div>
    <div class="jett-city-settings">
      <div>
        <label for="jettChartCity" title="用于比赛、球队和球员报告的顶部中间。默认留空，保存后重新生成图表即可显示。线稿保存在本机，可离线使用。">图表城市</label>
        <select id="jettChartCity" disabled><option value="">不显示</option></select>
      </div>
      <div class="jett-city-preview">
        <img class="jett-city-preview-brand" src="/assets/brand/jett-symbol.svg" alt="JETT">
        <img id="jettCityPreview" alt="" hidden>
        <span id="jettCityEmpty">不显示城市建筑</span>
      </div>
      <p class="settings-help" id="jettCityDetail">正在读取本机城市线稿…</p>
    </div>
    <div class="settings-grid jett-style-overrides" title="预览采用默认风格；生成图片与集锦封面采用各自指定的风格。">
      ${Object.entries(kinds).map(([key,label])=>`
        <div>
          <label for="jettStyle_${key}">${label}</label>
          <select id="jettStyle_${key}">
            <option value="inherit">跟随默认风格</option>
            ${styles.map(s=>`<option value="${s.id}">${s.label}</option>`).join('')}
          </select>
        </div>`).join('')}
    </div>`;
  const update=()=>{controls(draft());applyDraft();window.JETTI18n?.applyLanguage(window.JETTSettings?.language||'zh');};
  const citySelect=dialog.querySelector('#jettChartCity');citySelect.onchange=()=>{draft().charts.city=citySelect.value;update();};
  fetch('/assets/cities/catalog.json').then(r=>{if(!r.ok)throw Error('城市列表读取失败');return r.json();}).then(c=>{cityCatalog=c.cities;for(const city of cityCatalog){const option=new Option(city.name,city.id);option.setAttribute('data-jett-preserve','');citySelect.append(option);}citySelect.disabled=false;const current=draft()||window.JETTSettings?.preferences;if(current)cityControls(normalized(current));}).catch(()=>{dialog.querySelector('#jettCityDetail').textContent='城市列表读取失败，请重新打开软件后重试。';});
  for(const b of dialog.querySelectorAll('[data-palette]'))b.onclick=()=>{const d=draft();d.appearance={...appearanceDefaults,...presets[b.dataset.palette],preset:b.dataset.palette};update();};
  for(const k of ['accent','background','surface'])dialog.querySelector('#jettColor_'+k).oninput=e=>{const d=draft();d.appearance={...palette(d.appearance),preset:'custom',[k]:e.target.value};update();};
  for(const b of dialog.querySelectorAll('[data-chart-style]'))b.onclick=()=>{draft().charts.style=b.dataset.chartStyle;update();};
  for(const k of Object.keys(kinds))dialog.querySelector('#jettStyle_'+k).onchange=e=>{draft().charts.overrides[k]=e.target.value;update();};
  dialog.querySelector('#jettResetColors').onclick=()=>{draft().appearance={...appearanceDefaults};update();};dialog.querySelector('#jettResetCharts').onclick=()=>{draft().charts={...structuredClone(chartDefaults),city:draft().charts.city||''};update();};
 }
 function cityControls(n){const select=document.getElementById('jettChartCity');if(!select)return;const city=cityCatalog.find(c=>c.id===n.charts.city);select.value=city?.id||'';const image=document.getElementById('jettCityPreview'),empty=document.getElementById('jettCityEmpty');image.hidden=!city;empty.hidden=Boolean(city);if(city){image.src='/assets/cities/'+city.asset;image.alt=city.name+'城市建筑';}else image.removeAttribute('src');document.getElementById('jettCityDetail').textContent=city?city.name+' · '+city.landmarks.join(' / '):'';}
 function controls(p){const n=normalized(p);p.appearance=n.appearance;p.charts=n.charts;cityControls(n);const a=palette(n.appearance);
  for(const el of document.querySelectorAll('[data-palette]'))el.setAttribute('aria-pressed',String(el.dataset.palette===n.appearance.preset));
  for(const k of ['accent','background','surface']){
    const input=document.getElementById('jettColor_'+k);
    input.value=a[k];input.nextElementSibling.value=a[k].toUpperCase();
  }
  for(const el of document.querySelectorAll('[data-chart-style]'))el.setAttribute('aria-pressed',String(el.dataset.chartStyle===n.charts.style));
  for(const k of Object.keys(kinds)){document.getElementById('jettStyle_'+k).value=n.charts.overrides[k];const id=n.charts.overrides[k]==='inherit'?n.charts.style:n.charts.overrides[k];document.getElementById('jettStyle_'+k).title=(styles.find(s=>s.id===id)||styles[0]).label;}
 }
 const link=document.createElement('link');link.rel='stylesheet';link.href='/assets/personalization.css';document.head.append(link);
 window.JETTVisualStyles={normalized,apply,mount,controls,catalog:C,chartColors:()=>{const s=styles.find(s=>s.id===document.documentElement.dataset.jettChartStyle)||styles[0];return s.id==='classic'?['#0f766e','#3975c7','#7356b3','#2584c0','#c026d3','#64748b']:[s.palette.accent,s.palette.secondary,'#9e68ae','#338794','#b97327','#638987'];}};
})();
