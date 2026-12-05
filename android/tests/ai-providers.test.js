// AI providers (Gemini / Groq / OpenRouter) with the user's own key: request shape, model choice, answer checks.
const assert = require("node:assert/strict"), path = require("node:path"), fs = require("node:fs"), vm = require("node:vm");
const W = path.join(__dirname, "../app/src/main/assets/www/");
const src = fs.readFileSync(W + "ai.js", "utf8") + "\n;this.AI = AI;";

function load(store, routes) {
  const calls = [];
  const ctx = { window: {}, N: {}, localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    setTimeout: (f) => f(), console,
    fetch: async (url, o) => { calls.push({ url, o, body: o.body ? JSON.parse(o.body) : null }); const r = routes(url, o.body ? JSON.parse(o.body) : null, calls.length); return { status: r[0], text: async () => typeof r[1] === "string" ? r[1] : JSON.stringify(r[1]) }; } };
  vm.createContext(ctx); vm.runInContext(src, ctx);
  return { AI: ctx.AI, calls };
}

(async () => {
  // --- Groq: live /models list, best model first, Bearer key, reasoning hidden, <think> removed ---
  {
    const store = { aiProv: "groq", "aiKey.groq": "gsk_test_key_123456789012345" };
    const { AI, calls } = load(store, (url, body) => {
      if (url.endsWith("/models")) return [200, { data: [{ id: "whisper-large-v3" }, { id: "openai/gpt-oss-20b" }, { id: "qwen/qwen3.8-27b" }, { id: "openai/gpt-oss-120b" }, { id: "meta-llama/llama-prompt-guard-2-22m" }] }];
      return [200, { choices: [{ message: { content: "<think>xyz</think>\n**सरल अर्थ** ठीक" } }] }];
    });
    const t = await AI.generate([{ text: "hello" }], "sys");
    assert.equal(t, "**सरल अर्थ** ठीक");
    assert.equal(calls[0].url, "https://api.groq.com/openai/v1/models");
    assert.equal(calls[0].o.headers.Authorization, "Bearer gsk_test_key_123456789012345");
    assert.equal(calls[1].url, "https://api.groq.com/openai/v1/chat/completions");
    assert.equal(calls[1].body.model, "openai/gpt-oss-120b");
    assert.equal(calls[1].body.reasoning_effort, "low");
    assert.equal(calls[1].body.include_reasoning, false);
    assert.deepEqual(calls[1].body.messages.map(m => m.role), ["system", "user"]);
    assert.deepEqual(JSON.parse(store["aiModels.groq"]).list, ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]);
    assert.ok(!calls.some(c => c.o.headers["x-goog-api-key"]));
    assert.match(AI.label(), /Groq.*gpt-oss-120b/);
    // a PDF is Gemini-only
    await assert.rejects(AI.generate([{ inline_data: { mime_type: "application/pdf", data: "x" } }], "s"), /Gemini/);
  }
  // reasoning params refused -> same model again without them; 429 -> next model
  {
    const store = { aiProv: "groq", "aiKey.groq": "gsk_test_key_123456789012345", "aiModels.groq": JSON.stringify({ at: Date.now(), list: ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"] }) };
    const { AI, calls } = load(store, (url, body, n) => {
      if (n === 1) return [400, { error: { message: "reasoning_effort is not supported" } }];
      if (n === 2) return [429, { error: { message: "Rate limit reached for requests per minute" } }];
      return [200, { choices: [{ message: { content: "ok" } }] }];
    });
    assert.equal(await AI.generate([{ text: "q" }], "s"), "ok");
    assert.equal(calls[1].body.model, "openai/gpt-oss-120b"); assert.equal(calls[1].body.reasoning_effort, undefined);
    assert.equal(calls[2].body.model, "qwen/qwen3.8-27b"); assert.equal(calls[2].body.reasoning_effort, "none");
  }
  // friendly errors
  {
    const mk = (st, msg) => load({ aiProv: "groq", "aiKey.groq": "gsk_x_123456789012345678", "aiModels.groq": JSON.stringify({ at: Date.now(), list: ["m1"] }) }, () => [st, { error: { message: msg } }]).AI;
    await assert.rejects(mk(401, "Invalid API Key").generate([{ text: "q" }], "s"), /key galat/);
    await assert.rejects(mk(413, "Request too large for model").generate([{ text: "q" }], "s"), /seema se lambi/);
    await assert.rejects(mk(429, "Rate limit reached ... requests per day (RPD)").generate([{ text: "q" }], "s"), /Aaj ki free AI limit/);
  }
  // --- OpenRouter: only ':free' text models, from the real list fetched on the runner ---
  {
    const real = JSON.parse(fs.readFileSync(path.join(__dirname, "fixtures/openrouter-models.json"), "utf8"));
    const store = { aiProv: "openrouter", "aiKey.openrouter": "sk-or-v1-test1234567890123" };
    const { AI, calls } = load(store, url => url.endsWith("/models") ? [200, real] : [200, { choices: [{ message: { content: "जवाब" } }] }]);
    assert.equal(await AI.generate([{ text: "q" }], "s"), "जवाब");
    assert.equal(calls[0].url, "https://openrouter.ai/api/v1/models");
    const list = JSON.parse(store["aiModels.openrouter"]).list;
    assert.ok(list.length >= 1 && list.length <= 4);
    assert.ok(list.every(id => id.endsWith(":free")), list.join());
    assert.equal(calls[1].body.model, list[0]);
    assert.equal(calls[1].o.headers.Authorization, "Bearer sk-or-v1-test1234567890123");
  }
  // --- Gemini path unchanged: x-goog-api-key, generateContent ---
  {
    const store = { aiKey: "AIza_test_key_1234567890123", aiModels: JSON.stringify({ at: Date.now(), list: ["gemini-2.5-flash"] }) };
    const { AI, calls } = load(store, () => [200, { candidates: [{ content: { parts: [{ text: "g" }] } }] }]);
    assert.equal(await AI.generate([{ text: "q" }], "s"), "g");
    assert.match(calls[0].url, /^https:\/\/generativelanguage\.googleapis\.com\/v1beta\/models\/gemini-2\.5-flash:generateContent$/);
    assert.equal(calls[0].o.headers["x-goog-api-key"], "AIza_test_key_1234567890123");
    assert.equal(AI.provName(), "Google Gemini");
  }
  // --- answer checks: unknown sections and case citations are flagged, known ones are not ---
  {
    const { AI } = load({}, () => [500, ""]);
    const sent = "LAW: BNS section 351(2)\nOFFICIAL TEXT: ... sub-section (2) ... section 351 ...";
    assert.equal(AI.checks("धारा 351(2) में दो वर्ष तक", sent).length, 0);
    assert.equal(AI.checks("धारा ५०६ IPC भी लगेगी", sent).length, 1);
    assert.match(AI.checks("Section 115 also applies", sent)[0], /115/);
    assert.match(AI.checks("देखें राम बनाम राज्य, (2020) 3 SCC 1", sent).join(), /फैसले/);
    assert.equal(AI.checks("ये facts. 2 बातें", sent).length, 0);
  }
  console.log("ai providers: ok");
})().catch(e => { console.error(e); process.exit(1); });
