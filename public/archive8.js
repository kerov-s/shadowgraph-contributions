/* Black Archive. The host owns authentication, encrypted persistence and graph edits. */
window.createArchive8=function(api){
  const {esc,modal,close,toast,download,profile,portal,board,account,tool,tr}=api;
  const $=s=>document.querySelector(s);
  const settings=()=>profile.prefs.archive8||{};
  function save(changes){
    return profile.save(p=>({archive8:{...p.archive8,...changes}})).catch(()=>toast('Не удалось сохранить настройки профиля.'));
  }
  const projects=()=>api.projects().filter(p=>!p._draft67&&!p.archived67);
  const recent=()=>projects().find(p=>p.id===api.last())||projects().sort((a,b)=>Date.parse(b.updated)-Date.parse(a.updated))[0];
  const button=(act,text)=>`<button type="button" class="btn" data-arc="${act}">${text}</button>`;
  const date=d=>new Date(d).toLocaleDateString('ru-RU');
  const verbs=[
    ['commands','Команды','Commands'],['library','Материалы','Materials'],['calendar','Планировщик','Planner'],['automation','Автоматизация','Automation'],['custom','Настроить','Customize']
  ];
  function home(stats,list){
    const p=recent(),s=settings();
    const controls=verbs.map(([id,ru,en])=>button(id,tr(ru,en)+(id==='calendar'&&due()?' · '+due():'')+(id==='commands'?' <kbd>Ctrl K</kbd>':''))).join('');
    const resume=`<section class="arc-hero">
      <div><small>BLACK ARCHIVE &nbsp; / &nbsp; ${p?tr('ПОСЛЕДНЯЯ ДОСКА','LATEST BOARD'):tr('ПЕРВЫЕ ШАГИ','GET STARTED')}</small>
      <h2>${p?esc(p.name):tr('Откройте первое дело','Open your first case')}</h2>
      <p>${p?tr('Карточек','Cards')+' '+p.nodes.length+' &nbsp; / &nbsp; '+tr('Связей','Links')+' '+p.edges.length+' &nbsp; / &nbsp; '+tr('Файлов','Files')+' '+p.files.length:tr('Посмотрите учебный пример или импортируйте свой проект.','Explore a sample or import your project.')}</p>
      ${p?button('resume',tr('Продолжить работу','Resume')+' &nbsp; →'):button('demo',tr('Учебная доска','Demo board')+' &nbsp; →')}</div></section>`;
    const blocks={resume,stats,list};
    return `<nav class="arc-strip">${controls}</nav>`+order().filter(k=>!s.hidden?.includes(k)).map(k=>blocks[k]).join('');
  }
  const widgets={resume:'Последняя доска',stats:'Статистика',list:'Недавние проекты'};
  const order=()=>[...new Set([...(settings().order||[]),...Object.keys(widgets)])].filter(k=>Object.hasOwn(widgets,k));
  function panel(title,content){
    modal(`<div class="arc-bar"><div><small>SHADOWGRAPH &nbsp; / &nbsp; 08</small><h2>${title}</h2></div>${button('close','Закрыть')}</div>${content}`);
    const root=$('#modalRoot .modal');root.classList.add('arc-panel');return root;
  }
  function custom(){
    const keys=order(),s=settings();
    const el=panel('Главная страница',keys.map((k,i)=>`<div class="arc-row"><label><input type="checkbox" value="${k}" ${s.hidden?.includes(k)?'':'checked'}> ${widgets[k]}</label><button type="button" class="btn" aria-label="Поднять ${widgets[k]}" data-up="${i}">↑</button></div>`).join('')+`<label class="arc-row"><input id="arc-reduce" type="checkbox" ${profile.prefs.reduceMotion?'checked':''}> Сократить движение</label><button class="btn primary" id="arc-save">Сохранить</button>`);
    el.querySelectorAll('[data-up]').forEach(b=>b.onclick=()=>{const row=b.parentNode;el.insertBefore(row,row.previousElementSibling?.classList.contains('arc-row')?row.previousElementSibling:$('#arc-reduce').parentNode)});
    $('#arc-save').onclick=async()=>{
      const inputs=[...el.querySelectorAll('[value][type=checkbox]')];
      const hidden=inputs.filter(i=>!i.checked).map(i=>i.value);
      if(hidden.includes('list')&&hidden.includes('resume'))return toast('Оставьте хотя бы один блок проектов');
      await profile.save(p=>({reduceMotion:$('#arc-reduce').checked,archive8:{...p.archive8,order:inputs.map(i=>i.value),hidden}}));
      close();portal.show('home','replace');
    };
  }
  function library(){
    const el=panel('Материалы проектов',button('compare','Сравнить тексты')+`<input autofocus type="search" class="input" placeholder="Файл, проект или фрагмент текста"><div class="arc-results"></div>`);
    const files=projects().flatMap(p=>p.files.map(f=>({p,f}))).sort((a,b)=>Date.parse(b.f.added)-Date.parse(a.f.added));
    const input=el.querySelector('input'),out=el.querySelector('.arc-results');
    function draw(){
      const q=input.value.toLowerCase().trim();
      const hits=files.filter(({p,f})=>!q||[p.name,f.name,f.text].some(t=>t?.toLowerCase().includes(q)));
      out.innerHTML=`<p>Найдено файлов · ${hits.length}${hits.length>100?' · первые 100':''}</p>`+hits.slice(0,100).map(({p,f})=>`<button class="arc-item"><strong>${esc(f.name)}</strong><small>${esc(p.name)} · ${f.added?date(f.added):'Без даты'}</small></button>`).join('');
      out.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{const {p,f}=hits[i];close();portal.openBoard(p.id);const n=p.nodes.find(n=>n.fileId===f.id||n.evidence?.some(e=>e.fileId===f.id));if(n&&board()===p)api.focus(n.id)});
    }
    input.oninput=draw;draw();
  }
  function calendar(){
    const day=new Date();day.setMinutes(day.getMinutes()-day.getTimezoneOffset());
    const today=day.toISOString().slice(0,10);
    const tasks=settings().tasks||[];
    const el=panel('Планировщик',`<form class="arc-plan"><input autofocus class="input" maxlength="160" placeholder="Что проверить?" required><input class="input" type="date" value="${today}" required><button class="btn primary">Добавить</button></form>
      <div class="arc-results">${tasks.map(t=>`<div class="arc-row"><label><input type="checkbox" ${t.done?'checked':''}> ${esc(t.text)}<small>${t.day<=today&&!t.done?'К выполнению · ':''}${esc(t.day)}</small></label><button class="btn" aria-label="Удалить задачу">×</button></div>`).join('')||'<p>Пока нет задач.</p>'}</div>`);
    async function update(list){await save({tasks:list.sort((a,b)=>a.day.localeCompare(b.day))});if(el.isConnected)calendar()}
    el.querySelector('form').onsubmit=e=>{e.preventDefault();const [text,d]=e.target.elements;if(text.value.trim())update([...tasks,{day:d.value,text:text.value.trim(),done:false}])};
    el.querySelectorAll('.arc-row').forEach((row,i)=>{
      row.querySelector('input').onchange=()=>update(tasks.map((t,j)=>i===j?{...t,done:!t.done}:t));
      row.querySelector('button').onclick=()=>update(tasks.filter((_,j)=>j!==i));
    });
  }
  const rules={ocr:'Распознавать текст на изображениях с предпросмотром',automatic:'При каждом импорте скачивать незашифрованную JSON-копию текущей доски с файлами',preview:'Подтверждать находки и для текстовых файлов',sort:'Сортировать очередь по имени',layout:'Расставлять карточки после импорта',check:'Проверять источники и совпадения',report:'Готовить черновик отчёта после импорта',backup:'Предлагать скачать копию проекта перед импортом'};
  const rule=key=>settings().rules?.[key]??['layout','check'].includes(key);
  function automation(){
    const el=panel('Автоматизация',`<p>Правила для следующих загрузок файлов в этом профиле. PDF и таблицы всегда проходят предпросмотр при анализе.</p>
      ${Object.entries(rules).map(([k,label])=>`<label class="arc-row"><input type="checkbox" value="${k}" ${rule(k)?'checked':''}> ${label}</label>`).join('')}
      <button class="btn primary" id="arc-apply">Сохранить правила</button>
      <h3>Последние запуски</h3>${(settings().runs||[]).map(r=>`<p>${new Date(r.at).toLocaleString('ru-RU')} · ${esc(r.name)}<br>Файлов добавлено — ${r.count} · замечаний — ${r.issues??'проверка отключена'}</p>`).join('')||'<p>Импортов ещё нет.</p>'}`);
    $('#arc-apply').onclick=async()=>{await save({rules:Object.fromEntries([...el.querySelectorAll('input')].map(i=>[i.value,i.checked]))});if(el.isConnected)close()};
  }
  function imported(p,count,before){
    if(p!==board()||!account()||!count)return;
    const review=rule('check')||rule('report')?reviewBoard779(p):null;
    const run={name:p.name,at:Date.now(),count,issues:review?.issues.length};
    save({runs:[run,...(settings().runs||[])].slice(0,15)});
    const end=$('#doneImport');
    if(!end)return;
    end.parentElement.before(Object.assign(document.createElement('p'),{textContent:review?'Замечаний по всей доске — '+review.issues.length:''}));
    const after=api.snapshot(p);
    const undo=document.createElement('button');undo.className='btn';undo.textContent='Отменить импорт';
    undo.onclick=()=>{
      if(board()!==p||JSON.stringify(api.snapshot(p))!==JSON.stringify(after))return toast('Доска изменилась. Используйте историю версий.');
      if(confirm('Вернуть доску к состоянию перед добавлением файлов?')){close();api.restore(before,'Отмена импорта')}
    };
    end.before(undo);
    const pdf=document.createElement('button');pdf.className='btn';pdf.textContent=rule('report')?'Открыть черновик':'Проверка и PDF';
    if(rule('report')){
      const area=document.createElement('textarea');area.className='input';area.rows=4;area.value=review.draft;area.setAttribute('aria-label','Сводка импорта');end.parentElement.before(area);
      pdf.onclick=()=>{api.report();$('#reportSummary706').value=area.value};
    }else pdf.onclick=api.report;
    end.before(pdf);
  }
  function actions(){
    const cmds=[['library','Поиск по материалам',library],['compare','Сравнить тексты файлов',compareText],['automation','Правила импорта',automation],['calendar','Планировщик',calendar],['demo','Учебная доска',()=>studio(true)]];
    if(portal.isHome())cmds.unshift(['new','Создать проект',()=>portal.createDialog()],['import','Импорт проектов',()=>portal.importProjects()],['home','Главная',()=>portal.show('home')]);
    else cmds.unshift(['studio','Просмотр и презентация',()=>studio(false)],['pdf','PDF-отчёт',api.report],['diff','Что изменилось',()=>changes(board())],['shared','Совпадения в источниках',()=>related(board())],['history','История и восстановление',api.history],['fit','Вписать граф',api.fit],['home','Главная',()=>portal.show('home')],...api.tools().map(b=>[b.id,b.textContent||b.title,()=>b.click()]));
    for(const p of projects())cmds.push([p.id,'Доска · '+p.name,()=>portal.openBoard(p.id)]);
    return cmds;
  }
  function commands(){
    const cmds=actions(),el=panel('Быстрые команды','<input autofocus class="input" placeholder="Название команды или доски"><div class="arc-results"></div>');
    const input=el.querySelector('input'),out=el.querySelector('.arc-results');
    function draw(){
      const rows=cmds.filter(([,label])=>label.toLowerCase().includes(input.value.toLowerCase().trim()));
      out.innerHTML=rows.map(([,label])=>`<button class="arc-item">${esc(label)} ↗</button>`).join('')||'<p>Нет совпадений</p>';
      out.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{close();rows[i][2]()});
    }
    input.oninput=draw;input.onkeydown=e=>{if(e.key==='Enter'||e.key==='ArrowDown'){e.preventDefault();const row=out.querySelector('button');if(e.key==='Enter')row?.click();else row?.focus()}};draw();
  }
  document.addEventListener('keydown',e=>{
    if((e.ctrlKey||e.metaKey)&&e.code==='KeyK'&&account()&&!$('#entryRoot')&&!$('#modalRoot .modal')&&!api.busy()){
      e.preventDefault();e.stopImmediatePropagation();commands();
    }
  },true);
  document.addEventListener('click',e=>{
    const action=e.target.closest('[data-arc]')?.dataset.arc;
    if(!action)return;
    if(action==='demo')return studio(true);
    if(action==='close')return close();
    if(!account()||api.busy())return;
    const run={commands,compare:compareText,library,calendar,automation,custom,resume:()=>{const p=recent();if(p)portal.openBoard(p.id)},studio:()=>studio(false)};
    if(Object.hasOwn(run,action))run[action]();
  });

  function studio(demo){
    const sample=['Наблюдение','Перекрёсток','Отпечаток','Аудиозапись'];
    const p=demo?{files:[],name:'Учебное дело № 04',nodes:sample.map((label,id)=>({label,id,type:'note',detail:['Кадр из архива, 21:40. На заднем плане виден автомобиль.','21:44. Сравните машину с фотографией наблюдения.','Идентификация отсутствует. Связь с автомобилем требует проверки.','21:45. В записи слышен шум дороги.'][id]})),edges:[{from:0,to:1},{from:1,to:2},{from:1,to:3}]}:board();
    if(!p)return;
    const modes=['Evidence Wall','Blueprint','Constellation','3D Archive'];
    const el=panel(esc(p.name),`<div class="arc-strip">${modes.map((m,i)=>`<button class="btn" data-mode8="${i}">${m}</button>`).join('')}
      ${demo?'':'<button class="btn" id="arc-native">Хронология</button><button class="btn" id="arc-net">Обсидиан</button><button class="btn" id="arc-map">Карта</button>'}
      <button class="btn" id="arc-show">Презентация</button></div>
      <div class="arc-stage"><canvas tabindex="0" aria-label="Граф. Стрелки переключают карточки. Перетаскивание двигает камеру."></canvas>
      <aside class="arc-detail" hidden></aside>
      <button class="btn" id="arc-exit">К панели</button></div>
      <div class="arc-strip"><button class="btn" id="arc-less">−</button><button class="btn" id="arc-fit">Вписать</button><button class="btn" id="arc-more">+</button>
      <input type="search" class="input" placeholder="Найти карточку"><span></span></div>`);
    el.classList.add('arc-studio');
    if(!demo){
      $('#arc-native').onclick=()=>{close();api.view('timeline')};
      $('#arc-net').onclick=()=>{close();api.view('bedrock')};
      $('#arc-map').onclick=()=>{close();tool('mapTool710')};
    }
    const canvas=el.querySelector('canvas'),ctx=canvas.getContext('2d'),detail=el.querySelector('aside'),input=el.querySelector('input');
    const img=new Image();img.src=api.photo;img.onload=()=>draw();
    const pictures=autoImages(p,draw);
    let move=0,mode=0,zoom=1,dx=0,dy=0,yaw=0,pitch=0,active=null,hover=null,drag=null,items=[],positions=[],edges=[],box,frame=0;
    function layout(){
      const q=input.value.toLowerCase().trim();
      const matches=p.nodes.filter(n=>!q||String(n.label).toLowerCase().includes(q));
      items=matches.slice(0,600);
      const ix=new Map(items.map((n,i)=>[n.id,i]));
      edges=p.edges.filter(e=>ix.has(e.from)&&ix.has(e.to)).slice(0,4000).map(e=>[ix.get(e.from),ix.get(e.to)]);
      el.querySelector('.arc-strip:last-child span').textContent=`${items.length} из ${matches.length} · связей ${edges.length} · ${mode>=2?'Вращайте мышью':'Перетащите для обзора'}`;
      const cols=Math.max(1,Math.round(Math.sqrt(items.length*1.35))),n=items.length;
      positions=items.map((item,i)=>{
        if(mode===2){
          const y=1-(2*i+1)/n,r=Math.sqrt(1-y*y),a=2.4*i,radius=140+30*Math.sqrt(n);
          return [r*Math.cos(a)*radius,y*radius,r*Math.sin(a)*radius];
        }
        const col=i%cols,row=Math.floor(i/cols);
        return [(col-(cols-1)/2)*246,(row-(Math.ceil(n/cols)-1)/2)*(mode===1?116:220)+(mode===0?22*Math.sin(i*3):0),mode===3?Math.sin(i*1.6)*200:0];
      });
      active=hover=null;detail.hidden=true;reset();
    }
    function reset(){move++;
      const w=canvas.clientWidth,h=canvas.clientHeight;
      box={w:Math.max(240,...positions.map(a=>2*Math.abs(a[0])+232)),h:Math.max(220,...positions.map(a=>2*Math.abs(a[1])+205))};
      zoom=Math.min(1.45,w/box.w,h/box.h)*.9;dx=dy=0;yaw=mode===3?.34:0;pitch=mode===3?-.17:0;draw();
    }
    function draw(){
      if(frame||!el.isConnected)return;
      frame=requestAnimationFrame(()=>{frame=0;if(el.isConnected)paint()});
    }
    let coords=[],mini;
    function paint(){
      const w=canvas.clientWidth,h=canvas.clientHeight,d=Math.min(devicePixelRatio,2);
      if(!w||!h)return;
      if(canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)){canvas.width=Math.round(w*d);canvas.height=Math.round(h*d)}
      ctx.setTransform(d,0,0,d,0,0);ctx.clearRect(0,0,w,h);
      const front=hover??active,lit=new Set([front]);
      coords=positions.map(([x,y,z],i)=>{
        const u=x*Math.cos(yaw)-z*Math.sin(yaw),v=z*Math.cos(yaw)+x*Math.sin(yaw);
        const depth=v*Math.cos(pitch)+y*Math.sin(pitch),s=zoom/(1+depth/(Math.max(box.w,box.h)*1.6));
        return {x:w/2+dx+u*s,y:h/2+dy+(y*Math.cos(pitch)-v*Math.sin(pitch))*s,s,depth,i};
      });
      for(const [a,b] of edges){
        const hit=front===a||front===b;
        if(hit){lit.add(a);lit.add(b)}
        ctx.beginPath();ctx.moveTo(coords[a].x,coords[a].y);ctx.lineTo(coords[b].x,coords[b].y);
        ctx.strokeStyle=hit?'#fff':front!==null?'#ffffff1c':mode===0?'#aaa':'#a6bdcf66';
        ctx.lineWidth=hit?2:1;ctx.stroke();
      }
      const occupied=[];
      for(const {x,y,s,i} of [...coords].sort((a,b)=>b.depth-a.depth)){
        if(x< -220||x>w+220||y< -210||y>h+210)continue;
        const n=items[i],point=mode===2||s<.32;
        ctx.save();ctx.translate(x,y);
        ctx.globalAlpha=front===null||lit.has(i)?1:.28;
        if(point){
          ctx.fillStyle=lit.has(i)?'white':'#c3cdd5';ctx.beginPath();ctx.arc(0,0,lit.has(i)?8:4,0,7);ctx.fill();
          const rect=[x-60,y,x+60,y+27];
          if(lit.has(i)||!occupied.some(r=>r[0]<rect[2]&&r[2]>rect[0]&&r[1]<rect[3]&&r[3]>rect[1])){
            ctx.font='12px Segoe UI';ctx.textAlign='center';ctx.fillText(String(n.label).slice(0,22),0,21,128);occupied.push(rect);
          }
        }else{
          ctx.scale(s,s);
          if(mode===0)ctx.rotate(.082*Math.sin(i*4+1));
          const dark=mode===1,H=dark?36:78;
          ctx.fillStyle=dark?'#101b25':'#ecece8';ctx.fillRect(-87,-H,174,H*2);
          ctx.lineWidth=lit.has(i)?3:1;ctx.strokeStyle=lit.has(i)?'#fff':dark?'#7196aa':'#888';ctx.strokeRect(-87,-H,174,H*2);
          if(!dark){
            ctx.fillStyle='#252525';ctx.fillRect(-79,-70,158,104);
            if(demo&&img.naturalWidth){const a=img.width/2;ctx.drawImage(img,(i%2)*a+2,Math.floor(i/2)*a+a*.14,a-4,a*.66,-79,-70,158,104)}
            else if(pictures.get(n.id)?.naturalWidth){
              const pic=pictures.get(n.id),f=Math.min(158/pic.width,104/pic.height);
              ctx.drawImage(pic,-pic.width*f/2,-18-pic.height*f/2,pic.width*f,pic.height*f);
            }else{
              ctx.fillStyle='#eee';ctx.textAlign='center';ctx.font='34px Georgia';ctx.fillText(String(n.label||'?').slice(0,2).toUpperCase(),0,-10);
              ctx.font='10px monospace';ctx.fillText(String(n.type).toUpperCase(),0,17,142);
            }
          }
          ctx.textAlign='left';ctx.fillStyle=dark?'white':'#111';ctx.font='600 14px Segoe UI';ctx.fillText(String(n.label).slice(0,26),-77,dark?0:54,154);
          ctx.font='10px monospace';ctx.fillText('SG / '+String(i+1).padStart(3,'0'),-77,dark?19:69);
        }
        ctx.restore();
      }
      mini=null;
      if(w>550&&mode<2&&coords.length){
        const k=Math.min(124/box.w,78/box.h),x=82,y=h-58;
        mini={x,y,k};ctx.fillStyle='#111e';ctx.fillRect(x-70,y-45,140,90);
        ctx.fillStyle='#bbb';positions.forEach(([a,b])=>ctx.fillRect(x+a*k-2,y+b*k-2,4,4));
        ctx.strokeStyle='#eee';ctx.strokeRect(x-(dx+w/2)*k/zoom,y-(dy+h/2)*k/zoom,w*k/zoom,h*k/zoom);
      }
      if(!items.length){ctx.fillStyle='#eee';ctx.font='16px Segoe UI';ctx.textAlign='center';ctx.fillText('Нет карточек для показа',w/2,h/2)}
    }
    function select(i){
      active=i;draw();detail.hidden=i===null;
      if(i===null)return;
      const n=items[i];
      if(mode<2&&coords[i]){
        const toX=dx+canvas.clientWidth*.42-coords[i].x,toY=dy+canvas.clientHeight*.5-coords[i].y;
        const x=dx,y=dy,start=performance.now(),token=++move;
        const tick=t=>{if(token!==move||!el.isConnected)return;
          const part=stopMotion()?1:Math.min(1,Math.max(0,(t-start)/300)),k=1-(1-part)**3;
          dx=x+k*(toX-x);dy=y+k*(toY-y);draw();if(part<1)requestAnimationFrame(tick)};
        requestAnimationFrame(tick);
      }
      detail.innerHTML=`<button class="btn" aria-label="Скрыть">×</button><h3>${esc(n.label)}</h3><p>${esc(n.detail||'Нет заметки')}</p>${demo?'':'<button class="btn">Открыть на доске</button>'}`;
      detail.querySelector('button').onclick=()=>select(null);
      if(!demo)detail.lastElementChild.onclick=()=>{if(board()===p)api.focus(n.id)};
    }
    function hit(e){
      return coords.filter(c=>Math.abs(c.x-e.offsetX)<(mode===2||c.s<.32?12:c.s*88)&&Math.abs(c.y-e.offsetY)<(mode===2||c.s<.32?12:c.s*(mode===1?37:80))).sort((a,b)=>a.depth-b.depth)[0]?.i??null;
    }
    canvas.onpointerdown=e=>{move++;
      if(mini&&Math.abs(e.offsetX-mini.x)<70&&Math.abs(e.offsetY-mini.y)<45){dx=-(e.offsetX-mini.x)*zoom/mini.k;dy=-(e.offsetY-mini.y)*zoom/mini.k;draw();return}
      drag={x:e.clientX,y:e.clientY,dx,dy,yaw,pitch};canvas.setPointerCapture(e.pointerId)
    };
    canvas.onpointermove=e=>{
      if(!drag){const i=hit(e);if(i!==hover){hover=i;draw()}return}
      const x=e.clientX-drag.x,y=e.clientY-drag.y;hover=null;
      if(mode>=2&&!e.shiftKey){yaw=drag.yaw+x*.008;pitch=drag.pitch+y*.008}
      else{dx=drag.dx+x;dy=drag.dy+y}draw()
    };
    canvas.onpointerleave=()=>{hover=null;draw()};
    canvas.onpointerup=e=>{if(drag&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5)select(hit(e));drag=null};
    canvas.onpointercancel=()=>drag=null;
    canvas.onkeydown=e=>{if(items.length&&['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();select(((active??-1)+(e.key==='ArrowRight'?1:-1)+items.length)%items.length)}};
    function magnify(k){move++;const next=Math.max(.025,Math.min(5,zoom*k));dx*=next/zoom;dy*=next/zoom;zoom=next;draw()}
    canvas.onwheel=e=>{e.preventDefault();magnify(e.deltaY<0?1.12:.9)};
    $('#arc-less').onclick=()=>magnify(.8);$('#arc-more').onclick=()=>magnify(1.25);$('#arc-fit').onclick=reset;
    $('#arc-show').onclick=$('#arc-exit').onclick=()=>{el.classList.toggle('arc-present');requestAnimationFrame(reset)};
    const tabs=el.querySelectorAll('[data-mode8]');
    tabs.forEach((b,i)=>b.onclick=()=>{mode=i;tabs.forEach(t=>t.setAttribute('aria-pressed',String(t===b)));canvas.dataset.mode=i;layout()});
    input.oninput=layout;
    tabs[0].click();
    const observer=new ResizeObserver(()=>{if(el.isConnected)reset();else observer.disconnect()});observer.observe(canvas);
  }

  function reportControls(owner,generate){
    const root=$('#modalRoot .modal');
    const box=document.createElement('details');box.className='review779';
    box.innerHTML=`<summary>Обложка, конфиденциальность и экспорт</summary>
      <label>Заголовок<input class="input" id="arc-title" maxlength="100" placeholder="Название доски"></label>
      <label>Оформление<select class="input" id="arc-theme"><option>Archive</option><option>Intelligence</option><option>Minimal</option><option>Research</option></select></label>
      <label>Маркировка страниц<input class="input" id="arc-mark" maxlength="32" placeholder="Например, Черновик"></label>
      <label><input id="arc-dates" type="checkbox"> Хронология в полном PDF</label>
      <label><input id="arc-images" type="checkbox"> Фотоприложение в полном PDF (до 8 PNG/JPEG, до 3 МБ)</label>
      <label><input id="arc-private" type="checkbox"> Только статистика без названий, карты и комментария</label>
      <p>Текстовая версия содержит сводку и перечень карточек, файлов и связей. Проверьте личные данные перед передачей.</p>
      <button type="button" class="btn" id="arc-html">HTML</button> <button type="button" class="btn" id="arc-doc">DOCX</button>`;
    root.querySelector('.review779').after(box);
    const preview=document.createElement('button');preview.type='button';preview.className='btn';preview.id='arc-preview';preview.textContent='Предпросмотр';
    $('#generateReport').before(preview);
    function options(){
      const safe=$('#arc-private').checked;
      return {safe,dates:$('#arc-dates').checked,images:$('#arc-images').checked,theme:$('#arc-theme').value,title:safe?'Статистика проекта':$('#arc-title').value.trim()||owner.name,
        mark:safe?'':$('#arc-mark').value.trim(),summary:safe?'':$('#reportSummary706').value,brief:$('#brief779').checked,
        evidence:$('#reportEvidence').checked,details:$('#reportDetails66').checked};
    }
    function run(preview){
      if(board()!==owner)return toast('Доска изменилась');
      const o=options();
      generate(!o.brief&&o.evidence,!o.brief&&o.details,o.brief,{...o,preview});
    }
    preview.onclick=()=>run(true);
    $('#generateReport').onclick=()=>run(false);
    $('#arc-html').onclick=()=>textExport(owner,options(),false);
    $('#arc-doc').onclick=()=>textExport(owner,options(),true);
  }
  function textExport(p,o,word){
    if(board()!==p)return;
    const rows=[[1,o.title],[0,o.mark],[0,reviewBoard779(p).draft]];
    if(!o.safe){
      rows.push([0,o.summary]);
      if(!o.brief){
        const ids=new Map(p.nodes.map((n,i)=>[n.id,'N'+(i+1)]));
        for(const [name,items,prefix,describe] of [
          ['Материалы',p.files,'S',f=>f.name],['Карточки',p.nodes,'N',n=>[n.label,n.detail].filter(Boolean).join(' — ')],
          ['Связи',p.edges,'R',e=>[ids.get(e.from)||'?', '→',ids.get(e.to)||'?',e.label].join(' ')]]){
          rows.push([1,name]);items.forEach((v,i)=>rows.push([0,prefix+(i+1)+' · '+describe(v)]));
        }
      }
    }
    const clean=t=>esc(String(t??'').replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g,''));
    if(!word){
      const html='<!doctype html><html lang="ru"><meta charset="utf-8"><title>SHADOWGRAPH</title><style>body{margin:6vh auto;max-width:760px;padding:24px;font:16px/1.6 system-ui;overflow-wrap:anywhere;white-space:pre-wrap}h2{border-top:2px solid;padding-top:1em}</style><body>'+rows.map(([t,v])=>t?'<h2>'+clean(v)+'</h2>':'<p>'+clean(v)+'</p>').join('')+'</body></html>';
      return download(new Blob([html],{type:'text/html;charset=utf-8'}),'SHADOWGRAPH.html');
    }
    const xml=rows.map(([title,v])=>String(v||'').split(/\r?\n/).map(line=>`<w:p><w:r>${title?'<w:rPr><w:b/><w:sz w:val="32"/></w:rPr>':''}<w:t xml:space="preserve">${clean(line)}</w:t></w:r></w:p>`).join('')).join('');
    const doc=api.zip([
      {name:'[Content_Types].xml',data:'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'},
      {name:'_rels/.rels',data:'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'},
      {name:'word/document.xml',data:'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+xml+'</w:body></w:document>'}
    ]);
    download(new Blob([doc],{type:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}),'SHADOWGRAPH.docx');
  }
  function colors(o,base){
    const themes={
      Intelligence:['#102335','#15696e','#ecf6f7','#a1e2d9','#d0e7f2'],
      Minimal:['#f5f5f5','#101010','#fafafa','#151515','#353535'],
      Research:['#382b23','#844c2a','#faf5ec','#f2ca87','#f4e8d0']
    };
    if(!Object.hasOwn(themes,o.theme))return base;
    const [masthead,accent,paper,gold,lavender]=themes[o.theme];
    return {...base,masthead,accent,paper,gold,lavender,onDark:o.theme==='Minimal'?'#111111':'#ffffff',tint:paper,mastLine:gold};
  }
  async function finishPdf(blob,name,o){
    if(!o.preview){close();download(blob,name);return}
    const p=board(),el=panel('Предпросмотр PDF',`<div class="arc-strip"><button class="btn" id="arc-edit">Изменить</button><button class="btn" id="arc-prev">←</button><span>Загрузка…</span><button class="btn" id="arc-next">→</button><button class="btn primary" id="arc-download">Скачать PDF</button></div><div class="arc-sheet"><canvas></canvas></div>`);
    el.classList.add('arc-preview');
    $('#arc-download').onclick=()=>download(blob,name);
    $('#arc-edit').onclick=()=>{
      if(board()!==p)return;
      api.report();
      $('#arc-dates').checked=o.dates;$('#arc-images').checked=o.images;$('#arc-theme').value=o.theme;$('#arc-private').checked=o.safe;
      if(!o.safe){$('#arc-title').value=o.title;$('#arc-mark').value=o.mark;$('#reportSummary706').value=o.summary}
      if(o.brief)$('#brief779').click();
      $('#reportEvidence').checked=o.evidence;$('#reportDetails66').checked=o.details;
    };
    const next=$('#arc-next'),prev=$('#arc-prev'),label=el.querySelector('.arc-strip span'),canvas=el.querySelector('canvas');
    next.disabled=prev.disabled=true;
    const lib=await api.pdf();
    if(!el.isConnected)return;
    const task=lib.getDocument({data:new Uint8Array(await blob.arrayBuffer())});
    const guard=new MutationObserver(()=>{if(!el.isConnected){guard.disconnect();task.destroy().catch(()=>{})}});
    guard.observe($('#modalRoot'),{childList:true});
    try{
      const doc=await task.promise;let i=1;
      async function render(){
        next.disabled=prev.disabled=true;
        const page=await doc.getPage(i),viewport=page.getViewport({scale:1.55});
        canvas.width=viewport.width;canvas.height=viewport.height;
        await page.render({canvasContext:canvas.getContext('2d'),viewport}).promise;
        label.textContent=i+' / '+doc.numPages;
        canvas.parentNode.scrollTop=0;prev.disabled=i===1;next.disabled=i===doc.numPages;
      }
      const fail=()=>{label.textContent='Ошибка просмотра'};
      next.onclick=()=>{i++;render().catch(fail)};prev.onclick=()=>{i--;render().catch(fail)};
      await render();
    }catch{if(el.isConnected)label.textContent='Не удалось открыть PDF'}
  }
  async function statistics(p,o,JsPDF,normal,bold){
    const doc=new JsPDF({unit:'mm',format:'a4',compress:true,putOnlyUsedFonts:true});
    doc.addFileToVFS('Noto.ttf',normal);doc.addFont('Noto.ttf','Noto','normal');doc.setFont('Noto');
    const audit=reviewBoard779(p);
    doc.setFillColor('#161616');doc.rect(0,0,210,65,'F');doc.setTextColor('#ffffff');
    doc.setFontSize(11);doc.text('SHADOWGRAPH   /   '+date(Date.now()),18,21);doc.setFontSize(28);doc.text(o.title,18,47);
    doc.setTextColor('#171717');doc.setFontSize(13);
    const metrics=[['Карточек',p.nodes.length],['Связей',p.edges.length],['Файлов',p.files.length],['Карточек с материалами',audit.backed],['Связей с основанием',audit.grounded],['Изолированных карточек',audit.isolated],['Замечаний',audit.issues.length]];
    metrics.forEach(([k,v],i)=>{const y=90+i*23;doc.text(k,18,y);doc.text(String(v),192,y,{align:'right'});doc.setDrawColor('#dddddd');doc.line(18,y+7,192,y+7)});
    doc.setFontSize(9);doc.text('Названия, исходные материалы и карта исключены из этой копии.',18,272);
    return finishPdf(doc.output('blob'),'SHADOWGRAPH-stats.pdf',o);
  }

  function saved(p){
    return (settings().chats||[]).find(c=>c.id===p?.id)?.rows||[];
  }
  function remember(p,q,answer){
    if(!settings().memory||!p||board()!==p)return;
    const rows=[...saved(p),{q:q.slice(0,1200),text:[answer.title,...(answer.text||[])].join('\n').slice(0,3500)}].slice(-20);
    save({chats:[{id:p.id,rows},...(settings().chats||[]).filter(c=>c.id!==p.id)].slice(0,15)});
  }
  function chatMenu(){
    const p=board(),rows=saved(p);
    const el=panel('История Синапса',`<label class="arc-row"><input type="checkbox" ${settings().memory?'checked':''}> Запоминать текст ответов по доске</label>
      <p>В зашифрованном профиле сохраняются последние 20 пар вопросов и ответов для 15 досок. Таблицы и вложения не копируются. Сохранённые ответы могут устареть. Нажмите на вопрос, чтобы задать его заново.</p>
      <button class="btn" id="arc-clear">Очистить сохранённую историю всех досок</button>
      <div class="arc-results">${rows.slice().reverse().map(r=>`<button class="arc-item"><strong>${esc(r.q)}</strong><small>${esc(r.text)}</small></button>`).join('')}</div>`);
    el.querySelector('input').onchange=e=>save({memory:e.target.checked});
    $('#arc-clear').onclick=async()=>{if(confirm('Удалить все сохранённые диалоги Синапса?')){await save({chats:[]});close()}};
    el.querySelectorAll('.arc-item').forEach((b,i)=>b.onclick=()=>{
      if(p!==board())return;
      close();$('#synapseBoard').click();const field=$('#synapseInput751');field.value=rows[rows.length-1-i].q;field.focus();
    });
  }
  function voice(){
    const Rec=window.SpeechRecognition||window.webkitSpeechRecognition;
    if(!Rec||!confirm('Браузер может отправить аудио в службу распознавания речи. Начать диктовку?'))return;
    const rec=new Rec(),p=board(),input=$('#synapseInput751');
    rec.lang='ru-RU';rec.onresult=e=>{
      if(!account()||board()!==p||$('#synapse751').hidden)return;
      input.value=(input.value+' '+e.results[0][0].transcript).trim().slice(0,1200);
      input.dispatchEvent(new Event('input'));input.focus()
    };
    rec.onerror=()=>toast('Диктовка недоступна');rec.onend=()=>$('#arc-voice')?.removeAttribute('disabled');
    $('#arc-voice').disabled=true;
    try{rec.start()}catch{rec.onend();rec.onerror()}
  }
  function answerButtons(entry,answer,p){
    if(!p||answer.welcome)return;
    const body=[answer.title,...(answer.text||[])].join('\n').trim();
    if(!body)return;
    const b=document.createElement('button');b.type='button';b.className='arc-note';b.textContent='В заметку ↗';
    b.onclick=()=>{
      if(board()!==p||api.busy())return;
      const el=panel('Заметка на доске','<input class="input" maxlength="160" aria-label="Заголовок"><textarea class="input" rows="7" maxlength="4000" aria-label="Текст"></textarea><button type="button" class="btn primary" id="arc-note">Добавить на доску</button>');
      const title=el.querySelector('input'),note=el.querySelector('textarea');
      title.value=String(answer.title||'Ответ Синапса').slice(0,160);note.value=body.slice(0,4000);
      $('#arc-note').onclick=()=>{if(board()===p&&title.value.trim()){close();api.note(title.value.trim(),note.value)}};
    };
    entry.append(b);
  }
  function chart(p){
    const data=new Map();
    for(const node of p.nodes){
      const label=api.type(node.type);data.set(label,(data.get(label)||0)+1);
    }
    const rows=[...data].sort((a,b)=>b[1]-a[1]);
    return {title:'Карточки по типам',text:['Всего на доске — '+p.nodes.length],refs:[],chart8:rows};
  }
  function paintChart(entry,rows){
    for(const [label,n] of rows){
      const row=document.createElement('div');row.className='arc-chart';
      row.textContent=label+' · '+n;
      const meter=document.createElement('progress');meter.max=rows[0][1];meter.value=n;row.append(meter);entry.append(row);
    }
  }
  function mount(){
    const block=document.createElement('div');block.className='arc-chat';
    block.innerHTML='<button type="button" id="arc-chat">История</button><button type="button" id="arc-chart">Диаграмма</button>';
    if(window.SpeechRecognition||window.webkitSpeechRecognition)block.innerHTML+='<button type="button" id="arc-voice">Диктовка</button>';
    $('#synapse751 header').append(block);
    $('#arc-chat').onclick=chatMenu;
    $('#arc-chart').onclick=()=>{if(!$('#synapseSend751').disabled)api.ask('Диаграмма карточек')};
    if($('#arc-voice'))$('#arc-voice').onclick=voice;
    for(const [id,title,action] of [['diff8','Что изменилось',()=>changes(board())],['compare8','Сравнить тексты файлов',compareText],['shared8','Совпадения в источниках',()=>related(board())],['studio8','Просмотр и презентация',()=>studio(false)],['auto8','Автоматизация',automation],['quick8','Команды · Ctrl K',commands]]){
      const btn=document.createElement('button');btn.id=id;btn.type='button';btn.className='tool';btn.textContent=title;btn.onclick=()=>{close();action()};api.tools().push(btn);
    }
  }

  function changes(p){
    const entries=(p.history||[]).filter(e=>e.before?.nodes&&e.after?.nodes).slice().reverse();
    if(!entries.length)return panel('Изменения доски','<p>Пока нет сохранённых изменений.</p>');
    const el=panel('Что изменилось',`<label>Сравнить текущую доску с состоянием до операции</label><select class="input">${entries.map((e,i)=>`<option value="${i}">${esc(e.label)} · ${new Date(e.at).toLocaleString('ru-RU')}</option>`).join('')}</select><div class="arc-results"></div><button class="btn" id="arc-restore">История и восстановление</button>`);
    const select=el.querySelector('select');
    function diff(){
      const old=entries[select.selectedIndex].before;
      const lines=[];
      for(const [key,name] of [['nodes','Карточка'],['edges','Связь'],['files','Файл']]){
        const before=new Map((old[key]||[]).map(n=>[n.id,n])),after=new Map(p[key].map(n=>[n.id,n]));
        for(const [id,n] of after){
          const prior=before.get(id),title=n.label||n.name||n.id;
          if(!prior)lines.push('＋ '+name+' · '+title);
          else{
            const fields=['label','name','detail','type','review','from','to','text','sha256','explanations','evidence'].filter(f=>JSON.stringify(prior[f])!==JSON.stringify(n[f]));
            if(fields.length)lines.push('↻ '+name+' · '+title+' · '+fields.join(', '));
          }
        }
        for(const [id,n] of before)if(!after.has(id))lines.push('− '+name+' · '+(n.label||n.name||n.id));
      }
      el.querySelector('.arc-results').innerHTML=`<p>Изменений · ${lines.length}${lines.length>200?' · первые 200':''}</p>`+lines.slice(0,200).map(l=>`<div class="arc-row">${esc(l)}</div>`).join('');
    }
    $('#arc-restore').onclick=api.history;select.onchange=diff;diff();
  }
  function compareText(){
    const files=projects().flatMap(p=>p.files.filter(f=>typeof f.text==='string'&&f.text.trim()).map(f=>({name:p.name+' · '+f.name,text:f.text})));
    if(files.length<2)return panel('Сравнение файлов','<p>Добавьте два файла с извлечённым текстом в активные проекты.</p>');
    const choices=files.map((f,i)=>`<option value="${i}">${esc(f.name)}</option>`).join('');
    const el=panel('Сравнение файлов',`<p>Сравниваются непустые строки извлечённого текста с учётом повторений. Порядок строк не учитывается.</p><label>Исходный файл<select class="input">${choices}</select></label><label>Вторая версия<select class="input">${choices}</select></label><div class="arc-results"></div>`);
    const [a,b]=el.querySelectorAll('select');b.selectedIndex=1;
    const rows=i=>files[i].text.split(/\r?\n/).map((text,index)=>({text:text.trim(),index:index+1})).filter(r=>r.text);
    function subtract(first,second){
      const bag=new Map();
      for(const {text} of second)bag.set(text,(bag.get(text)||0)+1);
      return first.filter(({text})=>{if(!bag.get(text))return true;bag.set(text,bag.get(text)-1);return false});
    }
    function draw(){
      const one=rows(a.value),two=rows(b.value);
      el.querySelector('.arc-results').innerHTML=[['Убрано',subtract(one,two)],['Добавлено',subtract(two,one)]].map(([label,lines])=>
        `<h3>${label} · ${lines.length}${lines.length>100?' · первые 100':''}</h3>`+
        lines.slice(0,100).map(row=>`<div class="arc-row">${row.index} · ${esc(row.text.slice(0,800))}${row.text.length>800?'…':''}</div>`).join('')).join('');
    }
    a.onchange=b.onchange=draw;draw();
  }
  function related(p){
    const q=panel('Совпадения в источниках','<p>Карточки с упоминаниями в нескольких материалах. Откройте карточку, чтобы проверить контекст.</p><div class="arc-results"></div>');
    const files=new Map(p.files.map(f=>[f.id,f.name]));
    const out=q.querySelector('.arc-results');
    for(const n of p.nodes){
      const ids=[...new Set([n.fileId,...(n.evidence||[]).map(ev=>ev.fileId)].filter(id=>files.has(id)))];
      if(ids.length<2)continue;
      const row=document.createElement('button');row.className='arc-item';
      row.innerHTML=`<strong>${esc(n.label)}</strong><small>${ids.map(id=>esc(files.get(id))).join(' · ')}</small>`;
      row.onclick=()=>{if(p===board())api.focus(n.id)};out.append(row);
    }
    if(!out.children.length)out.textContent='Совпадений нет.';
  }
  function due(){
    const day=new Date();day.setMinutes(day.getMinutes()-day.getTimezoneOffset());
    return (settings().tasks||[]).filter(t=>!t.done&&t.day<=day.toISOString().slice(0,10)).length;
  }
  function animateStats(){
    const el=$('#counter747');
    if(!el||profile.prefs.reduceMotion||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    const goal=Number(el.textContent),start=performance.now();
    if(!goal||!Number.isFinite(goal))return;
    const abort=()=>el.dataset.stopped='1';
    document.querySelectorAll('[data-count747]').forEach(b=>b.addEventListener('click',abort,{once:true}));
    function frame(t){
      if(!el.isConnected||el.dataset.stopped)return;
      const part=Math.min(1,Math.max(0,(t-start)/420));
      el.textContent=Math.round(goal*(1-(1-part)**3));
      if(part<1)requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  function intro(video){
    if(!window.AudioContext)return;
    const sound=document.createElement('button');sound.type='button';sound.className='arc-audio';
    let audio;
    function stop(){audio?.close().catch(()=>{});audio=null;sound.textContent='Включить звук';sound.setAttribute('aria-pressed','false')}
    sound.onclick=()=>{
      if(audio)return stop();
      audio=new AudioContext();
      const bus=audio.createGain();bus.connect(audio.destination);
      const t=audio.currentTime,remaining=Math.max(.4,10-video.currentTime);
      bus.gain.setValueAtTime(0,t);bus.gain.linearRampToValueAtTime(.035,t+.18);bus.gain.linearRampToValueAtTime(0,t+remaining);
      for(const frequency of [65.41,98,130.9,196.1]){
        const osc=audio.createOscillator();osc.frequency.value=frequency;osc.connect(bus);osc.start();osc.stop(t+remaining);
      }
      sound.textContent='Выключить звук';sound.setAttribute('aria-pressed','true');
    };
    stop();video.addEventListener('pause',stop);video.addEventListener('ended',stop);video.parentElement.append(sound);
    const guard=new MutationObserver(()=>{if(!video.isConnected){guard.disconnect();stop()}});
    guard.observe(document.body,{childList:true});
  }
  function stopMotion(){return profile.prefs.reduceMotion||matchMedia('(prefers-reduced-motion: reduce)').matches}
  function autoImages(p,draw){
    const files=new Map(p.files.map(f=>[f.id,f])),pictures=new Map();
    for(const n of p.nodes){
      if(n.type!=='image'||pictures.size>=12)continue;
      const f=files.get(n.fileId),src=f?.data||f?.content;
      if(!/^data:image\/(?:jpeg|png|webp);base64,/i.test(src)||src.length>4000000)continue;
      const i=new Image();i.onload=draw;i.src=src;pictures.set(n.id,i);
    }
    return pictures;
  }
  function timeRows(p){
    return p.nodes.map((n,i)=>{
      const time=api.time(n),s=[n.date,n.event?.date,n.eventDate,n.properties?.date,n.label].filter(Boolean).join(' ');
      if(time==null||!Number.isFinite(time))return null;
      const d=new Date(time);
      const stamp=/\d{4}-\d\d-\d\d|\d{1,2}[./]\d{1,2}[./]\d{4}/.test(s)?d.toISOString().slice(0,10):String(d.getUTCFullYear());
      return {time,stamp,label:n.label,ref:'N'+(i+1)};
    }).filter(Boolean).sort((a,b)=>a.time-b.time);
  }
  function backup(p){
    if(!rule('automatic')||!p.nodes.length&&!p.files.length)return;
    api.exportProject();
  }

  mount();
  return {home,intro,timeRows,backup,animateStats,rule,imported,reportControls,colors,finishPdf,statistics,remember,answerButtons,chart,paintChart};
};
