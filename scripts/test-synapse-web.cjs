const assert = require('node:assert/strict');
const { webQuery, webReply } = require('../public/synapse.js');

async function main() {
  assert.equal(webQuery('дата рождения всех'), null);
  assert.equal(webQuery('Найди в интернете, почему бывает северное сияние?'), 'почему бывает северное сияние');
  assert.equal(webQuery('Поищи информацию в сети о северном сиянии'), 'северном сиянии');
  assert.equal(webQuery('/web'), '');
  assert.equal(webQuery('А за 2025?', true, 'Научные статьи 2024'), 'Научные статьи 2025');
  assert.equal(webQuery('А за 2025?', false, 'Научные статьи 2024'), null);

  const originalFetch = globalThis.fetch;
  const requests = [];
  globalThis.fetch = async (input, options) => {
    const url = new URL(input);
    requests.push({ url, options });
    if (url.hostname === 'synapse.example') return Response.json({ error: 'unavailable' }, { status: 503 });
    if (url.hostname === 'api.crossref.org') {
      return Response.json({ message: { items: [
        { title: ['Urban heat islands'], DOI: '10.5555/test', 'container-title': ['Research journal'], published: { 'date-parts': [[2024]] } }
      ] } });
    }
    assert.match(url.hostname, /^[a-z]+\.wikipedia\.org$/u);
    return Response.json({ query: { pages: [
      { index: 2, title: 'Другой источник', fullurl: 'https://ru.wikipedia.org/wiki/Other' },
      { index: 1, title: 'Полярное сияние', fullurl: 'https://ru.wikipedia.org/wiki/Aurora', extract: 'Выдержка из источника.' },
      { index: 3, title: 'Некорректная ссылка', fullurl: 'javascript:void(0)' }
    ] } });
  };
  try {
    const answer = await webReply('почему бывает северное сияние', undefined, () => {}, 'https://synapse.example/chat');
    assert.equal(requests[0].url.pathname, '/search');
    assert.deepEqual(JSON.parse(requests[0].options.body), { query: 'почему бывает северное сияние' });
    assert.equal(requests[1].url.searchParams.get('gsrsearch'), 'северное сияние');
    assert.equal(requests[1].url.searchParams.get('origin'), '*');
    assert.deepEqual(answer.webSources.map(source => source.title), ['Полярное сияние', 'Другой источник']);
    assert.equal(answer.webSources[0].excerpt, 'Выдержка из источника.');
    assert.equal(requests[1].options.credentials, 'omit');
    assert.equal(requests[1].options.referrerPolicy, 'no-referrer');
    assert.equal(new URL(answer.webSearchUrl).searchParams.get('q'), 'почему бывает северное сияние');

    const papers = await webReply('scientific studies on urban heat islands');
    assert(papers.webSources.some(source => source.url === 'https://doi.org/10.5555/test'));
    globalThis.fetch = async () => { throw Error('Offline'); };
    const offline = await webReply('северное сияние');
    assert.equal(offline.title, 'Поиск временно недоступен');
    assert(offline.webSearchUrl);
    const controller = new AbortController();
    controller.abort();
    await assert.rejects(webReply('северное сияние', controller.signal), { name: 'AbortError' });

    const { default: worker } = await import('../server/synapse/worker.mjs');
    const origin = 'https://shadowgraph-ux.github.io';
    const env = {
      BRAVE_SEARCH_API_KEY: 'test-token',
      SYNAPSE_ALLOWED_ORIGINS: origin,
      SYNAPSE_LIMIT: { limit: async ({ key }) => ({ success: key === 'search:192.0.2.1' }) }
    };
    const request = (body, requestOrigin = origin) => new Request('https://synapse.example/search', {
      method: 'POST', headers: { 'Content-Type': 'application/json', Origin: requestOrigin, 'CF-Connecting-IP': '192.0.2.1' },
      body: JSON.stringify(body)
    });
    assert.equal((await worker.fetch(request({ query: 'Aurora' }, 'https://other.example'), env)).status, 403);
    assert.equal((await worker.fetch(request({ query: 'Aurora', history: [] }), env)).status, 400);
    globalThis.fetch = async (url, options) => {
      assert.equal(url.hostname, 'api.search.brave.com');
      assert.equal(url.searchParams.get('q'), 'Aurora');
      assert.equal(options.headers['X-Subscription-Token'], 'test-token');
      return Response.json({ web: { results: [{ title: 'Aurora', url: 'https://example.com/aurora', description: 'Source excerpt' }] } });
    };
    const search = await worker.fetch(request({ query: 'Aurora' }), env);
    assert.equal(search.status, 200);
    assert.equal(search.headers.get('Access-Control-Allow-Origin'), origin);
    assert.deepEqual(await search.json(), { results: [{ title: 'Aurora', url: 'https://example.com/aurora', excerpt: 'Source excerpt' }] });
    const history = Array.from({ length: 8 }, (_, i) => ({ role: i % 2 ? 'assistant' : 'user', content: String(i) }));
    const chat = body => new Request('https://synapse.example/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json', Origin: origin, 'CF-Connecting-IP': '192.0.2.1' },
      body: JSON.stringify(body)
    });
    const chatEnv = {...env,SYNAPSE_LIMIT:{limit:async()=>({success:true})},AI:{run:async (model,options)=>{
      assert.equal(model,'@cf/openai/gpt-oss-120b');
      assert.equal(options.messages.length,10);
      assert.match(options.messages[0].content,/Синапс 3\.0/u);
      return {choices:[{message:{content:'<think>Скрытый текст</think>Готовый ответ.',reasoning_content:'Закрытый этап'}}]};
    }}};
    const reply=await worker.fetch(chat({question:'Сравни структуры данных',history}),chatEnv);
    assert.equal(reply.status,200);
    assert.deepEqual(await reply.json(),{answer:'Готовый ответ.',model:'gpt-oss-120b'});
    assert.equal((await worker.fetch(chat({question:'Вопрос',history,board:{}}),chatEnv)).status,400);
  } finally {
    globalThis.fetch = originalFetch;
  }
  console.log('PASS — web queries, sources, fallback and Worker request boundaries');
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
