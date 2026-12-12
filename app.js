/* 공문 통역사 체험 화면 — 화면 동작.
 *
 * 엔진(파이썬)은 worker.js가 브라우저 안에서 돌리고, 이 파일은 입력을 넘기고 결과를 그리기만 한다.
 * 사용자가 넣은 글은 모두 글자 노드(textContent)로만 넣는다. innerHTML은 쓰지 않는다.
 */
(function () {
  'use strict';

  const MAX_CHARS = 100000; // 이 화면이 받는 문서 길이 한도(글자) — 엔진 상한과 같게
  const RUN_TIMEOUT_MS = 30000; // 한 번 실행에 기다리는 시간
  const CANCEL_AFTER_MS = 2000; // 이 시간이 지나면 '중단' 단추를 보여 줌
  const ROWS_PER_PAGE = 200; // 표에 한 번에 그리는 줄 수
  const CARD_ITEMS_MAX = 8; // 할 일 카드 한 장에 보여 주는 항목 수
  const DEFAULT_EXAMPLE = { check: 'S1', fix: 'S1', notice: 'S3' };

  const numberFormat = new Intl.NumberFormat('ko-KR');
  const $ = (id) => document.getElementById(id);
  let uid = 0;

  // ── 작은 도구 ────────────────────────────────────────────────────────────
  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attrs || {})) {
      if (value == null || value === false) continue;
      if (name === 'class') node.className = value;
      else node.setAttribute(name, value === true ? '' : String(value));
    }
    for (const child of children.flat(Infinity)) {
      if (child == null || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  function announce(text) {
    const live = $('live');
    live.textContent = '';
    window.setTimeout(() => { live.textContent = text; }, 50);
  }

  /** 짝이 맞지 않는 대리 문자(깨진 이모지 등)를 대체 문자로 바꾼다. 파이썬으로 넘길 때 오류가 나지 않게. */
  function wellFormed(text) {
    if (typeof text.toWellFormed === 'function') return text.toWellFormed();
    let out = '';
    for (let i = 0; i < text.length; i += 1) {
      const code = text.charCodeAt(i);
      if (code >= 0xd800 && code <= 0xdbff) {
        const next = text.charCodeAt(i + 1);
        if (next >= 0xdc00 && next <= 0xdfff) { out += text[i] + text[i + 1]; i += 1; } else out += '�';
      } else if (code >= 0xdc00 && code <= 0xdfff) out += '�';
      else out += text[i];
    }
    return out;
  }

  function todayInKorea() {
    return new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10);
  }

  function asList(value) {
    return Array.isArray(value) ? value : [];
  }

  // ── 엔진(작업자) 연결 ──────────────────────────────────────────────────────
  const engine = { worker: null, ready: null, settle: null, pending: new Map(), nextId: 1, startedAt: 0, info: null };

  function startEngine() {
    engine.startedAt = performance.now();
    engine.info = null;
    engine.ready = new Promise((resolve, reject) => { engine.settle = { resolve, reject }; });
    engine.ready.catch(() => {}); // 실패는 화면에 따로 알린다
    showEngineProgress({ step: 1, label: '파이썬 실행 환경(Pyodide)을 내려받는 중', ratio: null });
    let worker;
    try {
      worker = new Worker('worker.js');
    } catch (error) {
      failEngine('runtime', String((error && error.message) || error));
      return;
    }
    engine.worker = worker;
    worker.onmessage = (event) => { if (engine.worker === worker) onWorkerMessage(event.data); };
    worker.onerror = (event) => {
      event.preventDefault();
      if (engine.worker === worker) failEngine('runtime', event.message || '작업자를 시작하지 못했습니다.');
    };
  }

  function onWorkerMessage(message) {
    if (message.type === 'progress') showEngineProgress(message);
    else if (message.type === 'ready') {
      engine.info = message;
      showEngineReady(message);
      engine.settle.resolve(message);
    } else if (message.type === 'fatal') failEngine(message.stage, message.message);
    else if (message.type === 'result') {
      const entry = engine.pending.get(message.id);
      if (!entry) return;
      engine.pending.delete(message.id);
      window.clearTimeout(entry.timer);
      if (!message.ok) {
        entry.reject({ kind: 'engine', type: message.error.type, detail: message.error.detail });
        return;
      }
      try {
        entry.resolve(Object.assign(JSON.parse(message.payload), { ms: message.ms }));
      } catch (error) {
        entry.reject({ kind: 'engine', type: 'ParseError', detail: String(error.message || error) });
      }
    }
  }

  function rejectPending(reason) {
    for (const entry of engine.pending.values()) {
      window.clearTimeout(entry.timer);
      entry.reject(reason);
    }
    engine.pending.clear();
  }

  function failEngine(stage, detail) {
    if (engine.worker) engine.worker.terminate();
    engine.worker = null;
    engine.settle.reject({ kind: 'load', stage: stage, detail: detail });
    rejectPending({ kind: 'load', stage: stage, detail: detail });
    showEngineFailure(stage, detail);
  }

  /** 실행 중인 작업자를 끝내고 새로 준비한다(시간 초과·중단). */
  function restartEngine(kind) {
    if (engine.worker) engine.worker.terminate();
    engine.worker = null;
    rejectPending({ kind: kind });
    startEngine();
  }

  async function callTool(tool, args) {
    await engine.ready;
    const worker = engine.worker;
    return new Promise((resolve, reject) => {
      const id = engine.nextId;
      engine.nextId += 1;
      const timer = window.setTimeout(() => { if (engine.pending.has(id)) restartEngine('timeout'); }, RUN_TIMEOUT_MS);
      engine.pending.set(id, { resolve: resolve, reject: reject, timer: timer });
      worker.postMessage({ type: 'run', id: id, tool: tool, args: args });
    });
  }

  // ── 엔진 상태 표시 ────────────────────────────────────────────────────────
  function showEngineProgress(progress) {
    const box = $('engine');
    const bar = $('engine-bar');
    box.className = 'engine loading';
    $('engine-text').textContent = '엔진 준비 중 (' + progress.step + '/3) — ' + progress.label;
    bar.hidden = false;
    $('engine-note').hidden = false;
    $('engine-retry').hidden = true;
    if (progress.step === 2 && progress.ratio != null) bar.value = 60 + Math.round(progress.ratio * 30);
    else if (progress.step === 3) bar.value = 95;
    else bar.removeAttribute('value'); // 얼마나 남았는지 모를 때는 움직이는 막대로
  }

  function showEngineReady(message) {
    const info = message.info || {};
    const dictionary = info.dictionary || {};
    const seconds = ((performance.now() - engine.startedAt) / 1000).toFixed(1);
    const byCategory = info.rules_by_category || {};
    const formatRules = byCategory['서식'];
    const totalRules = Object.values(byCategory).reduce((sum, n) => sum + n, 0);
    const parts = ['엔진 준비됨', '공문 통역사 엔진 v' + info.engine_version];
    if (dictionary.kept) parts.push('국립국어원 다듬은 말 ' + numberFormat.format(dictionary.kept) + '건 탑재');
    if (formatRules) {
      parts.push('규칙 ' + totalRules + '개(법정 서식 ' + formatRules + ' · 확인 필요 ' + (byCategory['확인'] || 0) +
        ' · 쉬운 말 ' + (byCategory['쉬운말'] || 0) + ')');
    }
    parts.push('준비에 ' + seconds + '초');
    $('engine').className = 'engine ready';
    $('engine-text').textContent = parts.join(' · ');
    $('engine-bar').hidden = true;
    $('engine-note').hidden = true;
    $('engine-retry').hidden = true;

    const build = message.build || {};
    const facts = ['엔진 v' + (build.engine_version || info.engine_version)];
    if (build.source && build.source.commit) facts.push('소스 커밋 ' + build.source.commit);
    if (build.archive) facts.push('엔진 묶음 SHA-256 ' + build.archive.sha256.slice(0, 12) + (build.verified ? '(내려받은 뒤 확인함)' : ''));
    if (dictionary.collected) facts.push('다듬은 말 ' + dictionary.collected + ' 수집 ' + numberFormat.format(dictionary.count || 0) + '건 가운데 ' + numberFormat.format(dictionary.kept || 0) + '건 사용');
    facts.push('Pyodide ' + message.pyodide + ' (Python ' + info.python + ')');
    $('facts').textContent = '지금 돌아가는 것: ' + facts.join(' · ');
  }

  function showEngineFailure(stage, detail) {
    const where = stage === 'runtime'
      ? '파이썬 실행 환경(Pyodide)을 내려받지 못했습니다. 인터넷 연결을 확인해 주세요. 기관 통신망에서는 cdn.jsdelivr.net 접속이 막혀 있을 수 있습니다.'
      : stage === 'engine'
        ? '규칙 엔진 파일을 내려받지 못했습니다. 잠시 뒤 다시 시도해 주세요.'
        : '엔진을 시작하지 못했습니다.';
    $('engine').className = 'engine failed';
    $('engine-text').textContent = where + ' (' + String(detail).slice(0, 200) + ')';
    $('engine-bar').hidden = true;
    $('engine-note').hidden = true;
    $('engine-retry').hidden = false;
  }

  // ── 탭 ───────────────────────────────────────────────────────────────────
  const TAB_NAMES = ['check', 'fix', 'notice'];
  const visited = new Set();

  function selectTab(name, options) {
    for (const tabName of TAB_NAMES) {
      const selected = tabName === name;
      const tab = $('tab-' + tabName);
      tab.setAttribute('aria-selected', String(selected));
      tab.tabIndex = selected ? 0 : -1;
      $('panel-' + tabName).hidden = !selected;
    }
    if (options && options.focus) $('tab-' + name).focus();
    if (window.location.hash !== '#' + name) window.history.replaceState(null, '', '#' + name);
    // 처음 연 탭이 비어 있으면 예시를 채워 바로 보여 준다
    if (!visited.has(name)) {
      visited.add(name);
      if (!(options && options.keepEmpty) && !$(name + '-text').value) loadExample(name, DEFAULT_EXAMPLE[name], { auto: true });
    }
  }

  function setUpTabs() {
    const list = document.querySelector('[role="tablist"]');
    list.addEventListener('click', (event) => {
      const tab = event.target.closest('[role="tab"]');
      if (tab) selectTab(tab.id.replace('tab-', ''));
    });
    list.addEventListener('keydown', (event) => {
      const current = TAB_NAMES.findIndex((name) => $('tab-' + name).getAttribute('aria-selected') === 'true');
      let next = null;
      if (event.key === 'ArrowRight') next = (current + 1) % TAB_NAMES.length;
      else if (event.key === 'ArrowLeft') next = (current + TAB_NAMES.length - 1) % TAB_NAMES.length;
      else if (event.key === 'Home') next = 0;
      else if (event.key === 'End') next = TAB_NAMES.length - 1;
      if (next == null) return;
      event.preventDefault();
      selectTab(TAB_NAMES[next], { focus: true });
    });
  }

  // ── 입력과 실행 ───────────────────────────────────────────────────────────
  const tabs = {
    check: {
      tool: 'check_official_document',
      busy: '검사하는 중',
      empty: '검사할 문서를 붙여 넣거나 예시 단추를 눌러 주세요.',
      args: () => ({ text: $('check-text').value, kind: checkedValue('check-kind'), strict: $('check-strict').checked }),
      render: renderCheck,
    },
    fix: {
      tool: 'fix_official_document',
      busy: '고치는 중',
      empty: '고칠 문서를 붙여 넣거나 예시 단추를 눌러 주세요.',
      args: () => ({ text: $('fix-text').value, kind: checkedValue('fix-kind') }),
      render: renderFix,
    },
    notice: {
      tool: 'explain_received_notice',
      busy: '푸는 중',
      empty: '받은 안내문을 붙여 넣거나 예시 단추를 눌러 주세요.',
      args: () => ({ text: $('notice-text').value, base_date: $('notice-date').value }),
      render: renderNotice,
    },
  };
  const runs = { check: newRunState(), fix: newRunState(), notice: newRunState() };

  function newRunState() {
    return { key: null, count: 0, hashes: new Set(), running: false, ticker: 0 };
  }

  function checkedValue(name) {
    const input = document.querySelector('input[name="' + name + '"]:checked');
    return input ? input.value : '공문';
  }

  function setChecked(name, value) {
    for (const input of document.querySelectorAll('input[name="' + name + '"]')) input.checked = input.value === value;
  }

  function showFormMessage(name, text) {
    const box = $(name + '-msg');
    box.textContent = text || '';
    box.hidden = !text;
  }

  function updateCount(name) {
    const length = $(name + '-text').value.length;
    const box = $(name + '-count');
    box.textContent = numberFormat.format(length) + '자';
    box.classList.toggle('over', length > MAX_CHARS);
  }

  function setBusy(name, phase) {
    const state = runs[name];
    const box = $('busy-' + name);
    const text = box.querySelector('.busy-text');
    const cancel = box.querySelector('[data-cancel]');
    window.clearInterval(state.ticker);
    state.running = Boolean(phase);
    $(name + '-run').disabled = state.running;
    const rerun = $('proof-' + name).querySelector('button');
    if (rerun) rerun.disabled = state.running;
    $('result-' + name).setAttribute('aria-busy', String(state.running));
    box.hidden = !phase;
    cancel.hidden = true;
    if (phase === 'waiting') text.textContent = '엔진이 준비되는 대로 바로 실행합니다.';
    if (phase === 'running') {
      const started = performance.now();
      text.textContent = tabs[name].busy + '…';
      state.ticker = window.setInterval(() => {
        const elapsed = performance.now() - started;
        text.textContent = tabs[name].busy + '… ' + Math.floor(elapsed / 1000) + '초';
        if (elapsed > CANCEL_AFTER_MS) cancel.hidden = false;
      }, 500);
    }
  }

  /** 입력란의 값을 도구 인자로 모은다. 비었거나 너무 길면 안내하고 null을 돌려준다. */
  function collectArgs(name) {
    const args = tabs[name].args();
    args.text = wellFormed(args.text);
    let problem = '';
    if (!args.text.trim()) problem = tabs[name].empty;
    else if (args.text.length > MAX_CHARS) {
      problem = '문서가 너무 깁니다(' + numberFormat.format(args.text.length) + '자). 이 화면은 ' +
        numberFormat.format(MAX_CHARS) + '자까지 받습니다. 문서를 나누어 넣어 주세요.';
    }
    showFormMessage(name, problem);
    if (problem) $(name + '-text').focus();
    return problem ? null : args;
  }

  async function runTab(name, options) {
    const tab = tabs[name];
    const state = runs[name];
    if (state.running || !collectArgs(name)) return;
    const box = $('result-' + name);
    setBusy(name, 'waiting');
    try {
      await engine.ready;
      const args = collectArgs(name); // 엔진을 기다리는 동안 입력이 바뀌었을 수 있으니 다시 읽는다
      if (!args) return;
      const key = JSON.stringify([tab.tool, args]);
      if (key !== state.key) {
        state.key = key;
        state.count = 0;
        state.hashes = new Set();
      }
      setBusy(name, 'running');
      const out = await callTool(tab.tool, args);
      state.count += 1;
      state.hashes.add(out.hash);
      const summary = tab.render(box, out.result, out.view, args);
      showProof(name, out);
      if (!(options && options.auto)) revealResult(name);
      announce(summary + ' 같은 입력으로 ' + state.count + '번 실행했고 ' +
        (state.hashes.size === 1 ? '결과가 모두 같습니다.' : '결과가 달라졌습니다.'));
    } catch (error) {
      $('proof-' + name).hidden = true;
      state.key = null;
      renderError(box, error);
      if (!(options && options.auto)) revealResult(name);
    } finally {
      setBusy(name, null);
      if (state.refocus) {
        state.refocus = false;
        const rerun = $('proof-' + name).querySelector('button');
        if (rerun && !$('proof-' + name).hidden) rerun.focus();
      }
    }
  }

  /** 입력과 결과가 위아래로 쌓이는 좁은 화면에서는, 사람이 누른 실행의 결과가 보이도록 화면을 옮긴다. */
  function revealResult(name) {
    if (!window.matchMedia('(max-width: 1179px)').matches) return;
    const target = $('proof-' + name).hidden ? $('result-' + name) : $('proof-' + name);
    const top = target.getBoundingClientRect().top;
    if (top >= 0 && top < window.innerHeight * 0.6) return; // 이미 보이는 자리면 그대로 둔다
    target.scrollIntoView({ behavior: 'auto', block: 'start' });
  }

  /** 「다시 실행」해도 결과가 같다는 것을 보여 주는 띠: 결과 지문 앞 8자리와 실행 횟수. */
  function showProof(name, out) {
    const state = runs[name];
    const box = $('proof-' + name);
    const same = state.hashes.size === 1;
    const verdict = state.count === 1
      ? el('span', { class: 'proof-verdict' }, '같은 입력으로 ', el('strong', null, '1번'), ' 실행 — ‘다시 실행’을 눌러 결과가 같은지 확인해 보세요')
      : same
        ? el('span', { class: 'proof-verdict' }, '같은 입력으로 ', el('strong', null, state.count + '번'), ' 실행 → ', el('strong', { class: 'ok' }, state.count + '번 모두 같은 결과'))
        : el('span', { class: 'proof-verdict' }, '같은 입력으로 ', el('strong', null, state.count + '번'), ' 실행 → ', el('strong', { class: 'diff' }, '결과가 달라졌습니다(지문 ' + state.hashes.size + '가지)'));
    const button = el('button', { type: 'button', class: 'btn small' }, '다시 실행');
    button.addEventListener('click', () => { state.refocus = true; runTab(name, { auto: true }); });
    box.className = 'proof' + (same ? '' : ' diff');
    box.replaceChildren(
      el('span', { class: 'proof-hash' }, '결과 지문 ', el('code', { title: 'SHA-256 ' + out.hash }, out.hash.slice(0, 8))),
      verdict,
      el('span', { class: 'proof-time' }, '엔진 실행 ' + (out.ms < 10 ? out.ms.toFixed(1) : Math.round(out.ms)) + 'ms'),
      button
    );
    box.hidden = false;
    box.classList.remove('flash');
    void box.offsetWidth; // 깜빡임 효과를 다시 시작
    box.classList.add('flash');
  }

  // ── 예시 문서 ─────────────────────────────────────────────────────────────
  const examples = fetch('examples/examples.json', { cache: 'no-cache' })
    .then((response) => (response.ok ? response.json() : Promise.reject(new Error('HTTP ' + response.status))))
    .then((data) => data.examples || {})
    .catch(() => ({}));

  async function loadExample(name, key, options) {
    const example = (await examples)[key];
    if (!example) {
      showFormMessage(name, '예시 문서를 불러오지 못했습니다. 문서를 직접 붙여 넣어 주세요.');
      return;
    }
    $(name + '-text').value = example.text;
    updateCount(name);
    if (name === 'check') $('check-strict').checked = false;
    if (name !== 'notice') setChecked(name + '-kind', example.kind || '공문');
    if (name === 'notice') $('notice-date').value = example.base_date || todayInKorea();
    runTab(name, options);
  }

  // ── 결과 그리기: 공통 부품 ──────────────────────────────────────────────────
  const BADGE_CLASS = { 위반: 'bad', '확인 필요': 'chk', 제안: 'warn', 참고: 'ref', 높음: 'bad', 보통: 'warn', 낮음: 'ref' };

  function badge(text) {
    return el('span', { class: 'badge ' + (BADGE_CLASS[text] || 'ref') }, text);
  }

  function tiles(items) {
    return el('dl', { class: 'tiles' }, items.map((item) => el('div', { class: 'tile ' + (item.cls || '') },
      el('dt', null, item.label),
      el('dd', null, el('strong', null, item.value), item.unit ? el('span', { class: 'unit' }, item.unit) : null),
      item.sub ? el('dd', { class: 'tile-sub' }, item.sub) : null)));
  }

  const ruleCache = new Map();

  function explainRule(ruleId) {
    if (!ruleCache.has(ruleId)) {
      const promise = callTool('explain_rule', { rule_id: ruleId }).then((out) => out.result);
      promise.catch(() => ruleCache.delete(ruleId));
      ruleCache.set(ruleId, promise);
    }
    return ruleCache.get(ruleId);
  }

  function ruleBox(ruleId) {
    const box = el('div', { class: 'basis' }, el('p', { class: 'muted' }, '근거 조문을 불러오는 중…'));
    explainRule(ruleId).then((rule) => {
      if (!rule || rule.error) {
        box.replaceChildren(el('p', { class: 'muted' }, (rule && rule.error) || '근거 조문을 찾지 못했습니다.'));
        return;
      }
      const parts = [
        el('p', { class: 'basis-head' }, el('code', null, rule.rule_id), ' ', rule.title, ' ', el('span', { class: 'badge ref' }, rule.category)),
        el('blockquote', null, rule.basis),
      ];
      if (/^https:\/\//.test(rule.url || '')) {
        let host = '';
        try { host = new URL(rule.url).hostname; } catch (error) { host = ''; }
        parts.push(el('p', { class: 'basis-link' },
          el('a', { href: rule.url, target: '_blank', rel: 'noopener noreferrer' }, '근거 원문 열기' + (host ? ' (' + host + ')' : '')),
          el('span', { class: 'muted' }, ' · 도구 explain_rule("' + rule.rule_id + '")의 결과')));
      }
      box.replaceChildren(...parts);
    }, () => {
      box.replaceChildren(el('p', { class: 'muted' }, '근거 조문을 불러오지 못했습니다. 규칙 번호를 다시 눌러 주세요.'));
      box.dataset.failed = '1';
    });
    return box;
  }

  /**
   * 지적 표. columns: [{label, cls}], rows: [{cells, ruleId, detail}] — cells 가운데 null인 칸에 규칙 단추가 들어간다.
   * 규칙 번호를 누르면 바로 아래에 설명과 근거 조문(explain_rule)이 펼쳐진다.
   */
  function findingsTable(caption, columns, rows) {
    const body = el('tbody', { role: 'rowgroup' });
    const table = el('table', { class: 'ftable', role: 'table' },
      el('caption', { class: 'sr-only' }, caption),
      el('thead', { role: 'rowgroup' }, el('tr', { role: 'row' },
        columns.map((column) => el('th', { scope: 'col', role: 'columnheader', class: column.cls }, column.label)))),
      body);
    const more = el('button', { type: 'button', class: 'btn more' });
    let shown = 0;
    function appendPage() {
      for (const row of rows.slice(shown, shown + ROWS_PER_PAGE)) body.append(...findingRow(columns, row));
      shown = Math.min(rows.length, shown + ROWS_PER_PAGE);
      if (shown >= rows.length) more.remove();
      else more.textContent = '나머지 ' + numberFormat.format(rows.length - shown) + '건 가운데 ' +
        Math.min(ROWS_PER_PAGE, rows.length - shown) + '건 더 보기';
    }
    more.addEventListener('click', appendPage);
    appendPage();
    return el('div', { class: 'table-wrap' }, table, shown < rows.length ? more : null);
  }

  function findingRow(columns, row) {
    if (row.note) {
      return [el('tr', { role: 'row', class: 'note-row' }, el('td', { role: 'cell', colspan: columns.length }, row.note))];
    }
    uid += 1;
    const detailId = 'detail-' + uid;
    const button = el('button', { type: 'button', class: 'rule', 'aria-expanded': 'false', 'aria-controls': detailId },
      row.ruleId, el('span', { class: 'sr-only' }, ' 근거 조문 보기'));
    const cells = row.cells.map((cell, index) => el('td', { role: 'cell', class: columns[index].cls, 'data-label': columns[index].label },
      cell === null ? button : cell));
    const detailCell = el('td', { role: 'cell', colspan: columns.length });
    const detailRow = el('tr', { role: 'row', class: 'detail', id: detailId, hidden: true }, detailCell);
    button.addEventListener('click', () => {
      const open = button.getAttribute('aria-expanded') !== 'true';
      button.setAttribute('aria-expanded', String(open));
      detailRow.hidden = !open;
      const failed = detailCell.querySelector('[data-failed]');
      if (open && (!detailCell.hasChildNodes() || failed)) {
        detailCell.replaceChildren(el('div', { class: 'detail-box' }, row.detail ? row.detail() : null, ruleBox(row.ruleId)));
      }
    });
    return [el('tr', { role: 'row' }, cells), detailRow];
  }

  function simpleTable(caption, columns, rows) {
    return el('div', { class: 'table-wrap' }, el('table', { class: 'ftable', role: 'table' },
      el('caption', { class: 'sr-only' }, caption),
      el('thead', { role: 'rowgroup' }, el('tr', { role: 'row' },
        columns.map((column) => el('th', { scope: 'col', role: 'columnheader', class: column.cls }, column.label)))),
      el('tbody', { role: 'rowgroup' }, rows.map((cells) => el('tr', { role: 'row' },
        cells.map((cell, index) => el('td', { role: 'cell', class: columns[index].cls, 'data-label': columns[index].label }, cell)))))));
  }

  function rawBox(summary, text) {
    return el('details', { class: 'raw' }, el('summary', null, summary), el('pre', { tabindex: '0' }, text));
  }

  function renderError(box, error) {
    const kind = error && error.kind;
    let title = '이 문서를 처리하는 중에 엔진에서 오류가 났습니다.';
    let body = '문서는 어디로도 보내지 않았습니다. 문서를 조금 줄이거나 바꾸어 다시 시도해 주세요.';
    let detail = error && error.detail ? '오류 내용: ' + error.detail : '';
    if (kind === 'timeout') {
      title = '검사가 ' + RUN_TIMEOUT_MS / 1000 + '초 안에 끝나지 않아 멈췄습니다.';
      body = '숫자나 기호가 빈칸 없이 아주 길게 이어지는 문서에서 생길 수 있습니다. 문서를 나누어 다시 시도해 주세요. 엔진은 지금 다시 준비하고 있습니다.';
      detail = '';
    } else if (kind === 'cancel') {
      title = '실행을 중단했습니다.';
      body = '엔진을 다시 준비하고 있습니다. 준비되면 다시 실행할 수 있습니다.';
      detail = '';
    } else if (kind === 'load') {
      title = '엔진을 불러오지 못해 실행하지 못했습니다.';
      body = '화면 위쪽의 ‘다시 시도’를 눌러 엔진을 다시 불러온 뒤 실행해 주세요.';
    }
    box.replaceChildren(el('div', { class: 'notice-box bad', role: 'alert' },
      el('p', null, el('strong', null, title)), el('p', null, body), detail ? el('p', { class: 'muted' }, detail) : null));
  }

  // ── 결과 그리기: ① 쓴 문서 검사 ─────────────────────────────────────────────
  const CHECK_COLUMNS = [
    { label: '줄', cls: 'c-line' }, { label: '표시', cls: 'c-mark' }, { label: '규칙', cls: 'c-rule' },
    { label: '원문', cls: 'c-orig' }, { label: '고칠 말', cls: 'c-sugg' }, { label: '근거 조문', cls: 'c-basis' },
  ];
  const RULE_ID = /^[A-Z]+-\d+$/;
  const TILE_CLASS = { 위반: 'bad', '확인 필요': 'chk', 제안: 'warn', 참고: 'ref' };

  /**
   * 도구가 돌려준 결과 표(result_table_markdown)를 줄 단위로 읽는다. 에이전트가 보여 주는 표와 글자까지 같게 하려는 것.
   * 돌려주는 값: isTable(표 모양인지), rows(칸 6개짜리 줄 또는 {note}), summary(표 아래 요약 줄).
   */
  function parseResultTable(markdown) {
    const lines = String(markdown || '').split('\n');
    const isTable = lines.length >= 2 && lines[0].startsWith('|') && /^\|[\s:|-]+\|$/.test(lines[1]);
    const rows = [];
    let i = isTable ? 2 : 0;
    for (; isTable && i < lines.length && lines[i].startsWith('|'); i += 1) {
      const line = lines[i];
      const cells = line.slice(2, line.endsWith(' |') ? -2 : undefined).split(' | ');
      if (cells.length === 6 && RULE_ID.test(cells[2])) rows.push(cells);
      else rows.push({ note: line.split('|').map((cell) => cell.trim()).filter(Boolean).join(' · ') }); // '외 N건' 같은 안내 줄
    }
    return { isTable: isTable, rows: rows, summary: lines.slice(i).join('\n').trim() };
  }

  /** 요약 줄('위반 8건 · 제안 1건 · … · 서식 점수 44 · …')을 엔진이 쓴 이름과 순서 그대로 숫자 칸으로 바꾼다. */
  function summaryTiles(summary) {
    const items = [];
    for (const part of summary.split('\n')[0].split(' · ')) {
      const count = /^(.+?) (\d+)건(?:\((.*)\))?$/.exec(part.trim());
      const score = /^(.+ 점수) (\d+)$/.exec(part.trim());
      if (count) items.push({ label: count[1], value: numberFormat.format(Number(count[2])), unit: '건', sub: count[3] || null, cls: TILE_CLASS[count[1]] || 'ref' });
      else if (score) items.push({ label: score[1], value: score[2], unit: '/100', sub: '자체 지표', cls: 'score' });
    }
    return items;
  }

  function findingDetail(finding, cells) {
    const fixable = finding.auto_fix && finding.confidence !== '낮음';
    const parts = [el('p', { class: 'detail-msg' }, finding.message)];
    if (cells && (cells[3] !== finding.original || cells[4] !== finding.suggestion)) {
      parts.push(el('p', { class: 'detail-full' }, '원문 전체: ', el('q', null, finding.original), ' → 고칠 말 전체: ', el('q', null, finding.suggestion)));
    }
    parts.push(el('p', { class: 'muted' }, '확신도 ' + finding.confidence + ' · ' +
      (fixable ? '「고친 문서 받기」에서 자동으로 고칩니다.' : '자동으로 고치지 않고 사람이 확인하도록 남깁니다.')));
    return parts;
  }

  function sameFinding(finding, cells) {
    return Boolean(finding) && cells[0] === String(finding.line) && cells[1] === finding.display && cells[2] === finding.rule_id;
  }

  function renderCheck(box, result, view, args) {
    const findings = asList(result.findings);
    const shown = findings.filter((finding) => finding.display !== '참고');
    const refs = findings.filter((finding) => finding.display === '참고');
    const scores = result.scores || {};
    const basisShort = (view && view.basis_short) || {};
    const parsed = parseResultTable(result.result_table_markdown);
    const out = [el('h2', null, '검사 결과')];

    let tileItems = summaryTiles(parsed.summary);
    if (!tileItems.length && findings.length) { // 요약 줄을 읽지 못하면 findings로 센다
      const labels = Array.from(new Set(findings.map((finding) => finding.display)));
      tileItems = labels.map((label) => ({
        label: label, value: numberFormat.format(findings.filter((finding) => finding.display === label).length), unit: '건', cls: TILE_CLASS[label] || 'ref',
      }));
      for (const key of Object.keys(scores)) {
        if (typeof scores[key] === 'number') tileItems.push({ label: key.replace(/_/g, ' '), value: scores[key], unit: '/100', sub: '자체 지표', cls: 'score' });
      }
    }
    if (tileItems.length) out.push(tiles(tileItems));
    if (!/[가-힣]/.test(args.text)) {
      out.push(el('p', { class: 'notice-box' }, '한글이 없는 문서입니다. 이 도구는 한국어 공문서의 서식과 쉬운 말을 보므로, 다른 언어 문서에서는 결과가 큰 뜻이 없습니다.'));
    }

    // 표: 도구의 표를 그대로 옮기고, 줄마다 같은 순서의 지적(findings)을 짝지어 설명을 붙인다
    let rows = [];
    if (parsed.isTable && (parsed.rows.length || !shown.length)) {
      let pointer = 0;
      rows = parsed.rows.map((cells) => {
        if (cells.note) return cells;
        const finding = sameFinding(shown[pointer], cells) ? shown[pointer] : null;
        if (finding) pointer += 1;
        return {
          ruleId: cells[2],
          cells: [cells[0], badge(cells[1]), null, cells[3], cells[4], cells[5]],
          detail: finding ? () => findingDetail(finding, cells) : null,
        };
      });
    } else {
      rows = shown.map((finding) => ({
        ruleId: finding.rule_id,
        cells: [String(finding.line), badge(finding.display), null, finding.original, finding.suggestion, basisShort[finding.rule_id] || ''],
        detail: () => findingDetail(finding, null),
      }));
    }
    if (rows.length) {
      out.push(findingsTable('위반·확인 필요·제안 ' + rows.filter((row) => !row.note).length + '건', CHECK_COLUMNS, rows));
      out.push(el('p', { class: 'table-hint' }, '규칙 번호를 누르면 설명과 근거 조문이 펼쳐집니다.'));
    } else if (parsed.isTable || findings.length) {
      out.push(el('p', { class: 'notice-box ok' }, '위반이나 제안으로 올릴 곳을 찾지 못했습니다. 다만 이 도구가 보는 범위 안에서의 결과입니다(아래 검사 범위 참고).'));
    } else if (result.result_table_markdown) {
      out.push(el('p', { class: 'notice-box' }, result.result_table_markdown));
    }
    if (result.findings_omitted) {
      out.push(el('p', { class: 'table-hint' }, '지적이 많아 도구가 앞 ' + numberFormat.format(findings.length) + '건의 자세한 내용만 돌려주었습니다(나머지 ' +
        numberFormat.format(result.findings_omitted) + '건은 건수만). 문서를 나누어 검사하면 모두 볼 수 있습니다.'));
    }

    if (refs.length) {
      const refRows = refs.map((finding) => ({
        ruleId: finding.rule_id,
        cells: [String(finding.line), badge('참고'), null, finding.original, finding.suggestion, basisShort[finding.rule_id] || ''],
        detail: () => findingDetail(finding, null),
      }));
      out.push(el('details', { class: 'refs' },
        el('summary', null, '참고 ' + refs.length + '건 보기', el('span', { class: 'muted' }, ' — 꼭 고칠 필요는 없는 것. 도구의 결과 표에서는 건수만 알립니다.')),
        findingsTable('참고 ' + refs.length + '건', CHECK_COLUMNS, refRows)));
    }

    const fixable = findings.some((finding) => finding.auto_fix && finding.confidence !== '낮음');
    if (fixable) {
      const button = el('button', { type: 'button', class: 'btn' }, '이 문서를 고친 문서로 받기');
      button.addEventListener('click', () => {
        $('fix-text').value = args.text;
        updateCount('fix');
        setChecked('fix-kind', result.kind || args.kind);
        selectTab('fix', { keepEmpty: true, focus: true });
        runTab('fix');
      });
      out.push(el('p', { class: 'next' }, button, el('span', { class: 'hint' }, ' 확실한 서식 위반만 자동으로 고쳐 원문과 나란히 보여 줍니다.')));
    }

    const scopeText = [result.scope, scores['설명']].filter(Boolean).join(' ');
    if (scopeText) out.push(el('p', { class: 'scope' }, scopeText));
    if (parsed.isTable) {
      out.push(rawBox('도구가 돌려준 결과 표 원본 보기 (에이전트는 이 표를 그대로 보여 줍니다)', result.result_table_markdown));
    }
    box.replaceChildren(...out);
    return '검사 끝. ' + (parsed.summary.split('\n')[0] || '결과를 표로 보여 줍니다.');
  }

  // ── 결과 그리기: ② 고친 문서 받기 ────────────────────────────────────────────
  function segments(pieces, tag) {
    return pieces.map((piece) => (piece[0] ? el(tag, null, piece[1]) : piece[1]));
  }

  function renderFix(box, result, view, args) {
    const applied = asList(result.applied);
    const review = asList(result.needs_human_review);
    const appliedTotal = applied.length + (result.applied_omitted || 0);
    const reviewTotal = review.length + (result.needs_human_review_omitted || 0);
    const fixedText = String(result.fixed_text == null ? '' : result.fixed_text);
    const out = [el('h2', null, '고친 문서')];

    out.push(tiles([
      { label: '자동으로 고친 곳', value: numberFormat.format(appliedTotal), unit: '곳', cls: 'ok' },
      { label: '사람이 확인할 것', value: numberFormat.format(reviewTotal), unit: '건', cls: 'warn' },
    ]));
    if (!appliedTotal) {
      out.push(el('p', { class: 'notice-box' }, '자동으로 고칠 서식 위반이 없어 원문 그대로입니다.'));
    }

    const copy = el('button', { type: 'button', class: 'btn small' }, '고친 문서 복사');
    copy.addEventListener('click', () => {
      const done = (text) => { copy.textContent = text; announce(text); window.setTimeout(() => { copy.textContent = '고친 문서 복사'; }, 2000); };
      if (!navigator.clipboard) { done('직접 선택해 복사해 주세요'); return; }
      navigator.clipboard.writeText(fixedText).then(() => done('복사했습니다'), () => done('직접 선택해 복사해 주세요'));
    });
    out.push(el('div', { class: 'compare' },
      el('section', { class: 'pane' },
        el('div', { class: 'pane-head' }, el('h3', null, '원문')),
        el('div', { class: 'doc', tabindex: '0', role: 'group', 'aria-label': '원문' }, view ? segments(view.original, 'del') : args.text)),
      el('section', { class: 'pane' },
        el('div', { class: 'pane-head' }, el('h3', null, '고친 문서'), copy),
        el('div', { class: 'doc', tabindex: '0', role: 'group', 'aria-label': '고친 문서' }, view ? segments(view.fixed, 'ins') : fixedText))));
    out.push(el('p', { class: 'table-hint' }, view
      ? ['바뀐 곳 표시: ', el('del', null, '바뀌기 전'), ' ', el('ins', null, '바뀐 뒤'),
        view.method === 'coarse' ? ' (고친 곳이 많아 줄마다 처음 달라진 곳부터 마지막 달라진 곳까지 묶어 표시)' : '',
        ' · 오른쪽 글은 도구가 돌려준 fixed_text 그대로입니다.']
      : '바뀐 곳을 표시하지 못해 강조 없이 보여 줍니다. 오른쪽 글은 도구가 돌려준 fixed_text 그대로입니다.'));

    if (applied.length) {
      out.push(el('h3', null, '자동으로 고친 곳'));
      out.push(findingsTable('자동으로 고친 곳 ' + applied.length + '곳', [
        { label: '줄', cls: 'c-line' }, { label: '규칙', cls: 'c-rule' }, { label: '원문', cls: 'c-orig pre' }, { label: '고친 말', cls: 'c-sugg pre' },
      ], applied.map((item) => ({ ruleId: item.rule_id, cells: [String(item.line), null, item.original, item.suggestion] }))));
      if (result.applied_omitted) {
        out.push(el('p', { class: 'table-hint' }, '목록은 도구가 돌려준 앞 ' + applied.length + '곳입니다(나머지 ' + numberFormat.format(result.applied_omitted) + '곳은 고친 문서에 반영되어 있습니다).'));
      }
    }
    if (review.length) {
      out.push(el('h3', null, '사람이 확인할 것'));
      out.push(findingsTable('사람이 확인할 것 ' + review.length + '건', [
        { label: '줄', cls: 'c-line' }, { label: '규칙', cls: 'c-rule' }, { label: '원문', cls: 'c-orig' },
        { label: '제안', cls: 'c-sugg' }, { label: '확신도', cls: 'c-mark' }, { label: '설명', cls: 'c-msg' },
      ], review.map((item) => ({
        ruleId: item.rule_id,
        cells: [String(item.line), null, item.original, item.suggestion, badge(item.confidence), item.message],
      }))));
      if (result.needs_human_review_omitted) {
        out.push(el('p', { class: 'table-hint' }, '목록은 도구가 돌려준 앞 ' + review.length + '건입니다(나머지 ' + numberFormat.format(result.needs_human_review_omitted) + '건 생략). 문서를 나누어 넣으면 모두 볼 수 있습니다.'));
      }
    }
    if (result.note) out.push(el('p', { class: 'scope' }, result.note));
    box.replaceChildren(...out);
    return '고친 문서를 받았습니다. 자동으로 고친 곳 ' + appliedTotal + '곳, 사람이 확인할 것 ' + reviewTotal + '건.';
  }

  // ── 결과 그리기: ③ 받은 안내문 풀기 ──────────────────────────────────────────
  /** 도구가 돌려준 할 일 카드(todo_card_markdown)의 첫 묶음 '- 이름: 내용' 줄들을 읽는다. */
  function parseCard(markdown) {
    const lines = String(markdown || '').split('\n');
    const cards = [];
    for (let i = 1; i < lines.length; i += 1) {
      const match = /^- ([^:]+): (.*)$/.exec(lines[i]);
      if (match) cards.push({ title: match[1], content: match[2] });
      else if (cards.length) break;
    }
    return cards;
  }

  /** 카드 한 장의 항목들. 도구가 '; '로 이어 붙인 것을 구조화된 결과(todo_card)의 개수와 맞을 때만 나눈다. */
  function cardItems(card, index, todo) {
    if (card.content === '못 찾음') return [];
    const parts = card.content.split('; ');
    const deadlines = asList(todo.deadlines);
    const amounts = asList(todo.amounts);
    if (index === 0 && parts.length === deadlines.length) return parts.map((label, i) => ({ label: label, src: deadlines[i].line }));
    if (index === 1) {
      const uniqueLines = new Set(amounts.map((amount) => amount.line)).size;
      return parts.length === uniqueLines || parts.length === amounts.length ? parts.map((label) => ({ label: label })) : [{ label: card.content }];
    }
    const list = asList(index === 2 ? todo.documents_to_prepare : index === 3 ? todo.contacts : null);
    if (list.length && list.join('; ') === card.content) return list.map((label) => ({ label: label }));
    return [{ label: card.content }];
  }

  function cardItemNode(item, index) {
    const dated = index === 0 ? /^(\d{4}-\d{2}-\d{2}) \((.+)\)$/.exec(item.label) : null;
    const main = dated
      ? [el('strong', { class: 'big' }, dated[1]), ' ', el('span', { class: 'when ' + (/^D-\d/.test(dated[2]) ? 'due' : 'past') }, dated[2])]
      : el('span', { class: index < 2 ? 'strongish' : null }, item.label);
    return el('li', null, main, item.src ? el('span', { class: 'src' }, '원문: ' + item.src) : null);
  }

  function renderNotice(box, result) {
    if (result.error) {
      box.replaceChildren(el('div', { class: 'notice-box bad', role: 'alert' }, el('p', null, el('strong', null, '할 일 카드를 만들지 못했습니다.')), el('p', null, result.error)));
      return '할 일 카드를 만들지 못했습니다. ' + result.error;
    }
    const todo = result.todo_card || {};
    const hard = asList(result.hard_words);
    const others = asList(todo.other_dates);
    const cards = parseCard(result.todo_card_markdown);
    const out = [el('h2', null, '할 일 카드 ', el('span', { class: 'h-sub' },
      '기준일 ' + (result.base_date || '') + (result.base_date_source ? ' (' + result.base_date_source + ')' : '')))];

    if (cards.length) {
      out.push(el('div', { class: 'todos' }, cards.map((card, index) => {
        const items = cardItems(card, index, todo);
        const first = items.slice(0, CARD_ITEMS_MAX);
        return el('section', { class: 'todo' }, el('h3', null, card.title),
          items.length ? el('ul', null, first.map((item) => cardItemNode(item, index))) : el('p', { class: 'none' }, '못 찾음'),
          items.length > first.length ? el('p', { class: 'src' }, '외 ' + numberFormat.format(items.length - first.length) + '건 — 아래 ‘원본 보기’에 모두 있습니다.') : null);
      })));
    } else if (result.todo_card_markdown) {
      out.push(el('p', { class: 'notice-box' }, result.todo_card_markdown));
    }

    if (others.length) {
      out.push(el('p', { class: 'scope' }, '기한으로 보지 않은 날짜: ' +
        others.map((item) => item.date + (item.role ? '(' + item.role + ')' : '')).join(', ')));
    }
    if (hard.length) {
      out.push(el('h3', null, '어려운 말 풀이'));
      out.push(simpleTable('어려운 말 풀이 ' + hard.length + '건', [
        { label: '어려운 말', cls: 'c-orig' }, { label: '쉬운 말', cls: 'c-sugg' }, { label: '줄', cls: 'c-line' }, { label: '출처', cls: 'c-msg' },
      ], hard.map((item) => [item.word, item.easy, String(item.where_line), item.source])));
    }
    if (result.limits) out.push(el('p', { class: 'scope' }, result.limits));
    if (cards.length) {
      out.push(rawBox('도구가 돌려준 할 일 카드 원본 보기 (에이전트는 이 카드를 그대로 보여 줍니다)', result.todo_card_markdown));
    }
    box.replaceChildren(...out);
    return '할 일 카드를 만들었습니다. ' + cards.map((card) => card.title + ' ' + card.content).join('. ').slice(0, 300);
  }

  // ── 시작 ─────────────────────────────────────────────────────────────────
  function setUp() {
    setUpTabs();
    for (const name of TAB_NAMES) {
      $('form-' + name).addEventListener('submit', (event) => { event.preventDefault(); runTab(name); });
      $(name + '-text').addEventListener('input', () => { updateCount(name); showFormMessage(name, ''); });
      $(name + '-text').addEventListener('keydown', (event) => {
        if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); runTab(name); }
      });
      $('busy-' + name).querySelector('[data-cancel]').addEventListener('click', () => restartEngine('cancel'));
      updateCount(name);
    }
    document.addEventListener('click', (event) => {
      const example = event.target.closest('[data-example]');
      if (example) loadExample(example.dataset.tab, example.dataset.example);
      const clear = event.target.closest('[data-clear]');
      if (clear) {
        const name = clear.dataset.clear;
        $(name + '-text').value = '';
        updateCount(name);
        showFormMessage(name, '');
        $(name + '-text').focus();
      }
    });
    $('engine-retry').addEventListener('click', startEngine);
    $('notice-date').value = todayInKorea();

    window.addEventListener('hashchange', () => {
      const name = window.location.hash.slice(1);
      if (TAB_NAMES.includes(name) && $('panel-' + name).hidden) selectTab(name);
    });

    startEngine();
    const wanted = window.location.hash.slice(1);
    selectTab(TAB_NAMES.includes(wanted) ? wanted : 'check');
  }

  setUp();
})();
