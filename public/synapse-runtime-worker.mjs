import { env, InferenceSession, Tensor } from './vendor/synapse/ort.wasm.min.mjs';
import { Tokenizer } from './vendor/synapse/tokenizers.mjs';

env.wasm.wasmPaths = new URL('./vendor/synapse/', import.meta.url).href;
env.wasm.numThreads = 1;

const loaders = new Map();
const embeddings = new Map();

async function json(url) {
  const reply = await fetch(url, { credentials: 'omit', referrerPolicy: 'no-referrer' });
  if (!reply.ok) throw Error('Local model asset unavailable');
  return reply.json();
}

function load(kind) {
  if (!loaders.has(kind)) {
    const embedding = kind === 'embedding';
    const base = new URL('./synapse-models/' + kind + '/', import.meta.url);
    const asset = name => {
      const url = new URL(name, base);
      if (!embedding) url.search = new URL(import.meta.url).search;
      return url;
    };
    const ready = Promise.all([
      InferenceSession.create(asset(embedding ? 'embedding.onnx' : 'synapse.onnx').href, { executionProviders: ['wasm'] }),
      json(asset('tokenizer.json')),
      json(asset(embedding ? 'tokenizer_config.json' : 'model.json'))
    ]).then(([session, config, metadata]) => ({ session, tokenizer: new Tokenizer(config, embedding ? metadata : {}), metadata }))
      .catch(error => { loaders.delete(kind); throw error; });
    loaders.set(kind, ready);
  }
  return loaders.get(kind);
}

const intTensor = (values, dimensions) => new Tensor('int64', BigInt64Array.from(values, BigInt), dimensions);

async function embed(texts, { session, tokenizer }) {
  const rows = texts.map(text => tokenizer.encode(text).ids.slice(0, 128));
  const width = Math.max(...rows.map(row => row.length));
  const ids = [], masks = [];
  const pad = tokenizer.token_to_id('<pad>') ?? 0;
  for (const row of rows) {
    for (let position = 0; position < width; position++) {
      ids.push(row[position] ?? pad);
      masks.push(Number(position < row.length));
    }
  }
  const { last_hidden_state: hidden } = await session.run({
    input_ids: intTensor(ids, [rows.length, width]), attention_mask: intTensor(masks, [rows.length, width])
  });
  const dimension = hidden.dims[2];
  return rows.map((row, index) => {
    const vector = new Float32Array(dimension);
    for (let token = 0; token < row.length; token++) {
      const offset = (index * width + token) * dimension;
      for (let channel = 0; channel < dimension; channel++) vector[channel] += hidden.data[offset + channel];
    }
    const norm = Math.hypot(...vector) || 1;
    return vector.map(value => value / norm);
  });
}

async function search({ question, documents }) {
  const model = await load('embedding');
  const [query] = await embed([question], model);
  const missing = [...new Set(documents)].filter(text => !embeddings.has(text));
  for (let offset = 0; offset < missing.length; offset += 12) {
    const batch = missing.slice(offset, offset + 12), vectors = await embed(batch, model);
    for (const [index, text] of batch.entries()) embeddings.set(text, vectors[index]);
  }
  const scored = documents.map((text, index) => {
    const vector = embeddings.get(text);
    return { index, score: query.reduce((sum, value, channel) => sum + value * vector[channel], 0) };
  }).sort((a, b) => b.score - a.score).slice(0, 6);
  while (embeddings.size > 480) embeddings.delete(embeddings.keys().next().value);
  return scored;
}

async function draft(context) {
  const { session, tokenizer, metadata } = await load('small');
  const encode = value => tokenizer.encode(value, { add_special_tokens: false }).ids
    .filter(id => id >= 7 && id < metadata.tokenizerSize);
  const system = encode(metadata.system);
  const prompt = encode(JSON.stringify(context));
  const maxTokens = 38;
  const available = metadata.context - system.length - maxTokens - 6;
  if (prompt.length > available) return '';
  let input = [1, 4, ...system, 2, 5, ...prompt, 2, 6];
  const states = {};
  for (let layer = 0; layer < metadata.layers; layer++) {
    for (const kind of ['key', 'value']) states['past_' + kind + '_' + layer] =
      new Tensor('float32', new Float32Array(0), [1, metadata.kvHeads, 0, metadata.headWidth]);
  }
  const output = [];
  for (let step = 0; step < maxTokens; step++) {
    const result = await session.run({ tokens: intTensor(input, [1, input.length]), ...states });
    const logits = result.logits.data;
    let token = 2;
    for (let id = 7; id < metadata.tokenizerSize; id++) if (logits[id] > logits[token]) token = id;
    if (token === 2) break;
    output.push(token);
    if (output.length >= 8 && output.slice(-4).every((id, index) => id === output[output.length - 8 + index])) break;
    for (const name of Object.keys(states)) states[name] = result[name.replace('past_', 'present_')];
    input = [token];
  }
  return tokenizer.decode(output, { skip_special_tokens: true }).trim();
}

self.addEventListener('message', async ({ data }) => {
  try {
    let result;
    if (data.kind === 'chat') {
      const { chat } = await import('./synapse-general.mjs');
      result = await chat(data.payload, stage => self.postMessage({ id: data.id, stage }),
        text => self.postMessage({ id: data.id, text }));
    } else result = data.kind === 'search' ? await search(data.payload) : await draft(data.payload);
    self.postMessage({ id: data.id, result });
  } catch (error) {
    self.postMessage({ id: data.id, error: String(error?.message || error) });
  }
});
