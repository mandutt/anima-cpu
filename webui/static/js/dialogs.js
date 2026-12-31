// Settings, the command palette, comparison tables, the list of keys.
import { h, effect, signal, icon, t, key, stored, setLanguage, duration, panel, clamp, later } from './core.js';
import { settings, change, server, api, failed, toast, form, values, estimate, loras, presets, fill, view, queue, queueAct } from './store.js';
import { dialog, button, segmented, slider, toggle, select, row } from './controls.js';
import { start } from './composer.js';
import { lookup, query, clearFilters, place } from './search.js';
import { words, toggleTag, hasTag } from './editor.js';
import { loadTags, suggest, surprise } from './tags.js';
import { pickLora, pickReference, pickInit, useLora } from './pickers.js';
import { openViewer } from './viewer.js';

export const theme = signal(stored('theme') || 'auto');
effect(() => { stored('theme', theme.v); if (theme.v === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = theme.v; });

// --- settings ---
let page = 0;
export const openSettings = panel((which) => {
  if (typeof which === 'number') page = which;
  const at = signal(page);
  effect(() => { page = at.v; });
  const base = server.v.defaults;
  const live = {};
  const s = (k) => { // a signal for one setting that saves itself
    if (!live[k]) {
      live[k] = signal(settings.peek()[k]);
      let timer = 0;
      effect(() => { const v = live[k].v; if (JSON.stringify(v) !== JSON.stringify(settings.peek()[k])) { clearTimeout(timer); timer = setTimeout(() => change({ [k]: v }), 300); } });
      effect(() => { const v = settings.v[k]; if (JSON.stringify(v) !== JSON.stringify(live[k].peek())) live[k].v = v; });
    }
    return live[k];
  };
  const line = (k, label, control, hint, wide) => row(t(label), control, { hint: hint && t(hint), wide, changed: () => JSON.stringify(s(k).v) !== JSON.stringify(base[k]), reset: () => { s(k).v = base[k]; } });
  const language = signal(stored('lang') || 'auto');
  const cpu = server.v.computer;
  const loads = [[0, t('全力'), 5], [Math.max(1, Math.round(cpu.cores * 0.75)), t('ふつう'), 10], [Math.max(1, Math.round(cpu.cores / 2)), t('控えめ'), 15]];
  const load = signal(null);
  effect(() => { const i = loads.findIndex(([n, , nice]) => n === s('threads').v && nice === s('nice').v); load.v = i < 0 ? 'own' : i; });
  const folders = (k, label, hint) => {
    const area = h('textarea.text', { rows: 3, spellcheck: false, placeholder: '/path/to/folder', 'aria-label': t(label) });
    effect(() => { area.value = s(k).v.join('\n'); });
    return row(t(label), h('div.stack', area, button('check', t('この内容で反映'), async () => {
      try { settings.v = (await api('/api/settings', { [k]: area.value.split('\n').map((x) => x.trim()).filter(Boolean) })).settings; toast(t('反映しました')); } catch (e) { failed(e); }
    })), { hint: t(hint), wide: true });
  };
  const pages = [
    ['image', t('表示'), () => [
      row(t('言語'), segmented(language, [['auto', t('自動')], ['ja', '日本語'], ['en', 'English'], ['zh', '简体中文']], { onpick: async (v) => { stored('lang', v); language.v = v; await setLanguage(v); location.reload(); } })),
      row(t('明るさ'), segmented(theme, [['auto', t('自動')], ['dark', t('暗い')], ['light', t('明るい')]])),
      line('monitor', 'リソースの表示', toggle(s('monitor'), t('リソースの表示')), 'CPU・メモリ・温度を上に出します。ページを見ていない間は測りません'),
      () => (s('monitor').v ? line('monitor_interval', '測る間隔(秒)', slider(s('monitor_interval'), { min: 1, max: 10 })) : null),
      row(t('終わったら知らせる'), segmented(notify, [['off', t('しない')], ['sound', t('音')], ['system', t('通知')]], { onpick: async (v) => { if (v === 'system' && 'Notification' in window) { if (await Notification.requestPermission() !== 'granted') { toast(t('ブラウザで通知が許可されていません')); return; } } notify.v = v; } }), { hint: t('待ち列がすべて終わったときに知らせます') })]],
    ['cpu', t('エンジン'), () => [
      row(t('CPU の使い方'), segmented(load, loads.map(([, name], i) => [i, name]), { onpick: (i) => { [s('threads').v, , s('nice').v] = loads[i]; } }), { hint: t('控えめにするほど、ほかの作業が軽くなり、描くのは遅くなります') }),
      line('threads', 'スレッド数', slider(s('threads'), { min: 0, max: cpu.threads, auto: [0, t('自動')] }), t('0 で自動(このパソコンでは {n} 個)。論理コアすべてを使うと、かえって遅くなります', { n: cpu.cores })),
      line('nice', '譲る度合い', slider(s('nice'), { min: 0, max: 19 }), '大きいほど、ほかのプログラムを優先します'),
      line('keep_alive', 'モデルを残す時間', select(s('keep_alive'), [[-1, t('自動(メモリに余裕があれば 10 分)')], [0, t('描き終わったらすぐ手放す')], [5, t('{n}分', { n: 5 })], [10, t('{n}分', { n: 10 })], [30, t('{n}分', { n: 30 })], [120, t('{n}分', { n: 120 })], [1440, t('ずっと')]]), '残しておくと、次の 1 枚がすぐ始まります'),
      server.v.models.length > 1 ? line('model', 'モデル', select(s('model'), server.v.models.map((m) => [m, m]))) : row(t('モデル'), h('span.dim', settings.v.model)),
      line('llm', 'テキストエンコーダ', select(s('llm'), [['', t('自動')], ...server.v.llms.map((m) => [m, m])]), 'プロンプトを画像の条件に変えるテキストモデル。変えると次の絵からエンジンが再起動します'),
      line('decoder', '画像への変換', segmented(s('decoder'), [['tae', t('軽い')], ['vae', t('高画質')]]), '高画質は線がわずかにきれいになりますが、832×1216 ではメモリを約 8.5 GB 使い、時間も長くかかります(Ryzen AI Max+ 395 で約 13 秒増)'),
      line('tiling', '変換を分割する', toggle(s('tiling')), 'sd-cli の --vae-tiling。切っていても、メモリが足りないときは自動で分割します'),
      h('h4', t('sd-cli の環境変数と同じもの')),
      line('lowmem', '省メモリ動作', toggle(s('lowmem')), 'SD_ANIMA_LOWMEM。切る利点は通常ありません'),
      line('ram_mb', '重みに使うメモリ(MB)', slider(s('ram_mb'), { min: 0, max: 4000, step: 100, auto: [0, t('自動')] }), 'SD_ANIMA_RAM_MB。0 で自動。足りない分はディスクから読みます'),
      line('bf16', 'AVX-512 BF16', toggle(s('bf16')), 'SD_FA_BF16。切ると遅くなります。対応 CPU でだけ働きます'),
      line('trim_text', '文章の空き枠を省く', toggle(s('trim_text')), 'SD_ANIMA_TRIM_TEXT'),
      button('info', t('エンジンの記録を見る'), async () => { const { lines } = await api('/api/log'); dialog(t('エンジンの記録'), h('pre.log', lines.join('\n') || t('まだありません')), { cls: 'wide' }); })]],
    ['down', t('画像と保存'), () => [
      line('preview', '途中の表示', segmented(s('preview'), [['none', t('なし')], ['proj', t('軽い')], ['tae', t('くっきり')]]), '「軽い」は時間が変わりません。「くっきり」は 2〜3 割長くかかります'),
      line('format', '保存する形式', segmented(s('format'), [['png', 'PNG'], ['webp', 'WebP'], ['jpeg', 'JPEG']]), 'PNG は劣化なし。WebP は約 1/5 の大きさです'),
      () => (s('format').v === 'png' ? null : line('quality', '画質', slider(s('quality'), { min: 50, max: 100 }))),
      line('embed', '設定を画像に埋め込む', toggle(s('embed')), 'プロンプトなどを画像ファイルに入れ、あとで読み込めるようにします。保存時に外すこともできます'),
      line('snapref_keep', '残す参照画像の解析', slider(s('snapref_keep'), { min: 1, max: 20 }), '1 件 約 235 MB。2 枚目からが速くなります')]],
    ['folder', t('フォルダ'), () => [
      row(t('保存先'), h('code', `${server.v.home}/outputs`)),
      folders('library_dirs', 'ほかに見るフォルダ', '1 行に 1 つ。ComfyUI や A1111 の出力フォルダも、設定ごと検索できます。中のファイルは動かしません'),
      folders('lora_dirs', 'ほかの LoRA フォルダ', '1 行に 1 つ。ComfyUI の models/loras などを、コピーせずに使えます'),
      row(t('ワイルドカード'), h('span.dim', server.v.wildcards.length ? server.v.wildcards.map((w) => `__${w}__`).join('  ') : `${server.v.home}/wildcards/名前.txt`), { hint: t('__名前__ と書くと、そのファイルの 1 行がランダムに入ります。{a|b|c} と書く方法もあります'), wide: true }),
      button('refresh', t('フォルダを読み直す'), async () => { const r = await api('/api/scan', {}).catch(failed); if (r) toast(r.changed ? t('{n}件を反映しました', { n: r.changed }) : t('変わりはありません')); })]],
    ['bolt', t('キー操作'), keyList],
    ['info', t('この WebUI について'), () => [
      h('p.say', `anima-cpu v${server.v.version}`),
      h('p.fine', t('Anima のイラストを CPU だけで描く、非公式のツールです。Anima の開発元(CircleStone Labs)、stable-diffusion.cpp、SnapRef とは関係ありません。')),
      h('p.fine', t('モデルと LoRA は非商用のみ(CircleStone Labs Non-Commercial License)。生成した画像は商用にも使えるとされています。詳しくは公式のモデルカードを確認してください。')),
      h('p.fine', t('外部への通信はしません。画像も設定も、このパソコンの中だけにあります。'))]]];
  dialog(t('設定'), h('div.settings', h('nav', pages.map(([name, text], i) => h('button', { type: 'button', 'aria-current': () => (at.v === i ? 'true' : 'false'), onclick: () => { at.v = i; } }, icon(name), text))), h('div.settings-in', () => pages[at.v][2]())), { cls: 'wide tall' });
});
export const notify = signal(stored('notify') || 'off');
effect(() => stored('notify', notify.v));

const KEYS = [['描く', [['Ctrl+Enter', '描く / 待ち列に追加'], ['Ctrl+↑ ↓', 'カーソルの言葉を強める・弱める'], ['Esc', '入力欄から出る'], ['P', 'プロンプトに移る']]],
  ['見る', [['/', '絵を探す'], ['← → ↑ ↓', '絵を移る'], ['Enter', '大きく見る'], ['スペース', '選ぶ(大きく見ているときはスライドショー)'], ['Shift+クリック', 'まとめて選ぶ'], ['Ctrl+A', 'すべて選ぶ']]],
  ['絵に対して', [['F', 'お気に入り'], ['R', '設定を読み込む'], ['G', '同じ設定でもう1枚'], ['C', '比べる'], ['Z', '拡大'], ['I', '情報'], ['S', '保存'], ['Del', 'ゴミ箱へ'], ['Ctrl+Z', 'ゴミ箱から戻す']]],
  ['どこでも', [['Ctrl+K', 'なんでも検索'], ['1 / 2', '描く / 見る'], ['?', 'この一覧']]]];
const keyList = () => h('div.keys', KEYS.map(([name, list]) => h('section', h('h4', t(name)), list.map(([k, text]) => h('div', h('kbd', key(t(k))), h('span', t(text)))))));

// --- one place to find everything ---
export const openPalette = panel(() => {
  const text = signal('');
  const at = signal(0);
  const go = (fn) => () => { el.close(); fn(); };
  loadTags();
  const commands = [
    ['bolt', t('描く'), 'Ctrl+Enter', () => start()], ['dice', t('おまかせで描く'), '', () => { form.prompt.v = surprise(); start(); }], ['stop', t('いますぐ全部止める'), '', () => queueAct('stop')],
    [queue.v.paused ? 'play' : 'pause', queue.v.paused ? t('待ち列を再開') : t('待ち列を一時停止'), '', () => queueAct(queue.v.paused ? 'resume' : 'pause')],
    ['layers', t('LoRA を選ぶ'), '', pickLora], ['person', t('参照画像を選ぶ'), '', pickReference], ['pencil', t('下絵を選ぶ'), '', pickInit], ['table', t('比較表をつくる'), '', () => openSweep()],
    ['image', t('見る'), '2', () => { view.v = 'browse'; }], ['heart', t('お気に入りを見る'), '', () => { clearFilters(); place.v = 'fav'; view.v = 'browse'; }], ['gear', t('設定'), '', () => openSettings()], ['info', t('キー操作'), '?', () => openSettings(4)],
    ['star', t('明るさを切り替える'), '', () => { theme.v = theme.peek() === 'light' ? 'dark' : 'light'; }], ['refresh', t('フォルダを読み直す'), '', () => api('/api/scan', {}).catch(failed)]];
  const options = () => {
    const q = text.v.trim().toLowerCase();
    const hit = (s) => s.toLowerCase().includes(q);
    const out = [];
    for (const [name, label, k, fn] of commands) if (!q || hit(label)) out.push({ icon: name, text: label, key: k, act: go(fn) });
    if (!q) return out;
    for (const p of presets.v) if (hit(p.name)) out.push({ icon: 'sliders', text: p.name, note: t('プリセット'), act: go(() => { fill(p.params, { seed: false }); view.v = 'draw'; }) });
    for (const l of loras.v) if (hit(`${l.name} ${l.alias} ${l.trigger}`)) out.push({ icon: 'layers', text: l.alias || l.name, note: 'LoRA', act: go(() => { useLora(l, !form.loras.peek().some((x) => x.id === l.id)); view.v = 'draw'; }) });
    for (const item of suggest(q, 5)) out.push({ icon: 'tag', text: item.tag, note: item.ja[0], act: () => { toggleTag(form.prompt, item.tag); toast(hasTag(words(form.prompt.peek()), item.tag) ? t('プロンプトに入れました: {x}', { x: item.tag }) : t('プロンプトから外しました: {x}', { x: item.tag }), { ms: 1500 }); } });
    out.push({ icon: 'search', text: t('「{x}」の絵を探す', { x: text.v }), note: t('{n}枚', { n: pictures.v.length }), act: go(() => { place.v = 'all'; clearFilters(); query.v = text.peek(); view.v = 'browse'; }) });
    return out;
  };
  const pictures = signal([]);
  effect(() => { const q = text.v.trim(); pictures.v = q.length > 1 ? lookup(q) : []; });
  const list = signal([]);
  effect(() => { list.v = options(); at.v = 0; });
  const input = h('input', { type: 'text', placeholder: t('なんでも検索(操作・タグ・LoRA・プリセット・絵)'), 'aria-label': t('なんでも検索'), oninput: () => { text.v = input.value; },
    onkeydown: (e) => {
      if (e.isComposing) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at.v = clamp(at.peek() + (e.key === 'ArrowDown' ? 1 : -1), 0, list.peek().length - 1); }
      if (e.key === 'Enter') { e.preventDefault(); list.peek()[at.peek()]?.act(); }
    } });
  const el = dialog(t('なんでも検索'), h('div.palette', h('div.palette-top', icon('search', 20), input, h('kbd', 'Esc')),
    h('div.palette-list', { role: 'listbox' }, () => list.v.map((o, i) => h('button', { type: 'button', role: 'option', class: () => (at.v === i ? 'on' : ''), 'aria-selected': () => (at.v === i ? 'true' : 'false'), onclick: o.act, ref: (b) => effect(() => { if (at.v === i) b.scrollIntoView({ block: 'nearest' }); }) }, icon(o.icon), h('span', o.text), o.note && h('small', o.note), o.key && h('kbd', key(o.key))))),
    () => (pictures.v.length ? h('div.palette-pics', pictures.v.slice(0, 14).map((p) => h('button', { type: 'button', title: p.prompt, onclick: go(() => openViewer(pictures.peek(), p.uid)) }, h('img', { src: `/thumb/${p.uid}`, alt: '' })))) : null)), { cls: 'palette-dlg' });
  input.focus();
});

// --- comparison tables: the same picture with one or two settings changed ---
const AXES = () => [
  ['steps', t('ステップ数'), '4, 8, 12'], ['seed', t('シード(枚数)'), '4'], ['cfg', 'CFG', '1, 1.5, 2'], ['sampler', t('サンプラー'), 'euler, euler_a, dpm++2m, res_multistep'], ['scheduler', t('スケジューラー'), 'beta, simple, sgm_uniform'],
  ['hires_sigma', t('仕上げの描き直し'), '0.6, 0.7, 0.8, 0.9'], form.loras.peek().length ? ['lora', t('LoRA の強さ'), '0, 0.4, 0.7, 1.0'] : null, form.ref.peek() ? ['ref_strength', t('参照の強さ'), '0.5, 1.0, 1.5'] : null,
  form.init.peek() ? ['init_strength', t('描き直す強さ'), '0.3, 0.5, 0.7'] : null, ['words', t('言葉の入れ替え'), t('例: 夏服 → summer uniform, winter uniform')]].filter(Boolean);
export const openSweep = panel(() => {
  const axes = AXES();
  const pick = [signal(axes.some((a) => a[0] === 'lora') ? 'lora' : 'steps'), signal('')];
  const text = pick.map((p) => signal(axes.find((a) => a[0] === p.peek())?.[2] || ''));
  const word = pick.map(() => signal(''));
  pick.forEach((p, i) => { let first = true; effect(() => { const v = p.v; if (first) { first = false; return; } text[i].v = v === 'words' ? '' : axes.find((a) => a[0] === v)?.[2] || ''; }); });
  const list = (i) => {
    const k = pick[i].v;
    if (!k) return [{}];
    const parts = text[i].v.split(k !== 'words' ? /[,\s]+/ : text[i].v.includes('|') ? '|' : ',').map((x) => x.trim()).filter(Boolean);
    if (k === 'seed') { const n = clamp(parseInt(parts[0], 10) || 1, 1, 12); const base0 = form.seed.peek() < 0 ? Math.floor(Math.random() * 4e9) : form.seed.peek(); return Array.from({ length: n }, (_, j) => ({ seed: base0 + j })); }
    if (k === 'sampler' || k === 'scheduler') return parts.map((x) => ({ [k]: x }));
    if (k === 'words') return word[i].v.trim() ? parts.map((x) => ({ from: word[i].v.trim(), to: x })) : [];
    const numbers = parts.map(Number).filter((n) => !Number.isNaN(n));
    if (k === 'lora') return numbers.map((n) => ({ loras: form.loras.v.map((l, j) => (j ? l : { ...l, weight: n })) }));
    return numbers.map((n) => ({ [k]: k === 'steps' ? Math.round(n) : n }));
  };
  const nameOf = (i, v) => { // the heading of a column or a line
    const k = pick[i].v;
    if (!k) return '';
    if (v.from) return v.to;
    const label = axes.find((a) => a[0] === k)[1];
    return k === 'lora' ? `${label} ${v.loras[0].weight}` : k === 'seed' ? `${t('シード')} ${v.seed}` : `${label} ${v[k]}`;
  };
  const variants = () => { const out = []; const xs = list(0); const ys = list(1); for (const y of ys) for (const x of xs) { const v = { ...y, ...x, column: nameOf(0, x), line: nameOf(1, y) }; for (const e of [x, y]) if (e.from) { v.prompt = (v.prompt ?? form.prompt.v).replaceAll(e.from, e.to); } delete v.from; delete v.to; out.push(v); } return out; };
  const total = signal(null);
  const weigh = later(async () => { const all = await estimate(variants().map((v) => ({ ...values(), ...v }))); total.v = all.every(Boolean) ? all.reduce((a, b) => a + b, 0) : null; }, 60);
  effect(() => { variants(); weigh(); });
  const go = async () => {
    const all = variants();
    if (!all.length) { failed(new Error(t('並べる値を入れてください'))); return; }
    if (form.seed.peek() < 0) { const seed = Math.floor(Math.random() * 4e9); for (const v of all) v.seed ??= seed; }
    const jobs = await start({ count: 1, repeat: false, variants: all });
    if (jobs) el.close();
  };
  const axis = (i) => h('div.axis', h('h4', i ? t('たて(なくてもよい)') : t('よこ')), select(pick[i], [...(i ? [['', t('なし')]] : []), ...axes.map(([k, name]) => [k, name])]),
    () => (pick[i].v === 'words' ? h('input.text', { type: 'text', placeholder: t('置き換えるもとの言葉'), value: word[i].peek(), oninput: (e) => { word[i].v = e.target.value; } }) : null),
    () => (pick[i].v ? h('input.text', { type: 'text', value: text[i].v, placeholder: axes.find((a) => a[0] === pick[i].v)[2], 'aria-label': t('並べる値'), onchange: (e) => { text[i].v = e.target.value; } }) : null));
  const el = dialog(t('比較表をつくる'), h('div.form', h('p.say', t('いまの設定のうち 1 つか 2 つだけを変えて、まとめて描きます。シードはそろえます。')), axis(0), axis(1),
    h('p.say', () => { const n = variants().length; const s = total.v; return `${t('{n}枚', { n })}${s ? ` ・ ${t('約{x}', { x: duration(s) })}` : ''}`; })), { foot: [button(null, t('キャンセル'), () => el.close()), button('bolt', t('描く'), go, { class: 'btn primary' })] });
});
document.addEventListener('sweep', () => openSweep());
