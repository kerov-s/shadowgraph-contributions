const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {features, intentVector, softmax, classify} = require('../public/synapse.js');
const {train, test} = require('./synapse-examples.json');

const labels = Object.keys(train);
const examples = labels.flatMap((name, label) => train[name].map(text => ({text, label})));
const counts = new Map();
for (const {text} of examples) {
  for (const token of features(text)) counts.set(token, (counts.get(token)||0)+1);
}
const tokens = [...counts.keys()].sort();
const vocabulary = Object.fromEntries(tokens.map((token,index) => [token,index]));
const idf = tokens.map(token => 1+Math.log((examples.length+1)/(counts.get(token)+1)));
const samples = examples.map(({text,label}) => ({label, vector:intentVector(text,vocabulary,idf)}));
const classes = labels.map(name => ({name,bias:0,weights:new Float64Array(tokens.length)}));
const regularization = .0018;

for (let epoch=0;epoch<520;epoch++) {
  const gradients = classes.map(() => ({bias:0,weights:new Float64Array(tokens.length)}));
  for (const {label,vector} of samples) {
    const probabilities = softmax(classes.map(({bias,weights}) =>
      vector.reduce((sum,[index,value]) => sum+weights[index]*value,bias)));
    for (const [index,modelClass] of gradients.entries()) {
      const error = probabilities[index]-Number(index===label);
      modelClass.bias += error;
      for (const [feature,value] of vector) modelClass.weights[feature] += error*value;
    }
  }
  const rate = 1.6/(1+epoch/350);
  for (const [index,modelClass] of classes.entries()) {
    const gradient=gradients[index];
    modelClass.bias -= rate*gradient.bias/samples.length;
    for (let feature=0;feature<tokens.length;feature++) {
      modelClass.weights[feature] -= rate*(gradient.weights[feature]/samples.length+regularization*modelClass.weights[feature]);
    }
  }
}

const round = value => Math.round(value*100000)/100000;
const model = {version:2,threshold:.37,margin:.085,vocabulary,idf:idf.map(round),
  classes:classes.map(({name,bias,weights}) => ({name,bias:round(bias),weights:Array.from(weights,round)}))};
const checks = Object.entries(test).flatMap(([expected,questions]) =>
  questions.map(question=>({question,expected,actual:classify(question,model)?.name||'other'})));
const missed = checks.filter(result => result.actual!==result.expected);
const correct = checks.length-missed.length;
assert(correct/checks.length>=.80, JSON.stringify(missed));
assert.equal(classify('сводка',model)?.name,'overview');
assert.equal(classify('связи',model)?.name,'connections');
assert.equal(classify('Как приготовить оладьи с яблоками?',model),null);
const filename = path.join(__dirname,'../public/synapse-model.json');
fs.writeFileSync(filename,JSON.stringify(model)+'\n');
console.log(JSON.stringify({training:examples.length,evaluation:checks.length,correct,missed}));
