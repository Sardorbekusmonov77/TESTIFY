/* TESTIFY — test va so'rovnoma muharrirlari, yuborish sahifalari */
(function () {
  'use strict';
  const { h, api, field } = window.T;
  const T = window.T;
  const LIM = { q: 300, opt: 100, expl: 200, maxOpts: 10 };

  // ---------- savolni mijoz tomonida tekshirish (server ham tekshiradi) ----------
  function problems(q) {
    const p = [], opts = q.options;
    const t = q.text.trim();
    if (!t) p.push('Savol matni bo\'sh.'); else if (t.length > LIM.q) p.push(`Savol ${t.length} belgi: ${LIM.q} tadan oshmasin.`);
    if (opts.length < 2) p.push('Kamida 2 ta javob varianti kerak.');
    if (opts.length > LIM.maxOpts) p.push(`Variantlar ${LIM.maxOpts} tadan oshmasin.`);
    opts.forEach((o, i) => {
      if (!o.text.trim()) p.push(`${i + 1}-variant bo'sh.`);
      else if (o.text.trim().length > LIM.opt) p.push(`${i + 1}-variant ${LIM.opt} belgidan oshmasin.`);
    });
    const c = opts.filter(o => o.correct).length;
    if (opts.length && c === 0) p.push('To\'g\'ri javob belgilanmagan.');
    if (c > 1) p.push('Faqat bitta to\'g\'ri javob bo\'lishi mumkin.');
    if (q.explanation.trim().length > LIM.expl) p.push(`Izoh ${LIM.expl} belgidan oshmasin.`);
    return p;
  }

  const SAMPLE = `1. O'zbekiston poytaxti qaysi shahar?
A) Samarqand
B) Toshkent *
C) Buxoro
D) Xiva

2. 2 + 2 nechiga teng?
A) 3
B) 4
C) 5
Javob: B
Izoh: Oddiy qo'shish.`;

  // =============================== TEST MUHARRIRI ===============================
  T.route(/^\/test\/(new|\d+)$/, async m => {
    const isNew = m[1] === 'new';
    const loaded = isNew ? { title: '', description: '', questions: [] } : (await api('GET', '/api/tests/' + m[1])).test;
    const S = {
      id: isNew ? null : loaded.id, title: loaded.title, description: loaded.description || '',
      questions: loaded.questions.map(q => ({ text: q.text, explanation: q.explanation || '', options: q.options.map(o => ({ text: o.text, correct: !!o.correct })) }))
    };
    let dirty = false;
    const markDirty = () => { dirty = true; };
    window.onbeforeunload = () => dirty ? 'Saqlanmagan o\'zgarishlar bor.' : undefined;
    T.onLeave(() => { window.onbeforeunload = null; });

    const list = h('div', { class: 'stack' });
    const summary = h('div', { class: 'muted' });
    function refreshSummary() {
      const bad = S.questions.filter(q => problems(q).length).length;
      summary.replaceChildren(`${S.questions.length} ta savol`, bad ? h('span', { class: 'badge bad', style: 'margin-left:8px' }, `${bad} tasida xato`) : (S.questions.length ? h('span', { class: 'badge ok', style: 'margin-left:8px' }, 'Hammasi joyida') : ''));
    }
    function card(q, i) {
      const issues = h('div'), optsBox = h('div'), gname = 'g' + Math.random().toString(36).slice(2);
      const el = h('div', { class: 'q-card' });
      const refresh = () => {
        const p = problems(q);
        el.classList.toggle('has-err', p.length > 0);
        issues.replaceChildren(...p.map(x => h('div', { class: 'issue' }, '⚠ ' + x)));
        refreshSummary();
      };
      const drawOpts = () => {
        optsBox.replaceChildren(...q.options.map((o, oi) => {
          const row = h('div', { class: 'opt' + (o.correct ? ' correct' : '') },
            h('input', { type: 'radio', name: gname, checked: o.correct, title: 'To\'g\'ri javob', 'aria-label': 'To\'g\'ri javob',
              onchange: () => { q.options.forEach(x => x.correct = false); o.correct = true; markDirty(); drawOpts(); refresh(); } }),
            h('input', { type: 'text', value: o.text, placeholder: `${String.fromCharCode(65 + oi)} variant`, maxlength: 300,
              oninput: e => { o.text = e.target.value; markDirty(); refresh(); } }),
            h('button', { class: 'btn ghost icon-btn', title: 'Variantni o\'chirish', type: 'button',
              onclick: () => { q.options.splice(oi, 1); markDirty(); drawOpts(); refresh(); } }, '✕'));
          return row;
        }), q.options.length < LIM.maxOpts && h('button', { class: 'btn sm', type: 'button', onclick: () => { q.options.push({ text: '', correct: false }); markDirty(); drawOpts(); refresh(); } }, '+ Variant'));
      };
      el.append(
        h('div', { class: 'q-head' }, h('div', { class: 'q-num' }, i + 1), h('div', { style: 'flex:1' }),
          h('button', { class: 'btn ghost icon-btn', title: 'Yuqoriga', type: 'button', disabled: i === 0, onclick: () => move(i, -1) }, '↑'),
          h('button', { class: 'btn ghost icon-btn', title: 'Pastga', type: 'button', disabled: i === S.questions.length - 1, onclick: () => move(i, 1) }, '↓'),
          h('button', { class: 'btn ghost icon-btn danger', title: 'Savolni o\'chirish', type: 'button', onclick: () => { S.questions.splice(i, 1); markDirty(); drawAll(); } }, '🗑')),
        h('textarea', { rows: 2, placeholder: 'Savol matni', value: q.text, 'aria-label': 'Savol matni', oninput: e => { q.text = e.target.value; markDirty(); refresh(); } }),
        h('div', { style: 'height:10px' }), optsBox,
        h('input', { type: 'text', value: q.explanation, placeholder: 'Izoh (ixtiyoriy): to\'g\'ri javob tanlanganda ko\'rsatiladi', style: 'margin-top:6px',
          oninput: e => { q.explanation = e.target.value; markDirty(); refresh(); } }),
        issues);
      drawOpts(); refresh();
      return el;
    }
    function move(i, d) { const j = i + d; if (j < 0 || j >= S.questions.length) return; [S.questions[i], S.questions[j]] = [S.questions[j], S.questions[i]]; markDirty(); drawAll(); }
    function drawAll() {
      list.replaceChildren(...S.questions.map(card));
      if (!S.questions.length) list.append(T.empty('🧩', 'Savollar yo\'q. Yuqoridagi maydonga matnni joylang yoki qo\'lda qo\'shing.'));
      refreshSummary();
    }

    const paste = h('textarea', { rows: 8, placeholder: SAMPLE, 'aria-label': 'Savollar matni' });
    const parseBtn = h('button', { class: 'btn primary', type: 'button' }, 'Savollarni ajratish');
    parseBtn.onclick = () => T.busy(parseBtn, async () => {
      if (!paste.value.trim()) return T.toast('Avval matnni joylang.', 'bad');
      try {
        const d = await api('POST', '/api/parse', { text: paste.value });
        if (!d.count) return T.toast('Savollar topilmadi. Namunadagi formatni tekshiring.', 'bad');
        d.questions.forEach(q => S.questions.push({ text: q.text, explanation: q.explanation || '', options: q.options }));
        const bad = d.questions.filter(q => q.issues.length).length;
        paste.value = ''; markDirty(); drawAll();
        T.toast(`${d.count} ta savol qo'shildi` + (bad ? `, ${bad} tasida tuzatish kerak` : ''), bad ? 'bad' : 'ok');
        list.scrollIntoView({ behavior: 'smooth', block: 'start' });
      } catch (e) { T.toast(e.message, 'bad'); }
    });

    const title = h('input', { type: 'text', value: S.title, maxlength: 150, placeholder: 'Masalan: Geografiya — 5-sinf', oninput: e => { S.title = e.target.value; markDirty(); } });
    const desc = h('input', { type: 'text', value: S.description, maxlength: 1000, placeholder: 'Izoh (ixtiyoriy)', oninput: e => { S.description = e.target.value; markDirty(); } });

    function preview() {
      const body = S.questions.map((q, i) => h('div', { class: 'tg-poll' }, h('div', { class: 'q' }, `${i + 1}. ${q.text || '(savol matni yo\'q)'}`),
        q.options.map(o => h('div', { class: 'o' + (o.correct ? ' c' : '') }, h('i'), o.text || '—', o.correct ? ' ✓' : '')),
        q.explanation && h('div', { class: 'ex' }, '💡 ' + q.explanation)));
      const m = T.modal([h('h3', {}, 'Oldindan ko\'rish'), h('p', { class: 'muted small' }, 'Telegramda har bir savol alohida quiz so\'rovi bo\'ladi.'),
        S.questions.length ? body : h('p', {}, 'Savollar yo\'q.'), h('button', { class: 'btn block', onclick: () => m.close() }, 'Yopish')]);
    }

    async function save(btn) {
      if (!S.title.trim()) { T.toast('Test nomini kiriting.', 'bad'); title.focus(); return null; }
      if (!S.questions.length) { T.toast('Kamida bitta savol qo\'shing.', 'bad'); return null; }
      return T.busy(btn, async () => {
        try {
          const body = { title: S.title, description: S.description, questions: S.questions };
          const d = S.id ? await api('PUT', '/api/tests/' + S.id, body) : await api('POST', '/api/tests', body);
          S.id = d.test.id; dirty = false; T.toast('Saqlandi', 'ok');
          history.replaceState(null, '', '#/test/' + S.id);
          return d.test;
        } catch (e) { T.toast(e.message, 'bad'); return null; }
      });
    }
    const saveBtn = h('button', { class: 'btn', type: 'button' }, 'Saqlash');
    const sendBtn = h('button', { class: 'btn primary', type: 'button' }, 'Saqlash va yuborish');
    saveBtn.onclick = () => save(saveBtn);
    sendBtn.onclick = async () => {
      const bad = S.questions.findIndex(q => problems(q).length);
      if (bad >= 0) { T.toast(`${bad + 1}-savolni tuzating, so'ng yuboring.`, 'bad'); list.children[bad] && list.children[bad].scrollIntoView({ behavior: 'smooth', block: 'center' }); return; }
      const t = await save(sendBtn); if (t) T.go('/send/test/' + t.id);
    };

    drawAll();
    return [
      h('div', { class: 'page-head' }, h('h1', {}, isNew ? 'Yangi test' : 'Testni tahrirlash'), !isNew && h('a', { href: '#/stats/test/' + S.id }, 'Natijalar →')),
      h('div', { class: 'card' }, field('Test nomi', title), field('Izoh', desc)),
      h('div', { class: 'card', style: 'margin-top:16px' }, h('h2', {}, 'Savollarni joylash'),
        h('p', { class: 'muted' }, 'Matnni nusxalab joylang. To\'g\'ri javob oxiriga ', h('b', {}, '*'), ' qo\'yiladi yoki ', h('b', {}, 'Javob: B'), ' qatori yoziladi.'),
        paste, h('div', { class: 'row', style: 'margin-top:10px' }, parseBtn,
          h('button', { class: 'btn', type: 'button', onclick: () => { paste.value = SAMPLE; } }, 'Namuna qo\'yish'))),
      h('h2', { style: 'margin:24px 0 12px' }, 'Savollar'), list,
      h('div', { style: 'margin-top:14px' }, h('button', { class: 'btn', type: 'button', onclick: () => { S.questions.push({ text: '', explanation: '', options: ['', '', '', ''].map(() => ({ text: '', correct: false })) }); markDirty(); drawAll(); list.lastChild.scrollIntoView({ behavior: 'smooth', block: 'center' }); } }, '+ Savol qo\'shish')),
      h('div', { class: 'sticky-bar' }, h('div', { class: 'sticky-bar-in' }, summary,
        h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', onclick: preview }, 'Oldindan ko\'rish'), saveBtn, sendBtn)))
    ];
  }, { auth: true });

  // =============================== SO'ROVNOMA MUHARRIRI ===============================
  T.route(/^\/survey\/(new|\d+)$/, async m => {
    const isNew = m[1] === 'new';
    const loaded = isNew ? { title: '', description: '', anonymous: true, allow_multiple: false, delivery: 'both', status: 'open', questions: [{ text: '', options: [] }], response_count: 0 }
      : (await api('GET', '/api/surveys/' + m[1])).survey;
    const locked = loaded.response_count > 0;
    const S = {
      id: isNew ? null : loaded.id, slug: loaded.slug, title: loaded.title, description: loaded.description || '', anonymous: loaded.anonymous,
      allow_multiple: loaded.allow_multiple, delivery: loaded.delivery, status: loaded.status,
      questions: loaded.questions.map(q => ({ text: q.text, options: q.options.map(o => typeof o === 'string' ? o : o.text).join('\n') }))
    };
    let dirty = false; const md = () => { dirty = true; };
    window.onbeforeunload = () => dirty ? 'Saqlanmagan o\'zgarishlar bor.' : undefined;
    T.onLeave(() => { window.onbeforeunload = null; });

    const list = h('div', { class: 'stack' });
    function drawQs() {
      list.replaceChildren(...S.questions.map((q, i) => h('div', { class: 'q-card' },
        h('div', { class: 'q-head' }, h('div', { class: 'q-num' }, i + 1), h('div', { style: 'flex:1' }),
          !locked && S.questions.length > 1 && h('button', { class: 'btn ghost icon-btn danger', type: 'button', title: 'Savolni o\'chirish', onclick: () => { S.questions.splice(i, 1); md(); drawQs(); } }, '🗑')),
        h('input', { type: 'text', value: q.text, maxlength: 300, placeholder: 'Savol, masalan: Bo\'sh vaqtingizda nima qilishni yoqtirasiz?', disabled: locked, oninput: e => { q.text = e.target.value; md(); } }),
        h('div', { style: 'height:8px' }),
        h('textarea', { rows: 4, value: q.options, disabled: locked, placeholder: 'Javob variantlari — har qatorda bittadan\nKitob o\'qish\nSport\nKino ko\'rish', oninput: e => { q.options = e.target.value; md(); } }),
        h('div', { class: 'hint' }, 'Har bir qator — bitta variant (kamida 2 ta, har biri 100 belgigacha).'))));
    }
    drawQs();

    const title = h('input', { type: 'text', value: S.title, maxlength: 150, placeholder: 'So\'rovnoma nomi', oninput: e => { S.title = e.target.value; md(); } });
    const desc = h('textarea', { rows: 2, value: S.description, maxlength: 1000, placeholder: 'Qisqacha tushuntirish (ixtiyoriy)', oninput: e => { S.description = e.target.value; md(); } });
    const anon = h('input', { type: 'checkbox', checked: S.anonymous, onchange: e => { S.anonymous = e.target.checked; md(); } });
    const multi = h('input', { type: 'checkbox', checked: S.allow_multiple, onchange: e => { S.allow_multiple = e.target.checked; md(); } });
    const delivery = h('select', { onchange: e => { S.delivery = e.target.value; md(); } },
      [['both', 'Bot va havola orqali'], ['bot', 'Faqat Telegram bot orqali'], ['link', 'Faqat sayt havolasi orqali']].map(([v, l]) => h('option', { value: v, selected: S.delivery === v }, l)));
    const status = h('select', { onchange: e => { S.status = e.target.value; md(); } },
      [['open', 'Ochiq — javob qabul qilinadi'], ['closed', 'Yopiq']].map(([v, l]) => h('option', { value: v, selected: S.status === v }, l)));

    const saveBtn = h('button', { class: 'btn primary', type: 'button' }, 'Saqlash');
    const save = (btn) => T.busy(btn, async () => {
      const body = { title: S.title, description: S.description, anonymous: S.anonymous, allow_multiple: S.allow_multiple, delivery: S.delivery, status: S.status,
        questions: S.questions.map(q => ({ text: q.text, options: q.options.split('\n').map(x => x.trim()).filter(Boolean).map(text => ({ text })) })) };
      try {
        const d = S.id ? await api('PUT', '/api/surveys/' + S.id, body) : await api('POST', '/api/surveys', body);
        dirty = false; T.toast('Saqlandi', 'ok');
        if (!S.id) { S.id = d.survey.id; location.replace('#/survey/' + S.id); } else T.render();
        return d.survey;
      } catch (e) { T.toast(e.message, 'bad'); return null; }
    });
    saveBtn.onclick = () => save(saveBtn);
    const sendBtn = h('button', { class: 'btn', type: 'button' }, 'Saqlash va yuborish');
    sendBtn.onclick = async () => { const s = await save(sendBtn); if (s) T.go('/send/survey/' + s.id); };

    const link = S.slug ? location.origin + '/s/' + S.slug : null;
    return [
      h('div', { class: 'page-head' }, h('h1', {}, isNew ? 'Yangi so\'rovnoma' : 'So\'rovnomani tahrirlash'), !isNew && h('a', { href: '#/stats/survey/' + S.id }, `Natijalar (${loaded.response_count}) →`)),
      locked && h('div', { class: 'alert warn' }, 'Bu so\'rovnomaga javoblar kelgan, shu sabab savollarni o\'zgartirib bo\'lmaydi. Nom, sozlamalar va holatni o\'zgartirish mumkin.'),
      h('div', { class: 'card' }, field('Nomi', title), field('Tavsif', desc)),
      h('div', { class: 'card', style: 'margin-top:16px' }, h('h2', {}, 'Sozlamalar'),
        h('label', { class: 'check', style: 'margin-bottom:12px' }, anon, h('span', {}, 'Anonim so\'rovnoma', h('div', { class: 'hint' }, 'Yoqilsa, ishtirokchining ismi va Telegram ID\'si saqlanmaydi.'))),
        h('label', { class: 'check', style: 'margin-bottom:14px' }, multi, h('span', {}, 'Bir kishi bir necha marta javob bera oladi')),
        h('div', { class: 'grid2' }, field('Tarqatish usuli', delivery), !isNew && field('Holati', status)),
        h('p', { class: 'small muted' }, 'Psixologik mavzudagi so\'rovnoma natijalari tibbiy yoki klinik tashxis hisoblanmaydi.'),
        link && h('div', { class: 'field' }, h('label', {}, 'Ommaviy havola'), h('div', { class: 'row' }, h('input', { type: 'text', readonly: true, value: link, style: 'flex:1' }),
          h('button', { class: 'btn sm', type: 'button', onclick: () => navigator.clipboard.writeText(link).then(() => T.toast('Nusxalandi', 'ok')) }, 'Nusxalash')))),
      h('h2', { style: 'margin:24px 0 12px' }, 'Savollar'), list,
      !locked && h('div', { style: 'margin-top:14px' }, h('button', { class: 'btn', type: 'button', onclick: () => { S.questions.push({ text: '', options: '' }); md(); drawQs(); } }, '+ Savol qo\'shish')),
      h('div', { class: 'sticky-bar' }, h('div', { class: 'sticky-bar-in' }, h('span', { class: 'muted' }, 'To\'g\'ri/noto\'g\'ri javob talab qilinmaydi'), h('div', { class: 'row' }, saveBtn, sendBtn)))
    ];
  }, { auth: true });

  // =============================== YUBORISH ===============================
  const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : 'k' + Date.now() + Math.random().toString(16).slice(2));

  T.route(/^\/send\/(test|survey)\/(\d+)$/, async m => {
    const kind = m[1], id = m[2];
    const [item, st, chats] = await Promise.all([api('GET', `/api/${kind}s/${id}`), api('GET', '/api/telegram/status'), api('GET', '/api/chats')]);
    const it = item[kind];
    const key = uuid();  // sahifa ochilganda bir marta yaratiladi: ikki marta bosish takroriy yuborishga olib kelmaydi
    let chosen = chats.chats.find(c => c.can_post) || null;
    const out = [h('div', { class: 'page-head' }, h('h1', {}, 'Telegramga yuborish'))];
    out.push(h('div', { class: 'card' }, h('div', { class: 't', style: 'font-weight:700' }, (kind === 'test' ? '📝 ' : '📊 ') + it.title),
      h('div', { class: 'muted' }, `${it.questions.length} ta savol`, kind === 'test' ? ' — har biri alohida quiz so\'rovi sifatida yuboriladi' : ' — guruh/kanalga so\'rovnoma havolasi va tugmalari yuboriladi')));
    if (kind === 'test' && !it.valid) {
      const bad = it.questions.map((q, i) => [i + 1, q.issues.filter(x => x.level === 'error')]).filter(x => x[1].length);
      out.push(h('div', { class: 'alert bad', style: 'margin-top:16px' }, h('b', {}, 'Testda tuzatilishi kerak bo\'lgan savollar bor:'),
        h('ul', {}, bad.slice(0, 8).map(([n, is]) => h('li', {}, `${n}-savol: ${is.map(x => x.msg).join(' ')}`))), bad.length > 8 && `…va yana ${bad.length - 8} ta. `,
        h('a', { href: '#/test/' + id }, 'Tahrirlashga o\'tish →')));
      return out;
    }
    if (kind === 'survey' && it.status !== 'open') { out.push(h('div', { class: 'alert warn', style: 'margin-top:16px' }, 'So\'rovnoma yopiq. ', h('a', { href: '#/survey/' + id }, 'Qayta ochish →'))); return out; }
    if (!st.linked) { out.push(h('div', { class: 'alert warn', style: 'margin-top:16px' }, 'Avval Telegram akkauntingizni ulang. ', h('a', { href: '#/cabinet' }, 'Kabinetga o\'tish →'))); return out; }
    if (!chats.chats.length) {
      out.push(h('div', { class: 'card', style: 'margin-top:16px' }, T.empty('💬', 'Hali guruh yoki kanal ulanmagan.', h('a', { class: 'btn primary', href: '#/cabinet' }, 'Guruh/kanal ulash'))));
      return out;
    }
    const radios = h('div', { class: 'list' }, chats.chats.map(c => h('label', { class: 'item', style: 'cursor:pointer' },
      h('span', { class: 'row' }, h('input', { type: 'radio', name: 'chat', checked: chosen && chosen.id === c.id, disabled: !c.can_post, onchange: () => { chosen = c; } }),
        h('span', {}, h('div', { class: 't' }, (c.type === 'channel' ? '📢 ' : '👥 ') + c.title), h('div', { class: 'meta' }, c.username ? '@' + c.username : 'ID ' + c.chat_id))),
      c.can_post ? null : h('span', { class: 'badge bad' }, 'Ruxsat yo\'q'))));
    const btn = h('button', { class: 'btn primary block', type: 'button' }, 'Yuborish');
    btn.onclick = async () => {
      if (!chosen) return T.toast('Manzilni tanlang.', 'bad');
      const what = kind === 'test' ? `${it.questions.length} ta quiz so'rovi` : 'so\'rovnoma xabari';
      if (!(await T.confirm(`${what} «${chosen.title}» ga yuboriladi. Davom etasizmi?`, 'Yuborish'))) return;
      await T.busy(btn, async () => {
        try {
          const d = await api('POST', '/api/send', { kind, ref_id: +id, chat_id: chosen.id, send_key: key });
          T.go('/sending/' + d.send.id);
        } catch (e) { T.toast(e.message, 'bad'); }
      });
    };
    out.push(h('div', { class: 'card', style: 'margin-top:16px' }, h('h2', {}, 'Manzilni tanlang'), radios,
      h('p', { class: 'hint' }, 'Bot tanlangan guruh/kanalga qo\'shilgan va yuborish huquqiga ega bo\'lishi kerak. Yuborishdan oldin ruxsatlar qayta tekshiriladi.'),
      h('div', { style: 'height:12px' }), btn));
    return out;
  }, { auth: true });

  T.route(/^\/sending\/(\d+)$/, async m => {
    const id = m[1];
    const box = h('div', { class: 'card' });
    let timer = null, stopped = false;
    T.onLeave(() => { stopped = true; clearTimeout(timer); });
    async function tick() {
      let d;
      try { d = await api('GET', '/api/sends/' + id); } catch (e) { box.replaceChildren(h('div', { class: 'alert bad' }, e.message)); return; }
      if (stopped) return;
      const s = d.send, done = s.sent + s.failed, active = s.status === 'queued' || s.status === 'running';
      const failedItems = d.items.filter(i => i.status === 'failed');
      const retry = h('button', { class: 'btn primary', type: 'button' }, 'Xatolarni qayta yuborish');
      retry.onclick = () => T.busy(retry, async () => { try { await api('POST', `/api/sends/${id}/retry`); tick(); } catch (e) { T.toast(e.message, 'bad'); } });
      box.replaceChildren(
        h('div', { class: 'row between' }, h('h2', { style: 'margin:0' }, s.title), T.statusBadge(s.status)),
        h('p', { class: 'muted' }, 'Manzil: ' + s.chat_title),
        h('div', { class: 'bar ' + (s.failed ? '' : 'ok'), style: 'margin:12px 0' }, h('i', { style: `width:${s.total ? Math.round(100 * done / s.total) : 0}%` })),
        h('div', { class: 'row' }, h('span', { class: 'badge ok' }, `Yuborildi: ${s.sent}`), h('span', { class: 'badge ' + (s.failed ? 'bad' : '') }, `Xato: ${s.failed}`), h('span', { class: 'badge' }, `Jami: ${s.total}`),
          active && h('span', { class: 'spinner' })),
        s.error && h('div', { class: 'alert bad', style: 'margin-top:14px' }, s.error),
        failedItems.length > 0 && !active && h('div', { style: 'margin-top:14px' }, h('h3', {}, 'Yuborilmagan savollar'),
          h('ul', {}, failedItems.slice(0, 20).map(i => h('li', {}, `${i.position + 1}. ${i.label.slice(0, 60)} — `, h('span', { class: 'issue' }, i.error || 'xato'))))),
        !active && s.status === 'done' && h('div', { class: 'alert ok', style: 'margin-top:14px' }, 'Hammasi muvaffaqiyatli yuborildi ✅'),
        !active && s.failed > 0 && h('div', { class: 'row', style: 'margin-top:14px' }, retry),
        h('div', { class: 'row', style: 'margin-top:16px' }, h('a', { class: 'btn', href: '#/history' }, 'Yuborishlar tarixi'), h('a', { class: 'btn', href: '#/library' }, 'Materiallarim')));
      if (active) timer = setTimeout(tick, 1500);
    }
    await tick();
    return [h('div', { class: 'page-head' }, h('h1', {}, 'Yuborish holati')), box];
  }, { auth: true });
})();
