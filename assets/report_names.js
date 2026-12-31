(() => {
 'use strict';
 // Preserve the full team name within its existing report region.
 window.JETTNamesReady=(async()=>{
  if(document.fonts?.ready)await document.fonts.ready;
  // Localization can turn an English title and its subtitle into the same label.
  // Keep its space so hiding the duplicate does not move any chart or data.
  const normalized=value=>value.normalize('NFKC').replace(/\s+/g,'').toLowerCase();
  for(const heading of document.querySelectorAll('.module-title')){
   const subtitle=heading.querySelector(':scope > small');
   const title=Array.from(heading.childNodes).filter(node=>node.nodeType===Node.TEXT_NODE).map(node=>node.textContent).join('');
   if(subtitle&&title.trim()&&normalized(title)===normalized(subtitle.textContent)){
    subtitle.style.visibility='hidden';
    subtitle.setAttribute('aria-hidden','true');
   }
  }
  // Table headers also pair English and translated labels across a line break.
  for(const cell of document.querySelectorAll('th')){
   const labels=Array.from(cell.childNodes).filter(node=>node.nodeType===Node.TEXT_NODE&&node.textContent.trim());
   if(labels.length===2&&/\p{L}/u.test(labels[0].textContent)&&normalized(labels[0].textContent)===normalized(labels[1].textContent)){
    const duplicate=document.createElement('span');
    duplicate.style.visibility='hidden';
    duplicate.setAttribute('aria-hidden','true');
    labels[1].replaceWith(duplicate);
    duplicate.append(labels[1]);
   }
  }
  for(const element of document.querySelectorAll('.team-name,.run-team-name,.box-title>b')){
   if(!element.clientWidth)continue;
   element.style.textOverflow='clip';
   const base=parseFloat(getComputedStyle(element).fontSize)||24;
   let size=base;
   while(element.scrollWidth>element.clientWidth+1&&size>16){size=Math.max(16,size-1);element.style.fontSize=size+'px';}
   if(element.scrollWidth>element.clientWidth+1){element.style.whiteSpace='normal';element.style.overflowWrap='anywhere';element.style.overflow='visible';}
  }
 })();
})();
