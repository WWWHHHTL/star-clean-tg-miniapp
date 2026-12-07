/* Star Clean — Telegram Mini App (vanilla JS, без сборщиков) */
(() => {
  'use strict';

  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  const inTelegram = !!(tg && tg.initData);
  const tgVersion = (v) => !!(tg && typeof tg.isVersionAtLeast === 'function' && tg.isVersionAtLeast(v));

  // ------------------------------------------------------------------ константы

  const STEPS = ['services', 'datetime', 'contacts', 'confirm'];
  const STEP_TITLES = { services: 'Услуги', datetime: 'Дата и время', contacts: 'Контакты', confirm: 'Подтверждение' };
  const OBJECT_TYPES = [['flat', 'Квартира'], ['office', 'Офис'], ['cottage', 'Коттедж']];
  const AREA_CHIPS = [30, 50, 70, 100, 150];
  const EXAMPLE_AREA = 50; // площадь для примера цены во вкладке «Акции»
  const MONTHS_GEN = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
  const MONTHS_NOM = ['Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь', 'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь'];
  const MONTHS_SHORT = ['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
  const WEEKDAYS_LONG = ['воскресенье', 'понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота'];
  const DAY_MS = 86400000;

  // Тонкие линейные иконки 24×24 (stroke)
  const ICONS = {
    flat: '<path d="M4 20V9.5L12 4l8 5.5V20"/><path d="M9.5 20v-5.5h5V20"/><path d="M3 20h18"/>',
    mop: '<path d="M16.5 3l-4.5 10"/><path d="M7.5 13h9l1.5 4H6z"/><path d="M7 17l-1 4M10.3 17l-.3 4M13.7 17l.3 4M17 17l1 4"/>',
    area: '<rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M4 9h3M4 14h3M9 4v3M14 4v3"/><path d="M11 15.5l4.5-4.5"/>',
    kitchen: '<path d="M5 10h14v5.5a4.5 4.5 0 0 1-4.5 4.5h-5A4.5 4.5 0 0 1 5 15.5z"/><path d="M3 10h2M19 10h2"/><path d="M9.5 7c0-1.2 1-1.3 1-2.5M13.5 7c0-1.2 1-1.3 1-2.5"/>',
    stove: '<rect x="3.5" y="4" width="17" height="16" rx="2.5"/><circle cx="8.5" cy="9.5" r="2.3"/><circle cx="15.5" cy="9.5" r="2.3"/><circle cx="8.5" cy="15.8" r="1.6"/><circle cx="15.5" cy="15.8" r="1.6"/>',
    oven: '<rect x="3.5" y="4" width="17" height="16" rx="2.5"/><path d="M3.5 8.5h17"/><rect x="7" y="11.5" width="10" height="5.5" rx="1.2"/><path d="M7 6.3h.01M10.5 6.3h.01"/>',
    microwave: '<rect x="3" y="5.5" width="18" height="13" rx="2.5"/><rect x="6" y="8.5" width="9" height="7" rx="1.2"/><path d="M18 9v.01M18 12v.01M18 15v.01"/>',
    hood: '<path d="M9.5 3h5v6h-5z"/><path d="M9.5 9L3.5 15h17l-6-6"/><path d="M8 18.5v1M12 18.5v2M16 18.5v1"/>',
    fridge: '<rect x="6" y="3" width="12" height="18" rx="2.5"/><path d="M6 10h12M9 6v2M9 12.5v3"/>',
    bath: '<path d="M3 12h18v1.5a5.5 5.5 0 0 1-5.5 5.5h-7A5.5 5.5 0 0 1 3 13.5z"/><path d="M6 12V6.5a2.5 2.5 0 0 1 5 0"/><path d="M7 19l-1 2M17 19l1 2"/>',
    toilet: '<path d="M6.5 3h6.5v6H6.5z"/><path d="M4.5 9h14a6 6 0 0 1-6 6h-3A5 5 0 0 1 4.5 10z"/><path d="M8.5 15l-.8 6h7.6l-.8-6"/>',
    window: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M12 3v18M4 12h16"/><path d="M6.8 8.5l2.2-2.2M14.8 17.5l2.2-2.2"/>',
    balcony: '<path d="M7 12V5.2A1.2 1.2 0 0 1 8.2 4h7.6A1.2 1.2 0 0 1 17 5.2V12"/><path d="M3 12h18M3 20h18"/><path d="M4.5 12v8M19.5 12v8M8.5 12v8M12 12v8M15.5 12v8"/>',
    sparkle: '<path d="M12 3c.9 5.4 3.6 8.1 9 9-5.4.9-8.1 3.6-9 9-.9-5.4-3.6-8.1-9-9 5.4-.9 8.1-3.6 9-9z"/>',
    roller: '<rect x="4" y="3.5" width="13" height="5" rx="1.5"/><path d="M17 6h2.5v5H11v3"/><rect x="9.5" y="14" width="3" height="7" rx="1"/>',
    sofa: '<path d="M5 11V8.5A2.5 2.5 0 0 1 7.5 6h9A2.5 2.5 0 0 1 19 8.5V11"/><path d="M3 12.5a2 2 0 0 1 4 0V14h10v-1.5a2 2 0 0 1 4 0V18H3z"/><path d="M5 18v2M19 18v2"/>',
    gift: '<rect x="3.5" y="8" width="17" height="4" rx="1"/><path d="M5 12v8h14v-8M12 8v12"/><path d="M12 8c-1.5-3-5-3.5-5-1.2C7 8 9 8 12 8zM12 8c1.5-3 5-3.5 5-1.2C17 8 15 8 12 8z"/>',
    clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  };
  const ICON_CHECK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
  const ICON_MINUS = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 12h12"/></svg>';
  const ICON_PLUS = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 12h12M12 6v12"/></svg>';

  // ------------------------------------------------------------------ состояние

  const state = {
    config: null,
    services: [],
    byId: new Map(),
    objectType: 'flat',
    mainId: null, // вид уборки
    area: null, // м²
    extras: new Map(), // 'windows' | id -> { id, qty }
    promoCode: '', // промокод, который принял сервер
    quote: null, // последний расчёт сервера для экрана подтверждения
    promos: null, // { promos: [...], free_dates_before_new_year }
    occasion: null, // выбранный случай во вкладке «Акции»
    date: null,
    time: null,
    slotsReq: 0,
    slotsFor: null, // `${date}|${hours}` — для чего загружены слоты
    screen: 'welcome',
    phoneDigits: '',
    idemKey: null,
    idemSig: null,
    submitting: false,
    servicesLoaded: false,
  };

  // ------------------------------------------------------------------ DOM

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const el = {
    topbar: $('#topbar'), backBtn: $('#backBtn'), stepTitle: $('#stepTitle'), stepCount: $('#stepCount'),
    progressBar: $('#progressBar'), bottombar: $('#bottombar'), barSummary: $('#barSummary'), nextBtn: $('#nextBtn'),
    startBtn: $('#startBtn'), cityNote: $('#cityNote'), servicesList: $('#servicesList'),
    calendar: $('#calendar'), monthLabel: $('#monthLabel'), slots: $('#slots'), durationNote: $('#durationNote'),
    form: $('#contactsForm'), name: $('#name'), phone: $('#phone'), address: $('#address'), comment: $('#comment'),
    consent: $('#consent'), tgPhoneBtn: $('#tgPhoneBtn'), addressHint: $('#addressHint'), privacyLink: $('#privacyLink'),
    summary: $('#summary'), orderNo: $('#orderNo'), doneText: $('#doneText'), contactBtn: $('#contactBtn'),
    newOrderBtn: $('#newOrderBtn'), privacyDialog: $('#privacyDialog'), privacyBody: $('#privacyBody'),
    privacyClose: $('#privacyClose'), toast: $('#toast'),
    objectSeg: $('#objectSeg'), objectHint: $('#objectHint'), servicesNote: $('#servicesNote'),
    servicesBanners: $('#servicesBanners'), promosBanners: $('#promosBanners'), promosBody: $('#promosBody'),
    welcomePromosBtn: $('#welcomePromosBtn'), promoCode: $('#promoCode'), promoApply: $('#promoApply'),
    promoHint: $('#promoHint'), confirmNote: $('#confirmNote'),
  };

  // ------------------------------------------------------------------ утилиты

  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const money = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  const priceLabel = (n, fixed) => (fixed ? `${money(n)} ₽` : `от ${money(n)} ₽`);
  const plural = (n, one, few, many) => {
    const a = Math.abs(n) % 100; const b = a % 10;
    if (a > 10 && a < 20) return many;
    if (b === 1) return one;
    if (b >= 2 && b <= 4) return few;
    return many;
  };
  const icon = (name) => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ICONS.sparkle}</svg>`;

  function uuid() {
    if (window.crypto && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
    const bytes = (window.crypto || window.msCrypto).getRandomValues(new Uint8Array(16));
    return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  }

  function parseISO(iso) { // 'YYYY-MM-DD' -> UTC Date (без сдвига таймзоны клиента)
    const [y, m, d] = iso.split('-').map(Number);
    return new Date(Date.UTC(y, m - 1, d));
  }
  function toISO(date) { return date.toISOString().slice(0, 10); }
  function humanDate(iso, long = true) {
    const d = parseISO(iso);
    const wd = WEEKDAYS_LONG[d.getUTCDay()];
    return `${long ? wd : wd.slice(0, 2)}, ${d.getUTCDate()} ${MONTHS_GEN[d.getUTCMonth()]}`;
  }
  function formatHours(h) { return `${h} ${plural(h, 'час', 'часа', 'часов')}`; }

  const haptic = {
    select() { try { tg && tg.HapticFeedback && tg.HapticFeedback.selectionChanged(); } catch (e) { /* старый клиент */ } },
    impact(style = 'light') { try { tg && tg.HapticFeedback && tg.HapticFeedback.impactOccurred(style); } catch (e) { /* noop */ } },
    notify(type) { try { tg && tg.HapticFeedback && tg.HapticFeedback.notificationOccurred(type); } catch (e) { /* noop */ } },
  };

  let toastTimer = null;
  function toast(message, isError = false) {
    el.toast.textContent = message;
    el.toast.classList.toggle('is-error', isError);
    el.toast.hidden = false;
    el.toast.style.animation = 'none'; void el.toast.offsetWidth; el.toast.style.animation = '';
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.toast.hidden = true; }, isError ? 4500 : 2800);
  }

  // ------------------------------------------------------------------ API

  class ApiError extends Error {
    constructor(status, message, fields, code) {
      super(message); this.status = status; this.fields = fields || {}; this.code = code || 'error';
    }
  }

  async function api(path, { method = 'GET', body, timeout = 15000 } = {}) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeout);
    const headers = { Accept: 'application/json' };
    if (body) headers['Content-Type'] = 'application/json';
    if (tg && tg.initData) headers['X-Telegram-Init-Data'] = tg.initData;
    let res;
    try {
      res = await fetch('/' + path.replace(/^\//, ''), { method, headers, body: body ? JSON.stringify(body) : undefined, signal: ctrl.signal, cache: 'no-store' });
    } catch (e) {
      throw new ApiError(0, 'Нет соединения с сервером. Проверьте интернет и попробуйте ещё раз.', {}, 'network');
    } finally {
      clearTimeout(timer);
    }
    let data = null;
    try { data = await res.json(); } catch (e) { /* не JSON */ }
    if (!res.ok) {
      const msg = (data && data.error) || (res.status >= 500 ? 'Сервер временно недоступен. Попробуйте позже.' : `Ошибка запроса (${res.status})`);
      throw new ApiError(res.status, msg, data && data.fields, data && data.code);
    }
    return data;
  }

  // ------------------------------------------------------------------ тема

  function applyTheme() {
    const root = document.documentElement;
    const dark = inTelegram && tg.colorScheme
      ? tg.colorScheme === 'dark'
      : window.matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'dark' : 'light';
    ['--bg', '--surface', '--surface-2', '--line', '--text', '--muted'].forEach((p) => root.style.removeProperty(p));

    // В тёмной теме подстраиваемся под цвета Telegram (themeParams), акцент — фирменный
    const tp = (tg && tg.themeParams) || {};
    const canMix = window.CSS && CSS.supports && CSS.supports('color', 'color-mix(in srgb, red 50%, blue)');
    let headerColor = getComputedStyle(root).getPropertyValue('--bg').trim() || '#FFFFFF';
    if (dark && inTelegram && tp.bg_color) {
      root.style.setProperty('--bg', tp.bg_color);
      if (tp.text_color) root.style.setProperty('--text', tp.text_color);
      if (tp.hint_color) root.style.setProperty('--muted', tp.hint_color);
      if (canMix) {
        root.style.setProperty('--surface', `color-mix(in srgb, #2ED3B7 7%, ${tp.bg_color})`);
        root.style.setProperty('--surface-2', `color-mix(in srgb, #2ED3B7 12%, ${tp.bg_color})`);
        root.style.setProperty('--line', `color-mix(in srgb, #2ED3B7 18%, ${tp.bg_color})`);
      }
      headerColor = tp.bg_color;
    }
    if (tg) {
      try { if (tgVersion('6.1')) { tg.setHeaderColor(headerColor); tg.setBackgroundColor(headerColor); } } catch (e) { /* noop */ }
      try { if (tgVersion('7.10')) tg.setBottomBarColor(headerColor); } catch (e) { /* noop */ }
    }
  }

  // ------------------------------------------------------------------ навигация

  function go(name, dir = 'forward') {
    state.screen = name;
    $$('.screen').forEach((s) => {
      const on = s.dataset.screen === name;
      s.hidden = !on;
      s.classList.toggle('is-active', on);
      s.classList.remove('enter-forward', 'enter-back');
      if (on) { void s.offsetWidth; s.classList.add(dir === 'back' ? 'enter-back' : 'enter-forward'); }
    });
    window.scrollTo(0, 0);

    const idx = STEPS.indexOf(name);
    const inWizard = idx >= 0;
    el.topbar.hidden = !inWizard;
    el.bottombar.hidden = !inWizard;
    if (inWizard) {
      el.stepTitle.textContent = STEP_TITLES[name];
      el.stepCount.textContent = `Шаг ${idx + 1} из ${STEPS.length}`;
      el.progressBar.setAttribute('aria-valuenow', String(idx + 1));
      $$('span', el.progressBar).forEach((seg, i) => seg.classList.toggle('is-done', i <= idx));
    }
    if (tg && tgVersion('6.1')) {
      if (inWizard || name === 'promos') tg.BackButton.show(); else tg.BackButton.hide();
    }
    updateClosingConfirmation();

    if (name === 'services') renderBanners();
    if (name === 'promos') { renderBanners(); renderPromos(); loadPromos(); }
    if (name === 'datetime') { renderCalendar(); loadSlots(); }
    if (name === 'contacts') prefillContacts();
    if (name === 'confirm') { renderSummary(); loadQuote(); }
    updateBar();

    const heading = $(`.screen[data-screen="${name}"] h1, .screen[data-screen="${name}"] h2`);
    if (heading) { heading.setAttribute('tabindex', '-1'); heading.focus({ preventScroll: true }); }
  }

  function back() {
    if (state.screen === 'promos') { go('services', 'back'); return; }
    const idx = STEPS.indexOf(state.screen);
    if (idx > 0) go(STEPS[idx - 1], 'back');
    else if (idx === 0) go('welcome', 'back');
  }

  function servicesError() {
    const t = totals();
    const main = state.byId.get(state.mainId);
    if (!main) return 'Выберите вид уборки';
    if (!state.area) return 'Укажите площадь в м²';
    if (state.area < main.min_qty || state.area > main.max_qty) return `Площадь — от ${main.min_qty} до ${money(main.max_qty)} м²`;
    const min = state.config && state.config.min_order;
    if (min && t.total < min) return `Минимальный заказ — ${money(min)} ₽. Увеличьте площадь или добавьте услуги`;
    return '';
  }

  function next() {
    switch (state.screen) {
      case 'services': {
        const err = servicesError();
        if (err) {
          haptic.notify('error'); toast(err, true);
          if (!state.mainId) el.servicesList.querySelector('.svc-main')?.focus();
          else if (err.includes('лощад')) { el.servicesList.querySelector('#area')?.focus(); }
          return;
        }
        haptic.impact('light'); go('datetime'); break;
      }
      case 'datetime':
        if (!state.date) { haptic.notify('error'); toast('Выберите дату уборки', true); return; }
        if (!state.time) { haptic.notify('error'); toast('Выберите время начала', true); return; }
        haptic.impact('light'); go('contacts'); break;
      case 'contacts':
        if (!validateContacts(true)) { haptic.notify('error'); return; }
        haptic.impact('light'); go('confirm'); break;
      case 'confirm':
        submit(); break;
      default: break;
    }
  }

  function updateClosingConfirmation() {
    if (!tg || !tgVersion('6.2')) return;
    const dirty = Boolean(state.mainId) && STEPS.includes(state.screen);
    try { if (dirty) tg.enableClosingConfirmation(); else tg.disableClosingConfirmation(); } catch (e) { /* noop */ }
  }

  // ------------------------------------------------------------------ итоги

  /** Позиции заказа: вид уборки (qty = площадь) + доп. услуги. */
  function cartItems() {
    const items = [];
    const main = state.byId.get(state.mainId);
    if (main && state.area) items.push({ s: main, qty: state.area });
    state.extras.forEach(({ id, qty }) => { const s = state.byId.get(id); if (s) items.push({ s, qty }); });
    return items;
  }

  function totals() {
    let total = 0; let duration = 0; let hasFrom = false;
    const items = cartItems();
    items.forEach(({ s, qty }) => {
      total += s.price * qty; duration += s.duration_min * qty;
      if (!s.fixed) hasFrom = true;
    });
    const hours = Math.max(1, Math.ceil(Math.ceil(duration) / 60));
    return { total, duration: Math.ceil(duration), count: items.length, hasFrom, hours };
  }

  /** Часы для расписания: из расчёта сервера (учитывает подарок), иначе — локально. */
  function scheduleHours() {
    const q = state.quote;
    if (q && q.forDate === state.date && q.sig === cartSig()) return q.hours;
    return totals().hours;
  }

  function cartSig() {
    return JSON.stringify([state.mainId, state.area, Array.from(state.extras.values()), state.objectType]);
  }

  function finalTotal() {
    const q = state.quote;
    const t = totals();
    if (q && q.sig === cartSig() && q.forDate === state.date) return { total: q.total, hasFrom: q.has_from, discount: q.discount };
    return { total: t.total, hasFrom: t.hasFrom, discount: 0 };
  }

  function updateBar() {
    const t = totals();
    const btn = el.nextBtn;
    btn.classList.remove('is-loading');
    btn.disabled = false;
    switch (state.screen) {
      case 'services': {
        const main = state.byId.get(state.mainId);
        let hint = '';
        if (!main) hint = 'Выберите вид уборки';
        else if (!state.area) hint = 'Укажите площадь';
        el.barSummary.innerHTML = hint
          ? `<span class="muted">${hint}</span>`
          : `<span>${esc(main.title)}, ${state.area} м²${t.count > 1 ? ` + ${t.count - 1} ${plural(t.count - 1, 'услуга', 'услуги', 'услуг')}` : ''}</span><b>${priceLabel(t.total, !t.hasFrom)}</b>`;
        btn.textContent = 'Выбрать дату и время';
        break;
      }
      case 'datetime':
        el.barSummary.innerHTML = state.date
          ? `<span>${esc(humanDate(state.date, false))}${state.time ? ` · ${state.time}` : ''}</span><b>${priceLabel(t.total, !t.hasFrom)}</b>`
          : '<span class="muted">Выберите дату и время</span>';
        btn.textContent = 'Далее';
        break;
      case 'contacts':
        el.barSummary.innerHTML = '';
        btn.textContent = 'Проверить заказ';
        break;
      case 'confirm': {
        const f = finalTotal();
        el.barSummary.innerHTML = `<span>Итого${f.discount ? ' со скидкой' : ''}</span><b>${priceLabel(f.total, !f.hasFrom)}</b>`;
        btn.textContent = state.submitting ? 'Отправляем…' : 'Отправить заказ';
        if (state.submitting) { btn.classList.add('is-loading'); btn.disabled = true; }
        break;
      }
      default: break;
    }
  }

  // ------------------------------------------------------------------ шаг 1: услуги

  function renderServices() {
    const mains = state.services.filter((s) => s.is_main);
    const extras = state.services.filter((s) => !s.is_main);
    const windows = extras.filter((s) => s.category === 'windows');
    const others = extras.filter((s) => s.category !== 'windows');

    el.objectSeg.innerHTML = OBJECT_TYPES.map(([key, title]) =>
      `<button type="button" class="seg-btn" role="radio" aria-checked="false" data-object="${key}">${title}</button>`).join('');

    let html = '<h3 class="group-title"><span>Вид уборки</span><small>выберите один</small></h3>'
      + '<div class="services" role="radiogroup" aria-label="Вид уборки">';
    mains.forEach((s) => {
      html += `
        <div class="svc" data-main="${s.id}">
          <button class="svc-main" type="button" role="radio" aria-checked="false" aria-label="${esc(s.title)}, ${esc(s.price_label)}">
            <span class="svc-ico">${icon(s.icon)}</span>
            <span class="svc-body"><span class="svc-title">${esc(s.title)}</span><span class="badge">${esc(s.price_label)}</span></span>
            <span class="svc-check is-radio">${ICON_CHECK}</span>
          </button>
        </div>`;
    });
    html += '</div>';

    html += `
      <h3 class="group-title"><label for="area">Площадь</label></h3>
      <div class="card area-card">
        <div class="area-row">
          <input id="area" type="number" inputmode="numeric" min="10" max="1000" step="1" placeholder="Например, 50" aria-describedby="areaPrice">
          <span class="area-unit">м²</span>
        </div>
        <div class="chips">${AREA_CHIPS.map((a) => `<button type="button" class="chip" data-area="${a}">${a} м²</button>`).join('')}</div>
        <p class="area-price" id="areaPrice" aria-live="polite"></p>
      </div>`;

    if (extras.length) {
      html += '<h3 class="group-title"><span>Дополнительно</span></h3><div class="services">';
      if (windows.length) html += extraCard('windows', windows, 'Мытьё окон', 'Створок');
      others.forEach((s) => { html += extraCard(String(s.id), [s], s.title, s.icon === 'sofa' ? 'Диванов' : 'Количество'); });
      html += '</div>';
    }
    el.servicesList.innerHTML = mains.length ? html : '<p class="muted">Прайс пока пуст. Загляните чуть позже.</p>';
    const areaInput = $('#area', el.servicesList);
    if (areaInput && state.area) areaInput.value = String(state.area);
    syncServices();
  }

  function extraCard(key, variants, title, qtyLabel) {
    const first = variants[0];
    const minPrice = Math.min(...variants.map((v) => v.price));
    const price = variants.length > 1 ? `от ${money(minPrice)} ₽/створка` : first.price_label;
    const variantRow = variants.length > 1 ? `
          <div class="seg seg-sm" role="radiogroup" aria-label="${esc(title)}: вариант">
            ${variants.map((v) => `<button type="button" class="seg-btn" role="radio" aria-checked="false" data-variant="${v.id}">${esc(variantLabel(v))}</button>`).join('')}
          </div>` : '';
    return `
      <div class="svc" data-extra="${key}">
        <button class="svc-main" type="button" role="checkbox" aria-checked="false" aria-label="${esc(title)}, ${esc(price)}">
          <span class="svc-ico">${icon(first.icon)}</span>
          <span class="svc-body"><span class="svc-title">${esc(title)}</span><span class="badge">${esc(price)}</span></span>
          <span class="svc-check">${ICON_CHECK}</span>
        </button>
        <div class="qty" hidden>${variantRow}
          <div class="qty-row">
            <span class="qty-label">${esc(qtyLabel)}</span>
            <div class="stepper">
              <button type="button" data-act="dec" aria-label="Уменьшить: ${esc(title)}">${ICON_MINUS}</button>
              <output aria-live="polite">1</output>
              <button type="button" data-act="inc" aria-label="Увеличить: ${esc(title)}">${ICON_PLUS}</button>
            </div>
          </div>
        </div>
      </div>`;
  }

  function variantLabel(s) {
    const t = s.title.replace(/^Мытьё окон\s*/i, '');
    return `${t.charAt(0).toUpperCase()}${t.slice(1)} · ${money(s.price)} ₽`;
  }

  function syncServices() {
    $$('[data-object]', el.objectSeg).forEach((b) => {
      const on = b.dataset.object === state.objectType;
      b.classList.toggle('is-on', on); b.setAttribute('aria-checked', String(on));
    });
    el.objectHint.textContent = state.objectType === 'flat'
      ? '' : 'Офис и коттедж считаем по тем же тарифам, точную сумму назовём после уточнения.';
    $$('[data-main]', el.servicesList).forEach((card) => {
      const on = Number(card.dataset.main) === state.mainId;
      card.classList.toggle('is-on', on);
      $('.svc-main', card).setAttribute('aria-checked', String(on));
    });
    $$('[data-area]', el.servicesList).forEach((c) => c.classList.toggle('is-on', Number(c.dataset.area) === state.area));
    const main = state.byId.get(state.mainId);
    const priceEl = $('#areaPrice', el.servicesList);
    if (priceEl) {
      if (main && state.area) priceEl.textContent = `${state.area} м² × ${money(main.price)} ₽ = ${priceLabel(main.price * state.area, main.fixed)}`;
      else if (main) priceEl.textContent = `${main.title}: ${money(main.price)} ₽ за м²`;
      else priceEl.textContent = 'Выберите вид уборки — посчитаем стоимость';
    }
    $$('[data-extra]', el.servicesList).forEach((card) => {
      const ex = state.extras.get(card.dataset.extra);
      const on = Boolean(ex);
      card.classList.toggle('is-on', on);
      $('.svc-main', card).setAttribute('aria-checked', String(on));
      const qtyRow = $('.qty', card);
      qtyRow.hidden = !on;
      if (!on) return;
      const s = state.byId.get(ex.id);
      $('output', qtyRow).textContent = String(ex.qty);
      $('[data-act="dec"]', qtyRow).disabled = ex.qty <= (s.min_qty || 1);
      $('[data-act="inc"]', qtyRow).disabled = ex.qty >= s.max_qty;
      $$('[data-variant]', card).forEach((b) => {
        const vOn = Number(b.dataset.variant) === ex.id;
        b.classList.toggle('is-on', vOn); b.setAttribute('aria-checked', String(vOn));
      });
    });
  }

  function extraVariants(key) {
    if (key === 'windows') return state.services.filter((s) => !s.is_main && s.category === 'windows');
    const s = state.byId.get(Number(key));
    return s ? [s] : [];
  }

  function onServicesClick(e) {
    const areaChip = e.target.closest('[data-area]');
    if (areaChip) {
      const input = $('#area', el.servicesList);
      if (input) input.value = areaChip.dataset.area;
      haptic.select(); setArea(areaChip.dataset.area);
      return;
    }
    const mainCard = e.target.closest('[data-main]');
    if (mainCard) {
      state.mainId = Number(mainCard.dataset.main);
      haptic.select(); syncServices(); cartChanged();
      return;
    }
    const card = e.target.closest('[data-extra]');
    if (!card) return;
    const key = card.dataset.extra;
    const variants = extraVariants(key);
    if (!variants.length) return;
    const ex = state.extras.get(key);
    const vBtn = e.target.closest('[data-variant]');
    if (vBtn && ex) {
      ex.id = Number(vBtn.dataset.variant);
      haptic.select(); syncServices(); cartChanged();
      return;
    }
    const actBtn = e.target.closest('[data-act]');
    if (actBtn && ex) {
      const s = state.byId.get(ex.id);
      const nextQty = actBtn.dataset.act === 'inc' ? Math.min(s.max_qty, ex.qty + 1) : Math.max(s.min_qty || 1, ex.qty - 1);
      if (nextQty !== ex.qty) { ex.qty = nextQty; haptic.impact('light'); }
      syncServices(); cartChanged();
      return;
    }
    if (!e.target.closest('.svc-main')) return;
    if (ex) state.extras.delete(key);
    else state.extras.set(key, { id: variants[0].id, qty: Math.max(1, variants[0].min_qty || 1) });
    haptic.select(); syncServices(); cartChanged();
  }

  function setArea(value) {
    const n = Math.round(Number(value));
    state.area = Number.isFinite(n) && n > 0 ? Math.min(n, 5000) : null;
    syncServices(); cartChanged();
  }

  function onObjectClick(e) {
    const b = e.target.closest('[data-object]');
    if (!b) return;
    state.objectType = b.dataset.object;
    haptic.select(); syncServices(); cartChanged();
  }

  function cartChanged() {
    state.slotsFor = null; // длительность могла измениться — слоты перезагрузим
    state.quote = null;
    updateBar();
    updateClosingConfirmation();
  }

  // ------------------------------------------------------------------ акции

  async function loadPromos() {
    try {
      state.promos = await api('api/promos');
    } catch (e) {
      if (!state.promos) state.promos = { promos: [], free_dates_before_new_year: null, error: e.message };
    }
    updatePromoBadges();
    renderBanners();
    if (state.screen === 'promos') renderPromos();
  }

  function updatePromoBadges() {
    const n = state.promos ? state.promos.promos.length : 0;
    $$('[data-promo-count]').forEach((b) => { b.hidden = !n; b.textContent = String(n); });
    el.welcomePromosBtn.hidden = !n;
  }

  function urgencyText(n) {
    if (n == null || n > 7) return '';
    if (n === 0) return 'Все даты до Нового года заняты — запишитесь на январь';
    const verb = n % 10 === 1 && n % 100 !== 11 ? 'осталась' : 'осталось';
    return `До Нового года ${verb} ${n} ${plural(n, 'свободная дата', 'свободные даты', 'свободных дат')}`;
  }

  function renderBanners() {
    const p = state.promos;
    if (!p) return;
    const urgent = urgencyText(p.free_dates_before_new_year);
    const urgentHtml = urgent
      ? `<div class="banner banner-warn">${icon('clock')}<span><b>${esc(urgent)}</b>${p.free_dates_before_new_year ? 'Успейте записаться на предновогоднюю уборку' : ''}</span></div>`
      : '';
    const first = p.promos.find((x) => x.id === 'first' && x.eligible !== false);
    const firstHtml = first
      ? `<button type="button" class="banner banner-promo" data-tab="promos">${icon('gift')}<span><b>${esc(first.title)}</b>${esc(first.note)}</span></button>`
      : '';
    el.servicesBanners.innerHTML = urgentHtml + firstHtml;
    el.promosBanners.innerHTML = urgentHtml;
  }

  function renderPromos() {
    const p = state.promos;
    if (!p) { el.promosBody.innerHTML = '<p class="muted">Загрузка…</p>'; return; }
    if (!p.promos.length) {
      el.promosBody.innerHTML = `<p class="muted">${esc(p.error || 'Сейчас акций нет — загляните позже.')}</p>`;
      return;
    }
    if (!p.promos.some((x) => x.id === state.occasion)) state.occasion = p.promos[0].id;
    const cur = p.promos.find((x) => x.id === state.occasion);
    el.promosBody.innerHTML = `
      <p class="lbl" id="occasionLabel">Для какого случая уборка?</p>
      <div class="chips" role="radiogroup" aria-labelledby="occasionLabel">
        ${p.promos.map((x) => `<button type="button" class="chip${x.id === cur.id ? ' is-on' : ''}" role="radio" aria-checked="${x.id === cur.id}" data-occasion="${x.id}">${esc(x.occasion)}</button>`).join('')}
      </div>
      ${promoResult(cur)}
      <h3 class="group-title"><span>Все акции</span></h3>
      <ul class="promo-list">
        ${p.promos.map((x) => `<li><span class="promo-ico">${icon('gift')}</span><span><b>${esc(x.title)}</b>${esc(x.note)}${x.code ? `. Промокод <code>${esc(x.code)}</code>` : ''}</span></li>`).join('')}
      </ul>`;
  }

  function promoResult(x) {
    const s = state.services.find((v) => v.code === x.service);
    let example = ''; let priceHtml = '';
    if (s) {
      const qty = s.unit === 'm2' ? (state.mainId === s.id && state.area ? state.area : EXAMPLE_AREA) : 1;
      const base = s.price * qty;
      const cut = x.pct ? Math.round((base * x.pct) / 100) : 0;
      example = s.unit === 'm2' ? `${s.title}, ${qty} м²` : s.title;
      priceHtml = cut
        ? `<p class="promo-price"><b>от ${money(base - cut)} ₽</b><s>${money(base)} ₽</s></p>`
        : `<p class="promo-price"><b>от ${money(base)} ₽</b></p>`;
    }
    return `
      <div class="promo-result" aria-live="polite">
        <p class="promo-kicker">Ваша акция</p>
        <p class="promo-title">${esc(x.title)}</p>
        ${example ? `<p class="promo-example">${esc(example)}</p>` : ''}
        ${priceHtml}
        ${x.gift ? '<p class="promo-gift">+ мойка 1 створки окна снаружи в подарок</p>' : ''}
        ${x.code ? `<p class="promo-code">Промокод: <code>${esc(x.code)}</code></p>` : ''}
        <p class="promo-note">${esc(x.note)}</p>
        ${x.eligible === false ? `<p class="promo-warn">${esc(x.not_eligible || 'Акция вам не подходит')}</p>` : ''}
        <button class="btn btn-primary" type="button" data-use-promo="${x.id}">${x.code ? 'Оформить с промокодом' : 'Оформить заказ'}</button>
      </div>`;
  }

  function onPromosClick(e) {
    const chip = e.target.closest('[data-occasion]');
    if (chip) { state.occasion = chip.dataset.occasion; haptic.select(); renderPromos(); return; }
    const use = e.target.closest('[data-use-promo]');
    if (!use || !state.promos) return;
    const x = state.promos.promos.find((v) => v.id === use.dataset.usePromo);
    if (!x) return;
    const s = state.services.find((v) => v.code === x.service);
    if (s && s.is_main) state.mainId = s.id;
    if (s && !s.is_main && !state.extras.has(String(s.id))) state.extras.set(String(s.id), { id: s.id, qty: 1 });
    if (x.code) el.promoCode.value = x.code;
    haptic.impact('light');
    syncServices(); cartChanged();
    go('services');
    if (x.code) toast(`Промокод ${x.code} подставлен — он применится на шаге «Проверьте заказ»`);
    else if (!state.area) toast('Укажите площадь — посчитаем стоимость');
  }

  // ------------------------------------------------------------------ расчёт сервера (скидки, подарок)

  let quoteReq = 0;

  function fetchQuote(code) {
    const items = cartItems().map(({ s, qty }) => ({ service_id: s.id, qty }));
    return api('api/quote', {
      method: 'POST',
      body: { items, date: state.date, object_type: state.objectType, promo_code: code || '' },
    });
  }

  function setPromoError(message) {
    const field = el.promoCode.closest('.field');
    field.classList.toggle('has-error', Boolean(message));
    $('#promo_codeError').textContent = message || '';
    if (message) el.promoCode.setAttribute('aria-invalid', 'true'); else el.promoCode.removeAttribute('aria-invalid');
  }

  async function loadQuote(codeOverride) {
    const code = (codeOverride !== undefined ? codeOverride : el.promoCode.value).trim().toUpperCase();
    const req = ++quoteReq;
    const sig = cartSig(); const forDate = state.date;
    try {
      const q = await fetchQuote(code);
      if (req !== quoteReq) return;
      state.quote = { ...q, sig, forDate };
      state.promoCode = code && !q.code_error ? code : '';
      if (state.promoCode) el.promoCode.value = state.promoCode;
      setPromoError(code ? (q.code_error || '') : '');
      el.promoHint.textContent = code && !q.code_error ? (q.code_note || 'Промокод применён') : '';
    } catch (e) {
      if (req !== quoteReq) return;
      state.quote = null; // покажем расчёт без скидок
      if (codeOverride !== undefined) toast(e.message, true);
    }
    if (state.screen === 'confirm') renderSummary();
    updateBar();
  }

  function applyPromo() {
    if (!el.promoCode.value.trim()) { setPromoError('Введите промокод'); el.promoCode.focus(); return; }
    haptic.select();
    loadQuote(el.promoCode.value);
  }

  function renderServicesError(message) {
    el.servicesList.innerHTML = `
      <div class="card"><p class="muted" style="margin-bottom:12px">${esc(message)}</p>
      <button class="btn btn-soft" type="button" id="retryServices">Повторить</button></div>`;
    $('#retryServices').addEventListener('click', loadInitial);
  }

  // ------------------------------------------------------------------ шаг 2: дата и время

  function renderCalendar() {
    const cfg = state.config;
    if (!cfg) return;
    const start = parseISO(cfg.today);
    const days = [];
    for (let i = 0; i < cfg.days_ahead; i += 1) days.push(new Date(start.getTime() + i * DAY_MS));
    const pad = (days[0].getUTCDay() + 6) % 7; // понедельник = 0
    const first = days[0]; const last = days[days.length - 1];
    el.monthLabel.textContent = first.getUTCMonth() === last.getUTCMonth()
      ? `${MONTHS_NOM[first.getUTCMonth()]} ${first.getUTCFullYear()}`
      : `${MONTHS_NOM[first.getUTCMonth()]} — ${MONTHS_NOM[last.getUTCMonth()].toLowerCase()}`;

    let html = '';
    for (let i = 0; i < pad; i += 1) html += '<span class="day day-pad" aria-hidden="true"></span>';
    if (cfg.today_open === false && state.date === toISO(days[0])) { state.date = null; state.time = null; }
    days.forEach((d, i) => {
      const iso = toISO(d);
      const selected = state.date === iso;
      const closed = i === 0 && cfg.today_open === false; // на сегодня записаться уже нельзя
      const label = `${i === 0 ? 'сегодня, ' : i === 1 ? 'завтра, ' : ''}${humanDate(iso)}${closed ? ', запись закрыта' : ''}`;
      html += `<button type="button" class="day${i === 0 ? ' is-today' : ''}${selected ? ' is-selected' : ''}" role="option"
        aria-selected="${selected}" data-date="${iso}" aria-label="${esc(label)}"${closed ? ' disabled' : ''}>
        <span class="day-num">${d.getUTCDate()}</span>
        <span class="day-mon">${i === 0 ? 'сег.' : MONTHS_SHORT[d.getUTCMonth()]}</span></button>`;
    });
    el.calendar.innerHTML = html;
  }

  function onCalendarClick(e) {
    const btn = e.target.closest('.day[data-date]');
    if (!btn || btn.disabled) return;
    if (state.date !== btn.dataset.date) {
      state.date = btn.dataset.date;
      state.time = null;
      state.slotsFor = null;
    }
    haptic.select();
    $$('.day[data-date]', el.calendar).forEach((b) => {
      const on = b.dataset.date === state.date;
      b.classList.toggle('is-selected', on); b.setAttribute('aria-selected', String(on));
    });
    loadSlots();
    updateBar();
  }

  function updateDurationNote(hours) {
    const cfg = state.config || {};
    const dayHours = cfg.day_hours || 14;
    el.durationNote.textContent = hours > dayHours
      ? `Большой объём: около ${formatHours(hours)} — больше рабочего дня. Бригада начнёт в ${String(cfg.slot_first_hour).padStart(2, '0')}:00, сроки окончания менеджер согласует с вами.`
      : `Уборка займёт около ${formatHours(hours)}. Показываем время, когда бригада свободна на весь этот срок.`;
  }

  async function loadSlots() {
    updateDurationNote(scheduleHours());
    if (!state.date) {
      el.slots.innerHTML = '<p class="muted">Сначала выберите дату</p>';
      return;
    }
    const req = ++state.slotsReq;
    // Длительность считает сервер: он знает про подарок к генеральной уборке
    const sig = cartSig(); const forDate = state.date;
    if (!(state.quote && state.quote.sig === sig && state.quote.forDate === forDate)) {
      try {
        const q = await fetchQuote('');
        if (req !== state.slotsReq) return;
        state.quote = { ...q, sig, forDate };
      } catch (e) { /* посчитаем длительность локально */ }
    }
    const hours = scheduleHours();
    updateDurationNote(hours);
    const key = `${state.date}|${hours}`;
    if (state.slotsFor === key && el.slots.querySelector('.slot')) return;
    el.slots.setAttribute('aria-busy', 'true');
    el.slots.innerHTML = '<div class="skeleton-slot"></div>'.repeat(8);
    try {
      const data = await api(`api/slots?date=${encodeURIComponent(state.date)}&hours=${hours}`);
      if (req !== state.slotsReq) return;
      state.slotsFor = key;
      renderSlots(data.slots, hours);
    } catch (e) {
      if (req !== state.slotsReq) return;
      el.slots.innerHTML = `<p class="slots-empty">${esc(e.message)}</p>
        <button class="btn btn-soft" type="button" id="retrySlots" style="grid-column:1/-1">Обновить</button>`;
      $('#retrySlots').addEventListener('click', () => { state.slotsFor = null; loadSlots(); });
    } finally {
      if (req === state.slotsReq) el.slots.removeAttribute('aria-busy');
    }
  }

  function renderSlots(slots, hours) {
    const free = slots.filter((s) => s.free);
    if (state.time && !free.some((s) => s.time === state.time)) state.time = null;
    let html = slots.map((s) => {
      const selected = s.time === state.time;
      return `<button type="button" class="slot${selected ? ' is-selected' : ''}" role="option" data-time="${s.time}"
        aria-selected="${selected}" ${s.free ? '' : 'disabled aria-disabled="true"'}
        aria-label="${s.time}${s.free ? '' : ', занято'}">${s.time}</button>`;
    }).join('');
    if (!free.length) {
      html += `<p class="slots-empty">На этот день свободного времени ${hours > 6 ? `для уборки на ${formatHours(hours)} ` : ''}нет — выберите другой день${hours > 6 ? ' или напишите менеджеру' : ''}.</p>`;
    }
    el.slots.innerHTML = html;
    updateBar();
  }

  function onSlotsClick(e) {
    const btn = e.target.closest('.slot[data-time]');
    if (!btn || btn.disabled) return;
    state.time = btn.dataset.time;
    haptic.select();
    $$('.slot', el.slots).forEach((b) => {
      const on = b.dataset.time === state.time;
      b.classList.toggle('is-selected', on); b.setAttribute('aria-selected', String(on));
    });
    updateBar();
  }

  // ------------------------------------------------------------------ шаг 3: контакты

  function phoneDigits(value) {
    const raw = value.trim();
    let d = raw.replace(/\D/g, '');
    if (raw.startsWith('+7')) d = d.slice(1);
    else if (/^[78]/.test(d) && (d.length === 11 || d.length === 1)) d = d.slice(1);
    return d.slice(0, 10);
  }

  function formatPhone(d) {
    let out = '+7 (' + d.slice(0, 3);
    if (d.length >= 3) out += ')';
    if (d.length > 3) out += ' ' + d.slice(3, 6);
    if (d.length > 6) out += '-' + d.slice(6, 8);
    if (d.length > 8) out += '-' + d.slice(8, 10);
    return out;
  }

  function setPhone(digits) {
    state.phoneDigits = digits;
    el.phone.value = digits || document.activeElement === el.phone ? formatPhone(digits) : '';
  }

  function onPhoneInput(e) {
    let d = phoneDigits(el.phone.value);
    if (e.inputType && e.inputType.startsWith('delete') && d === state.phoneDigits && d.length) {
      d = d.slice(0, -1); // стёрли скобку/дефис — убираем предыдущую цифру
    }
    setPhone(d);
    const len = el.phone.value.length;
    try { el.phone.setSelectionRange(len, len); } catch (err) { /* noop */ }
    clearFieldError('phone');
  }

  function requestTelegramPhone() {
    if (!tg || !tgVersion('6.9')) return;
    tg.requestContact((shared, response) => {
      const phone = shared && response && response.responseUnsafe && response.responseUnsafe.contact
        ? response.responseUnsafe.contact.phone_number : '';
      if (phone) {
        setPhone(phoneDigits(phone.startsWith('+') ? phone : `+${phone}`));
        clearFieldError('phone');
        haptic.notify('success');
      } else if (shared) {
        toast('Номер отправлен, но не пришёл в форму — введите его, пожалуйста, вручную');
      }
    });
  }

  function prefillContacts() {
    const user = tg && tg.initDataUnsafe && tg.initDataUnsafe.user;
    if (user && !el.name.value.trim()) {
      el.name.value = [user.first_name, user.last_name].filter(Boolean).join(' ').slice(0, 60);
    }
  }

  function setFieldError(field, message) {
    const wrap = el.form.querySelector(`.field[data-field="${field}"]`);
    const err = $(`#${field}Error`);
    if (wrap) wrap.classList.toggle('has-error', !!message);
    if (err) err.textContent = message || '';
    const input = $(`#${field}`);
    if (input) {
      if (message) { input.setAttribute('aria-invalid', 'true'); input.setAttribute('aria-describedby', `${field}Error`); }
      else input.removeAttribute('aria-invalid');
    }
  }
  function clearFieldError(field) { setFieldError(field, ''); }

  function contactErrors() {
    const errors = {};
    const name = el.name.value.trim();
    if (!name) errors.name = 'Укажите имя';
    else if (name.length < 2) errors.name = 'Имя слишком короткое';
    if (!state.phoneDigits.length) errors.phone = 'Укажите телефон';
    else if (state.phoneDigits.length !== 10) errors.phone = 'Введите номер полностью: +7 (XXX) XXX-XX-XX';
    const address = el.address.value.trim();
    if (!address) errors.address = 'Укажите адрес';
    else if (address.length < 5) errors.address = 'Укажите улицу, дом и квартиру';
    if (!el.consent.checked) errors.consent = 'Нужно согласие на обработку персональных данных';
    return errors;
  }

  function validateContacts(focusFirst) {
    const errors = contactErrors();
    ['name', 'phone', 'address', 'consent'].forEach((f) => setFieldError(f, errors[f]));
    const first = ['name', 'phone', 'address', 'consent'].find((f) => errors[f]);
    if (first && focusFirst) {
      const input = $(`#${first}`);
      input.focus({ preventScroll: true });
      input.closest('.field').scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    return !first;
  }

  // ------------------------------------------------------------------ шаг 4: подтверждение

  function summaryRows() {
    const q = state.quote && state.quote.sig === cartSig() && state.quote.forDate === state.date ? state.quote : null;
    const label = (title, unit, qty) => `${title}${unit === 'm2' ? `, ${qty} м²` : qty > 1 ? ` × ${qty}` : ''}`;
    if (q) {
      return {
        q,
        rows: q.items.map((it) => (it.gift
          ? `<div class="sum-row sum-gift"><span>🎁 ${esc(it.title)}</span><span>0 ₽</span></div>`
          : `<div class="sum-row"><span>${esc(label(it.title, it.unit, it.qty))}</span><span>${priceLabel(it.subtotal, it.fixed)}</span></div>`)).join(''),
      };
    }
    return {
      q: null,
      rows: cartItems().map(({ s, qty }) => `<div class="sum-row"><span>${esc(label(s.title, s.unit, qty))}</span><span>${priceLabel(s.price * qty, s.fixed)}</span></div>`).join(''),
    };
  }

  function renderSummary() {
    const t = totals();
    const { q, rows } = summaryRows();
    const f = finalTotal();
    const hours = q ? q.hours : t.hours;
    const dayHours = (state.config && state.config.day_hours) || 14;
    const endHour = Number(state.time.slice(0, 2)) + Math.min(hours, dayHours);
    const comment = el.comment.value.trim();
    const objectTitle = (OBJECT_TYPES.find(([k]) => k === state.objectType) || [, 'Квартира'])[1];
    const discountRows = q && q.discount
      ? `<div class="sum-row sum-muted"><span>Без скидки</span><span>${priceLabel(q.base_total, !q.has_from)}</span></div>`
        + q.promo.filter((p) => p.amount).map((p) => `<div class="sum-row sum-discount"><span>${esc(p.title)}</span><span>−${money(p.amount)} ₽</span></div>`).join('')
      : '';

    el.summary.innerHTML = `
      <div class="sum-block">
        <div class="sum-head"><span class="sum-label">Услуги · ${esc(objectTitle)}</span>
          <button class="link sum-edit" type="button" data-goto="services">Изменить</button></div>
        ${rows}
        ${discountRows}
        <div class="sum-total"><span>Итого</span><span>${priceLabel(f.total, !f.hasFrom)}</span></div>
      </div>
      <div class="sum-block">
        <div class="sum-head"><span class="sum-label">Дата и время</span>
          <button class="link sum-edit" type="button" data-goto="datetime">Изменить</button></div>
        <p class="sum-text"><b>${esc(humanDate(state.date))}</b></p>
        <p class="sum-text">${hours > dayHours
          ? `с ${state.time} · около ${formatHours(hours)}, сроки согласуем`
          : `${state.time}–${String(Math.min(endHour, 24)).padStart(2, '0')}:00 · около ${formatHours(hours)}`}</p>
      </div>
      <div class="sum-block">
        <div class="sum-head"><span class="sum-label">Контакты</span>
          <button class="link sum-edit" type="button" data-goto="contacts">Изменить</button></div>
        <p class="sum-text"><b>${esc(el.name.value.trim())}</b></p>
        <p class="sum-text">${esc(formatPhone(state.phoneDigits))}</p>
        <p class="sum-text">${esc(el.address.value.trim())}</p>
        ${comment ? `<p class="sum-text muted">${esc(comment)}</p>` : ''}
      </div>`;
    el.confirmNote.textContent = state.objectType === 'flat'
      ? 'Цены указаны «от». Точную стоимость подтвердит менеджер после уточнения деталей.'
      : 'Офис и коттедж считаем по тем же тарифам. Точную сумму менеджер назовёт после уточнения.';
  }

  function buildPayload() {
    const items = cartItems().map(({ s, qty }) => ({ service_id: s.id, qty }));
    return {
      items,
      object_type: state.objectType,
      promo_code: state.promoCode,
      date: state.date,
      time: state.time,
      name: el.name.value.trim(),
      phone: `+7${state.phoneDigits}`,
      address: el.address.value.trim(),
      comment: el.comment.value.trim(),
      consent: el.consent.checked,
    };
  }

  const CONTACT_FIELDS = ['name', 'phone', 'address', 'comment', 'consent'];

  async function submit() {
    if (state.submitting) return;
    if (!validateContacts(false)) { go('contacts', 'back'); validateContacts(true); return; }
    const payload = buildPayload();
    const sig = JSON.stringify(payload);
    if (state.idemSig !== sig) { state.idemKey = uuid(); state.idemSig = sig; } // тот же заказ → тот же ключ
    state.submitting = true; updateBar();
    haptic.impact('medium');
    try {
      const res = await api('api/order', { method: 'POST', body: { ...payload, idempotency_key: state.idemKey }, timeout: 25000 });
      haptic.notify('success');
      showDone(res);
    } catch (e) {
      haptic.notify('error');
      handleSubmitError(e);
    } finally {
      state.submitting = false;
      updateBar();
    }
  }

  function handleSubmitError(e) {
    const fields = e.fields || {};
    const fieldNames = Object.keys(fields);
    if (e.code === 'promo_code' || fields.promo_code) {
      state.promoCode = '';
      setPromoError(fields.promo_code || e.message);
      el.promoHint.textContent = '';
      loadQuote('');
      toast(e.message, true);
      return;
    }
    if (e.code === 'slot_taken') {
      state.time = null; state.slotsFor = null;
      go('datetime', 'back');
      toast(e.message, true);
      return;
    }
    if (fieldNames.some((f) => CONTACT_FIELDS.includes(f))) {
      go('contacts', 'back');
      fieldNames.filter((f) => CONTACT_FIELDS.includes(f)).forEach((f) => setFieldError(f, fields[f]));
      toast(e.message, true);
      return;
    }
    if (e.code === 'date' || e.code === 'time' || fields.date || fields.time) {
      state.slotsFor = null;
      if (fields.date) state.date = null;
      state.time = null;
      go('datetime', 'back');
      toast(e.message, true);
      return;
    }
    if (e.code === 'items' || fields.items || fields.area) {
      go('services', 'back');
      toast(e.message, true);
      if (fields.items) loadInitial();
      return;
    }
    toast(e.message, true); // сеть/лимит/сервер — ключ сохранён, повтор не создаст дубль
  }

  function showDone(res) {
    el.orderNo.textContent = `Заказ №${res.order_id}`;
    el.doneText.textContent = res.duplicate
      ? 'Этот заказ уже был отправлен — повторно мы его не создавали. Менеджер свяжется с вами.'
      : 'Менеджер свяжется с вами, чтобы подтвердить время и стоимость. Подтверждение мы также отправили в чат с ботом.';
    state.mainId = null; state.area = null; state.extras.clear(); state.objectType = 'flat';
    state.promoCode = ''; state.quote = null;
    el.promoCode.value = ''; setPromoError(''); el.promoHint.textContent = '';
    const areaInput = $('#area', el.servicesList);
    if (areaInput) areaInput.value = '';
    state.date = null; state.time = null; state.slotsFor = null;
    state.idemKey = null; state.idemSig = null;
    syncServices();
    loadPromos(); // скидка на первую уборку уже использована
    go('done');
  }

  function openManager() {
    const link = state.config && state.config.manager_link;
    if (!link) return;
    if (tg && tgVersion('6.1')) tg.openTelegramLink(link);
    else window.open(link, '_blank', 'noopener');
  }

  // ------------------------------------------------------------------ политика

  let privacyLoaded = false;
  async function openPrivacy() {
    const dlg = el.privacyDialog;
    if (typeof dlg.showModal === 'function') dlg.showModal(); else dlg.setAttribute('open', '');
    if (privacyLoaded) return;
    try {
      const res = await fetch('/privacy.html', { cache: 'no-store' });
      if (!res.ok) throw new Error(String(res.status));
      const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
      const main = doc.querySelector('main');
      el.privacyBody.innerHTML = main ? main.innerHTML : '<p>Текст политики недоступен.</p>';
      $$('script', el.privacyBody).forEach((s) => s.remove());
      const m = state.config && state.config.manager;
      if (m) {
        $$('[data-manager-wrap]', el.privacyBody).forEach((w) => { w.hidden = false; });
        $$('[data-manager]', el.privacyBody).forEach((a) => {
          a.textContent = `@${m}`; a.href = `https://t.me/${m}`;
        });
      }
      privacyLoaded = true;
    } catch (e) {
      el.privacyBody.innerHTML = '<p class="muted">Не удалось загрузить текст. Проверьте интернет и откройте ещё раз.</p>';
    }
  }
  function closePrivacy() {
    const dlg = el.privacyDialog;
    if (typeof dlg.close === 'function') dlg.close(); else dlg.removeAttribute('open');
  }

  // ------------------------------------------------------------------ загрузка

  async function loadInitial() {
    el.servicesList.innerHTML = '<div class="skeleton-card"></div>'.repeat(5);
    try {
      const [config, services] = await Promise.all([api('api/config'), api('api/services')]);
      state.config = config;
      state.services = services;
      state.byId = new Map(services.map((s) => [s.id, s]));
      // услуги, которых больше нет, убираем из заказа
      if (!state.byId.has(state.mainId)) state.mainId = null;
      Array.from(state.extras.entries()).forEach(([k, v]) => { if (!state.byId.has(v.id)) state.extras.delete(k); });
      state.servicesLoaded = true;
      renderServices();
      el.servicesNote.textContent = 'Цены ориентировочные, «от».'
        + (config.min_order ? ` Минимальный заказ — ${money(config.min_order)} ₽.` : '')
        + ' Выезд за КАД — по договорённости.';
      loadPromos();
      el.cityNote.textContent = `Город обслуживания — ${config.city}`;
      el.addressHint.textContent = `${config.city}. Укажите улицу, дом, квартиру`;
      // «Связаться с нами» показываем, только если в настройках указан менеджер
      const hasManager = Boolean(config.manager_link);
      el.contactBtn.hidden = !hasManager;
      el.newOrderBtn.classList.toggle('btn-primary', !hasManager);
      el.newOrderBtn.classList.toggle('btn-ghost', hasManager);
      if (!inTelegram && !config.dev_mode) {
        el.cityNote.textContent += '. Чтобы оформить заказ, откройте приложение из Telegram-бота.';
      }
      updateBar();
    } catch (e) {
      renderServicesError(e.message);
    }
  }

  function bind() {
    el.startBtn.addEventListener('click', () => { haptic.impact('light'); go('services'); });
    el.nextBtn.addEventListener('click', next);
    el.backBtn.addEventListener('click', back);
    el.servicesList.addEventListener('click', onServicesClick);
    el.servicesList.addEventListener('input', (e) => { if (e.target.id === 'area') setArea(e.target.value); });
    el.objectSeg.addEventListener('click', onObjectClick);
    el.promosBody.addEventListener('click', onPromosClick);
    document.addEventListener('click', (e) => {
      const tab = e.target.closest('[data-tab]');
      if (!tab || tab.dataset.tab === state.screen) return;
      haptic.select();
      go(tab.dataset.tab, tab.dataset.tab === 'services' && state.screen === 'promos' ? 'back' : 'forward');
    });
    el.promoApply.addEventListener('click', applyPromo);
    el.promoCode.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); applyPromo(); } });
    el.promoCode.addEventListener('input', () => { setPromoError(''); });
    el.calendar.addEventListener('click', onCalendarClick);
    el.slots.addEventListener('click', onSlotsClick);
    el.summary.addEventListener('click', (e) => {
      const b = e.target.closest('[data-goto]');
      if (b) go(b.dataset.goto, 'back');
    });

    el.phone.addEventListener('input', onPhoneInput);
    el.phone.addEventListener('focus', () => { if (!el.phone.value) el.phone.value = '+7 ('; });
    el.phone.addEventListener('blur', () => { if (!state.phoneDigits) el.phone.value = ''; });
    ['name', 'address'].forEach((f) => el[f].addEventListener('input', () => clearFieldError(f)));
    el.consent.addEventListener('change', () => { clearFieldError('consent'); haptic.select(); });
    el.form.addEventListener('submit', (e) => { e.preventDefault(); next(); });

    el.privacyLink.addEventListener('click', openPrivacy);
    el.privacyClose.addEventListener('click', closePrivacy);
    el.privacyDialog.addEventListener('click', (e) => { if (e.target === el.privacyDialog) closePrivacy(); });

    el.contactBtn.addEventListener('click', openManager);
    el.newOrderBtn.addEventListener('click', () => go('services'));

    if (tg && tgVersion('6.9')) el.tgPhoneBtn.hidden = false;
    el.tgPhoneBtn.addEventListener('click', requestTelegramPhone);

    // В Telegram используем нативную кнопку «Назад», в браузере — свою
    if (tg && tgVersion('6.1') && inTelegram) {
      el.backBtn.hidden = true;
      tg.BackButton.onClick(back);
    }
  }

  function init() {
    if (inTelegram) {
      try { tg.ready(); tg.expand(); } catch (e) { /* noop */ }
      try { if (tgVersion('7.7')) tg.disableVerticalSwipes(); } catch (e) { /* noop */ }
      tg.onEvent('themeChanged', applyTheme);
    } else {
      window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', applyTheme);
    }
    applyTheme();
    bind();
    loadInitial();
  }

  init();
})();
