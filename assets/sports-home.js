(() => {
 'use strict';
 // The home sidebar and the separate sports page share the same motion module.
 const motionStyle=document.createElement('link');motionStyle.rel='stylesheet';motionStyle.href='/assets/sport-mode-motion.css';document.head.append(motionStyle);
 const motionScript=document.createElement('script');motionScript.src='/assets/sport-mode-motion.js';motionScript.defer=true;document.head.append(motionScript);
 const sports=[['basketball','篮球','basketball','个人记录 · 双队对抗 · 多队轮转'],['football','足球','soccer','半场计时 · 进球与射门'],['volleyball','排球','volleyball','逐局计分 · 进攻与防守'],['badminton','羽毛球','badminton','单打 / 双打 · 逐分记录'],['tabletennis','乒乓球','tabletennis','单打 / 双打 · 11 分制'],['tennis','网球','tennis','分 / 局 / 盘 · 抢七']];
 const dialog=document.createElement('dialog');dialog.className='jsport-chooser';dialog.setAttribute('aria-label','选择运动');
 let done;
 function ready(){document.body.append(dialog);dialog.innerHTML='<header><h2>选择运动</h2><button type="button" aria-label="关闭">×</button></header><div class="jsport-grid"></div>';dialog.querySelector('header button').onclick=()=>dialog.close();
 for(const [id,name,icon,description] of sports){const b=document.createElement('button');b.type='button';b.dataset.sport=id;b.title=description;b.innerHTML=`<svg aria-hidden="true"><use href="/assets/brand/sport-icons.svg#${icon}"></use></svg><strong>${name}</strong>`;b.onclick=()=>{dialog.close();done(id);};dialog.querySelector('.jsport-grid').append(b);}}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready,{once:true});else ready();
 window.JETTSports={choose(callback){done=callback;if(!dialog.open)dialog.showModal();},names:Object.fromEntries(sports.map(([id,name])=>[id,name]))};
})();
