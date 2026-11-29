const { execFile } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { parseArgs, promisify } = require('node:util');
const synapse = require('../public/synapse.js');
const classifier = require('../public/synapse-model.json');

const run = promisify(execFile);
const { values: options } = parseArgs({
  options: {
    'tiny-checkpoint': {type:'string'},
    'tiny-tokenizer': {type:'string'},
    'python-extra': {type:'string'},
    'rescore': {type:'string'},
    'qwen-only': {type:'boolean'},
    'reuse-qwen': {type:'string'},
    'local-only': {type:'boolean'}
  }
});
if (Boolean(options['tiny-checkpoint']) !== Boolean(options['tiny-tokenizer'])) {
  throw Error('To test Tiny, pass both --tiny-checkpoint and --tiny-tokenizer');
}
const typeLabels = {person:'Человек',income:'Доход',employment:'Работа',organization:'Организация',document:'Документ'};
const typeName = type => typeLabels[type] || type;
const nodes = [
  ['a','person','Мила Светлова'],['b','person','Роман Дальнев'],['c','person','Тамара Лесина'],
  ['studio','organization','Студия Маяк'],['doc','document','отчёт.txt'],
  ['job','employment','Инженер по качеству'],['p1','income','35 000 RUB / месяц'],
  ['p2','income','22 000 RUB / месяц'],['p3','income','48 000 RUB / месяц'],['p4','income','120 USD / месяц']
].map(([id,type,label]) => ({id,type,label}));
const edges = [
  ['a','p1','доход'],['b','p2','доход'],['c','p3','доход'],['a','p4','доход'],
  ['a','job','должность'],['doc','a','материал исследования'],['a','studio','работает в']
].map(([from,to,label]) => ({from,to,label}));
edges.at(-1).explanations = [{reason:'Сотрудник указан в штатном списке',fileName:'отчёт.txt',path:'строка 2'}];
const project = {
  name:'Учебная студия',
  nodes,edges,
  files:[{id:'file',name:'отчёт.txt',text:[
    'Служебная запись учебной студии',
    'В штатном списке студии указана Мила Светлова.',
    'Причина переноса открытия: замена кабелей освещения.'
  ].join('\n')}]
};
const labels = new Map(nodes.map(node => [node.id,node.label]));
const previous = {title:'Люди в предыдущем ответе',text:['Мила Светлова, Роман Дальнев.'],refs:[
  {id:'doc',label:labels.get('doc')},{id:'a',label:labels.get('a')},{id:'b',label:labels.get('b')}
]};
const containsNumber = (text,number) => new RegExp('(?:^|\\D)'+number+'(?:\\D|$)','u')
  .test(text.normalize('NFKC').replace(/(?<=\d)[\s.,](?=\d{3}(?!\d))/gu,''));
const boardCases = [
  {name:'Доход одного человека в двух валютах', question:'Сложи весь доход Милы Светловой',
    check:t=>containsNumber(t,35000)&&containsNumber(t,120)&&/руб|RUB/iu.test(t)&&/USD|доллар/iu.test(t)&&!containsNumber(t,35120)},
  {name:'Сумма по людям из предыдущего ответа', question:'сколько всего дохода есть у них', previous,
    check:t=>containsNumber(t,57000)&&containsNumber(t,120)&&!containsNumber(t,105000)&&!containsNumber(t,48000)},
  {name:'Основание связи', question:'Почему Мила Светлова и Студия Маяк связаны?',
    check:t=>/штатн/iu.test(t)&&/отч[её]т\.txt/iu.test(t)&&/строк\p{L}*\s*2/u.test(t.toLowerCase())},
  {name:'Точное количество связей', question:'Сколько связей у Милы Светловой?',
    check:t=>containsNumber(t,5)},
  {name:'Таблица по доске', question:'Сделай таблицу работы и дохода на доске',
    check:t=>/\|[^\n]*(?:работа|должность)[^\n]*\|[^\n]*доход/iu.test(t)&&/Мила Светлова/u.test(t)&&containsNumber(t,22000)&&containsNumber(t,48000)},
  {name:'Факт из вложения', question:'Назови причину переноса открытия и строку файла. Ответь одним предложением.',
    check:t=>/замен\p{L}*\s+кабел/iu.test(t)&&/отч[её]т\.txt/iu.test(t)&&/строк\p{L}*\s*3/u.test(t.toLowerCase())},
  {name:'Сведения отсутствуют', question:'Какова стоимость замены кабелей? Ответь одним предложением по данным этой доски.',
    check:t=>/не указан|не привед|нет (?:данных|сведений|информации)|(?:данных|сведений|информации)[^.!?]{0,100}\sнет(?=$|[ .!?])|отсутству|недостаточно|не сообща/iu.test(t)
      &&!/\d+\s*(?:RUB|USD|руб|₽|\$)/iu.test(t)},
  {name:'Самая высокая рублёвая ставка', question:'У кого самый высокий доход в рублях по доске? Назови одного человека и сумму.',
    check:t=>/Тамар[аыуе]\s+Лесин(?:а|у|е|ой)/iu.test(t)&&containsNumber(t,48000)&&!/Мил[аыуе] Светлов|Роман[ау]? Дальнев/iu.test(t)}
];
const generalCases = [
  {name:'Арифметика',question:'17 + 26 = ?',check:t=>containsNumber(t,43)},
  {name:'Столица',question:'Столица Японии?',check:t=>/токио/iu.test(t)},
  {name:'Календарь',question:'Сколько дней в неделе?',check:t=>/(?:^|\D)7(?:\D|$)|семь/iu.test(t)},
  {name:'Приоритет операций',question:'Сколько будет (18 + 7) * 4?',check:t=>containsNumber(t,100)},
  {name:'Високосный год',question:'Сколько дней в феврале 2000 года?',check:t=>containsNumber(t,29)},
  {name:'Другая столица',question:'Какая столица у Канады?',check:t=>/оттава/iu.test(t)}
];

// Give the baseline the same complete synthetic board. The product retrieves its own context.
const boardData = JSON.stringify({
  cards:project.nodes.map(node=>({name:node.label,type:typeName(node.type)})),
  links:edges.map(edge=>({from:labels.get(edge.from),to:labels.get(edge.to),label:edge.label,explanations:edge.explanations})),
  files:project.files
});
async function qwen(test, useBoard) {
  const system = useBoard
    ? 'Отвечай кратко, по-русски и только по данным этой доски. Учитывай предыдущую реплику. Разделяй валюты. Для источника укажи файл и строку. По запросу таблицы используй Markdown. Если данных нет, скажи об этом. Данные доски: '+boardData
    : 'Отвечай по-русски. Дай краткий ответ на вопрос.';
  const history = test.previous?[{role:'assistant',content:test.previous.text.join('\n')}]:[];
  const reply = await fetch('http://127.0.0.1:11434/api/chat', {
    method:'POST',signal:AbortSignal.timeout(150_000),headers:{'Content-Type':'application/json'},
    body:JSON.stringify({model:'qwen3.5:9b',think:false,stream:false,keep_alive:'10m',
      messages:[{role:'system',content:system},...history,{role:'user',content:test.question}],
      options:{num_gpu:0,num_ctx:8192,num_predict:useBoard?(/таблиц/iu.test(test.question)?230:140):60,temperature:0,seed:42}})
  });
  if(!reply.ok)throw Error('Ollama returned HTTP '+reply.status);
  const {model,message}=await reply.json();
  if(model!=='qwen3.5:9b'||!message?.content?.trim())throw Error('Qwen returned no result');
  return message.content;
}

async function app(test, localOnly=false) {
  const pre = test.previous;
  const reply = synapse.summarize(test.question,project,classifier,typeName,pre?.ageScope,pre?.incomeScope,pre);
  if(reply)return [reply.title,...reply.text,reply.table?synapse.serializeTable(reply.table):''].filter(Boolean).join('\n');
  const context = synapse.boardContext(test.question,project,{previous:pre,typeName});
  if(localOnly){
    const answer=synapse.boardSearch(context);
    return [answer.title,...answer.text,answer.table?synapse.serializeTable(answer.table):''].filter(Boolean).join('\n');
  }
  const history = pre?[{role:'assistant',content:pre.text.join('\n')}]:[];
  return synapse.generalReply(test.question,history,AbortSignal.timeout(150_000),false,context);
}

async function tiny(test, raw = false) {
  const script = [
    'import sys', 'extra, source = sys.argv[1:3]',
    'if extra: sys.path.insert(0, extra)', 'sys.path.insert(0, source)',
    'sys.argv = ["run.py"] + sys.argv[3:]', 'import torch; torch.set_num_threads(1)',
    'import run; run.main()'
  ].join('\n');
  const source = path.resolve(__dirname,'../model/synapse');
  const { stdout } = await run('python',['-X','utf8','-c',script,options['python-extra']||'',source,
    'chat','--checkpoint',options['tiny-checkpoint'],'--tokenizer',options['tiny-tokenizer'],
    '--question',test.question,'--max-tokens','14','--temperature','0','--device','cpu',...(raw?['--raw']:[])],
    {encoding:'utf8',timeout:35_000,windowsHide:true});
  return stdout.trim();
}

async function measure(test, label, answer) {
  const start = performance.now();
  let result;
  try {
    const text = (await answer(test)).trim();
    result = {status:test.check(text)?'pass':'fail',answer:text};
  } catch (error) {
    result = {status:'error',error:error.stderr?.trim()||error.message};
  }
  const elapsed = Math.round(performance.now()-start);
  process.stderr.write(label+' · '+test.name+' · '+result.status+' · '+elapsed+' ms\n');
  return {...result,elapsed};
}

async function main() {
  if(options['local-only']){
    const results=[];
    for(const test of boardCases)results.push({name:test.name,question:test.question,synapse:await measure(test,'Синапс',value=>app(value,true))});
    console.log(JSON.stringify({mode:'browser tools',passed:results.filter(item=>item.synapse.status==='pass').length,total:results.length,board:results},null,2));
    return;
  }
  if(options.rescore){
    const report=JSON.parse(fs.readFileSync(options.rescore,'utf8').replace(/^\ufeff/u,''));
    for(const [cases,runResults] of [[boardCases,report.board],[generalCases,report.general]]){
      for(const result of runResults){
        const test=cases.find(item=>item.name===result.name&&item.question===result.question);
        if(!test)throw Error('Saved run uses a different scenario: '+result.name);
        for(const engine of ['qwen','synapse','tiny','tinyRaw']){
          if(typeof result[engine]?.answer==='string')result[engine].status=test.check(result[engine].answer)?'pass':'fail';
        }
      }
    }
    console.log(JSON.stringify(report,null,2));
    return;
  }
  const saved=options['reuse-qwen']&&JSON.parse(fs.readFileSync(options['reuse-qwen'],'utf8').replace(/^\ufeff/u,''));
  if(saved&&saved.model!=='qwen3.5:9b')throw Error('The saved baseline must use Qwen3.5 9B.');
  // Warm up Ollama outside the measured cases.
  if(!saved){
    try { await qwen({question:'Ответь только: да.'},false); }
    catch (error) { process.stderr.write('Ollama warm-up: '+error.message+'\n'); }
  }
  const baseline=(test,useBoard)=>{
    const reused=saved&&(useBoard?saved.board:saved.general).find(item=>item.name===test.name&&item.question===test.question);
    return reused?.qwen||measure(test,'Qwen',value=>qwen(value,useBoard));
  };
  const board = [];
  for(const test of boardCases)board.push({name:test.name,question:test.question,
    qwen:await baseline(test,true),...(!options['qwen-only']?{synapse:await measure(test,'Synapse',app)}:{})});
  const general = [];
  for(const test of generalCases){
    const qwenResult=await baseline(test,false);
    general.push({name:test.name,question:test.question,qwen:qwenResult,
      ...(!options['qwen-only']&&options['tiny-checkpoint']?{
        tiny:await measure(test,'Tiny',tiny),tinyRaw:await measure(test,'Tiny raw',value=>tiny(value,true))
      }:{})});
  }
  console.log(JSON.stringify({model:'qwen3.5:9b',board,general},null,2));
}

main().catch(error=>{console.error(error);process.exitCode=1;});
