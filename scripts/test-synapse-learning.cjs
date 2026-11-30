const assert = require('node:assert/strict');
const synapse = require('../public/synapse.js');

const question = 'Платёжные данные Рената Орлова';
assert.equal(synapse.correctionIntent('Нет, я про доход.'), 'income');
assert.equal(synapse.correctionIntent('Это вопрос об источниках'), 'sources');
assert.equal(synapse.correctionIntent('Что известно о доходах?'), null);
const learned = synapse.learnQuestion(null, question, 'income');
assert.equal(synapse.learnedQuestion(learned, 'Покажи платёжные данные Рената Орлова'), 'income');
assert.equal(synapse.learnedQuestion(learned, 'Платёжные данные Рената Орлову'), 'income');
assert.equal(synapse.learnedQuestion(learned, 'Источники по торговым договорам'), null);
assert.equal(synapse.learnedQuestion(null, question), null);
assert.equal(synapse.learnQuestion(learned, question, '__proto__'), null);
assert(!JSON.stringify(learned).includes('Орлов'));

const revised = synapse.learnQuestion(learned, question, 'sources');
assert.equal(revised.examples.length, 1);
assert.equal(synapse.learnedQuestion(revised, question), 'sources');
assert.deepEqual(synapse.learningExamples({version: 1, examples: [
  {type: 'income', signature: [1, 2, 3, 'invalid']}, null
]}), []);

const project = {
  name: 'Проверка',
  nodes: [
    {id: 'person', type: 'person', label: 'Ренат Орлов'},
    {id: 'income', type: 'income', label: '57 000 RUB / месяц'},
    {id: 'job', type: 'employment', label: 'Инженер'}
  ],
  edges: [
    {from: 'person', to: 'income', label: 'Доход'},
    {from: 'person', to: 'job', label: 'Должность'}
  ],
  files: [{id: 'source', name: 'ведомость.txt'}]
};
const answer = type => synapse.summarize(question, project, null, value => value, null, null, null, {learned: type});
assert.equal(answer('income').title, 'Доход по доске');
assert(answer('income').text.some(line => line.includes('57 000 RUB')));
assert.equal(answer('employment').title, 'Работа по доске');
assert.equal(answer('sources').title, 'Прикреплённые источники');
console.log('PASS — corrections, similar questions, revised labels, privacy and board facts');
