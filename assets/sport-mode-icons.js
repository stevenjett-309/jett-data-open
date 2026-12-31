/* Sport equipment identifies the sport; people/arrows identify the recording mode. */
(() => {
 'use strict';
 const equipment={
  basketball:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3v18M6 5c10 3 10 11 0 14M18 5C8 8 8 16 18 19"/>',
  football:'<circle cx="12" cy="12" r="9"/><path d="m12 7 5 4-2 5H9l-2-5ZM6 5l2 3M18 5l-2 3M4 15l5 1M20 15l-5 1M12 16v5"/>',
  volleyball:'<circle cx="12" cy="12" r="9"/><path d="M12 12C6 9 5 6 7 4M12 12c2-6 6-8 9-5M12 12c5 3 7 7 4 9M12 12c-4 4-7 4-9 1M11 3c-2 4-2 7 1 9"/>',
  badminton:'<path d="M5 3h14l-5 14h-4ZM10 17h4v2a2 2 0 0 1-4 0ZM5 3l7 14 7-14M12 3v14M7 8h10"/>',
  tabletennis:'<ellipse cx="14" cy="9" rx="6" ry="7" transform="rotate(35 14 9)"/><path d="m10 14-7 7-2-2 7-7"/><circle cx="4" cy="5" r="2.5"/>',
  tennis:'<circle cx="12" cy="12" r="9"/><path d="M5 6c10 3 10 9 0 12M19 6c-10 3-10 9 0 12"/>'
 };
 const modes={
  personal:'<circle cx="6" cy="5" r="2.4"/><path d="M1.5 18v-3a4.5 4.5 0 0 1 9 0"/>',
  singles:'<circle cx="3.5" cy="5" r="1.8"/><circle cx="20.5" cy="5" r="1.8"/><path d="M1 15v-3a2.5 2.5 0 0 1 5 0v3M18 15v-3a2.5 2.5 0 0 1 5 0v3"/>',
  doubles:'<circle cx="3" cy="4" r="1.5"/><circle cx="8" cy="4" r="1.5"/><circle cx="16" cy="4" r="1.5"/><circle cx="21" cy="4" r="1.5"/><path d="M1 12V9a2 2 0 0 1 4 0M6 12V9a2 2 0 0 1 4 0M14 12V9a2 2 0 0 1 4 0M19 12V9a2 2 0 0 1 4 0"/>',
  match:'<circle cx="3.5" cy="4" r="1.8"/><circle cx="8" cy="7" r="1.5"/><circle cx="16" cy="7" r="1.5"/><circle cx="20.5" cy="4" r="1.8"/><path d="M1 14v-4a2.5 2.5 0 0 1 5 0M18 10a2.5 2.5 0 0 1 5 0v4"/>',
  rotation:'<path d="M4 8a8.5 8.5 0 0 1 14-3M18 2v4h-4M20 16a8.5 8.5 0 0 1-14 3M6 22v-4h4"/>'
 };
 function markup(sport,mode){
  mode=({friendly:'match',pickup:'rotation'})[mode]||mode;
  if(!equipment[sport]||!modes[mode])return '';
  const transform=mode==='rotation'?'translate(6 6) scale(.5)':mode==='personal'?'translate(12 11) scale(.46)':'translate(6 11) scale(.5)';
  return `<svg class="jett-sport-mode-icon" data-icon-sport="${sport}" data-icon-mode="${mode}" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${modes[mode]}<g transform="${transform}" stroke-width="2.6">${equipment[sport]}</g></svg>`;
 }
 window.JETTSportModeIcons=Object.freeze({markup});
})();
