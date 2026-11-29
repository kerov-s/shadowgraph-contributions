const assert=require('node:assert/strict');
const synapse=require('../public/synapse.js');
const model=require('../public/synapse-model.json');

const nodes=[
  ['a','person','Анна Примерова'],['b','person','Борис Тестов'],['c','organization','Учебный центр'],
  ['i1','income','32 000 RUB / месяц · 2020–2022'],['i2','income','40 000 RUB / месяц · 2022–2024'],
  ['i3','income','52 000 RUB / месяц'],['j1','employment','Аналитик центра']
].map(([id,type,label])=>({id,type,label}));
const edges=[['a','i1','доход'],['a','i2','доход'],['b','i3','доход'],['a','j1','должность'],['a','c','работает в']]
  .map(([from,to,label])=>({from,to,label}));
edges.at(-1).explanations=[{reason:'Организация указана в карточке работодателя',fileName:'учебный файл.txt',path:'строка 7'}];
const project={nodes,edges,files:[]};
const ask=(q,previous)=>synapse.summarize(q,project,null,String,previous?.ageScope,previous?.incomeScope,previous);
const list=ask('Сделай таблицу работы и дохода на доске');
assert.deepEqual(list.table.rows.map(row=>row[0]),['Анна Примерова','Борис Тестов']);
assert.deepEqual(ask('Сделай таблицу работы и дохода').table,list.table);
const second=ask('а у второго?',list);
assert.match(second.text.join(' '),/Борис Тестов.*52 000/s);
assert.doesNotMatch(second.text.join(' '),/32 000/);
const result=ask('сложи весь доход',ask('Доход Анны Примеровой'));
assert.match(result.text.join(' ').replace(/\s+/g,' '),/72 000 RUB/);
const extraPeople={...project,nodes:[...nodes,{id:'doc',type:'document',label:'протокол.txt'},
  {id:'d',type:'person',label:'Илья Примеров'},{id:'i4',type:'income',label:'20 000 USD / месяц'}],
  edges:[...edges,{from:'d',to:'i4',label:'доход'}]};
const incomeAsk=(q,previous)=>synapse.summarize(q,extraPeople,model,String,previous?.ageScope,previous?.incomeScope,previous);
const peopleFromGraph={refs:[{id:'doc'},{id:'a'},{id:'b'}]};
const firstTotal=incomeAsk('а всего доход какой',peopleFromGraph);
assert.match(firstTotal?.text.join(' '),/Анна Примерова, Борис Тестов.*72\s000 RUB.*52\s000 RUB/su);
assert.doesNotMatch(firstTotal.text.join(' '),/USD|Илья|протокол/u);
const incomeFollowUp=incomeAsk('сколько всего дохода есть у них',firstTotal);
assert.deepEqual(incomeFollowUp.incomeScope,firstTotal.incomeScope);
const totalAfterList=incomeAsk('а всего доход какой',incomeAsk('Доход Анны Примеровой'));
assert.deepEqual(incomeAsk('сколько всего дохода есть у них',totalAfterList).incomeScope,['i1','i2']);
assert.match(incomeAsk('сколько всего дохода есть у них').title,/Уточни/u);
assert.match(incomeAsk('какой общий доход на доске',firstTotal).text.join(' '),/20\s000 USD/u);
const highest = incomeAsk('У кого на доске максимальный доход?');
assert.match(highest.text.join(' '),/Борис Тестов — 52\s000 RUB/u);
assert.match(highest.text.join(' '),/Илья Примеров — 20\s000 USD/u);
const highestRub = incomeAsk('Кто больше всех зарабатывает в рублях?');
assert.match(highestRub.text.join(' '),/Борис Тестов — 52\s000 RUB/u);
assert.doesNotMatch(highestRub.text.join(' '),/USD/u);
const relation=ask('почему Анна Примерова и Учебный центр связаны?');
assert.match(relation.text.join(' '),/Организация указана.*учебный файл\.txt.*строка 7/s);
const context=ask('почему эти карточки связаны?',{refs:[{id:'a'},{id:'c'}]});
assert.match(context.text.join(' '),/Организация указана/);
assert.deepEqual(ask('собери таблицу',list).table,list.table);
assert.deepEqual(ask('собери таблицу',ask('Кто где работает и какой доход')).table,list.table);
const stored=synapse.serializeTable({headings:['Поле','Значение'],rows:[['канал A|B','C:\\данные\\|файл\nвторая строка']]});
assert.deepEqual(synapse.markdownTableAt(stored.split('\n'),0).rows,[['канал A|B','C:\\данные\\|файл\u2028вторая строка']]);
assert.match(ask('Почему Учебный центр и Аналитик центра связаны?').title,/через/u);
const short={nodes:[{id:'x',label:'Вега'},{id:'y',label:'Орион'}],edges:[{from:'x',to:'y',label:'Общий проект'}],files:[]};
assert.match(synapse.summarize('Почему Вега и Орион связаны?',short,null,String).text.join(' '),/Общий проект/u);
assert.equal(ask('какая ты модель'),null);
assert.match(ask('Сколько всего карточек на этой доске?').text.join(' '),/Карточек: 7/u);
assert.match(ask('Сколько связей у Анны Примеровой?').text.join(' '),/связей: 4/u);
assert.match(ask('Сколько людей?').text.join(' '),/Людей: 2/u);
assert.match(synapse.summarize('Почему эта связь?',project,null,String,null,null,null,{selectedIds:['a','c']}).text.join(' '),/работодателя/u);
assert.match(synapse.summarize('Какой у неё доход?',project,null,String,null,null,null,{selectedIds:['a']}).text.join(' '),/32 000/u);
assert.equal(ask('Какой доход у Анны Примеровой в 2023 году?'),null);
assert.equal(ask('Что известно про Анну Примерову?'),null);
const notes={...project,nodes:[...project.nodes,{id:'n',type:'note',label:'Итоги встречи',detail:'Встреча завершилась переносом поставки.'}],
  files:[{id:'f',name:'Протокол.txt',text:'Логистика\nПричина переноса поставки: модернизация склада.\nНовый срок поставки: 14 декабря.'}],
  manualGroups709:[{id:'g',label:'Снабжение',ids:['n','c']}]};
const found=synapse.boardContext('Почему перенесли поставку?',notes);
assert.equal(found.records[0].id,'n');
assert.equal(found.materials[0].position,2);
assert.match(synapse.boardSearch(found).text.join('\n'),/модернизация склада/u);
assert.match(synapse.boardSearch(found).text.join('\n'),/Строка 3.*14 декабря/u);
assert.equal(synapse.boardContext('Что в группе снабжения?',notes).overview.groups[0].members,2);
assert.equal(synapse.boardContext('А что о ней ещё известно?',project,{previous:{focusId:'a'}}).records[0].id,'a');
assert.match(synapse.boardSearch(synapse.boardContext('Какой марки термоплан?',project)).title,/не найдено/u);
assert.match(synapse.quickReply('Как связать эти карточки?').text.join(' '),/Связать два узла/u);
assert.match(synapse.quickReply('67').title,/Число 67/u);
assert.equal(synapse.quickReply('67',{allowNumber:false}),null);
assert.match(synapse.quickReply('какие планы на сегодня?').text.join(' '),/проверить спорные связи/u);
const birthdays={
  nodes:[
    {id:'a',type:'person',label:'Анна Примерова',detail:'Место рождения: Учебный город\nДата рождения: 2000-02-29'},
    {id:'b',type:'person',label:'Борис Тестов',profileFacts:[{name:'Год рождения',value:'1994'}]},
    {id:'c',type:'person',label:'Вера Учебная'},
    {id:'d',type:'person',label:'Илья Примеров'},
    {id:'place',type:'profilefact',label:'Место рождения: Учебный город'},
    {id:'duplicate',type:'date',label:'29.02.2000'},
    {id:'unrelated',type:'date',label:'05.05.2021'},
    {id:'invalid',type:'date',label:'31.02.2000'},
    {id:'old',type:'date',label:'01.12.1998'},
    {id:'different',type:'profilefact',label:'Дата рождения: 1998-12-02'}
  ],
  edges:[
    {from:'a',to:'place',label:'место рождения'},
    {from:'a',to:'duplicate',label:'дата рождения указана в досье'},
    {from:'a',to:'invalid',label:'дата рождения'},
    {from:'b',to:'unrelated',label:'событие'},
    {from:'d',to:'old',label:'дата рождения в записи'},
    {from:'d',to:'different',label:'сведение из поля'},
  ],files:[]
};
const birthAsk=(q,previous)=>synapse.summarize(q,birthdays,model,String,null,null,previous);
const dates=birthAsk('дата рождения всех');
assert.equal(synapse.hasBoardScope('дата рождения всех'),true);
assert.equal(dates.title,'Даты рождения по карточкам');
assert.deepEqual(dates.table.rows,[
  ['Анна Примерова','29.02.2000','Указана дата'],
  ['Борис Тестов','1994','Указан год'],
  ['Вера Учебная','—','Нет записи'],
  ['Илья Примеров','01.12.1998 · 02.12.1998','Расходятся']
]);
assert.deepEqual(birthAsk('когда все родились?').table,dates.table);
assert.deepEqual(birthAsk('а у второго?',dates).table.rows,[dates.table.rows[1]]);
assert.deepEqual(birthAsk('Кто родился 29.02.2000?').table.rows,[dates.table.rows[0]]);
assert.deepEqual(birthAsk('Кто родился в 1994?').table.rows,[dates.table.rows[1]]);
assert.match(birthAsk('где родилась Анна Примерова?').text.join(' '),/Учебный город/u);
assert.match(birthAsk('Кто родился 30.02.2000?').text.join(' '),/Проверь дату/u);
console.log('PASS — exact calculations, context, graph counts, source excerpts and follow-up tables');
