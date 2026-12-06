/* TESTIFY — yadro: yordamchilar, API, marshrutlash, autentifikatsiya sahifalari, bosh sahifa, kutubxona */
(function () {
  'use strict';
  const T = window.T = { state: { user: null, csrf: null, bot: null }, routes: [], cleanups: [] };

  // ---------- DOM yordamchisi (matnlar doimo textContent orqali — XSS dan himoya) ----------
  const h = T.h = function (tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') e.className = v;
      else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
      else if (k === 'value' || k === 'checked' || k === 'disabled' || k === 'selected') e[k] = v;
      else e.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid == null || kid === false) continue;
      e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
    return e;
  };

  T.fmtDate = function (s) {
    if (!s) return '—';
    const d = new Date(s.replace(' ', 'T') + 'Z');
    if (isNaN(d)) return s;
    const p = n => String(n).padStart(2, '0');
    return `${p(d.getDate())}.${p(d.getMonth() + 1)}.${d.getFullYear()} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };

  T.toast = function (msg, kind) {
    const el = h('div', { class: 'toast ' + (kind || '') }, msg);
    document.getElementById('toasts').append(el);
    setTimeout(() => el.remove(), kind === 'bad' ? 6000 : 3500);
  };

  T.modal = function (content) {
    const bg = h('div', { class: 'modal-bg', onclick: e => { if (e.target === bg) close(); } },
      h('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true' }, content));
    const onKey = e => { if (e.key === 'Escape') close(); };
    function close() { bg.remove(); document.removeEventListener('keydown', onKey); }
    document.addEventListener('keydown', onKey);
    document.body.append(bg);
    return { close };
  };

  T.confirm = function (message, okText, danger) {
    return new Promise(resolve => {
      let m;
      const done = v => { m.close(); resolve(v); };
      m = T.modal([h('h3', {}, 'Tasdiqlang'), h('p', {}, message),
        h('div', { class: 'row', style: 'justify-content:flex-end' },
          h('button', { class: 'btn', onclick: () => done(false) }, 'Bekor qilish'),
          h('button', { class: 'btn ' + (danger ? 'danger' : 'primary'), onclick: () => done(true) }, okText || 'Ha'))]);
    });
  };

  // ---------- API ----------
  T.api = async function (method, url, body) {
    const opts = { method, credentials: 'same-origin', headers: {} };
    if (T.state.csrf) opts.headers['X-CSRF-Token'] = T.state.csrf;
    if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
    let res;
    try { res = await fetch(url, opts); } catch (e) { throw Object.assign(new Error('Serverga ulanib bo\'lmadi. Internetni tekshiring.'), { status: 0 }); }
    let data = {};
    try { data = await res.json(); } catch (e) { /* bo'sh javob */ }
    if (!res.ok) {
      if (res.status === 401 && T.state.user) { T.state.user = null; T.renderNav(); T.go('/login'); }
      throw Object.assign(new Error(data.error || 'Xatolik yuz berdi'), { status: res.status, data });
    }
    return data;
  };
  const api = T.api;

  T.loadMe = async function () {
    const d = await api('GET', '/api/auth/me');
    T.state.user = d.user; T.state.csrf = d.csrf; T.state.bot = d.bot_username;
  };

  // ---------- marshrutlash ----------
  T.route = (re, fn, opts) => T.routes.push({ re, fn, opts: opts || {} });
  T.go = p => { if (location.hash === '#' + p) T.render(); else location.hash = p; };
  T.onLeave = fn => T.cleanups.push(fn);
  T.query = () => Object.fromEntries(new URLSearchParams((location.hash.split('?')[1] || '')));

  T.render = async function () {
    T.cleanups.splice(0).forEach(f => { try { f(); } catch (e) { /* e'tiborsiz */ } });
    const path = (location.hash.slice(1) || '/').split('?')[0];
    const app = document.getElementById('app');
    T.renderNav(path);
    for (const r of T.routes) {
      const m = path.match(r.re);
      if (!m) continue;
      if (r.opts.auth && !T.state.user) { sessionStorage.setItem('after', location.hash); return T.go('/login'); }
      if (r.opts.admin && (!T.state.user || T.state.user.role !== 'admin')) return T.go('/');
      app.replaceChildren(h('div', { class: 'loading' }, h('span', { class: 'spinner' })));
      try {
        const node = await r.fn(m, T.query());
        app.replaceChildren(...[].concat(node));
        window.scrollTo(0, 0);
      } catch (e) {
        app.replaceChildren(h('div', { class: 'card' }, h('div', { class: 'alert bad' }, e.message),
          h('a', { class: 'btn', href: '#/' }, 'Bosh sahifa')));
      }
      return;
    }
    app.replaceChildren(h('div', { class: 'empty' }, h('div', { class: 'ico' }, '🧭'), h('p', {}, 'Sahifa topilmadi.'),
      h('a', { class: 'btn', href: '#/' }, 'Bosh sahifa')));
  };

  T.renderNav = function (path) {
    path = path || (location.hash.slice(1) || '/').split('?')[0];
    const u = T.state.user;
    const link = (href, text) => h('a', { href: '#' + href, class: path === href || (href !== '/' && path.startsWith(href)) ? 'active' : '' }, text);
    const nav = h('nav', { class: 'nav' }, link('/', 'Bosh sahifa'),
      u && link('/library', 'Mening materiallarim'), u && link('/history', 'Yuborishlar'),
      u && link('/cabinet', 'Kabinet'), u && u.role === 'admin' && link('/admin', 'Admin'));
    const right = h('div', { class: 'topbar-right' }, u
      ? [h('span', { class: 'muted small' }, u.name),
        h('button', { class: 'btn sm', onclick: logout }, 'Chiqish')]
      : [h('a', { class: 'btn sm', href: '#/login' }, 'Kirish'), h('a', { class: 'btn sm primary', href: '#/register' }, 'Ro\'yxatdan o\'tish')]);
    document.getElementById('topbar').replaceChildren(
      h('a', { class: 'logo', href: '#/' }, h('span', { class: 'logo-mark' }, '✓'), 'TESTIFY'), nav, right);
  };

  async function logout() {
    try { await api('POST', '/api/auth/logout'); } catch (e) { /* e'tiborsiz */ }
    await T.loadMe(); T.renderNav(); T.go('/');
  }

  // ---------- umumiy komponentlar ----------
  T.field = (label, input, hint) => h('div', { class: 'field' }, h('label', {}, label), input, hint && h('div', { class: 'hint' }, hint));
  T.statusBadge = function (s) {
    const m = { queued: ['Navbatda', 'info'], running: ['Yuborilmoqda…', 'info'], done: ['Yuborildi', 'ok'], partial: ['Qisman', 'warn'], failed: ['Xato', 'bad'] }[s] || [s, ''];
    return h('span', { class: 'badge ' + m[1] }, m[0]);
  };
  T.empty = (ico, text, action) => h('div', { class: 'empty' }, h('div', { class: 'ico' }, ico), h('p', {}, text), action);
  T.busy = async function (btn, fn) {
    const old = btn.textContent; btn.disabled = true; btn.textContent = 'Kuting…';
    try { return await fn(); } finally { btn.disabled = false; btn.textContent = old; }
  };

  // ---------- bosh sahifa ----------
  T.route(/^\/$/, async () => {
    const u = T.state.user;
    const cards = h('div', { class: 'big-cards' },
      h('a', { class: 'big-card t', href: u ? '#/test/new' : '#/register' }, h('div', { class: 'ico' }, '📝'),
        h('h2', {}, 'Test yaratish'), h('p', {}, 'Ko\'p savolni bir marta joylashtiring — har biri Telegramda alohida quiz bo\'lib ketadi.')),
      h('a', { class: 'big-card s', href: u ? '#/survey/new' : '#/register' }, h('div', { class: 'ico' }, '📊'),
        h('h2', {}, 'So\'rovnoma yaratish'), h('p', {}, 'To\'g\'ri/noto\'g\'ri javobsiz so\'rovnomalar. Bot yoki havola orqali tarqating, natijani grafikda ko\'ring.')));
    const out = [h('section', { class: 'hero' }, h('h1', {}, u ? `Salom, ${u.name}!` : 'Telegram uchun testlar va so\'rovnomalar — bir joyda'),
      h('p', {}, u ? 'Nima yaratamiz?' : 'Savollarni platformada bir marta tayyorlang, guruh yoki kanalingizga avtomatik yuboring va natijalarni tahlil qiling.')), cards];
    if (!u) {
      out.push(h('div', { class: 'steps' }, ...[['1', 'Savollarni joylang', 'Matnni nusxalab qo\'ying — tizim savollar va to\'g\'ri javoblarni o\'zi ajratadi.'],
        ['2', 'Tekshiring va tahrirlang', 'Xatolar belgilanadi, tartibni o\'zgartirish va oldindan ko\'rish mumkin.'],
        ['3', 'Telegramga yuboring', 'Botni ulang, guruh yoki kanalni tanlang — qolganini TESTIFY bajaradi.']].map(([n, t, d]) =>
        h('div', { class: 'card' }, h('div', { class: 'step-n' }, n), h('h3', {}, t), h('p', { class: 'muted' }, d)))));
    } else {
      const [t, s] = await Promise.all([api('GET', '/api/tests'), api('GET', '/api/surveys')]);
      const items = [...t.tests.map(x => ({ ...x, kind: 'test' })), ...s.surveys.map(x => ({ ...x, kind: 'survey' }))]
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, 5);
      out.push(h('div', { class: 'row between' }, h('h2', {}, 'So\'nggi materiallar'), h('a', { href: '#/library' }, 'Barchasi →')));
      out.push(items.length ? h('div', { class: 'list' }, items.map(materialItem)) : T.empty('✨', 'Hali hech narsa yaratilmagan.'));
      if (!u.telegram_linked) out.push(h('div', { class: 'alert warn', style: 'margin-top:16px' }, 'Telegram akkauntingiz ulanmagan. ', h('a', { href: '#/cabinet' }, 'Kabinetda ulang →')));
    }
    return out;
  });

  function materialItem(x) {
    const isT = x.kind === 'test';
    return h('div', { class: 'item' },
      h('div', {}, h('div', { class: 't' }, (isT ? '📝 ' : '📊 ') + x.title),
        h('div', { class: 'meta' }, isT ? `${x.question_count} ta savol` : `${x.question_count} ta savol · ${x.response_count} ta javob`, ' · ', T.fmtDate(x.updated_at))),
      h('div', { class: 'row' },
        isT ? null : h('span', { class: 'badge ' + (x.status === 'open' ? 'ok' : '') }, x.status === 'open' ? 'Ochiq' : 'Yopiq'),
        h('a', { class: 'btn sm', href: `#/${x.kind}/${x.id}` }, 'Ochish'),
        h('a', { class: 'btn sm primary', href: `#/send/${x.kind}/${x.id}` }, 'Yuborish')));
  }

  // ---------- kutubxona ----------
  T.route(/^\/library$/, async () => {
    const [t, s] = await Promise.all([api('GET', '/api/tests'), api('GET', '/api/surveys')]);
    let tab = sessionStorage.getItem('libtab') || 'test';
    const body = h('div');
    const tabs = h('div', { class: 'tabs' });
    async function del(kind, x) {
      if (!(await T.confirm(`«${x.title}» o'chirilsinmi? Bu amalni qaytarib bo'lmaydi.`, 'O\'chirish', true))) return;
      try { await api('DELETE', `/api/${kind}s/${x.id}`); T.toast('O\'chirildi', 'ok'); T.render(); } catch (e) { T.toast(e.message, 'bad'); }
    }
    async function dup(kind, x) {
      try { const d = await api('POST', `/api/${kind}s/${x.id}/duplicate`); T.go(`/${kind}/${d[kind].id}`); } catch (e) { T.toast(e.message, 'bad'); }
    }
    function draw() {
      tabs.replaceChildren(...[['test', `Testlar (${t.tests.length})`], ['survey', `So'rovnomalar (${s.surveys.length})`]].map(([k, l]) =>
        h('button', { class: 'tab' + (tab === k ? ' active' : ''), onclick: () => { tab = k; sessionStorage.setItem('libtab', k); draw(); } }, l)));
      const list = tab === 'test' ? t.tests : s.surveys;
      body.replaceChildren(list.length ? h('div', { class: 'list' }, list.map(x => {
        const it = materialItem({ ...x, kind: tab });
        it.lastChild.append(
          h('a', { class: 'btn sm', href: `#/stats/${tab}/${x.id}` }, 'Natijalar'),
          h('button', { class: 'btn sm', onclick: () => dup(tab, x), title: 'Nusxa olish' }, 'Nusxa'),
          h('button', { class: 'btn sm danger', onclick: () => del(tab, x) }, 'O\'chirish'));
        return it;
      })) : T.empty(tab === 'test' ? '📝' : '📊', tab === 'test' ? 'Hali test yo\'q.' : 'Hali so\'rovnoma yo\'q.',
        h('a', { class: 'btn primary', href: `#/${tab}/new` }, tab === 'test' ? 'Test yaratish' : 'So\'rovnoma yaratish')));
    }
    draw();
    return [h('div', { class: 'page-head' }, h('h1', {}, 'Mening materiallarim'),
      h('div', { class: 'row' }, h('a', { class: 'btn primary', href: '#/test/new' }, '+ Test'), h('a', { class: 'btn primary', href: '#/survey/new' }, '+ So\'rovnoma'))),
      tabs, body];
  }, { auth: true });

  // ---------- autentifikatsiya sahifalari ----------
  function authCard(title, ...kids) { return h('div', { class: 'narrow' }, h('div', { class: 'card' }, h('h1', {}, title), ...kids)); }
  const inp = (type, name, extra) => h('input', Object.assign({ type, name, required: true }, extra || {}));

  T.route(/^\/login$/, () => {
    const email = inp('email', 'email', { autocomplete: 'email' }), pw = inp('password', 'password', { autocomplete: 'current-password' });
    const msg = h('div'); let unverified = false;
    const btn = h('button', { class: 'btn primary block', type: 'submit' }, 'Kirish');
    const form = h('form', {
      onsubmit: async e => {
        e.preventDefault(); msg.replaceChildren();
        await T.busy(btn, async () => {
          try {
            const d = await api('POST', '/api/auth/login', { email: email.value, password: pw.value });
            T.state.user = d.user; T.state.csrf = d.csrf;
            const after = sessionStorage.getItem('after'); sessionStorage.removeItem('after');
            location.hash = after && after !== '#/login' ? after : '#/';
          } catch (err) {
            msg.replaceChildren(h('div', { class: 'alert bad' }, err.message));
            if (err.data && err.data.code === 'email_unverified') msg.append(h('button', {
              class: 'btn sm', type: 'button', onclick: async () => {
                const r = await api('POST', '/api/auth/resend', { email: email.value });
                msg.replaceChildren(h('div', { class: 'alert ok' }, r.message), devLink(r));
              }
            }, 'Tasdiqlash xatini qayta yuborish'));
          }
        });
      }
    }, msg, T.field('Email', email), T.field('Parol', pw), btn);
    return authCard('Kirish', form, h('p', { class: 'small', style: 'margin-top:14px' }, h('a', { href: '#/forgot' }, 'Parolni unutdingizmi?'), ' · ', h('a', { href: '#/register' }, 'Ro\'yxatdan o\'tish')));
  });

  function devLink(r) {  // faqat ishlab chiqish rejimida (SMTP yo'q) server havolani qaytaradi
    return r && r.dev_link ? h('div', { class: 'alert warn' }, 'Ishlab chiqish rejimi: ', h('a', { href: r.dev_link.replace(/^https?:\/\/[^#]+/, '') }, 'havolani ochish')) : null;
  }

  T.route(/^\/register$/, () => {
    const name = inp('text', 'name', { autocomplete: 'name', maxlength: 80 }), email = inp('email', 'email', { autocomplete: 'email' }),
      pw = inp('password', 'password', { autocomplete: 'new-password', minlength: 8 });
    const msg = h('div'); const btn = h('button', { class: 'btn primary block', type: 'submit' }, 'Ro\'yxatdan o\'tish');
    const card = authCard('Ro\'yxatdan o\'tish');
    const form = h('form', {
      onsubmit: async e => {
        e.preventDefault(); msg.replaceChildren();
        await T.busy(btn, async () => {
          try {
            const r = await api('POST', '/api/auth/register', { name: name.value, email: email.value, password: pw.value });
            form.replaceChildren(h('div', { class: 'alert ok' }, r.message), devLink(r), h('a', { class: 'btn block', href: '#/login' }, 'Kirish sahifasiga'));
          } catch (err) { msg.replaceChildren(h('div', { class: 'alert bad' }, err.message)); }
        });
      }
    }, msg, T.field('Ism', name), T.field('Email', email), T.field('Parol', pw, 'Kamida 8 belgi, harf va raqam bo\'lsin.'), btn);
    card.firstChild.append(form, h('p', { class: 'small', style: 'margin-top:14px' }, 'Hisobingiz bormi? ', h('a', { href: '#/login' }, 'Kirish')));
    return card;
  });

  T.route(/^\/forgot$/, () => {
    const email = inp('email', 'email'); const msg = h('div'); const btn = h('button', { class: 'btn primary block', type: 'submit' }, 'Havola yuborish');
    const form = h('form', {
      onsubmit: async e => {
        e.preventDefault();
        await T.busy(btn, async () => {
          try { const r = await api('POST', '/api/auth/forgot', { email: email.value }); msg.replaceChildren(h('div', { class: 'alert ok' }, r.message), devLink(r)); }
          catch (err) { msg.replaceChildren(h('div', { class: 'alert bad' }, err.message)); }
        });
      }
    }, msg, T.field('Email', email), btn);
    return authCard('Parolni tiklash', form);
  });

  T.route(/^\/reset$/, () => {
    const token = T.query().token; const pw = inp('password', 'password', { autocomplete: 'new-password', minlength: 8 }); const msg = h('div');
    const btn = h('button', { class: 'btn primary block', type: 'submit' }, 'Parolni yangilash');
    const form = h('form', {
      onsubmit: async e => {
        e.preventDefault();
        await T.busy(btn, async () => {
          try { const r = await api('POST', '/api/auth/reset', { token, password: pw.value }); form.replaceChildren(h('div', { class: 'alert ok' }, r.message), h('a', { class: 'btn primary block', href: '#/login' }, 'Kirish')); }
          catch (err) { msg.replaceChildren(h('div', { class: 'alert bad' }, err.message)); }
        });
      }
    }, msg, T.field('Yangi parol', pw), btn);
    return authCard('Yangi parol o\'rnating', form);
  });

  T.route(/^\/verify$/, async () => {
    try { const r = await api('POST', '/api/auth/verify', { token: T.query().token }); return authCard('Email tasdiqlandi', h('div', { class: 'alert ok' }, r.message), h('a', { class: 'btn primary block', href: '#/login' }, 'Kirish')); }
    catch (err) { return authCard('Tasdiqlab bo\'lmadi', h('div', { class: 'alert bad' }, err.message), h('a', { class: 'btn block', href: '#/login' }, 'Kirish sahifasi')); }
  });

  // ---------- ishga tushirish ----------
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
  window.addEventListener('hashchange', () => T.render());
  window.addEventListener('DOMContentLoaded', async () => {
    try { await T.loadMe(); } catch (e) { /* mehmon */ }
    T.render();
  });
})();
