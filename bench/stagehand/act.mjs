// Hands one saved action to Stagehand with self-healing on, on a page another program has prepared.
// Reads one JSON request per line on stdin: {cdpUrl, action, url}. Answers one JSON line each.
import { createInterface } from 'node:readline';
import { localBrowser, Stagehand } from '@browserbasehq/stagehand';

const MODEL = process.env.AMBER_VLM ?? 'qwen3.5:4b';
const OLLAMA = process.env.OLLAMA_URL ?? 'http://127.0.0.1:11434';
let calls = 0, tokens = 0;

const text = (content) => (Array.isArray(content) ? content : [content])
  .filter((b) => b.type === 'text').map((b) => b.text).join('\n');

// Small models copy element ids with their square brackets, which Stagehand refuses. A larger model
// would not, so this is tidied up rather than counted against Stagehand.
const tidy = (answer) => {
  const id = answer?.action?.elementId?.match(/\d+-\d+/)?.[0];
  if (id) answer.action.elementId = id;
  return answer;
};

// The same local model the VLM baseline uses.
const llm = {
  generate: async (p) => {
    calls += 1;
    const messages = [...(p.systemPrompt ? [{ role: 'system', content: p.systemPrompt }] : []),
      ...p.messages.map((m) => ({ role: m.role, content: text(m.content) }))];
    const structured = p.responseFormat?.type === 'json_schema';
    const reply = await fetch(`${OLLAMA}/api/chat`, { method: 'POST', body: JSON.stringify({
      model: MODEL, stream: false, think: false, messages, keep_alive: '10m',
      ...(structured ? { format: p.responseFormat.schema } : {}),
      options: { temperature: 0, seed: 0, num_ctx: 16384 } }) }).then((r) => r.json());
    if (reply.error) throw new Error(reply.error);
    const usage = { inputTokens: reply.prompt_eval_count ?? 0, outputTokens: reply.eval_count ?? 0,
      totalTokens: (reply.prompt_eval_count ?? 0) + (reply.eval_count ?? 0) };
    tokens += usage.totalTokens;
    const content = { type: 'text', text: reply.message.content };
    return structured
      ? { role: 'assistant', content, outputFormat: 'json_schema', structuredContent: tidy(JSON.parse(reply.message.content)), usage }
      : { role: 'assistant', content, outputFormat: 'text', usage };
  },
};

for await (const line of createInterface({ input: process.stdin })) {
  const { cdpUrl, action } = JSON.parse(line);
  calls = tokens = 0;
  let out, browser, stagehand;
  try {
    browser = await localBrowser.connect({ cdpUrl });
    stagehand = await Stagehand.create({ browser, model: llm, selfHeal: true, logging: { level: 'off' } });
    const result = await stagehand.act(action, { timeout: 60000 });
    out = { ok: true, result: result.data ?? result };
  } catch (e) {
    out = { ok: false, error: String(e?.message ?? e).slice(0, 400) };
  }
  try { await stagehand?.close(); } catch {}
  process.stdout.write(JSON.stringify({ ...out, calls, tokens }) + '\n');
}
