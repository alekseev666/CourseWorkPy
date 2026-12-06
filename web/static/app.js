// Состояние редактора хранится отдельно для каждой вкладки браузера
const $ = id => document.getElementById(id);
const reasons = {no_match: 'Подходящих правил больше нет', final_rule: 'Сработало заключительное правило', limit: 'Достигнут лимит подстановок'};
let examples = [], saved = [], opened = null, draft = '', run = null, page = 0, timer = null, busy = false;
let revision = 0, selectionVersion = 0, draftName = 'Свои правила', draftDocument = {};
const pageSize = 25;

// Запросы к серверу всегда проходят через общую обработку ошибок
async function api(path, method = 'GET', body) {
  let response, data;
  try {
    response = await fetch('/api/' + path, {method, headers: {'Content-Type': 'application/json'}, body: body === undefined ? undefined : JSON.stringify(body)});
    data = await response.json();
  } catch { throw new Error('Не удалось получить ответ от сервера'); }
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Не удалось выполнить запрос');
  return data;
}
function message(text = '') {
  $('message').textContent = text;
  $('message').hidden = !text;
}
function action(id, handler) {
  $(id).addEventListener('click', async () => {
    message();
    try { await handler(); } catch (error) { message(error.message || 'Не удалось выполнить действие'); }
  });
}
function node(tag, text = '', className = '') {
  const element = document.createElement(tag);
  element.textContent = text;
  element.className = className;
  return element;
}
function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], {type}));
  const link = node('a'); link.href = url; link.download = name; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function invalidate() {
  revision++;
  run = null; page = 0;
  $('result').value = ''; $('status').textContent = ''; $('steps').replaceChildren(); $('chart').replaceChildren();
  $('page').textContent = ''; $('stepsTab').textContent = 'Шаги';
  for (const id of ['saveText', 'playback', 'prevPage', 'nextPage']) $(id).disabled = true;
}

// Готовые схемы доступны только для чтения, пользовательская схема остаётся редактируемой
async function refreshSchemes(selected = 'example:0') {
  const data = await api('schemes'); examples = data.examples; saved = data.saved;
  const select = $('schemes'); select.replaceChildren();
  const choices = [...examples.map((x, i) => ['example:' + i, x.name]), ['custom', 'Свои правила'], ...saved.map(x => ['saved:' + x, x])];
  for (const [value, label] of choices) { const option = node('option', label); option.value = value; select.append(option); }
  select.value = choices.some(x => x[0] === selected) ? selected : 'custom';
}
async function selectScheme() {
  const choice = $('schemes').value, version = ++selectionVersion;
  opened = null; invalidate();
  $('rules').readOnly = choice.startsWith('example:');
  $('deleteScheme').disabled = true;
  if (choice.startsWith('example:')) $('rules').value = examples[Number(choice.slice(8))].rules.join('\n');
  else if (choice.startsWith('saved:')) {
    const name = choice.slice(6);
    $('rules').value = ''; $('rules').readOnly = true;
    const document = await api('schemes/' + encodeURIComponent(name));
    if (version !== selectionVersion) return;
    $('rules').readOnly = false;
    opened = {name, document}; $('rules').value = document.rules.join('\n'); $('deleteScheme').disabled = false;
  } else $('rules').value = draft;
  invalidate();
}
function custom(rules, name = 'Свои правила', document = {}) {
  selectionVersion++; opened = null; draft = rules; draftName = name; draftDocument = document; $('schemes').value = 'custom'; $('rules').value = rules; $('rules').readOnly = false; $('deleteScheme').disabled = true; invalidate();
}
function schemeDocument() { return {...(opened?.document || ($('schemes').value === 'custom' ? draftDocument : {})), rules: $('rules').value.split('\n')}; }
function schemeName() { return opened?.name || ($('schemes').value === 'custom' ? draftName : $('schemes').selectedOptions[0]?.textContent || 'Свои правила'); }
$('schemes').addEventListener('change', async () => {
  try { message(); await selectScheme(); } catch (error) { custom(draft); message(error.message); }
});
$('source').addEventListener('input', invalidate);
$('rules').addEventListener('input', () => { if ($('schemes').value === 'custom') draft = $('rules').value; invalidate(); });
action('newScheme', () => custom(''));
action('openText', () => $('textFile').click());
action('importScheme', () => $('schemeFile').click());
// TextDecoder с fatal не заменяет испорченные байты незаметно для пользователя
async function readFile(event, handler) {
  const file = event.target.files[0]; event.target.value = '';
  if (!file) return;
  try {
    if (file.size > 2_000_000) throw new Error('Файл слишком большой');
    const text = new TextDecoder('utf-8', {fatal: true}).decode(await file.arrayBuffer());
    await handler(text);
  } catch (error) { message(error instanceof TypeError ? 'Не удалось прочитать файл в кодировке UTF-8' : error.message); }
}
$('textFile').addEventListener('change', e => readFile(e, text => { $('source').value = text; invalidate(); }));
$('schemeFile').addEventListener('change', e => readFile(e, async text => {
  let document;
  try { document = JSON.parse(text); } catch { throw new Error('Некорректный JSON'); }
  await api('validate', 'POST', {document}); custom(document.rules.join('\n'), 'Свои правила', document);
}));
action('exportScheme', async () => {
  const document = await api('validate', 'POST', {document: schemeDocument()});
  download(schemeName() + '.json', JSON.stringify(document, null, 2), 'application/json');
});
action('saveScheme', async () => {
  const name = prompt('Имя схемы', schemeName()); if (name === null) return;
  const document = await api('schemes/' + encodeURIComponent(name), 'PUT', {document: schemeDocument(), previous: opened?.name === name ? opened.document : null});
  await refreshSchemes('saved:' + name); opened = {name, document}; $('rules').readOnly = false; $('deleteScheme').disabled = false;
});
action('deleteScheme', async () => {
  if (!opened || !confirm('Удалить схему «' + opened.name + '»?')) return;
  await api('schemes/' + encodeURIComponent(opened.name), 'DELETE', {document: opened.document});
  await refreshSchemes('custom'); custom($('rules').value);
});

// Сервер передаёт позиции в символах Python, поэтому учитываем Unicode-кодовые точки
function offset(text, position) {
  if (!/[\uD800-\uDBFF]/.test(text)) return position;
  let index = 0;
  for (let i = 0; i < position; i++) index += text.codePointAt(index) > 0xffff ? 2 : 1;
  return index;
}
function replacement(rule) { return rule[1].endsWith('*') ? rule[1].slice(0, -1) : rule[1]; }
function change(text, row, reverse = false) {
  const rule = run.scheme[run.numbers[row] - 1], index = offset(text, run.positions[row]);
  const old = reverse ? replacement(rule) : rule[0], next = reverse ? rule[0] : replacement(rule);
  return text.slice(0, index) + next + text.slice(index + old.length);
}
let cursor = 0, current = '';
function step(row) {
  // При переходе к краям быстрее начать с исходного или итогового текста
  if (row < Math.abs(cursor - row)) { cursor = 0; current = run.source; }
  if (run.numbers.length - row < Math.abs(cursor - row)) { cursor = run.numbers.length; current = run.result; }
  while (cursor < row) { current = change(current, cursor); cursor++; }
  while (cursor > row) { cursor--; current = change(current, cursor, true); }
  return [current, change(current, row)];
}
function preview(text, row) {
  const index = offset(text, run.positions[row]);
  return (index > 24 ? '…' : '') + text.slice(Math.max(0, index - 24), index + 56) + (text.length > index + 56 ? '…' : '');
}
function renderPage() {
  const body = $('steps'); body.replaceChildren();
  const total = run.numbers.length, start = page * pageSize;
  for (let row = start; row < Math.min(total, start + pageSize); row++) {
    const [before, after] = step(row), tr = node('tr');
    for (const value of [row + 1, run.numbers[row], preview(before, row), preview(after, row)]) tr.append(node('td', String(value)));
    tr.tabIndex = 0; tr.addEventListener('click', () => openStep(row)); tr.addEventListener('keydown', e => { if (e.key === 'Enter') openStep(row); }); body.append(tr);
  }
  $('page').textContent = total ? `${start + 1}–${Math.min(start + pageSize, total)} из ${total}` : 'Нет подстановок';
  $('prevPage').disabled = page === 0; $('nextPage').disabled = start + pageSize >= total;
}
function showRun(data) {
  run = data; cursor = 0; current = run.source; page = 0;
  $('result').value = run.result; $('status').textContent = `${reasons[run.reason]} · подстановок: ${run.numbers.length}`;
  $('stepsTab').textContent = `Шаги (${run.numbers.length})`;
  $('saveText').disabled = run.reason === 'limit'; $('playback').disabled = !run.numbers.length;
  const chart = $('chart'); chart.replaceChildren(); const max = Math.max(1, ...run.counts);
  run.counts.forEach((count, i) => {
    const row = node('div', '', 'bar-row'), track = node('div', '', 'track'), bar = node('div', '', 'bar');
    bar.style.width = `${100 * count / max}%`; track.append(bar); row.title = run.scheme[i].join(' = ');
    row.append(node('span', `Правило ${i + 1}`), track, node('span', String(count))); chart.append(row);
  });
  renderPage(); if (data.warning) message(data.warning);
}
action('run', async () => {
  if (busy) return;
  busy = true; $('run').disabled = true; const version = revision;
  try {
    const data = await api('run', 'POST', {source: $('source').value, rules: $('rules').value, name: schemeName()});
    if (version === revision) showRun(data);
  } finally { busy = false; $('run').disabled = false; }
});
document.addEventListener('keydown', e => { if (e.ctrlKey && e.key === 'Enter' && !$('dialog').open) { e.preventDefault(); $('run').click(); } });
action('saveText', () => { if (run && run.reason !== 'limit') download('результат.txt', run.result, 'text/plain;charset=utf-8'); });
action('prevPage', () => { if (run && page > 0) { page--; renderPage(); } });
action('nextPage', () => { if (run && (page + 1) * pageSize < run.numbers.length) { page++; renderPage(); } });
function tab(chart) { $('chart').hidden = !chart; $('stepsPanel').hidden = chart; $('stepsTab').classList.toggle('active', !chart); $('chartTab').classList.toggle('active', chart); }
action('stepsTab', () => tab(false)); action('chartTab', () => tab(true));

// Диалог показывает полный текст, а не обрезанное содержимое таблицы
function dialog(title, ...children) {
  stop(); $('dialogTitle').textContent = title; $('dialogBody').replaceChildren(...children); if (!$('dialog').open) $('dialog').showModal();
}
function stop() { if (timer !== null) clearInterval(timer); timer = null; }
action('closeDialog', () => $('dialog').close()); $('dialog').addEventListener('close', stop);
function highlight(text, row, after) {
  const rule = run.scheme[run.numbers[row] - 1], old = Array.from(rule[0]), next = Array.from(replacement(rule));
  let start = 0, endOld = old.length, endNext = next.length;
  while (start < Math.min(endOld, endNext) && old[start] === next[start]) start++;
  while (start < Math.min(endOld, endNext) && old[endOld - 1] === next[endNext - 1]) { endOld--; endNext--; }
  const begin = offset(text, run.positions[row] + start), end = offset(text, run.positions[row] + (after ? endNext : endOld));
  const box = node('pre', '', after ? 'after' : 'before');
  box.append(document.createTextNode(text.slice(0, begin)));
  if (endOld !== start || endNext !== start) box.append(node('mark', text.slice(begin, end) || '|'));
  box.append(document.createTextNode(text.slice(end))); return box;
}
function openStep(row) {
  if (!run?.numbers.length) return;
  const content = node('div'), controls = node('div', '', 'line dialog-controls');
  const back = node('button', 'Назад'), play = node('button', 'Воспроизвести'), forward = node('button', 'Вперёд'), speed = node('select');
  for (const [label, value] of [['0,5×',1600],['1×',800],['2×',400]]) { const option = node('option', label); option.value = value; speed.append(option); } speed.value = '800';
  controls.append(back, play, forward, speed); dialog('Шаги', content, controls);
  function display() {
    const [before, after] = step(row); $('dialogTitle').textContent = `Шаг ${row + 1} из ${run.numbers.length}, правило ${run.numbers[row]}`;
    content.replaceChildren(node('h3', 'До подстановки'), highlight(before, row, false), node('h3', 'После подстановки'), highlight(after, row, true));
    back.disabled = row === 0; forward.disabled = row === run.numbers.length - 1; play.disabled = run.numbers.length < 2;
    if (forward.disabled) { stop(); play.textContent = 'Воспроизвести'; }
  }
  function start() { timer = setInterval(() => { row++; display(); }, Number(speed.value)); play.textContent = 'Пауза'; }
  back.onclick = () => { if (row > 0) { row--; display(); } }; forward.onclick = () => { if (row + 1 < run.numbers.length) { row++; display(); } };
  play.onclick = () => { if (timer !== null) { stop(); play.textContent = 'Воспроизвести'; } else { if (forward.disabled) { row = 0; display(); } start(); } };
  speed.onchange = () => { if (timer !== null) { stop(); start(); } }; display();
}
action('playback', () => openStep(0));
action('help', async () => dialog('Справка', node('pre', (await api('help')).text)));
action('history', async () => {
  const records = await api('history');
  if (!records.length) { dialog('История запусков', node('p', 'История пока пуста')); return; }
  const table = node('table'), head = node('tr');
  for (const label of ['№', 'Время', 'Схема', 'Шагов', 'Остановка']) head.append(node('th', label)); table.append(head);
  for (const record of records) {
    const row = node('tr');
    for (const value of [record.id, new Date(record.date).toLocaleString('ru-RU'), record.name, record.steps, reasons[record.reason]]) row.append(node('td', String(value)));
    row.tabIndex = 0;
    const load = async () => { try { const data = await api('history/' + record.id); $('dialog').close(); custom(data.rules, data.name); $('source').value = data.source; showRun(data); } catch (error) { $('dialogBody').prepend(node('p', error.message)); } };
    row.onclick = load; row.onkeydown = e => { if (e.key === 'Enter') load(); }; table.append(row);
  }
  dialog('История запусков', table);
});
action('log', async () => {
  const select = node('select'), pre = node('pre');
  for (const level of ['all','INFO','WARNING','ERROR']) { const option = node('option', level === 'all' ? 'Все уровни' : level); option.value = level; select.append(option); }
  async function refresh() { try { pre.textContent = (await api('log?level=' + select.value)).text; } catch (error) { pre.textContent = error.message; } }
  select.onchange = refresh; await refresh(); dialog('Журнал событий', select, pre);
});
// При старте загружаем справочник схем с сервера
(async () => { try { await refreshSchemes(); await selectScheme(); } catch (error) { message(error.message); } })();
