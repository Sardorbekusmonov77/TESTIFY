/* TESTIFY — natijalar, kabinet, tarix, administrator paneli */
(function () {
  'use strict';
  const T = window.T, { h, api, field } = T;

  const cssVar = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || '#4338ca';
  const pct = v => (Math.round(v * 10) / 10) + '%';

  function resultRows(opts, extra) {
    return h('div', {}, opts.map(o => h('div', { class: 'res-row' + (o.top || o.correct ? ' top-pick' : '') },
      h('div', { class: 'top' }, h('span', { class: 'name' }, o.text, o.top ? ' 🏆' : '', o.correct ? ' ✓' : ''), h('span', {}, `${o.count} · ${pct(o.percent)}`)),
      h('div', { class: 'bar' + (o.correct ? ' ok' : '') }, h('i', { style: `width:${o.percent}%` })))), extra);
  }

  function chart(opts) {
    if (!window.Chart) return null;  // Chart.js yuklanmasa, jadval/chiziqlar baribir ko'rinadi
    const box = h('div', { class: 'chart-box' }), cv = h('canvas', { role: 'img', 'aria-label': 'Natijalar grafigi' });
    box.append(cv);
    const c = new window.Chart(cv, {
      type: 'bar',
      data: { labels: opts.map(o => o.text.length > 28 ? o.text.slice(0, 27) + '…' : o.text), datasets: [{ data: opts.map(o => o.count), backgroundColor: opts.map(o => o.top ? cssVar('--ok') : cssVar('--primary')), borderRadius: 6 }] },
      options: { indexAxis: 'y', responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { x: { beginAtZero: true, ticks: { precision: 0 } } } }
    });
    T.onLeave(() => c.destroy());
    return box;
  }

  // =============================== NATIJALAR ===============================
  T.route(/^\/stats\/survey\/(\d+)$/, async m => {
    const d = await api('GET', `/api/surveys/${m[1]}/stats`);
    const out = [h('div', { class: 'page-head' }, h('div', {}, h('h1', {}, d.survey.title), h('span', { class: 'badge ' + (d.survey.status === 'open' ? 'ok' : '') }, d.survey.status === 'open' ? 'Ochiq' : 'Yopiq'),
      ' ', h('span', { class: 'badge info' }, d.survey.anonymous ? 'Anonim' : 'Ismli')),
      h('div', { class: 'row' }, h('button', { class: 'btn', onclick: () => T.render() }, '↻ Yangilash'), h('a', { class: 'btn', href: '#/survey/' + m[1] }, 'Tahrirlash'), h('a', { class: 'btn primary', href: '#/send/survey/' + m[1] }, 'Yuborish'))),
      h('div', { class: 'grid4' }, [['Jami ishtirokchi', d.total], ['Bot orqali', d.by_source.bot || 0], ['Sayt orqali', d.by_source.web || 0], ['Savollar', d.questions.length]].map(([l, v]) => h('div', { class: 'stat' }, h('b', {}, v), h('span', {}, l))))];
    if (!d.total) out.push(h('div', { class: 'card', style: 'margin-top:16px' }, T.empty('⏳', 'Hali javob kelmagan. So\'rovnomani Telegramga yuboring yoki havolani ulashing.')));
    else d.questions.forEach((q, i) => out.push(h('div', { class: 'card', style: 'margin-top:16px' }, h('h3', {}, `${i + 1}. ${q.text}`), h('p', { class: 'muted small' }, `${q.answered} ta javob`),
      chart(q.options), resultRows(q.options,
        q.answered ? h('p', { class: 'small muted' }, 'Eng ko\'p tanlangan: ', h('b', {}, q.options.filter(o => o.top).map(o => o.text).join(', '))) : null))));
    if (!d.survey.anonymous) {
      const r = await api('GET', `/api/surveys/${m[1]}/responses`);
      out.push(h('div', { class: 'card', style: 'margin-top:16px' }, h('h2', {}, 'Ishtirokchilar javoblari'), r.responses.length ? h('div', { class: 'tbl-wrap' }, h('table', {},
        h('thead', {}, h('tr', {}, ['Ism', 'Manba', 'Sana', 'Javoblar'].map(x => h('th', {}, x)))),
        h('tbody', {}, r.responses.map(x => h('tr', {}, h('td', {}, x.name), h('td', {}, x.source === 'bot' ? 'Bot' : 'Sayt'), h('td', {}, T.fmtDate(x.completed_at)),
          h('td', {}, x.answers.map(a => h('div', {}, h('span', { class: 'muted' }, a.q + ': '), a.a)))))))) : h('p', { class: 'muted' }, 'Hali yo\'q.')));
    }
    return out;
  }, { auth: true });

  T.route(/^\/stats\/test\/(\d+)$/, async m => {
    const d = await api('GET', `/api/tests/${m[1]}/stats`);
    const out = [h('div', { class: 'page-head' }, h('h1', {}, d.test.title), h('div', { class: 'row' }, h('button', { class: 'btn', onclick: () => T.render() }, '↻ Yangilash'),
      h('a', { class: 'btn', href: '#/test/' + m[1] }, 'Tahrirlash'), h('a', { class: 'btn primary', href: '#/send/test/' + m[1] }, 'Yuborish'))),
      h('div', { class: 'alert' }, 'Quiz natijalari bot ishlab turgan paytda Telegramdan olinadi. Yuborilgan har bir so\'rov bo\'yicha ovozlar shu yerda yig\'iladi.')];
    if (!d.sends.length) out.push(h('div', { class: 'card' }, T.empty('📭', 'Bu test hali Telegramga yuborilmagan.')));
    d.sends.forEach(s => {
      const voters = s.questions.reduce((a, q) => Math.max(a, q.total), 0);
      out.push(h('div', { class: 'card', style: 'margin-top:16px' }, h('div', { class: 'row between' }, h('h2', { style: 'margin:0' }, s.send.chat_title), T.statusBadge(s.send.status)),
        h('p', { class: 'muted small' }, `${T.fmtDate(s.send.created_at)} · ${s.send.sent}/${s.send.total} savol yuborilgan · eng ko'p ishtirok: ${voters}`),
        s.questions.map((q, i) => h('details', { style: 'margin:8px 0' }, h('summary', { style: 'cursor:pointer;font-weight:600' }, `${i + 1}. ${q.label}`, ' ', h('span', { class: 'badge ' + (q.total ? 'info' : '') }, `${q.total} ovoz`), q.total ? ' ' : '', q.total ? h('span', { class: 'badge ok' }, `${pct(q.correct_percent)} to'g'ri`) : ''),
          q.status !== 'sent' ? h('p', { class: 'issue' }, 'Bu savol yuborilmagan.') : resultRows(q.options)))));
    });
    return out;
  }, { auth: true });

  // =============================== KABINET ===============================
  T.route(/^\/cabinet$/, async () => {
    const [tests, surveys, st, chats, sends] = await Promise.all([api('GET', '/api/tests'), api('GET', '/api/surveys'), api('GET', '/api/telegram/status'), api('GET', '/api/chats'), api('GET', '/api/sends')]);
    const u = T.state.user;
    let stopped = false, timer = null; T.onLeave(() => { stopped = true; clearTimeout(timer); });

    // --- profil
    const name = h('input', { type: 'text', value: u.name, maxlength: 80 });
    const saveName = h('button', { class: 'btn', type: 'button' }, 'Saqlash');
    saveName.onclick = () => T.busy(saveName, async () => { try { const d = await api('PUT', '/api/auth/profile', { name: name.value }); T.state.user = d.user; T.renderNav(); T.toast('Saqlandi', 'ok'); } catch (e) { T.toast(e.message, 'bad'); } });
    const oldPw = h('input', { type: 'password', autocomplete: 'current-password' }), newPw = h('input', { type: 'password', autocomplete: 'new-password', minlength: 8 });
    const savePw = h('button', { class: 'btn', type: 'button' }, 'Parolni almashtirish');
    savePw.onclick = () => T.busy(savePw, async () => { try { await api('POST', '/api/auth/password', { old: oldPw.value, new: newPw.value }); oldPw.value = newPw.value = ''; T.toast('Parol yangilandi', 'ok'); } catch (e) { T.toast(e.message, 'bad'); } });

    // --- Telegram ulanishi
    const tgBox = h('div');
    function drawTg(s) {
      if (s.linked) {
        const off = h('button', { class: 'btn danger', type: 'button' }, 'Uzish');
        off.onclick = async () => {
          if (!(await T.confirm('Telegram akkaunti TESTIFY hisobidan uziladi. Botni guruh/kanaldan olib tashlash alohida amal bo\'lib, u avtomatik bajarilmaydi.', 'Uzish', true))) return;
          try { await api('DELETE', '/api/telegram/link'); T.state.user.telegram_linked = false; T.render(); } catch (e) { T.toast(e.message, 'bad'); }
        };
        tgBox.replaceChildren(h('div', { class: 'row between' }, h('div', {}, h('span', { class: 'badge ok' }, 'Ulangan'), ' ', h('b', {}, s.username ? '@' + s.username : s.name), h('div', { class: 'muted small' }, 'Ulangan sana: ' + T.fmtDate(s.linked_at))), off),
          h('p', { class: 'muted small', style: 'margin-top:10px' }, 'Keyingi kirishlarda qayta ulash shart emas.'));
      } else {
        const btn = h('button', { class: 'btn primary', type: 'button' }, 'Telegram botni ulash');
        btn.onclick = () => T.busy(btn, async () => {
          try {
            const d = await api('POST', '/api/telegram/link');
            tgBox.replaceChildren(h('div', { class: 'alert' }, '1) Pastdagi tugma orqali botni oching. 2) Telegramda ', h('b', {}, 'Start'), ' tugmasini bosing. Havola 10 daqiqa amal qiladi.'),
              h('a', { class: 'btn primary', href: d.url, target: '_blank', rel: 'noopener' }, 'Telegramda ochish'), h('span', { class: 'muted small', style: 'margin-left:12px' }, 'Ulanish kutilmoqda… ', h('span', { class: 'spinner' })));
            const poll = async () => {
              if (stopped) return;
              try { const s2 = await api('GET', '/api/telegram/status'); if (s2.linked) { T.state.user.telegram_linked = true; T.toast('Telegram ulandi ✅', 'ok'); return T.render(); } } catch (e) { /* e'tiborsiz */ }
              timer = setTimeout(poll, 3000);
            };
            timer = setTimeout(poll, 3000);
          } catch (e) { T.toast(e.message, 'bad'); }
        });
        tgBox.replaceChildren(h('div', { class: 'row between' }, h('span', { class: 'badge' }, 'Ulanmagan'), btn),
          !s.bot_configured && h('div', { class: 'alert warn', style: 'margin-top:12px' }, 'Bot serverda sozlanmagan (BOT_TOKEN). Administratorga murojaat qiling.'));
      }
    }
    drawTg(st);

    // --- guruh/kanallar
    const chatBox = h('div', { class: 'list' });
    const chatIn = h('input', { type: 'text', placeholder: '@kanal_nomi, t.me havolasi yoki chat ID', disabled: !st.linked });
    const addBtn = h('button', { class: 'btn primary', type: 'button', disabled: !st.linked }, 'Ulash');
    function drawChats(list) {
      chatBox.replaceChildren(...(list.length ? list.map(c => {
        const chk = h('button', { class: 'btn sm', type: 'button' }, 'Tekshirish');
        chk.onclick = () => T.busy(chk, async () => { try { await api('POST', `/api/chats/${c.id}/check`); T.toast('Bot huquqlari joyida ✅', 'ok'); } catch (e) { T.toast(e.message, 'bad'); } T.render(); });
        return h('div', { class: 'item' }, h('div', {}, h('div', { class: 't' }, (c.type === 'channel' ? '📢 ' : '👥 ') + c.title), h('div', { class: 'meta' }, c.username ? '@' + c.username : 'ID ' + c.chat_id)),
          h('div', { class: 'row' }, h('span', { class: 'badge ' + (c.can_post ? 'ok' : 'bad') }, c.can_post ? 'Yuborish mumkin' : 'Ruxsat yo\'q'), chk,
            h('button', { class: 'btn sm danger', type: 'button', onclick: async () => { if (await T.confirm(`«${c.title}» ro'yxatdan olib tashlansinmi? Bot guruh/kanaldan chiqarilmaydi.`, 'Olib tashlash', true)) { await api('DELETE', '/api/chats/' + c.id); T.render(); } } }, 'Olib tashlash')));
      }) : [h('p', { class: 'muted' }, st.linked ? 'Hali guruh yoki kanal ulanmagan.' : 'Avval Telegram akkauntini ulang.')]));
    }
    drawChats(chats.chats);
    addBtn.onclick = () => T.busy(addBtn, async () => { try { await api('POST', '/api/chats', { chat: chatIn.value }); T.toast('Ulandi ✅', 'ok'); T.render(); } catch (e) { T.toast(e.message, 'bad'); } });
    const botName = st.bot_username ? '@' + st.bot_username : 'TESTIFY boti';

    const stat = (l, v) => h('div', { class: 'stat' }, h('b', {}, v), h('span', {}, l));
    return [h('div', { class: 'page-head' }, h('h1', {}, 'Shaxsiy kabinet')),
      h('div', { class: 'grid4' }, stat('Testlar', tests.tests.length), stat('So\'rovnomalar', surveys.surveys.length), stat('Yuborishlar', sends.sends.length), stat('Guruh/kanallar', chats.chats.length)),
      h('div', { class: 'grid2', style: 'margin-top:16px' },
        h('div', { class: 'card' }, h('h2', {}, 'Profil'), field('Ism', name), h('div', { class: 'field' }, h('label', {}, 'Email'), h('div', {}, u.email)), saveName,
          h('hr', { style: 'border:0;border-top:1px solid var(--line);margin:18px 0' }), h('h3', {}, 'Parolni almashtirish'), field('Joriy parol', oldPw), field('Yangi parol', newPw), savePw),
        h('div', { class: 'card' }, h('h2', {}, 'Telegram akkaunti'), tgBox)),
      h('div', { class: 'card', style: 'margin-top:16px' }, h('h2', {}, 'Guruh va kanallar'),
        h('ol', { class: 'muted' }, h('li', {}, `${botName} ni guruhingizga qo'shing. Kanal uchun uni administrator qiling va «Xabar yuborish» huquqini bering.`),
          h('li', {}, 'Bot qo\'shilganda manzil ba\'zan avtomatik ro\'yxatga tushadi; bo\'lmasa, pastda @username yoki ID kiriting.'), h('li', {}, 'Siz ham shu guruh/kanalning administratori bo\'lishingiz kerak.')),
        h('div', { class: 'row', style: 'margin:12px 0' }, h('div', { style: 'flex:1;min-width:220px' }, chatIn), addBtn), chatBox),
      h('div', { class: 'card', style: 'margin-top:16px' }, h('div', { class: 'row between' }, h('h2', { style: 'margin:0' }, 'So\'nggi yuborishlar'), h('a', { href: '#/history' }, 'Barchasi →')),
        sends.sends.length ? sendsTable(sends.sends.slice(0, 5)) : h('p', { class: 'muted' }, 'Hali yuborilmagan.'))];
  }, { auth: true });

  function sendsTable(rows, admin) {
    return h('div', { class: 'tbl-wrap' }, h('table', {}, h('thead', {}, h('tr', {}, ['Sana', admin && 'Foydalanuvchi', 'Material', 'Manzil', 'Holat', 'Natija', ''].filter(x => x !== false).map(x => h('th', {}, x)))),
      h('tbody', {}, rows.map(r => h('tr', {}, h('td', {}, T.fmtDate(r.created_at)), admin && h('td', {}, r.email), h('td', {}, (r.kind === 'test' ? '📝 ' : '📊 ') + r.title), h('td', {}, r.chat_title),
        h('td', {}, T.statusBadge(r.status)), h('td', {}, `${r.sent}/${r.total}`, r.failed ? h('span', { class: 'issue' }, ` (${r.failed} xato)`) : ''),
        h('td', {}, admin ? (r.error || '') : h('a', { href: '#/sending/' + r.id }, 'Batafsil')))))));
  }

  // =============================== TARIX ===============================
  T.route(/^\/history$/, async () => {
    const d = await api('GET', '/api/sends');
    return [h('div', { class: 'page-head' }, h('h1', {}, 'Yuborishlar tarixi')),
      h('div', { class: 'card' }, d.sends.length ? sendsTable(d.sends) : T.empty('📭', 'Hali hech narsa yuborilmagan.', h('a', { class: 'btn primary', href: '#/library' }, 'Materiallarga o\'tish')))];
  }, { auth: true });

  // =============================== ADMIN ===============================
  T.route(/^\/admin$/, async () => {
    let tab = sessionStorage.getItem('admintab') || 'stats';
    const body = h('div'), tabs = h('div', { class: 'tabs' });
    const names = [['stats', 'Statistika'], ['users', 'Foydalanuvchilar'], ['bot', 'Bot holati'], ['sends', 'Yuborishlar'], ['errors', 'Xatoliklar'], ['log', 'Amallar jurnali']];
    async function draw() {
      tabs.replaceChildren(...names.map(([k, l]) => h('button', { class: 'tab' + (tab === k ? ' active' : ''), onclick: () => { tab = k; sessionStorage.setItem('admintab', k); draw(); } }, l)));
      body.replaceChildren(h('div', { class: 'loading' }, h('span', { class: 'spinner' })));
      try { body.replaceChildren(await panels[tab]()); } catch (e) { body.replaceChildren(h('div', { class: 'alert bad' }, e.message)); }
    }
    const panels = {
      async stats() {
        const s = await api('GET', '/api/admin/stats');
        const L = [['users', 'Foydalanuvchilar'], ['users_active', 'Faol'], ['users_telegram', 'Telegram ulagan'], ['tests', 'Testlar'], ['questions', 'Test savollari'], ['surveys', 'So\'rovnomalar'], ['responses', 'So\'rovnoma javoblari'],
          ['chats', 'Ulangan guruh/kanal'], ['sends', 'Yuborishlar'], ['sends_failed', 'Xatoli yuborishlar'], ['errors_24h', 'Xatoliklar (24 soat)']];
        return h('div', { class: 'grid4' }, L.map(([k, l]) => h('div', { class: 'stat' }, h('b', {}, s[k]), h('span', {}, l))));
      },
      async users() {
        const q = h('input', { type: 'search', placeholder: 'Ism yoki email bo\'yicha qidirish' }), tbody = h('tbody'), info = h('div', { class: 'muted small' });
        async function load() {
          const d = await api('GET', '/api/admin/users?q=' + encodeURIComponent(q.value));
          info.textContent = `Jami: ${d.total}`;
          tbody.replaceChildren(...d.users.map(u => {
            const act = (label, payload, danger) => h('button', { class: 'btn sm' + (danger ? ' danger' : ''), onclick: async () => {
              try { await api('PATCH', '/api/admin/users/' + u.id, payload); T.toast('Bajarildi', 'ok'); load(); } catch (e) { T.toast(e.message, 'bad'); } } }, label);
            return h('tr', {}, h('td', {}, h('b', {}, u.name), h('div', { class: 'muted small' }, u.email)), h('td', {}, u.role === 'admin' ? h('span', { class: 'badge info' }, 'Admin') : 'Foydalanuvchi'),
              h('td', {}, u.is_active ? h('span', { class: 'badge ok' }, 'Faol') : h('span', { class: 'badge bad' }, 'Bloklangan'), !u.email_verified && h('span', { class: 'badge warn' }, 'Tasdiqlanmagan')),
              h('td', {}, u.tg ? (u.telegram_username ? '@' + u.telegram_username : 'Ulangan') : '—'), h('td', {}, `${u.tests} / ${u.surveys}`), h('td', {}, T.fmtDate(u.created_at)),
              h('td', {}, h('div', { class: 'row', style: 'gap:6px' }, u.is_active ? act('Bloklash', { is_active: false }, true) : act('Faollashtirish', { is_active: true }),
                u.role === 'admin' ? act('Adminlikni olish', { role: 'user' }) : act('Admin qilish', { role: 'admin' }), u.tg && act('Telegramni uzish', { unlink_telegram: true }))));
          }));
        }
        let t; q.oninput = () => { clearTimeout(t); t = setTimeout(load, 300); };
        await load();
        return h('div', { class: 'card' }, h('div', { class: 'row between', style: 'margin-bottom:12px' }, h('div', { style: 'flex:1;min-width:200px' }, q), info),
          h('div', { class: 'tbl-wrap' }, h('table', {}, h('thead', {}, h('tr', {}, ['Foydalanuvchi', 'Rol', 'Holat', 'Telegram', 'Test / so\'rovnoma', 'Ro\'yxatdan o\'tgan', ''].map(x => h('th', {}, x)))), tbody)));
      },
      async bot() {
        const b = await api('GET', '/api/admin/bot'), p = b.polling;
        return h('div', { class: 'card' }, h('h2', {}, 'Telegram bot'),
          !b.configured ? h('div', { class: 'alert bad' }, 'BOT_TOKEN sozlanmagan.') : b.ok ? h('div', { class: 'alert ok' }, `Bot ishlayapti: @${b.username} (${b.name})`) : h('div', { class: 'alert bad' }, 'Bot API xatosi: ' + b.error),
          h('p', {}, 'Yangilanishlarni qabul qilish (polling): ', p ? [h('span', { class: 'badge ' + (p.last_error ? 'bad' : 'ok') }, p.last_error ? 'Xato' : 'Ishlayapti'), ` Oxirgi muvaffaqiyatli so'rov: ${T.fmtDate(p.last_ok)}. Qayta ishlangan yangilanishlar: ${p.updates}.`, p.last_error && h('div', { class: 'issue' }, p.last_error)] : h('span', { class: 'badge warn' }, 'Bu jarayonda ishga tushirilmagan')));
      },
      async sends() { const d = await api('GET', '/api/admin/sends'); return h('div', { class: 'card' }, d.sends.length ? sendsTable(d.sends, true) : T.empty('📭', 'Yuborishlar yo\'q.')); },
      async errors() {
        const d = await api('GET', '/api/admin/errors');
        return h('div', { class: 'card' }, d.errors.length ? h('div', { class: 'tbl-wrap' }, h('table', {}, h('thead', {}, h('tr', {}, ['Sana', 'Manba', 'Xabar'].map(x => h('th', {}, x)))), h('tbody', {}, d.errors.map(e => h('tr', {}, h('td', {}, T.fmtDate(e.created_at)), h('td', {}, e.source), h('td', {}, e.message)))))) : T.empty('✅', 'Xatoliklar qayd etilmagan.'));
      },
      async log() {
        const d = await api('GET', '/api/admin/log');
        return h('div', { class: 'card' }, d.log.length ? h('div', { class: 'tbl-wrap' }, h('table', {}, h('thead', {}, h('tr', {}, ['Sana', 'Administrator', 'Amal', 'Obyekt'].map(x => h('th', {}, x)))), h('tbody', {}, d.log.map(e => h('tr', {}, h('td', {}, T.fmtDate(e.created_at)), h('td', {}, e.admin || e.admin_id), h('td', {}, e.action), h('td', {}, e.target)))))) : T.empty('📜', 'Jurnal bo\'sh.'));
      }
    };
    await draw();
    return [h('div', { class: 'page-head' }, h('h1', {}, 'Administrator paneli')), tabs, body];
  }, { auth: true, admin: true });
})();
