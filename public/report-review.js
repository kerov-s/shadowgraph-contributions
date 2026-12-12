/* Read-only snapshot. N and R numbers follow the PDF registers. */
function reviewBoard779(project) {
  const {nodes, edges, files} = project;
  const fileIds = new Set(files.map(f=>f.id).filter(Boolean));
  const byId = new Set(nodes.map(n=>n.id));
  const labels = new Map();
  const linked = new Set();
  const issues = [];
  let backed = 0, grounded = 0, isolated = 0;
  function add(ref,id,label,reason) {
    issues.push({ref,id,label:String(label || 'Без названия'),reason});
  }
  edges.forEach((edge,i)=>{
    const start=byId.has(edge.from), end=byId.has(edge.to);
    const ref='R'+(i+1), target=start?edge.from:end?edge.to:null;
    const label=edge.label || 'Связь';
    if(!start||!end) add(ref,target,label,'Нет одной из карточек');
    else if(edge.from!==edge.to){linked.add(edge.from);linked.add(edge.to)}
    const reasons=edge.explanations || [];
    if(reasons.some(ex=>[ex.fileId,...(ex.evidence||[]).map(ev=>ev.fileId)].some(id=>id&&!fileIds.has(id))))add(ref,target,label,'Файл основания недоступен');
    if(reasons.some(ex=>String(ex.reason||'').trim()||fileIds.has(ex.fileId)||ex.evidence?.some(ev=>String(ev.snippet||'').trim()||fileIds.has(ev.fileId)))) grounded++;
    else add(ref,target,label,'Не записано основание');
    if(['error','doubtful'].includes(edge.review))add(ref,target,label,edge.review==='error'?'Отмечена ошибка':'Сомнительная связь');
  });
  nodes.forEach((node,i)=>{
    const ref='N'+(i+1);
    const flag=reason=>add(ref,node.id,node.label,reason);
    const refs=[node.fileId,...(node.evidence||[]).map(ev=>ev.fileId)].filter(Boolean);
    if(refs.some(id=>fileIds.has(id)))backed++;
    if(!refs.length)flag('Нет ссылки на файл');
    else if(refs.some(id=>!fileIds.has(id)))flag('Файл недоступен');
    if(!linked.has(node.id)){isolated++;flag('Нет связей с другими карточками')}
    if(['error','doubtful'].includes(node.review))flag(node.review==='error'?'Отмечена ошибка':'Сомнительная карточка');
    const label=String(node.label||'').trim().replace(/\s+/g,' ').toLowerCase();
    const key=JSON.stringify([node.type,label]);
    if(!label)flag('Пустое название');
    else if(labels.has(key))flag('Совпадает название с '+labels.get(key));
    else labels.set(key,ref);
  });
  const draft=[
    'Карточек — '+nodes.length+', связей — '+edges.length+', файлов — '+files.length+'.',
    'Ссылки на файлы есть у '+backed+' из '+nodes.length+' карточек. Основание записано для '+grounded+' из '+edges.length+' связей.',
    'Изолированных карточек — '+isolated+'. Замечаний по структуре и статусам — '+issues.length+'.'
  ].join('\n');
  return {issues,backed,grounded,isolated,draft};
}
if(typeof module!=='undefined' && module.exports)module.exports=reviewBoard779;
