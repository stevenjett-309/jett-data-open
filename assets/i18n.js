(() => {
  'use strict';
  const catalog = window.JETT_LOCALES || {};
  const languageConfig = window.JETT_LANGUAGE_CONFIG;
  const languages = Object.keys(languageConfig);
  let active = 'zh';
  let preservedNames = [];
  function setNames(names) { preservedNames=[...new Set([...preservedNames,...names.filter(n=>typeof n==='string'&&n.length>0)])].sort((a,b)=>b.length-a.length); }
  const sources = new WeakMap();
  const attributes = new WeakMap();
  const keys = Object.keys(catalog).filter(k => k.length >= 2).sort((a,b)=>b.length-a.length);
  const escape = s => s.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
  const pattern = new RegExp(keys.map(escape).join('|'),'g');
  const protectedSelectors = '.saved-game-title,.saved-game-id,#personalName,#matchName,#pickupName,[data-jett-preserve]';
  function translate(value, lang=active) {
    if (typeof value !== 'string' || !value) return value;
    if (catalog[value]) return catalog[value][lang] || value;
    if (catalog[value.trim()]) return value.replace(value.trim(),catalog[value.trim()][lang]||value.trim());
    // Translate only the gaps between names. Numeric player names must never
    // be able to rewrite placeholder indexes or leak tokens into score text.
    const localize=text=>{
      let result=text.replace(pattern,(phrase,offset,input)=>{if(/^[\x00-\x7f]+$/.test(phrase)&&/[A-Za-z0-9_]/.test(phrase)&&(/[A-Za-z0-9_]/.test(input[offset-1]||'')||/[A-Za-z0-9_]/.test(input[offset+phrase.length]||'')))return phrase;return catalog[phrase][lang]||phrase;});
      if(lang!=='zh')result=result.replace(/(\d+)\s*次/g,'$1 '+((catalog['次']||{})[lang]||'times'));
      return result;
    };
    if(!preservedNames.length)return localize(value);
    const names=new RegExp(preservedNames.map(escape).join('|'),'g');
    let offset=0,result='';
    for(const match of value.matchAll(names)){
      result+=localize(value.slice(offset,match.index))+match[0];
      offset=match.index+match[0].length;
    }
    return result+localize(value.slice(offset));
  }
  function protectedNode(node) {
    const p=node.parentElement;
    if (!p) return false;
    if (p.closest('script,style,textarea,option[data-preserve],'+protectedSelectors)) return true;
    const cell=p.closest('td');
    if (cell) {
      const table=cell.closest('table');
      // Player/team identity cells are user data; keep proper names unchanged.
      if (table && table.id==='eventTable' && cell.cellIndex <= 1) {
        return !/^Team [ABCDEF]$/.test((sources.get(node)?.source || node.nodeValue).trim());
      }
      if (table && /team[A-F]Table/.test(table.id)) {const shifted=Boolean(table.querySelector('.jett-position-heading'));if(shifted?cell.cellIndex>=1&&cell.cellIndex<=3:cell.cellIndex<=2)return true;}
    }
    const playerButton=p.closest('.left-button-container button,.right-button-container button,.left-bottom-button-container button,.right-bottom-button-container button');
    if(playerButton) return !/^队员[0-9]+$/.test(sources.get(node)?.source || node.nodeValue.trim());
    if(p.closest('#player,#objectPlayer')&&!p.hasAttribute('data-jett-i18n')) return !/^请选择/.test(sources.get(node)?.source || node.nodeValue.trim());
    const id=p.id||'';
    if(id==='desktopProjectBadge') return !['尚未选择比赛','已选择比赛'].includes(sources.get(node)?.source || node.nodeValue);
    if(/^(team[A-F]NameDisplay|pickupTeam[A-F]Name|team[A-F]Name)$/.test(id)) return !/^Team [ABCDEF]$/.test(sources.get(node)?.source || node.nodeValue);
    if (/^(main-name|player-name|team-name|match-name|name)/.test(id)) return true;
    if (p.closest('.leader-name,.player-name,.team-name,.match-name')) return true;
    return false;
  }
  function sourceFor(node) {
    const key=node.parentElement?.getAttribute?.("data-jett-i18n");if(key)return key;
    const previous=sources.get(node);
    if (previous && node.nodeValue===previous.display) return previous.source;
    return node.nodeValue;
  }
  function textNode(node) {
    if (!node.nodeValue.trim() || protectedNode(node)) return;
    const source=sourceFor(node);
    const display=translate(source);
    sources.set(node,{source,display});
    if (node.nodeValue!==display) node.nodeValue=display;
  }
  function translateAttributes(el) {
    if(el.closest?.(protectedSelectors))return;
    let saved=attributes.get(el)||{};
    for (const attr of ['placeholder','title','aria-label']) {
      if (!el.hasAttribute(attr)) continue;
      const value=el.getAttribute(attr);
      const old=saved[attr];
      const source=old && value===old.display ? old.source : value;
      const display=translate(source);
      saved[attr]={source,display};
      if (display!==value) el.setAttribute(attr,display);
    }
    // Browser native validation follows the selected UI language too.
    attributes.set(el,saved);
  }
  function localizeNode(node) {
    if (node.nodeType===Node.TEXT_NODE) { textNode(node); return; }
    if (node.nodeType!==Node.ELEMENT_NODE || /^(SCRIPT|STYLE|TEXTAREA)$/.test(node.tagName)) return;
    if (node.matches(protectedSelectors)) return;
    translateAttributes(node);
    Array.from(node.childNodes).forEach(localizeNode);
  }
  let observer;
  function applyLanguage(lang) {
    active=languages.includes(lang)?lang:'zh';
    document.documentElement.lang=languageConfig[active].locale;
    localizeNode(document.body);
    if (!observer && document.body) {
      observer=new MutationObserver(changes=>{
        for (const change of changes) {
          if (change.type==='characterData') textNode(change.target);
          else if(change.type==='attributes') translateAttributes(change.target);
          else change.addedNodes.forEach(localizeNode);
        }
      });
      observer.observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['placeholder','title','aria-label']});
    }
  }
  const fields=Object.fromEntries(Object.entries(languageConfig).map(([code,config])=>[code,config.event_fields]));
  const valueKeys=['2分球出手','3分球出手','罚球出手','罚球','助攻','抢断','失误','盖帽','篮板','犯规','换人','计时开始','计时结束','进球','不进','前场','后场','2分','3分','五大囧','普普通通','有点小帅','精彩绝伦','出界','违例','被犯规','投篮犯规','技术犯规','进攻犯规','违体犯规进攻','违体犯规防守','普通犯规未犯满','普通犯规犯满','球进加罚'];
  function normalizeValue(value) {
    const text=String(value??'');
    for(const key of valueKeys) {
      const labels=catalog[key]||{};
      if(Object.values(labels).includes(text)) return key;
    }
    for(const {shot_prefix:prefix} of Object.values(languageConfig))for(const colon of [':','：'])if(text.startsWith(prefix+colon))return '投篮点:'+text.slice(prefix.length+1);
    return text;
  }
  function eventValue(value, index, lang) {
    const canonical=normalizeValue(value);
    if(index===3 || index===4) return (catalog[canonical]||{})[lang]||canonical;
    if(index===6 && valueKeys.includes(canonical)) return (catalog[canonical]||{})[lang]||canonical;
    if(index===6) return canonical.replace(/^投篮点[:：]/,(languageConfig[lang]?.shot_prefix||languageConfig.zh.shot_prefix)+':');
    return String(value??'');
  }
  const csvCell=value=>/[",\r\n]/.test(value)?'"'+value.replace(/"/g,'""')+'"':value;
  function eventsCSV(rows,lang=active) {
    return [fields[lang].join(','),...rows.map(row=>[0,1,2,3,4,5,6].map(i=>csvCell(eventValue(row[i],i,lang))).join(','))].join('\n')+'\n';
  }
  function canonicalHeader(value) {
    const index=Object.values(fields).map(row=>row.indexOf(value.trim())).find(i=>i>=0);
    return index===undefined?value:fields.en[index];
  }
  window.JETTI18n={setNames,sourceText:node=>node.nodeType===Node.TEXT_NODE?sourceFor(node):Array.from(node.childNodes).map(child=>child.nodeType===Node.TEXT_NODE?sourceFor(child):child.textContent).join(''),translate,applyLanguage,eventsCSV,normalizeValue,canonicalHeader,fields,get language(){return active;}};
  for(const name of ['alert','confirm','prompt']) {
    window.__JETT_NATIVE_DIALOGS ||= {alert:window.alert.bind(window),confirm:window.confirm.bind(window),prompt:window.prompt.bind(window)};
    const native=window.__JETT_NATIVE_DIALOGS[name];
    window[name]=(message,...args)=>native(translate(String(message)),...args);
  }
})();
