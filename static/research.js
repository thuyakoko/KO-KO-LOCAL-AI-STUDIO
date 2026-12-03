'use strict';

const $ = selector => document.querySelector(selector);
const STORAGE = 'ko-ko-research-workspace-v1';
const MODEL_NAMES = {'llama3.2:latest': 'Llama 3.2', 'deepseek-r1:7b': 'DeepSeek R1 · 7B'};
const MAX_FILE = 4 * 1024 * 1024;
const STAGES = [
  {title: 'Research setup', purpose: 'Define the question, study design, and meaning of one observation before choosing a method.', next: 'Import & dictionary', fields: [
    ['platform_version', 'Platform version & available modules', 'Record your Python/R version and packages, or SPSS version and licensed modules when relevant.'],
    ['objectives', 'Objectives & hypotheses', 'Include confirmatory or exploratory status and any existing protocol.'],
    ['design', 'Study design & approach', 'Quantitative, qualitative or mixed; observational or experimental; cross-sectional, paired, repeated or clustered.'],
    ['sampling', 'Population, sampling & unit of observation', 'Describe recruitment and what one row represents. Do not assume random sampling or assignment.']
  ]},
  {title: 'Import & dictionary', purpose: 'Inspect a copy of your file and confirm what its columns mean. Data types do not establish analytical roles.', next: 'Data quality review', fields: [
    ['column_mappings', 'Column meanings & analytical roles', 'Use exact column names. Identify outcomes, predictors, groups, covariates, IDs, and time variables.'],
    ['spss_metadata', 'Variable labels, value labels & measurement levels', 'For SPSS: preserve labels and distinguish system-missing from user-defined missing values. Record any metadata lost during conversion.'],
    ['analysis_settings', 'Weights, filters & Split File settings', 'Record active settings and missing-value handling. Changes require researcher agreement.'],
    ['missing_values', 'Units, allowed values & missing codes', 'Record measurement units and documented codes. Zero is not automatically missing.'],
    ['dataset_version', 'Dataset version & source notes', 'Record the version, provenance, header row, and any notes or totals to review.']
  ]},
  {title: 'Data quality review', purpose: 'Review missingness, duplicates, values, and study structure. Inspection does not clean or exclude records.', next: 'Cleaning & scoring', fields: [
    ['quality_review', 'Quality findings to investigate', 'Record affected counts only when verified. Check labels, parsing, duplicate IDs, pairing, sparse groups, and possible identifiers.'],
    ['unresolved_issues', 'Unresolved issues & proposed options', 'Document what still needs researcher confirmation. Do not automatically remove outliers or duplicates.']
  ]},
  {title: 'Cleaning & scoring', purpose: 'Specify the transformations and scoring rules, then review them before changing analytical data.', next: 'Analysis plan', fields: [
    ['cleaning_plan', 'Proposed cleaning plan', 'State each rule, its reason, affected records, and handling of exclusions or missing data.'],
    ['scoring_rules', 'Questionnaire scoring instructions', 'Use the instrument manual: item membership, allowed ranges, reverse coding, and minimum answered items.'],
    ['cleaning_decisions', 'Researcher decisions & audit notes', 'Record approved rules and their scope. Use the cleaning panel to review code and run supported transformations on a copy.']
  ]},
  {title: 'Analysis plan', purpose: 'Agree the target quantity, method, assumptions, missing-data strategy, and uncertainty before inferential testing.', next: 'Reproducible execution', fields: [
    ['analysis_plan', 'Proposed analysis plan', 'Include the question, exact variable mappings, dependence structure, method, diagnostics, effect sizes, confidence intervals, comparisons and sensitivity analyses.'],
    ['amendments', 'Plan amendments', 'Record what changed and why. Distinguish prespecified and exploratory work.']
  ]},
  {title: 'Reproducible execution', purpose: 'Draft readable Python/R code or SPSS syntax. Run reviewed Python/R CSV cleaning in the app. Other analyses and SPSS syntax still need an appropriate external environment.', next: 'Interpretation', fields: [
    ['execution_notes', 'External execution notes', 'Record the script version, seed, package versions, and where you ran it. Generated code here is not executed.'],
    ['warnings', 'Outputs, checks & warnings', 'Provide actual outputs, denominators, exclusions, convergence checks, and warnings. These notes are researcher supplied.']
  ]},
  {title: 'Interpretation', purpose: 'Interpret verified outputs with their uncertainty, practical meaning, diagnostics, and limits.', next: 'Report & export', fields: [
    ['interpretation', 'Interpretation notes', 'Include the method, analyzed sample, effect estimates, units, confidence intervals, and diagnostics from actual outputs.'],
    ['limitations', 'Limitations & sensitivity findings', 'Separate association from causation and statistical significance from practical importance.']
  ]},
  {title: 'Report & export', purpose: 'Draft methods and results from confirmed details, identify open questions, and preserve a reproducibility checkpoint.', next: 'Researcher review', fields: [
    ['researcher_review', 'Remaining decisions & researcher review', 'List what remains unresolved. Do not invent ethics approval, methods, or references.'],
    ['reproducibility', 'Reproducibility & external artifacts', 'Record how to rerun the work and the actual scripts, tables or charts created in your external environment.']
  ]}
];
const RECORD_FIELDS = STAGES.flatMap(stage => stage.fields.map(field => field[0]));
const WELCOME = 'Welcome. Let’s begin with three things.\n\n1. Which analysis platform would you like to use: Python, R, or SPSS?\n2. What is your research question or main objective?\n3. Do you have an Excel, CSV, or SPSS dataset ready?';
let session = freshSession(), attachment = null, inspection = null;
let generating = false, inspecting = false, controller = null, saveTimer = null, paintTimer = null;
let storageAvailable = true, capabilities = null;

function freshSession() {
  return {version: 1, started: false, model: 'llama3.2:latest', record: {language: 'English', code_language: 'Python', mode: 'guided', stage: 1, question: '', dataset_ready: 'not_yet', cleaning_approval: '', analysis_approval: '', revision_note: ''}, messages: [], dataset_meta: null};
}
function notice(text) { $('#notice').textContent = text; $('#notice').hidden = !text; }
function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  if (className) node.className = className;
  return node;
}
function updateSaveStatus(text) { $('#save-status').textContent = text; }
function save() {
  clearTimeout(saveTimer);
  try {
    localStorage.setItem(STORAGE, JSON.stringify(session));
    storageAvailable = true;
    updateSaveStatus('Saved in this browser');
  } catch {
    storageAvailable = false;
    updateSaveStatus('Not saved');
    notice('Browser storage is unavailable or full. This study is only in this page session. Download a checkpoint and conversation before leaving.');
  }
}
function queueSave() { updateSaveStatus('Saving…'); clearTimeout(saveTimer); saveTimer = setTimeout(save, 300); }
function load() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE) || 'null');
    if (!saved || saved.version !== 1 || !saved.started || !saved.record || !Array.isArray(saved.messages)) return;
    const r = saved.record;
    session.started = true;
    session.model = MODEL_NAMES[saved.model] ? saved.model : session.model;
    for (const key of ['language', 'question', 'dataset_ready', 'cleaning_approval', 'analysis_approval', 'revision_note', ...RECORD_FIELDS]) {
      if (typeof r[key] === 'string') session.record[key] = r[key];
    }
    session.record.language = 'English';
    session.record.code_language = ['Python', 'R', 'SPSS'].includes(r.code_language) ? r.code_language : 'Python';
    session.record.mode = r.mode === 'advanced' ? 'advanced' : 'guided';
    session.record.stage = Number.isInteger(r.stage) && r.stage >= 1 && r.stage <= 8 ? r.stage : 1;
    session.messages = saved.messages.filter(m => m && ['user', 'assistant'].includes(m.role) && typeof m.content === 'string').map(m => ({role: m.role, content: m.content, model: MODEL_NAMES[m.model] ? m.model : session.model, error: m.pending ? 'This reply was interrupted when the page closed. It is incomplete.' : typeof m.error === 'string' ? m.error : '', stopped: !!m.stopped, pending: false}));
    if (saved.dataset_meta && typeof saved.dataset_meta.filename === 'string') {
      const meta = saved.dataset_meta;
      session.dataset_meta = {filename: meta.filename, sha256: typeof meta.sha256 === 'string' ? meta.sha256 : '', sheet: typeof meta.sheet === 'string' ? meta.sheet : null, header_row: Number(meta.header_row) || 1, rows: Number.isInteger(meta.rows) ? meta.rows : null, columns: Array.isArray(meta.columns) ? meta.columns.filter(v => typeof v === 'string') : []};
    }
    updateSaveStatus('Restored from this browser');
  } catch {
    storageAvailable = false;
    notice('The saved research session could not be read. You can start a new study; download checkpoints to keep a separate copy.');
    updateSaveStatus('Storage unavailable');
  }
}
function showWorkspace() {
  $('#setup').hidden = session.started;
  $('#workspace').hidden = !session.started;
  $('#model').value = session.model;
  $('#guide-mode').value = session.record.mode;
  $('#record-language').value = session.record.language;
  $('#record-code').value = session.record.code_language;
  $('#record-question').value = session.record.question;
  $('#study-title').textContent = session.record.question || 'Your research study';
  renderStages(); renderRecord(); renderMessages(); renderDataset(); showRevision();
  updateControls();
  window.dispatchEvent(new Event('research-context-changed'));
}
function renderStages() {
  $('#stages').replaceChildren();
  STAGES.forEach((stage, index) => {
    const button = element('button'); button.type = 'button';
    button.append(element('span', String(index + 1).padStart(2, '0')), document.createTextNode(stage.title));
    if (index + 1 === session.record.stage) button.setAttribute('aria-current', 'step');
    button.disabled = !session.started || generating || inspecting || !!window.researchExecution?.busy;
    button.onclick = () => {
      session.record.stage = index + 1;
      save(); renderStages(); renderRecord(); showRevision();
      $('#stage-title').focus({preventScroll: true});
    };
    $('#stages').append(button);
  });
  const stage = STAGES[session.record.stage - 1];
  $('#stage-number').textContent = String(session.record.stage).padStart(2, '0');
  $('#stage-label').textContent = `STAGE ${session.record.stage} OF 8 · ${session.record.mode === 'advanced' ? 'ADVANCED' : 'GUIDED'}`;
  $('#stage-title').textContent = stage.title;
  $('#stage-title').tabIndex = -1;
  $('#stage-purpose').textContent = stage.purpose;
  $('#composer-hint').textContent = `Next: ${stage.next} · move when ready`;
}
function invalidate(reason, stage = 1) {
  // Approval records refer only to the context the researcher actually reviewed.
  if (stage <= 4) session.record.cleaning_approval = '';
  if (stage <= 5) session.record.analysis_approval = '';
  session.record.revision_note = reason + (stage <= 5 ? ' Review affected later steps and approve the relevant plan again before using it.' : ' Review later interpretation and report notes for consistency.');
  showRevision(); renderApproval();
}
function showRevision() {
  $('#revision-note').textContent = session.record.revision_note || '';
  $('#revision-note').hidden = !session.record.revision_note;
}
function renderRecord() {
  const stage = STAGES[session.record.stage - 1];
  $('#record-fields').replaceChildren();
  for (const [key, title, hint] of stage.fields) {
    const wrap = element('div', null, 'field'), label = element('label', title), input = element('textarea');
    input.id = `record-${key}`; label.htmlFor = input.id;
    input.rows = key === 'analysis_plan' ? 6 : 3;
    input.maxLength = key === 'analysis_plan' || key === 'cleaning_plan' ? 2500 : 1200;
    input.placeholder = hint;
    input.value = session.record[key] || '';
    input.disabled = generating || inspecting || !!window.researchExecution?.busy;
    input.addEventListener('input', () => {
      const changed = session.record[key] !== input.value;
      session.record[key] = input.value;
      if (changed) invalidate(`The ${stage.title.toLowerCase()} record changed.`, session.record.stage);
      queueSave();
    });
    wrap.append(label, input); $('#record-fields').append(wrap);
  }
  renderApproval();
}
function renderApproval() {
  const panel = $('#approval-panel'); panel.replaceChildren();
  const stage = session.record.stage;
  panel.hidden = ![4, 5].includes(stage);
  if (panel.hidden) return;
  const field = stage === 4 ? 'cleaning_approval' : 'analysis_approval';
  const plan = stage === 4 ? 'cleaning_plan' : 'analysis_plan';
  const label = element('label', null, 'approval-box'), box = element('input');
  box.type = 'checkbox'; box.checked = !!session.record[field]; box.disabled = generating || inspecting || !!window.researchExecution?.busy || !(session.record[plan] || '').trim();
  label.append(box, element('span', stage === 4 ? 'I have reviewed and approve the cleaning plan recorded above. Use Approve & run in the cleaning panel to execute its exact reviewed recipe.' : 'I have reviewed and approve the analysis plan recorded above. Inferential statistical tests still need an appropriate external environment.'));
  box.addEventListener('change', () => {
    session.record[field] = box.checked ? `Researcher explicitly approved the recorded ${stage === 4 ? 'cleaning' : 'analysis'} plan at ${new Date().toISOString()}.` : '';
    save();
  });
  panel.append(label);
}
function markdown(target, content) {
  if (typeof marked === 'undefined' || typeof DOMPurify === 'undefined') { target.textContent = content; return; }
  target.innerHTML = DOMPurify.sanitize(marked.parse(content, {gfm: true, breaks: true}), {FORBID_TAGS: ['img', 'style', 'input', 'button', 'form', 'iframe'], FORBID_ATTR: ['style']});
  target.querySelectorAll('a').forEach(link => {
    try {
      const url = new URL(link.getAttribute('href'));
      if (!['https:', 'http:'].includes(url.protocol)) throw new Error('Unsupported link');
      link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
    } catch { link.removeAttribute('href'); link.title = 'This workspace has not created this linked artifact.'; }
  });
  target.querySelectorAll('pre > code').forEach(code => {
    const text = code.textContent, language = (code.className.match(/language-([\w+-]+)/) || [])[1] || 'code';
    if (typeof hljs !== 'undefined' && text.length < 40000 && hljs.getLanguage(language)) hljs.highlightElement(code);
    const wrapper = element('div', null, 'code-block'), header = element('div', null, 'code-header'), copy = element('button', 'Copy code');
    copy.type = 'button'; copy.onclick = () => copyText(text);
    header.append(element('span', `${language} · Not executed`), copy);
    const extension = {python: 'py', py: 'py', r: 'R', spss: 'sps', sps: 'sps'}[language.toLowerCase()];
    if (extension) {
      const saveCode = element('button', 'Download script'); saveCode.type = 'button';
      saveCode.onclick = () => download(`research-not-executed.${extension}`, (extension === 'sps' ? '* Not executed. Review before running.\n' : '# Not executed. Review before running.\n') + text, 'text/plain;charset=utf-8');
      header.append(saveCode);
    }
    const pre = code.parentElement; pre.replaceWith(wrapper); wrapper.append(header, pre);
  });
  target.querySelectorAll('table').forEach(table => { const wrap = element('div', null, 'table-scroll'); table.replaceWith(wrap); wrap.append(table); });
}
function visibleContent(text) { return text.replace(/<think>[\s\S]*?(?:<\/think>|$)/g, '').trim(); }
function renderMessages() {
  $('#messages').replaceChildren();
  session.messages.forEach((message, index) => $('#messages').append(renderMessage(message, index)));
}
function renderMessage(message, index) {
  const article = element('article', null, `message ${message.role}`);
  const content = visibleContent(message.content);
  if (message.role === 'user') article.textContent = message.content;
  else {
    const label = element('div', null, 'message-label'); label.append(element('span', '✦'), document.createTextNode('Research Analysis Guide' + (message.model ? ` · ${MODEL_NAMES[message.model] || 'Local model'}` : ''))); article.append(label);
    const body = element('div', null, 'message-body'); markdown(body, content); article.append(body);
    if (message.pending && !content) article.append(element('p', message.status || 'Preparing a careful response…', 'pending'));
    if (message.error || message.stopped) article.append(element('p', message.error || 'Response stopped. This reply is incomplete.', 'message-error'));
    const actions = element('div', null, 'message-actions');
    if (content) { const copy = element('button', 'Copy reply'); copy.type = 'button'; copy.onclick = () => copyText(content); actions.append(copy); }
    if (!generating && !inspecting && index === session.messages.length - 1 && session.messages.some(m => m.role === 'user')) {
      const retry = element('button', '↻ Regenerate'); retry.type = 'button';
      retry.onclick = () => { session.messages.pop(); save(); generate(); };
      actions.append(retry);
    }
    article.append(actions);
  }
  return article;
}
function paintLast() {
  const index = session.messages.length - 1;
  const last = $('#messages').lastElementChild;
  if (last && index >= 0) last.replaceWith(renderMessage(session.messages[index], index));
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); notice('Copied to clipboard.'); }
  catch { notice('Clipboard access is unavailable. Select the text and copy it manually.'); }
}
function updateControls() {
  const locked = generating || inspecting || !!window.researchExecution?.busy;
  for (const selector of ['#restore-checkpoint', '#model', '#refresh-models', '#guide-mode', '#reset-session', '#record-language', '#record-code', '#record-question', '#dataset-file', '#dataset-sheet', '#header-row', '#reinspect', '#remove-dataset', '#ask-stage']) $(selector).disabled = locked;
  $('#record-fields').querySelectorAll('textarea').forEach(input => input.disabled = locked);
  $('#prompt').disabled = locked;
  $('#send').disabled = inspecting;
  $('#send').textContent = generating ? 'Stop ■' : 'Send ↑';
  $('#send').setAttribute('aria-label', generating ? 'Stop generating' : 'Send research message');
  $('#stages').querySelectorAll('button').forEach(button => button.disabled = locked || !session.started);
  $('#setup-form').querySelectorAll('input,select,textarea,button').forEach(input => input.disabled = locked);
  renderApproval();
}
function boundedMessages() {
  const available = session.messages.filter((message, index) => !(index === 0 && message.role === 'assistant' && message.content === WELCOME) && !message.error && !message.stopped && message.content.trim()).map(message => ({role: message.role, content: message.role === 'assistant' ? visibleContent(message.content) : message.content})).filter(message => message.content.trim());
  let messages = available.slice(-30), omitted = available.length - messages.length, shortened = false;
  messages = messages.map(message => {
    if (message.content.length <= 20000) return message;
    shortened = true;
    return {...message, content: message.content.slice(0, 19900) + '\n[Earlier reply shortened for the request limit; full text remains in the saved conversation.]'};
  });
  while (messages.length > 1 && messages.reduce((total, message) => total + message.content.length, 0) > 60000) { messages.shift(); omitted++; }
  const note = omitted || shortened ? `${omitted ? `${omitted} earlier message(s) are outside this request’s conversation limit. ` : ''}${shortened ? 'A long earlier reply was shortened for this request. ' : ''}Your full conversation remains in this browser; include essential decisions in the analysis record.` : '';
  $('#history-note').textContent = note; $('#history-note').hidden = !note;
  return messages;
}
function recordForRequest() {
  const record = {...session.record, storage_status: storageAvailable ? 'Browser reported successful localStorage save of the record and conversation; raw attachment not persisted.' : 'Browser storage unavailable; session is not saved.'};
  // A historical file label is not sent as inspected evidence after a reload.
  record.dataset_attachment = attachment && inspection && !inspection.needs_sheet ? 'Attached and inspected again by the server on this request.' : 'No dataset currently attached. Do not treat earlier inspection or remembered values as current verified data.';
  if (JSON.stringify(record).length > 15500) throw new Error('The analysis record is too long for one request. Download a checkpoint, then shorten the notes to the essential decisions (about 15,000 characters in total).');
  if (!record.language.trim()) throw new Error('Enter an explanation language in the analysis record.');
  if (!record.question.trim()) throw new Error('Enter your research question in the analysis record.');
  return record;
}
async function responseError(response) {
  try { const body = await response.json(); return typeof body.detail === 'string' ? body.detail : 'The request could not be accepted. Check the file, record length, and message, then try again.'; }
  catch { return `The app returned an error (${response.status}). Check that it is running and try again.`; }
}
async function generate() {
  if (generating || inspecting || !!window.researchExecution?.busy) return;
  let record, messages;
  try {
    record = recordForRequest(); messages = boundedMessages();
    if (!messages.length || messages[messages.length - 1].role !== 'user') return;
    if (attachment && (!inspection || inspection.needs_sheet)) throw new Error('Choose a workbook sheet and inspect it before sending, or remove the attachment to continue without a dataset.');
  } catch (error) { notice(error.message); renderMessages(); return; }
  const message = {role: 'assistant', content: '', model: session.model, pending: true, status: 'Connecting to your research guide…'};
  session.messages.push(message); generating = true; controller = new AbortController(); updateControls(); renderMessages(); save();
  $('#messages').lastElementChild?.scrollIntoView({block: 'nearest', behavior: 'smooth'});
  let done = false;
  try {
    const response = await fetch('/api/research/chat', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({model: session.model, messages, record, dataset: attachment}), signal: controller.signal});
    if (!response.ok) throw new Error(await responseError(response));
    if (!response.body) throw new Error('Streaming is unavailable in this browser. Try a current browser.');
    const reader = response.body.getReader(), decoder = new TextDecoder(); let buffer = '';
    function receive(line) {
      if (!line.trim()) return;
      const data = JSON.parse(line);
      if (data.error) throw new Error(typeof data.error === 'string' ? data.error : 'The model could not complete this reply.');
      if (typeof data.context_note === 'string' && data.context_note) { $('#history-note').textContent = ($('#history-note').hidden ? '' : $('#history-note').textContent + ' ') + data.context_note; $('#history-note').hidden = false; }
      if (typeof data.status === 'string') message.status = data.status;
      if (typeof data.content === 'string') message.content += data.content;
      if (data.thinking && !message.content) message.status = 'The model is working through your question…';
      done ||= data.done === true;
      if (!paintTimer) paintTimer = setTimeout(() => { paintTimer = null; paintLast(); }, 100);
    }
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) { buffer += decoder.decode(); if (buffer.trim()) receive(buffer); break; }
      buffer += decoder.decode(chunk.value, {stream: true}); const lines = buffer.split('\n'); buffer = lines.pop(); lines.forEach(receive);
    }
    if (!done) throw new Error('The connection ended before this reply finished. Regenerate to try again.');
    if (!visibleContent(message.content)) throw new Error('The model returned no visible answer. Try again or choose the other installed model.');
  } catch (error) {
    if (error.name === 'AbortError') message.stopped = true;
    else message.error = error.message || 'The research guide could not be reached. Please try again.';
  } finally {
    clearTimeout(paintTimer); paintTimer = null; message.pending = false; delete message.status;
    controller = null; generating = false; updateControls(); save(); renderMessages(); $('#prompt').focus({preventScroll: true});
  }
}
function sendText(text) {
  if (generating || inspecting || !!window.researchExecution?.busy || !text.trim()) return;
  // Validate before adding a message so invalid records do not strand a draft.
  try { recordForRequest(); if (attachment && (!inspection || inspection.needs_sheet)) throw new Error('Choose a workbook sheet and inspect it before sending, or remove the attachment to continue without a dataset.'); }
  catch (error) { notice(error.message); return; }
  session.messages.push({role: 'user', content: text.trim()}); $('#prompt').value = ''; save(); generate();
}
function metadata(result) {
  return {filename: result.filename, sha256: result.sha256, sheet: result.sheet || null, header_row: result.header_row || 1, rows: result.rows, columns: (result.columns || []).map(column => column.name)};
}
function table(headers, rows) {
  const wrapper = element('div', null, 'table-scroll'), grid = element('table'), head = element('thead'), headRow = element('tr'), body = element('tbody');
  headers.forEach(text => headRow.append(element('th', text))); head.append(headRow);
  rows.forEach(row => { const tr = element('tr'); row.forEach(text => tr.append(element('td', text === null || text === undefined ? '' : typeof text === 'object' ? JSON.stringify(text) : text))); body.append(tr); });
  grid.append(head, body); wrapper.append(grid); return wrapper;
}
function renderDataset() {
  const summary = $('#dataset-summary'); summary.replaceChildren();
  $('#dataset-options').hidden = !attachment;
  $('#sheet-field').hidden = !inspection || !(inspection.sheets || []).length;
  if (!attachment) {
    $('#dataset-status').textContent = session.dataset_meta ? `Previous attachment: ${session.dataset_meta.filename}. It is not attached now. Reattach the original to verify data for this session.` : 'No dataset attached. Maximum file size: 4 MB.';
    if (session.dataset_meta) summary.append(element('p', 'Only the previous file label and fingerprint were restored. No saved preview or old summary is used as current verified evidence.', 'hint'));
    return;
  }
  if (!inspection) { $('#dataset-status').textContent = `Inspecting ${attachment.filename}…`; return; }
  const sheetSelect = $('#dataset-sheet'); sheetSelect.replaceChildren();
  if (inspection.needs_sheet) { const placeholder = element('option', 'Choose a sheet'); placeholder.value = ''; placeholder.disabled = true; placeholder.selected = true; sheetSelect.append(placeholder); }
  for (const name of inspection.sheets || []) { const option = element('option', name); option.value = name; sheetSelect.append(option); }
  if (inspection.sheet) sheetSelect.value = inspection.sheet;
  $('#header-row').value = attachment.header_row;
  if (inspection.needs_sheet) { $('#dataset-status').textContent = 'This workbook has more than one sheet. Choose one, then select Inspect.'; return; }
  $('#dataset-status').textContent = `${inspection.filename}${inspection.sheet ? ` · ${inspection.sheet}` : ''} · inspected in this page session`;
  const facts = element('div', null, 'dataset-facts');
  for (const [value, label] of [[inspection.rows, 'data rows'], [(inspection.columns || []).length, 'columns'], [inspection.quality?.duplicate_rows ?? '—', 'exact duplicates']]) {
    const cell = element('div'); cell.append(element('strong', value), element('span', label)); facts.append(cell);
  }
  summary.append(facts);
  const dictionary = element('details');
  dictionary.append(element('summary', 'Proposed data dictionary'), element('p', 'Confirm labels, roles, measurement levels, units, allowed values and missing definitions in your analysis record. Numeric identifiers must not be assumed continuous.', 'hint'));
  dictionary.append(table(['Variable', 'Storage', 'Role', 'Level'], (inspection.proposed_dictionary || []).map(item => [item.original_name, item.storage_type, item.analytical_role, item.measurement_level])));
  summary.append(dictionary);
  for (const [label, filename, getData] of [
    ['Download dictionary', 'research-dictionary.json', () => ({status: 'Proposed; researcher confirmation required', dataset: metadata(inspection), variables: inspection.proposed_dictionary, researcher_mappings: session.record.column_mappings || '', metadata_notes: session.record.spss_metadata || '', units_and_missing_codes: session.record.missing_values || ''})],
    ['Download inspection', 'research-inspection.json', () => ({...inspection, preview: undefined, status: 'Read-only structural inspection; no cleaning or statistical analysis performed'})]
  ]) {
    const button = element('button', label); button.type = 'button';
    button.onclick = () => download(filename, JSON.stringify(getData(), null, 2), 'application/json'); summary.append(button);
  }
  const columns = element('details'), columnsTitle = element('summary', 'Column types & missing cells'); columns.append(columnsTitle);
  columns.append(table(['Original column', 'Storage type', 'Empty cells', 'Formula cells'], (inspection.columns || []).map(column => [column.name, column.storage_type, column.missing, column.formula_cells || 0])));
  columns.append(element('p', 'Storage types are observed structure, not measurement levels or analytical roles. Confirm meanings and missing-value codes in the analysis record.', 'hint')); summary.append(columns);
  if (inspection.preview?.length) {
    const preview = element('details'); preview.append(element('summary', 'Limited dataset preview'), element('p', 'Potential identifier columns are masked when recognized. Review the original file for identifiers that automated checks may miss. The row preview is not sent to the model.', 'hint'), table((inspection.columns || []).map(column => column.name), inspection.preview)); summary.append(preview);
  }
  if (inspection.notes?.length) { const notes = element('ul'); inspection.notes.forEach(note => notes.append(element('li', note))); summary.append(notes); }
  summary.append(element('p', `File fingerprint: ${inspection.sha256}`, 'file-hash'));
}
async function inspectAttachment() {
  if (!attachment || generating || inspecting || !!window.researchExecution?.busy) return;
  inspecting = true; updateControls(); $('#dataset-status').textContent = `Inspecting ${attachment.filename}…`;
  try {
    const response = await fetch('/api/research/inspect', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(attachment)});
    if (!response.ok) throw new Error(await responseError(response));
    inspection = await response.json();
    if (!inspection || !Array.isArray(inspection.columns) || !Array.isArray(inspection.sheets)) throw new Error('The app returned an invalid inspection response. Please try again.');
    if (inspection.sheet) attachment.sheet = inspection.sheet;
    const previous = session.dataset_meta, next = metadata(inspection);
    const changed = !previous || previous.sha256 !== next.sha256 || previous.sheet !== next.sheet || previous.header_row !== next.header_row;
    session.dataset_meta = next;
    if (changed) invalidate('The dataset attachment, selected sheet, or header row changed.', 2);
    save(); renderDataset();
  } catch (error) {
    inspection = null;
    $('#dataset-summary').replaceChildren();
    $('#dataset-status').textContent = 'Inspection failed. No dataset evidence is available for the guide.';
    $('#dataset-options').hidden = false;
    notice(error.message || 'This file could not be inspected. Try a UTF-8 CSV copy.');
  } finally { inspecting = false; updateControls(); window.dispatchEvent(new Event('research-context-changed')); }
}
async function attachFile(file) {
  if (!file || generating || inspecting || !!window.researchExecution?.busy) return;
  if (!/\.(csv|xlsx)$/i.test(file.name)) { notice('Choose a CSV or .xlsx workbook. Legacy Excel files and macro-enabled workbooks are not supported.'); $('#dataset-file').value = ''; return; }
  if (file.size > MAX_FILE || !file.size) { notice('Choose a nonempty file no larger than 4 MB. Export a smaller sheet as CSV if needed.'); $('#dataset-file').value = ''; return; }
  if (/\.xlsx$/i.test(file.name) && capabilities?.read_xlsx === false) { notice('Excel inspection is unavailable on this app server. Install the project requirements and restart it, or choose a UTF-8 CSV copy.'); $('#dataset-file').value = ''; return; }
  inspecting = true; updateControls();
  try {
    const base64 = await new Promise((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(String(reader.result).split(',')[1]); reader.onerror = () => reject(new Error('The browser could not read this file. Please select it again.')); reader.readAsDataURL(file); });
    attachment = {filename: file.name, content_base64: base64, sheet: null, header_row: 1}; inspection = null;
    $('#header-row').value = '1'; renderDataset();
  } catch (error) { notice(error.message); }
  finally { inspecting = false; updateControls(); $('#dataset-file').value = ''; }
  if (attachment && !inspection) await inspectAttachment();
}
function download(filename, content, type) {
  const blob = new Blob([content], {type}), url = URL.createObjectURL(blob), link = element('a');
  link.href = url; link.download = filename; document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function dateLabel() { return new Date().toISOString().slice(0, 10); }
function downloadRecord() {
  const checkpoint = {format: 'Ko Ko AI research checkpoint', version: 1, exported_at: new Date().toISOString(), record: session.record, model: session.model, messages: session.messages, dataset_reference: session.dataset_meta, dataset_attached_at_export: !!(attachment && inspection && !inspection.needs_sheet), capabilities: {execution: false, plots: false, inspection: !!inspection}, notes: ['Researcher-supplied record; not independently verified.', 'No raw dataset or statistical outputs are included.', 'This checkpoint does not include verified execution artifacts. Download the run bundle separately for executed cleaning code and results.', 'Reattach the original dataset to repeat inspection. The file fingerprint identifies the original bytes.']};
  download(`research-checkpoint-${dateLabel()}.json`, JSON.stringify(checkpoint, null, 2), 'application/json');
}
async function restoreCheckpoint(file) {
  if (!file || generating || inspecting || !!window.researchExecution?.busy) return;
  try {
    if (!file.size || file.size > 4 * 1024 * 1024) throw new Error('Choose a checkpoint smaller than 4 MB.');
    const saved = JSON.parse(await file.text());
    if (saved.format !== 'Ko Ko AI research checkpoint' || saved.version !== 1 || !saved.record || typeof saved.record !== 'object' || Array.isArray(saved.record)) throw new Error('This is not a supported research checkpoint.');
    const restored = freshSession(), r = saved.record;
    if (!['Python', 'R', 'SPSS'].includes(r.code_language) || typeof r.question !== 'string' || !r.question.trim() || !Number.isInteger(r.stage) || r.stage < 1 || r.stage > 8) throw new Error('The checkpoint has invalid study settings.');
    for (const key of ['question', 'dataset_ready', ...RECORD_FIELDS]) {
      if (r[key] !== undefined && (typeof r[key] !== 'string' || r[key].length > 4000)) throw new Error('The checkpoint contains invalid or oversized notes.');
      if (typeof r[key] === 'string') restored.record[key] = r[key];
    }
    restored.record.code_language = r.code_language; restored.record.stage = r.stage;
    restored.record.mode = r.mode === 'advanced' ? 'advanced' : 'guided';
    restored.record.revision_note = 'Checkpoint restored. Reattach the original dataset and review recorded plans before approving them again. Imported notes and outputs are researcher supplied.';
    restored.model = MODEL_NAMES[saved.model] ? saved.model : restored.model;
    if (saved.messages !== undefined) {
      if (!Array.isArray(saved.messages) || saved.messages.some(m => !m || !['user', 'assistant'].includes(m.role) || typeof m.content !== 'string')) throw new Error('The checkpoint conversation is invalid.');
      restored.messages = saved.messages.map(m => ({role: m.role, content: m.content, error: m.pending ? 'Interrupted at export.' : typeof m.error === 'string' ? m.error : '', stopped: !!m.stopped}));
    }
    const meta = saved.dataset_reference;
    if (meta && typeof meta.filename === 'string') restored.dataset_meta = {filename: meta.filename, sha256: typeof meta.sha256 === 'string' ? meta.sha256 : '', sheet: typeof meta.sheet === 'string' ? meta.sheet : null, header_row: Number.isInteger(meta.header_row) ? meta.header_row : 1, columns: [], rows: null};
    if (session.started && !confirm('Restore this checkpoint and replace the current browser study? Download the current checkpoint first if you want to keep it.')) return;
    clearTimeout(saveTimer); restored.started = true; session = restored; attachment = null; inspection = null;
    save(); showWorkspace(); refreshModels(); notice('Checkpoint restored. Reattach your dataset to verify it again.');
  } catch (error) { notice(error.message || 'Could not restore this checkpoint.'); }
  finally { $('#restore-checkpoint').value = ''; }
}
function downloadPlan() {
  const keys = ['question', 'code_language', 'design', 'sampling', 'column_mappings', 'analysis_settings', 'missing_values', 'cleaning_plan', 'scoring_rules', 'cleaning_decisions', 'cleaning_approval', 'analysis_plan', 'analysis_approval', 'amendments', 'unresolved_issues', 'researcher_review', 'reproducibility'];
  download(`research-plans-${dateLabel()}.json`, JSON.stringify({exported_at: new Date().toISOString(), status: 'Researcher-supplied plans and decisions; no execution or transformations performed', dataset: session.dataset_meta, record: Object.fromEntries(keys.map(key => [key, session.record[key] || 'Not recorded']))}, null, 2), 'application/json');
}
function downloadTranscript() {
  const lines = ['# Research Analysis Guide — conversation', '', `Exported: ${new Date().toISOString()}`, '', 'Researcher review required. Chat code is not automatically executed. The separate cleaning run bundle records executed code and results. No inferential statistical tests were verified here.', '', `Explanation language: ${session.record.language}`, `Analysis language: ${session.record.code_language}`, '', ...session.messages.flatMap(message => [`## ${message.role === 'user' ? 'Researcher' : 'Research Analysis Guide'}`, '', message.role === 'assistant' ? visibleContent(message.content) : message.content, '', ...(message.error || message.stopped || message.pending ? [`[Incomplete reply: ${message.error || (message.pending ? 'still generating at export' : 'stopped by researcher')}]`, ''] : [])])];
  download(`research-conversation-${dateLabel()}.md`, lines.join('\n'), 'text/markdown;charset=utf-8');
}
async function refreshModels() {
  if (generating || inspecting || !!window.researchExecution?.busy) return;
  $('#refresh-models').disabled = true; $('#model-status').textContent = 'Checking Ollama…';
  try {
    const response = await fetch('/models');
    if (!response.ok) throw new Error(await responseError(response));
    const data = await response.json();
    if (!Array.isArray(data.models)) throw new Error('Invalid model list');
    data.models.forEach(model => { const option = [...$('#model').options].find(item => item.value === model.id); if (option) option.textContent = MODEL_NAMES[model.id] + (model.installed ? '' : ' · not installed'); });
    const selected = data.models.find(model => model.id === session.model);
    $('#model-status').textContent = selected?.installed ? '● Ollama connected' : 'Selected model not installed';
  } catch { $('#model-status').textContent = 'Ollama unavailable · start the local server'; }
  finally { $('#refresh-models').disabled = generating || inspecting || !!window.researchExecution?.busy; }
}
async function refreshCapabilities() {
  try {
    const response = await fetch('/api/research/capabilities'); if (!response.ok) throw new Error('Capabilities unavailable');
    capabilities = await response.json();
    $('#capability-status').textContent = capabilities.read_xlsx ? 'File inspection is available for CSV and .xlsx. Formulas are not executed; formula values require review.' : 'CSV inspection is available. Excel support is unavailable; install project requirements or export a CSV copy.';
  } catch { $('#capability-status').textContent = 'Could not verify file support. Check that the app server is running.'; }
}

$('#setup-form').addEventListener('submit', event => {
  event.preventDefault(); if (generating || inspecting || !!window.researchExecution?.busy) return;
  const language = 'English';
  const question = $('#setup-question').value.trim(); if (!language || !question) return;
  session.record = {...session.record, language, code_language: $('#setup-code').value, question, dataset_ready: $('#setup-dataset').value};
  session.started = true;
  session.messages = [{role: 'assistant', content: WELCOME}, {role: 'user', content: `Explanation language: ${language}\nAnalysis language: ${session.record.code_language}\nResearch question: ${question}\nDataset: ${$('#setup-dataset').selectedOptions[0].textContent}\nPlease continue with Stage 1 using these choices. Ask only for information still needed.`}];
  save(); showWorkspace(); generate();
});
$('#composer').addEventListener('submit', event => { event.preventDefault(); if (generating) { controller?.abort(); return; } sendText($('#prompt').value); });
$('#prompt').addEventListener('keydown', event => { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); if (!generating) sendText($('#prompt').value); } });
$('#model').addEventListener('change', () => { session.model = $('#model').value; if (session.started) save(); refreshModels(); });
$('#refresh-models').onclick = refreshModels;
$('#guide-mode').addEventListener('change', () => { session.record.mode = $('#guide-mode').value; save(); renderStages(); });
for (const [selector, key] of [['#record-code', 'code_language'], ['#record-question', 'question']]) {
  $(selector).addEventListener('change', () => {
    const value = $(selector).value.trim();
    if (!value) { $(selector).value = session.record[key]; notice('Keep a language and research question in the record so the guide can use your choices consistently.'); return; }
    if (value !== session.record[key]) { session.record[key] = value; invalidate('The study question or language choice changed.'); save(); $('#study-title').textContent = session.record.question; window.dispatchEvent(new Event('research-context-changed')); }
  });
}
$('#ask-stage').onclick = () => { const stage = STAGES[session.record.stage - 1]; $('#prompt').value = `Help me with Stage ${session.record.stage}: ${stage.title}. Use my analysis record and any currently attached dataset. Explain the available evidence, recommended action and reason, any decision I need to make, and the next step. Ask no more than three focused questions. Do not treat this request as approval of any plan.`; $('#prompt').focus(); };
$('#dataset-file').addEventListener('change', event => attachFile(event.target.files?.[0]));
$('#reinspect').onclick = async () => {
  if (!attachment || generating || inspecting || !!window.researchExecution?.busy) return;
  const header = Number($('#header-row').value);
  if (!Number.isInteger(header) || header < 1 || header > 1000) { notice('Choose a whole-number header row from 1 to 1,000.'); return; }
  const selectedSheet = $('#dataset-sheet').value;
  if (!$('#sheet-field').hidden && !selectedSheet) { notice('Choose the workbook sheet to inspect.'); return; }
  attachment.header_row = header; attachment.sheet = $('#sheet-field').hidden ? null : selectedSheet; inspection = null;
  await inspectAttachment();
};
$('#dataset-sheet').addEventListener('change', () => { $('#dataset-status').textContent = inspection?.needs_sheet ? 'Select Inspect to read the chosen sheet.' : 'Sheet choice changed. Select Inspect to use it. The previous inspection remains selected until then.'; });
$('#header-row').addEventListener('input', () => { $('#dataset-status').textContent = 'Header-row choice changed. Select Inspect to use it. The previous inspection remains selected until then.'; });
$('#remove-dataset').onclick = () => {
  if (generating || inspecting || !!window.researchExecution?.busy) return;
  attachment = null; inspection = null; session.dataset_meta = null;
  invalidate('The dataset attachment was removed.', 2); save(); renderDataset(); window.dispatchEvent(new Event('research-context-changed'));
};
$('#restore-checkpoint').addEventListener('change', event => restoreCheckpoint(event.target.files?.[0]));
$('#download-plan').onclick = downloadPlan;
$('#download-record').onclick = downloadRecord;
$('#download-transcript').onclick = downloadTranscript;
$('#reset-session').onclick = () => {
  if (generating || inspecting || !!window.researchExecution?.busy || !confirm('Start a new study? This replaces the research record and conversation saved in this browser. Download them first if you want to keep a copy.')) return;
  clearTimeout(saveTimer); session = freshSession(); attachment = null; inspection = null; save(); notice(''); $('#setup-form').reset(); $('#history-note').hidden = true; showWorkspace(); $('#setup-code').focus();
};
window.addEventListener('pagehide', () => { if (session.started) save(); });

load(); showWorkspace(); refreshModels(); refreshCapabilities();
