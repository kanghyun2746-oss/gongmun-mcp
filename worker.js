/* 공문 통역사 체험 화면 — 엔진 실행용 작업자(Web Worker).
 *
 * Pyodide(브라우저용 파이썬)를 고정 버전 CDN에서 불러오고, build.py가 만든 엔진 묶음(engine/gongmun.zip)을
 * 풀어 glue.py로 도구를 부른다. 붙여 넣은 문서는 이 작업자 안에서만 처리되고 어디로도 보내지 않는다.
 * 화면을 멈추지 않으려고 따로 돌리며, 너무 오래 걸리면 화면 쪽에서 이 작업자를 끝내고 새로 만든다.
 */
'use strict';

const PYODIDE_VERSION = '0.29.5';
const PYODIDE_BASE = 'https://cdn.jsdelivr.net/pyodide/v' + PYODIDE_VERSION + '/full/';
const ENGINE_DIR = '/engine';

let glue = null;

function send(message) {
  self.postMessage(message);
}

function progress(step, label, ratio) {
  send({ type: 'progress', step: step, label: label, ratio: ratio == null ? null : ratio });
}

async function download(url, expectedSize, onRatio) {
  const response = await fetch(url);
  if (!response.ok) throw new Error('HTTP ' + response.status + ' — ' + url);
  if (!response.body || !expectedSize) return new Uint8Array(await response.arrayBuffer());
  const reader = response.body.getReader();
  const chunks = [];
  let received = 0;
  for (;;) {
    const part = await reader.read();
    if (part.done) break;
    chunks.push(part.value);
    received += part.value.length;
    onRatio(Math.min(1, received / expectedSize));
  }
  const bytes = new Uint8Array(received);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.length;
  }
  return bytes;
}

async function sha256Hex(bytes) {
  if (!self.crypto || !self.crypto.subtle) return null; // 보안 연결(https·localhost)이 아니면 건너뜀
  const digest = await self.crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
}

async function init() {
  let stage = 'runtime';
  try {
    progress(1, '파이썬 실행 환경(Pyodide)을 내려받는 중', null);
    importScripts(PYODIDE_BASE + 'pyodide.js');
    const pyodide = await self.loadPyodide({ indexURL: PYODIDE_BASE });

    stage = 'engine';
    progress(2, '규칙 엔진과 다듬은 말 사전을 내려받는 중', 0);
    const infoResponse = await fetch('engine/build_info.json', { cache: 'no-cache' });
    if (!infoResponse.ok) throw new Error('HTTP ' + infoResponse.status + ' — engine/build_info.json');
    const buildInfo = await infoResponse.json();
    const archive = buildInfo.archive;
    const bytes = await download(
      'engine/' + archive.name + '?v=' + archive.sha256.slice(0, 12),
      archive.size,
      (ratio) => progress(2, '규칙 엔진과 다듬은 말 사전을 내려받는 중', ratio)
    );
    const digest = await sha256Hex(bytes);
    if (digest && digest !== archive.sha256) {
      throw new Error('엔진 묶음의 SHA-256이 build_info.json과 다릅니다.');
    }
    const glueResponse = await fetch('glue.py', { cache: 'no-cache' });
    if (!glueResponse.ok) throw new Error('HTTP ' + glueResponse.status + ' — glue.py');
    const glueSource = await glueResponse.text();

    stage = 'start';
    progress(3, '사전을 읽어 엔진을 준비하는 중', null);
    pyodide.FS.mkdirTree(ENGINE_DIR);
    pyodide.unpackArchive(bytes, 'zip', { extractDir: ENGINE_DIR });
    pyodide.FS.writeFile(ENGINE_DIR + '/glue.py', glueSource);
    pyodide.runPython('import sys\nsys.path.insert(0, "' + ENGINE_DIR + '")');
    glue = pyodide.pyimport('glue');
    const info = JSON.parse(glue.warm_up());

    send({
      type: 'ready',
      info: info,
      build: { engine_version: buildInfo.engine_version, source: buildInfo.source, archive: archive, verified: Boolean(digest) },
      pyodide: PYODIDE_VERSION,
    });
  } catch (error) {
    send({ type: 'fatal', stage: stage, message: String((error && error.message) || error) });
  }
}

/** 파이썬 오류에서 화면에 보여 줄 한 줄(예: "ValueError: ...")만 고른다. */
function describe(error) {
  const text = String((error && error.message) || error).trim();
  const lines = text.split('\n').filter((line) => line.trim());
  return {
    type: (error && error.type) || (error && error.name) || 'Error',
    detail: (lines[lines.length - 1] || '알 수 없는 오류').slice(0, 300),
  };
}

self.onmessage = (event) => {
  const message = event.data;
  if (!message || message.type !== 'run') return;
  const started = performance.now();
  if (!glue) {
    send({ type: 'result', id: message.id, ok: false, error: { type: 'NotReady', detail: '엔진이 아직 준비되지 않았습니다.' }, ms: 0 });
    return;
  }
  try {
    const payload = glue.call(message.tool, JSON.stringify(message.args));
    send({ type: 'result', id: message.id, ok: true, payload: payload, ms: performance.now() - started });
  } catch (error) {
    send({ type: 'result', id: message.id, ok: false, error: describe(error), ms: performance.now() - started });
  }
};

init();
