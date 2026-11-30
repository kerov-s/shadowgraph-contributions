import { InferenceSession, Tensor } from './vendor/synapse/ort.wasm.min.mjs';
import { Tokenizer } from './vendor/synapse/tokenizers.mjs';

const revision = '22942cb7d7ba4cc81bb4673549ca4d4614469b5e';
const assets = `https://huggingface.co/onnx-community/Qwen2.5-0.5B-Instruct/resolve/${revision}/`;
const download = { credentials: 'omit', referrerPolicy: 'no-referrer' };
const endOfText = 151643, startMessage = 151644, endMessage = 151645;
const cacheKeys = Array.from({ length: 24 }, (_, layer) => [`${layer}.key`, `${layer}.value`]).flat();
const tensor = values => new Tensor('int64', BigInt64Array.from(values, BigInt), [1, values.length]);
let readiness;

async function asset(name) {
  const url = assets + name;
  const cache = await globalThis.caches?.open('shadowgraph-synapse-chat-' + revision).catch(() => null);
  const response = await cache?.match(url).catch(() => null);
  if (response) return response;
  const fresh = await fetch(url, download);
  if (!fresh.ok) throw Error('Не удалось загрузить файлы модели.');
  cache?.put(url, fresh.clone()).catch(() => {});
  return fresh;
}

function load(progress) {
  if (!readiness) {
    progress('Загружаю браузерную модель · 520 МБ');
    readiness = Promise.all([
      asset('onnx/model_int8.onnx').then(async response => {
        const bytes = await response.arrayBuffer();
        if (bytes.byteLength !== 512096557) throw Error('Получен неполный файл модели.');
        progress('Подготавливаю модель на устройстве');
        return InferenceSession.create(bytes, { executionProviders: ['wasm'] });
      }),
      asset('tokenizer.json').then(response => response.json()),
      asset('tokenizer_config.json').then(response => response.json())
    ]).then(([session, config, metadata]) => ({ session, tokenizer: new Tokenizer(config, metadata) }))
      .catch(error => { readiness = null; throw error; });
  }
  return readiness;
}

const system = 'Ты Синапс, помощник в SHADOWGRAPH. Отвечай на языке вопроса, кратко и конкретно. Ты можешь объяснять, писать и проверять обычный код, работать с текстом и составлять таблицы. Оформляй таблицы в Markdown. Если нужны актуальные сведения или исходные данные, попроси их. Избегай инструкций по причинению вреда, оружию, опасным биологическим агентам и взлому.';

export async function chat({ question, history, code }, progress, onText) {
  const { session, tokenizer } = await load(progress);
  progress('Готовлю ответ на устройстве');
  const encode = text => tokenizer.encode(text, { add_special_tokens: false }).ids;
  const body = text => encode(text.replace(/<\|(?:im_start|im_end|endoftext)\|>/gu, ''));
  const wrap = (role, ids) => [startMessage, ...encode(role + '\n'), ...ids, endMessage, ...encode('\n')];
  const start = wrap('system', body(system));
  const ask = wrap('user', body(question));
  const reply = [startMessage, ...encode('assistant\n')];
  let budget = 1024 - start.length - ask.length - reply.length;
  if (budget < 0) throw Error('Вопрос слишком длинный для браузерной модели.');
  const context = [];
  for (let i = history.length - 2; i >= 0; i -= 2) {
    const user = history[i], assistant = history[i + 1];
    if (user.role !== 'user' || assistant.role !== 'assistant') break;
    const pair = [...wrap('user', body(user.content)), ...wrap('assistant', body(assistant.content))];
    if (pair.length > budget) break;
    context.unshift(...pair);
    budget -= pair.length;
  }
  let input = [...start, ...context, ...ask, ...reply], past = 0;
  const states = Object.fromEntries(cacheKeys.map(key => ['past_key_values.' + key,
    new Tensor('float32', new Float32Array(0), [1, 2, 0, 64])]));
  const output = [];
  const decode = () => tokenizer.decode(output, { skip_special_tokens: true }).trim();
  try {
    for (let step = 0; step < (code ? 320 : 224); step++) {
      const length = past + input.length;
      const prediction = await session.run({ ...states, input_ids: tensor(input),
        position_ids: tensor(input.map((_, position) => past + position)), attention_mask: tensor(Array(length).fill(1)) });
      for (const key of cacheKeys) {
        states['past_key_values.' + key].dispose();
        states['past_key_values.' + key] = prediction['present.' + key];
      }
      const { logits } = prediction, values = logits.data, width = logits.dims.at(-1);
      let token = endMessage, best = values[values.length - width + token];
      for (let i = 0; i <= endOfText; i++) {
        const value = values[values.length - width + i];
        if (value > best) { token = i; best = value; }
      }
      logits.dispose();
      if (token === endMessage || token === endOfText) break;
      output.push(token);
      if (output.length >= 24 && output.slice(-12).every((id, index) => id === output[output.length - 24 + index])) break;
      if (step % 6 === 5) onText(decode());
      input = [token];
      past = length;
    }
    return decode();
  } finally {
    for (const state of Object.values(states)) state.dispose();
  }
}
