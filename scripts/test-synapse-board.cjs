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
const dated = ask('Какой доход у Анны Примеровой в 2023 году?');
assert.deepEqual(dated.table.rows,[['Анна Примерова','40 000 RUB / месяц · 2022–2024']]);
assert.deepEqual(ask('А в 2021?',dated).table.rows,[['Анна Примерова','32 000 RUB / месяц · 2020–2022']]);
assert.match(ask('А за 2025?',dated).text.join(' '),/явно указанным периодом/u);
assert.equal(synapse.hasBoardScope('А в 2021?',dated),true);
assert.match(ask('А у второго какой был доход?',list).text.join(' '),/Борис Тестов.*52 000/su);
const history={...project,nodes:[...nodes,
  {id:'j2',type:'employment',label:'Аналитик · 2021–2023'},
  {id:'j3',type:'employment',label:'Инженер · 2024'},
  {id:'j4',type:'employment',label:'Руководитель · 2023'},
  {id:'c2',type:'organization',label:'Другой центр'}
],edges:[...edges,
  {from:'a',to:'j2',label:'должность'}, {from:'j2',to:'c',label:'работает в'},
  {from:'b',to:'j3',label:'должность'}, {from:'j3',to:'c',label:'работает в'},
  {from:'b',to:'j4',label:'должность'}, {from:'j4',to:'c2',label:'работает в'}
]};
const companyAsk=(q,previous)=>synapse.summarize(q,history,model,String,null,null,previous,{selectedIds:['c']});
const past=companyAsk('Кто работал в этой компании в 2023 году?');
assert.deepEqual(past.table.rows,[['Анна Примерова','Аналитик · 2021–2023 · Учебный центр']]);
assert.deepEqual(companyAsk('Кто работал в Учебном центре в 2023 году?').table.rows,past.table.rows);
assert.match(companyAsk('Кто работал в неизвестной компании в 2023 году?').title,/Уточни организацию/u);
assert.deepEqual(companyAsk('А за 2024?',past).table.rows,[['Борис Тестов','Инженер · 2024 · Учебный центр']]);
assert(past.table.rowRefs[0].some(ref=>ref.id==='j2'));
assert(!past.table.rowRefs[0].some(ref=>ref.id==='j1'));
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
assert.equal(synapse.quickReply('какая ты модель').title,'Синапс 3.0');
assert.match(synapse.quickReply('Сколько будет (18 + 7) × 4?').text[0],/=\s*100$/u);
assert.match(synapse.quickReply('вычисли 8 - 4 - 2').text[0],/=\s*2$/u);
assert.match(synapse.quickReply('посчитай 1,5 * 2').text[0],/=\s*3$/u);
assert.equal(synapse.quickReply('17 / 0').title,'Деление на ноль');
assert.equal(synapse.quickReply('2 + alert(1)'),null);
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
const topology={nodes:[
  {id:'a',label:'Иван Речной',type:'person',review:'confirmed',detail:'Дата рождения: 1994-04-14'},
  {id:'b',label:'Студия Маяк',type:'organization',review:'confirmed'},
  {id:'c',label:'Ольга Лесная',type:'person',review:'unreviewed'},
  {id:'d',label:'2000-04-01',type:'date',review:'confirmed'},
  {id:'e',label:'1984-04-01',type:'date',review:'doubtful'}
],edges:[
  {from:'a',to:'b',label:'работает в',review:'confirmed'},
  {from:'b',to:'c',label:'партнёр',review:'confirmed'},
  {from:'a',to:'e',label:'дата события',review:'unreviewed'},
  {from:'c',to:'d',label:'дата рождения',review:'confirmed'}
],files:[{id:'f',name:'протокол.txt',text:'Раздел о поставке.\nЛот B2, деталь Кассиопея.\nПоставка упомянута в журнале.\nКассиопея и поставка проверены по акту.'}]};
const graphAsk=q=>synapse.summarize(q,topology,model,String);
const shortest=graphAsk('Кратчайший путь между Ivan Rechnoy и Ольга Лесная по подтверждённым связям');
assert.equal(shortest.table.rows.length,2);
assert.equal(shortest.table.rows[0][2],'Студия Маяк');
assert.equal(graphAsk('Сколько подтверждённых людей?').text[0],'person · карточек: 1.');
assert.deepEqual(graphAsk('Покажи сомнительные карточки').table.rows.map(row=>row[0]),['1984-04-01']);
assert.equal(graphAsk('Найди мостики между группами').table.rows[0][0],'Студия Маяк');
assert.match(graphAsk('Что стоит проверить?').table.rows.flat().join(' '),/раньше даты рождения/u);
assert.equal(synapse.boardContext('Что известно про Иван Речней?',topology).records[0].id,'a');
assert.equal(synapse.boardContext('Кассиопея поставка',topology).materials[0].position,4);
assert.equal(synapse.classify('сводка',model).name,'overview');
assert.equal(synapse.classify('связи',model).name,'connections');
const narrative={entities:[
  {key:'p',type:'person',label:'Иван Речной',evidence:[{path:'строка 1'}]},
  {key:'o',type:'organization',label:'Студия Маяк',evidence:[{path:'строка 2'}]}
],relations:[]};
synapse.annotateNarrative('Иван Речной выступил на встрече.\nОн работает в Студия Маяк. Слухов о других работах нет.',narrative,'отчёт.txt');
assert.deepEqual(narrative.relations.map(({from,to,label,label64})=>[from,to,label,label64.path]),[['p','o','работает в','строка 2']]);
const grounded=synapse.localDraftInput('Покажи дату',synapse.boardContext('Иван Речной',topology));
assert.equal(synapse.groundedDraft('Иван Речной родился в 2003 году.',grounded),'');

const careerFixture={nodes:[
  {id:'a',type:'person',label:'Вера Ветрова'},
  {id:'b',type:'person',label:'Иван Ветров'},
  ...['Студия Луч','Бюро Маяк'].map((label,i)=>({id:'org'+i,label,type:'organization',review:'confirmed'})),
  ...[2024,2025].map((year,i)=>({id:'job'+i,type:'employment',review:'confirmed',label:'Аналитик · '+year})),
  ...[2024,2025,2026].map((year,i)=>({id:'pay'+i,type:'income',review:'confirmed',
    finance:{amount:50000+i*6500,currency:'RUB',period:'месяц',when:String(year)},label:(50000+i*6500)+' RUB / месяц · '+year})),
  {id:'dup',type:'income',review:'confirmed',label:'50000 RUB / месяц · 2024'},
  {id:'doubt',type:'income',review:'doubtful',label:'90000 RUB / месяц · 2025'},
  {id:'other',type:'income',review:'confirmed',label:'80000 RUB / месяц · 2024'}
],edges:[
  ...['job0','job1','pay0','pay1','pay2','dup','doubt'].map(to=>({from:'a',to,label:'связано'})),
  {from:'job0',to:'org0',label:'работает в'}, {from:'job1',to:'org1',label:'работает в'}, {from:'b',to:'other',label:'доход'}
],files:[]};
const careerQuestion='Сравни подтверждённые доходы за 2024 и 2025 годы. Оставь только тех, кто сменил работу.';
const careerCompare=synapse.summarize(careerQuestion,careerFixture,model,String);
assert.equal(careerCompare.table.rows.length,1);
assert.deepEqual(careerCompare.table.rows[0].map(s=>s.replace(/\s/g,'')),
  ['ВераВетрова','СтудияЛуч→БюроМаяк','50000RUB/месяц','56500RUB/месяц','+6500RUB']);
assert.ok(careerCompare.table.rowRefs[0].some(ref=>ref.id==='dup'));
assert.ok(!careerCompare.table.rowRefs[0].some(ref=>ref.id==='doubt'));
const fresh=synapse.summarize('А за 2026?',careerFixture,model,String,null,null,careerCompare);
assert.deepEqual(fresh.careerComparison.years,[2024,2026]);
assert.equal(fresh.table,undefined);
careerFixture.nodes.find(node=>node.id==='pay1').finance.period='год';
const incommensurate=synapse.summarize(careerQuestion,careerFixture,model,String);
assert.equal(incommensurate.table.rows[0].at(-1),'—');
const correctedPerson=synapse.summarize('Какой доход у Веры Ветровой?',careerFixture,model,String,
  null,null,null,{subjectId:'b'});
assert.ok(correctedPerson.refs.some(ref=>ref.id==='other'));
assert.ok(!correctedPerson.refs.some(ref=>ref.id==='pay0'));

const evidence={nodes:[
  {id:'east',type:'organization',label:'Бюро Восток'},
  {id:'north',type:'organization',label:'Студия Север'},
  {id:'a1',type:'address',label:'Лесная улица, 5',review:'confirmed'},
  {id:'a2',type:'address',label:'Лесная улица, 5',review:'confirmed'},
  {id:'opening',type:'event',label:'Открытие офиса',eventDate:'2024-04-09',publicationDate:'2024-05-02'},
  {id:'audit',type:'event',label:'Проверка',eventDate:'2024-07-09'},
],edges:[
  {from:'east',to:'a1',label:'Адрес офиса в 2024',review:'confirmed'},
  {from:'north',to:'a2',label:'Адрес офиса',review:'confirmed'},
],files:[]};
const hypothesis='Бюро Восток и Студия Север работали по одному адресу в 2024 году?';
assert.equal(synapse.summarize(hypothesis,evidence,model,String).title,'Для вывода недостаточно подтверждений');
evidence.edges[1].label='Адрес офиса в 2024';
assert.equal(synapse.summarize(hypothesis,evidence,model,String).title,'Есть подтверждённое совпадение');
evidence.nodes.find(node=>node.id==='a2').label='Садовая улица, 8';
assert.equal(synapse.summarize(hypothesis,evidence,model,String).title,'Подтверждённые адреса расходятся');
const chronology=synapse.summarize('Что происходило с марта по июнь 2024?',evidence,model,String);
assert.deepEqual(chronology.table.rows.map(([date,,kind])=>[date,kind]),
  [['2024-04-09','Событие'],['2024-05-02','Публикация']]);
evidence.history=[{before:structuredClone(evidence)}];
evidence.nodes.find(node=>node.id==='audit').review='confirmed';
evidence.edges.pop();
evidence.files.push({id:'new-file',name:'акт.txt',type:'text/plain'});
const edits=synapse.summarize('Что изменилось с прошлого раза?',evidence,model,String);
assert.deepEqual(edits.table.rows.map(([,action])=>action),['Исправлено','Удалено','Добавлено']);
assert.equal(edits.table.rowRefs[0][0].id,'audit');
console.log('PASS — exact calculations, context, graph counts, source excerpts and follow-up tables');
