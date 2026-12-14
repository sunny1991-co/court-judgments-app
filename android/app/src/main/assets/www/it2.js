/* English -> Hindi translation inside any modern browser (Firefox, phone browsers) with AI4Bharat's
   IndicTrans2 (MIT licence), run on the user's own device with ONNX Runtime Web. Nothing is uploaded.
   Used only where neither the Android app's translator nor Chrome's built-in Translator exists.
   The model (about 310 MB) is downloaded once, after the user agrees, and kept in the browser's cache.
   Model: ai4bharat/indictrans2-en-indic-dist-200M, int8 ONNX export hari31416/indictrans2-en-indic-dist-200M-ONNX-int8,
   pinned to one revision so the files can never change underneath the app. */
const IT2 = (() => {
  const REV = "1eaa43a3fb76f382f1b22c76e56f6ab4926ad68b";
  const BASE = `https://huggingface.co/hari31416/indictrans2-en-indic-dist-200M-ONNX-int8/resolve/${REV}/`;
  const ORT = "https://cdn.jsdelivr.net/npm/onnxruntime-web@1.22.0/dist/";
  const TOK = "https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2";
  const FILES = {
    "tokenizer_config.json": 1106, "tokenizer_src.json": 3906621, "tokenizer_tgt.json": 23869629,
    "encoder_model.onnx": 831399, "encoder_model.onnx.data": 73791488,
    "decoder_model.onnx": 2037502, "decoder_with_past_model.onnx": 1850479, "decoder_shared.onnx.data": 203048944,
  };
  const TOTAL = Object.values(FILES).reduce((a, b) => a + b, 0);
  const MB = Math.round(TOTAL / 1e6);
  const CACHE = "it2-" + REV;
  const SRC_VOCAB = 32322, TGT_VOCAB = 122672, UNK = 3, EOS = 2;

  const supported = () => typeof WebAssembly === "object" && typeof fetch === "function" && typeof BigInt64Array === "function";
  const store = async () => { try { return self.caches ? await caches.open(CACHE) : null; } catch (_) { return null; } };
  async function cached() {
    const c = await store(); if (!c) return false;
    try { for (const f of Object.keys(FILES)) if (!(await c.match(BASE + f))) return false; return true; } catch (_) { return false; }
  }
  // one file: from the cache, or downloaded (with progress) and then cached
  async function file(name, got) {
    const c = await store(), url = BASE + name;
    let r = c && await c.match(url).catch(() => null);
    if (r) { const b = new Uint8Array(await r.arrayBuffer()); got(b.length); return b; }
    r = await fetch(url, { credentials: "omit" });
    if (!r.ok || !r.body) throw new Error("मॉडल फाइल डाउनलोड नहीं हुई (" + r.status + ") — इंटरनेट जाँचें");
    const parts = [], reader = r.body.getReader(); let n = 0;
    for (;;) { const { done, value } = await reader.read(); if (done) break; parts.push(value); n += value.length; got(value.length); }
    if (n !== FILES[name]) throw new Error("मॉडल फाइल अधूरी डाउनलोड हुई — दोबारा कोशिश करें");
    const b = new Uint8Array(n); let o = 0; for (const p of parts) { b.set(p, o); o += p.length; }
    if (c) await c.put(url, new Response(b, { headers: { "content-type": "application/octet-stream" } })).catch(() => {});
    return b;
  }

  let loading = null, M = null;
  function load(onProgress) {
    if (M) return Promise.resolve(M);
    if (!loading) loading = (async () => {
      let done = 0, last = -1;
      const got = n => { done += n; const p = Math.min(99, Math.floor(done * 100 / TOTAL)); if (p !== last && onProgress) onProgress(last = p); };
      const [ort, tf] = await Promise.all([import(ORT + "ort.min.mjs"), import(TOK)]);
      ort.env.wasm.wasmPaths = ORT;
      const text = async f => JSON.parse(new TextDecoder().decode(await file(f, got)));
      const cfg = await text("tokenizer_config.json");
      const src = new tf.PreTrainedTokenizer(await text("tokenizer_src.json"), cfg);
      const tgt = new tf.PreTrainedTokenizer(await text("tokenizer_tgt.json"), cfg);
      const opt = { executionProviders: ["wasm"] };
      const enc = await ort.InferenceSession.create(await file("encoder_model.onnx", got),
        { ...opt, externalData: [{ path: "encoder_model.onnx.data", data: await file("encoder_model.onnx.data", got) }] });
      const shared = [{ path: "decoder_shared.onnx.data", data: await file("decoder_shared.onnx.data", got) }];
      const dec = await ort.InferenceSession.create(await file("decoder_model.onnx", got), { ...opt, externalData: shared });
      const decP = await ort.InferenceSession.create(await file("decoder_with_past_model.onnx", got), { ...opt, externalData: shared });
      shared.length = 0;
      if (onProgress) onProgress(100);
      return (M = { ort, src, tgt, enc, dec, decP });
    })().catch(e => { loading = null; throw e; });
    return loading;
  }

  // The model runs on the page's own thread: give the browser a turn between steps so buttons ("रोकें") and the
  // progress text keep working. (A resolved promise alone does not let the page draw or take clicks.)
  const tick = () => new Promise(r => { if (typeof MessageChannel !== "function") return setTimeout(r, 0); const c = new MessageChannel(); c.port1.onmessage = () => { c.port1.close(); r(); }; c.port2.postMessage(0); });
  // one sentence (greedy decoding, like the model card's reference)
  let queue = Promise.resolve();
  function translate(sentence) {
    const run = queue.then(async () => {
      const { ort, src, tgt, enc, dec, decP } = await load();
      const I = a => new ort.Tensor("int64", BigInt64Array.from(a.map(BigInt)), [1, a.length]);
      let ids = src.encode("eng_Latn hin_Deva " + String(sentence).trim()).map(i => i < SRC_VOCAB ? i : UNK);
      if (ids.length > 256) ids = ids.slice(0, 255).concat(ids[ids.length - 1]);
      const mask = I(ids.map(() => 1));
      const h = (await enc.run({ input_ids: I(ids), attention_mask: mask })).last_hidden_state;
      const out = []; let past = null, next = EOS;
      const max = Math.min(256, ids.length * 3 + 10);
      for (let step = 0; step < max; step++) {
        await tick();
        let r;
        if (!past) r = await dec.run({ input_ids: I([next]), encoder_hidden_states: h, encoder_attention_mask: mask });
        else {
          const feed = { input_ids: I([next]), encoder_attention_mask: mask };
          for (const n of decP.inputNames) if (n.startsWith("past_key_values.")) feed[n] = past[n];
          r = await decP.run(feed);
        }
        const np = past ? { ...past } : {};
        for (const [k, v] of Object.entries(r)) if (k.startsWith("present.")) np[k.replace("present.", "past_key_values.")] = v;
        past = np;
        const d = r.logits.data, V = r.logits.dims[2], off = d.length - V;
        let best = 0, bv = -Infinity; for (let i = 0; i < V; i++) if (d[off + i] > bv) { bv = d[off + i]; best = i; }
        if (best === EOS) break;
        out.push(best); next = best;
      }
      return tgt.decode(out.map(i => i < TGT_VOCAB ? i : UNK), { skip_special_tokens: true }).replace(/\s+([।,.?!:;])/g, "$1").trim();
    });
    queue = run.catch(() => {});
    return run;
  }

  // Numbers (sections, dates, amounts, case numbers) replaced by <ID1>, <ID2>… so the model cannot change them,
  // then put back exactly as written in the source. The model sometimes writes a placeholder in Devanagari ("< आई. डी. 1").
  // a law-report citation ("(2014) 8 SCC 273", "[2024] 6 S.C.R. 666", "2024 INSC 414", "2023 SCC OnLine SC 123", "AIR 1980 SC 1579") is locked as one piece
  const CITE = "(?:\\(\\d{4}\\)\\s*\\d+|\\[\\d{4}\\]\\s*\\d+|\\d{4}\\s*\\(\\d+\\)|\\d{4})\\s+(?:SCC OnLine\\s+[A-Z][A-Za-z]{1,6}|SCC|SCR|S\\.C\\.R\\.|INSC|MPLJ|MPHT|Cri\\.?\\s?L\\.?J\\.?|SCALE|JLJ)\\s+\\d+|AIR\\s+\\d{4}\\s+[A-Z][A-Za-z]{1,6}\\s+\\d+";
  const NUMRE = new RegExp(CITE + "|₹?\\d+(?:[.,/-]\\d+)*(?:-?[A-Z](?![A-Za-z]))?(?:\\(\\w{1,3}\\))*", "g");
  function protect(s) { const v = []; return { text: String(s).replace(NUMRE, m => { v.push(m); return `<ID${v.length}>`; }), values: v }; }
  // text: the protected source, so "<ID1>, <ID2>" keeps its comma when the model drops it
  function restore(out, values, text = "") {
    const used = new Set();
    let t = String(out).replace(/<\s*(?:ID|आई\.?\s*डी\.?)\s*(\d+)\s*[>′'’]?/g, (m, n) => { const v = values[n - 1]; if (v === undefined) return m; used.add(+n); return " " + v + " "; });
    t = t.replace(/[ \t]{2,}/g, " ").replace(/ +([।,.?!:;)])/g, "$1").replace(/\( +/g, "(").trim();
    // a placeholder lost or repeated, or one left over: not usable
    if (used.size !== values.length || /<\s*(?:ID|आई)|\bID\s*\d/.test(t)) return null;
    for (const m of String(text).matchAll(/<ID(\d+)>, (?=<ID(\d+)>)/g)) {
      const a = values[m[1] - 1], b = values[m[2] - 1];
      if (a !== undefined && b !== undefined) t = t.split(a + " " + b).join(a + ", " + b);
    }
    return t;
  }

  return { supported, cached, load, loaded: () => !!M, translate, protect, restore, MB };
})();
if (typeof module !== "undefined") module.exports = IT2;
