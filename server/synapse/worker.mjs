const SYSTEM_PROMPT = 'Ты Синапс 2.0, помощник команды SHADOWGRAPH. Отвечай на языке пользователя и по существу. Таблицы оформляй в Markdown, код — в блоках с названием языка. У тебя нет доступа к доске, файлам пользователя и внешним инструментам. Не выдумывай сведения. Не давай практических инструкций по взлому, вредоносным программам, применению оружия, насилию или опасным биологическим агентам.';
const MAX_BODY_BYTES = 12_000;

async function readChat(request) {
  if (!request.body) return null;
  const reader = request.body.getReader();
  const decoder = new TextDecoder();
  let size = 0;
  let body = '';
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > MAX_BODY_BYTES) {
        await reader.cancel();
        return null;
      }
      body += decoder.decode(value, { stream: true });
    }
    const payload = JSON.parse(body + decoder.decode());
    if (!payload || typeof payload.question !== 'string' || !payload.question.trim() || payload.question.length > 600 ||
        Object.keys(payload).some(key => key !== 'question' && key !== 'history')) return null;
    const history = payload.history ?? [];
    if (!Array.isArray(history) || history.length > 4 || history.length % 2 !== 0) return null;
    if (history.some((entry, index) => entry?.role !== (index % 2 ? 'assistant' : 'user') || typeof entry.content !== 'string' || entry.content.length > 900)) return null;
    return [...history.map(({ role, content }) => ({ role, content })), { role: 'user', content: payload.question.trim() }];
  } catch {
    return null;
  } finally {
    reader.releaseLock();
  }
}

export default {
  async fetch(request, env) {
    const origin = request.headers.get('Origin');
    const allowed = (env.SYNAPSE_ALLOWED_ORIGINS || '').split(',').map(value => value.trim());
    const headers = { 'Cache-Control': 'no-store', Vary: 'Origin', 'X-Content-Type-Options': 'nosniff' };
    const reply = (status, body) => Response.json(body, { status, headers });
    if (new URL(request.url).pathname !== '/chat') return reply(404, { error: 'not_found' });
    if (!origin || !allowed.includes(origin)) return reply(403, { error: 'origin_denied' });
    headers['Access-Control-Allow-Origin'] = origin;
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: {
      ...headers, 'Access-Control-Allow-Methods': 'POST, OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Max-Age': '600'
    } });
    if (request.method !== 'POST') return reply(405, { error: 'method_not_allowed' });
    if (!/^application\/json(?:;|$)/i.test(request.headers.get('Content-Type') || '')) return reply(415, { error: 'unsupported_content_type' });
    const messages = await readChat(request);
    if (!messages) return reply(400, { error: 'invalid_chat' });
    const ip = request.headers.get('CF-Connecting-IP');
    if (!ip || !env.SYNAPSE_LIMIT || !env.AI) return reply(503, { error: 'unavailable' });
    try {
      if (!(await env.SYNAPSE_LIMIT.limit({ key: ip })).success) return reply(429, { error: 'rate_limit' });
      const result = await env.AI.run(env.SYNAPSE_MODEL, {
        messages: [{ role: 'system', content: SYSTEM_PROMPT }, ...messages],
        max_completion_tokens: 600, reasoning_effort: 'low', temperature: 0.35, stream: false, store: false
      });
      const content = result?.choices?.[0]?.message?.content ?? result?.response;
      const answer = typeof content === 'string' ? content.replace(/<think>[\s\S]*?(?:<\/think>|$)/gi, '').trim() : '';
      return answer ? reply(200, { answer: answer.slice(0, 6000) }) : reply(502, { error: 'empty_answer' });
    } catch (error) {
      if (error?.status === 429 || error?.statusCode === 429) return reply(429, { error: 'rate_limit' });
      return reply(503, { error: 'unavailable' });
    }
  }
};
