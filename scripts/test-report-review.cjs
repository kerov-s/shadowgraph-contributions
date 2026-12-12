const assert = require('node:assert/strict');
const review = require('../public/report-review.js');

assert.deepEqual(review({nodes:[], edges:[], files:[]}).issues, []);
const project = {
  nodes:[
    {id:'a',label:'Офис А',type:'note',fileId:'lost'},
    {id:'b',label:'офис  а ',type:'note',evidence:[{fileId:'file'}]},
    {id:'c',label:'Офис А',type:'address',review:'doubtful'}
  ],
  edges:[
    {from:'a',to:'b',explanations:[{fileId:'lost'}]},
    {from:'b',to:'missing',review:'error',explanations:[{reason:'Описание'}]},
    {from:'c',to:'c',explanations:[{evidence:[{fileId:'file'}]}]}
  ],
  files:[{id:'file'}]
};
const snapshot=structuredClone(project);
const audit=review(project);
assert.deepEqual(project,snapshot);
assert.equal(audit.backed,1);
assert.equal(audit.grounded,2);
assert.equal(audit.isolated,1);
assert.deepEqual(audit.issues.filter(row=>row.reason.includes('Совпадает')).map(row=>row.ref),['N2']);
for(const label of ['Файл недоступен','Файл основания недоступен','Сомнительная карточка','Нет одной из карточек','Отмечена ошибка','Не записано основание']){
  assert(audit.issues.some(row=>row.reason===label),label);
}
project.files.push({id:'lost'});
assert.equal(review(project).backed,2);
assert.equal(review(project).grounded,3);
assert.equal(review(project).issues.length,audit.issues.length-3);
console.log('Report checks passed');
