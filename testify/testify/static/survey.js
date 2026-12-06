/* Ommaviy so'rovnoma sahifasi (kirish talab qilinmaydi) */
(function () {
  'use strict';
  const root = document.getElementById('root');
  const slug = location.pathname.split('/').filter(Boolean).pop();
  function h(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') e.className = v; else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
      else if (k === 'value' || k === 'checked' || k === 'disabled') e[k] = v; else e.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat(Infinity)) { if (kid == null || kid === false) continue; e.append(kid.nodeType ? kid : document.createTextNode(String(kid))); }
    return e;
  }
  const msg = (cls, title, text) => root.replaceChildren(h('div', { class: 'card' }, h('h1', {}, title), h('div', { class: 'alert ' + cls }, text)));

  async function main() {
    let res, d;
    try { res = await fetch('/api/public/surveys/' + encodeURIComponent(slug), { credentials: 'same-origin' }); d = await res.json(); }
    catch (e) { return msg('bad', 'Xatolik', 'Serverga ulanib bo\'lmadi.'); }
    if (!res.ok) return msg('bad', 'So\'rovnoma topilmadi', d.error || '');
    document.title = d.title + ' — TESTIFY';
    if (d.closed) return msg('warn', d.title, 'Bu so\'rovnoma yopilgan.');
    if (d.already_answered) return msg('ok', d.title, 'Siz bu so\'rovnomaga allaqachon javob bergansiz. Rahmat!');
    const answers = {};
    const name = h('input', { type: 'text', maxlength: 80, placeholder: 'Ismingiz', autocomplete: 'name' });
    const err = h('div'); const btn = h('button', { class: 'btn primary block', type: 'submit' }, 'Yuborish');
    const form = h('form', { novalidate: true, onsubmit: async e => {
      e.preventDefault(); err.replaceChildren();
      const miss = d.questions.findIndex(q => !answers[q.id]);
      if (!d.anonymous && name.value.trim().length < 2) return err.replaceChildren(h('div', { class: 'alert bad' }, 'Ismingizni kiriting.'));
      if (miss >= 0) return err.replaceChildren(h('div', { class: 'alert bad' }, `${miss + 1}-savolga javob bering.`));
      btn.disabled = true; btn.textContent = 'Yuborilmoqda…';
      try {
        const r = await fetch('/api/public/surveys/' + encodeURIComponent(slug) + '/respond', { method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ answers, name: name.value }) });
        const j = await r.json();
        if (!r.ok) throw new Error(j.error || 'Xatolik');
        msg('ok', d.title, j.message);
      } catch (x) { err.replaceChildren(h('div', { class: 'alert bad' }, x.message)); btn.disabled = false; btn.textContent = 'Yuborish'; }
    } },
      d.questions.map((q, i) => h('div', { class: 'card', style: 'margin-bottom:14px' }, h('h3', {}, `${i + 1}. ${q.text}`),
        q.options.map(o => h('label', { class: 'choice' }, h('input', { type: 'radio', name: 'q' + q.id, onchange: () => { answers[q.id] = o.id; } }), o.text)))),
      !d.anonymous && h('div', { class: 'card', style: 'margin-bottom:14px' }, h('label', {}, 'Ismingiz'), name),
      err, btn);
    root.replaceChildren(h('h1', {}, d.title), d.description && h('p', { class: 'muted' }, d.description),
      h('p', { class: 'small muted' }, d.anonymous ? '🔒 Javoblaringiz anonim saqlanadi.' : 'Javoblaringiz ismingiz bilan saqlanadi.'), form);
  }
  main();
})();
