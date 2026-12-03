'use strict';

// Shares the research page's attachment and record; raw results stay in memory.
window.researchExecution = {busy: false, runId: null};
let cleaningDraft = null, cleaningResult = null, runtimeState = null, executionContext = '';

function executionStatus(text) { $('#execution-status').textContent = text; }
function setExecutionBusy(value) {
  window.researchExecution.busy = value;
  updateControls(); executionControls();
}
function executionControls() {
  const busy = generating || inspecting || window.researchExecution.busy;
  $('#execution-work').querySelectorAll('button, input, textarea').forEach(node => { node.disabled = busy; });
  $('#execution-refresh').disabled = busy;
  $('#execution-run').disabled = busy || !cleaningDraft || !runtimeState?.[cleaningDraft.platform]?.available;
}
function invalidateCleaningDraft() {
  cleaningDraft = null; cleaningResult = null; window.researchExecution.runId = null;
  $('#execution-draft').hidden = true; $('#execution-result').replaceChildren();
  executionStatus('Rules changed. Generate and review the updated code before running.'); executionControls();
}
async function checkExecutionRuntimes() {
  try {
    const response = await fetch('/api/research/runtime');
    if (!response.ok) throw new Error(await responseError(response));
    runtimeState = await response.json();
    $('#execution-runtime').textContent = `Python: ${runtimeState.Python.available ? 'ready' : 'unavailable'} · R: ${runtimeState.R.available ? 'installed' : 'install Rscript and restart the app'}. Built-in cleaning runs locally; no IDE or extra packages needed.`;
  } catch (error) { runtimeState = null; $('#execution-runtime').textContent = error.message || 'Could not check runtimes.'; }
  executionControls();
}
function currentExecutionContext() {
  return JSON.stringify([session.started, session.record.question, session.record.code_language,
    attachment?.filename, inspection?.sha256, inspection?.sheet, inspection?.header_row, inspection?.needs_sheet]);
}
async function syncExecutionContext() {
  const key = currentExecutionContext();
  if (key === executionContext) { executionControls(); return; }
  executionContext = key; invalidateCleaningDraft();
  const platform = session.record.code_language;
  const usable = session.started && attachment && inspection && !inspection.needs_sheet && /\.csv$/i.test(attachment.filename) && ['Python', 'R'].includes(platform);
  $('#execution-work').hidden = !usable;
  if (!usable) {
    $('#execution-context').textContent = platform === 'SPSS' ? 'In-app cleaning supports Python and R. SPSS remains guidance-only; choose a different platform explicitly to run here.' : attachment && !/\.csv$/i.test(attachment.filename) ? 'Export the selected Excel sheet to CSV for in-app cleaning.' : 'Attach and inspect a CSV to generate a starter program. Your original file stays unchanged.';
    return;
  }
  $('#execution-context').textContent = `${attachment.filename} · ${platform} · ${inspection.rows} original rows. Every run starts from this original file.`;
  $('#cleaning-column-list').replaceChildren();
  for (const col of inspection.columns) {
    const label = element('label'), input = element('input'); input.type = 'checkbox'; input.value = col.name;
    input.addEventListener('change', invalidateCleaningDraft); label.append(input, document.createTextNode(col.name)); $('#cleaning-column-list').append(label);
  }
  for (const id of ['#clean-trim', '#clean-drop-missing', '#clean-duplicates']) $(id).checked = false;
  $('#clean-missing').value = ''; $('#cleaning-request').value = '';
  if (!generating && !inspecting && !window.researchExecution.busy) await buildCleaningDraft([]);
}
async function cleaningPost(url, fields) {
  const response = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({dataset: attachment, platform: session.record.code_language, ...fields})});
  if (!response.ok) throw new Error(await responseError(response));
  return response.json();
}
function describeCleaningRule(rule) {
  const cols = rule.columns?.length ? ` Columns: ${rule.columns.join(', ')}.` : '';
  const detail = rule.operation === 'missing_codes' ? ` Codes: ${JSON.stringify(rule.values)}.` : rule.operation === 'fill_missing' ? ` Constant: ${JSON.stringify(rule.value)}.` : rule.operation === 'recode' ? ` Mapping: ${JSON.stringify(rule.mapping)}.` : '';
  return `${rule.operation.replaceAll('_', ' ')}.${cols}${detail} Reason: ${rule.reason}`;
}
function showCleaningDraft(draft) {
  cleaningDraft = draft; cleaningResult = null; window.researchExecution.runId = null;
  $('#execution-result').replaceChildren(); $('#execution-draft').hidden = false;
  $('#execution-rules').replaceChildren();
  for (const rule of draft.rules) $('#execution-rules').append(element('li', describeCleaningRule(rule)));
  if (!draft.rules.length) $('#execution-rules').append(element('li', 'Inspect and export an unchanged copy. No cleaning decisions have been selected.'));
  $('#execution-explanation').textContent = draft.explanation || draft.notes.join(' ');
  $('#execution-code').textContent = draft.code;
  $('#execution-code-label').textContent = `${draft.platform} generated code · Not executed`;
  executionStatus('Code ready. Review the rules and code, then select Approve & run.');
  executionControls();
}
async function buildCleaningDraft(rules) {
  if (generating || inspecting || window.researchExecution.busy) return;
  setExecutionBusy(true); executionStatus('Generating reproducible cleaning code…');
  try { showCleaningDraft(await cleaningPost('/api/research/draft', {rules})); }
  catch (error) { cleaningDraft = null; $('#execution-draft').hidden = true; executionStatus(error.message); }
  finally { setExecutionBusy(false); }
}
function selectedCleaningRules() {
  const columns = [...$('#cleaning-column-list').querySelectorAll('input:checked')].map(n => n.value);
  const rules = [];
  if ($('#clean-trim').checked) rules.push({operation: 'trim', columns, reason: 'Researcher selected removal of surrounding whitespace.'});
  const values = $('#clean-missing').value.split(',').map(v => v.trim()).filter(Boolean);
  if (values.length) rules.push({operation: 'missing_codes', columns, values, reason: 'Researcher specified these exact missing-value codes.'});
  if ($('#clean-drop-missing').checked) rules.push({operation: 'drop_missing', columns, reason: 'Researcher selected exclusion of rows blank in any selected column.'});
  if ($('#clean-duplicates').checked) rules.push({operation: 'drop_duplicates', reason: 'Researcher selected removal of exact duplicate rows across all columns.'});
  return rules;
}
async function suggestCleaning() {
  if (generating || inspecting || window.researchExecution.busy) return;
  const instruction = $('#cleaning-request').value.trim();
  if (!instruction) { executionStatus('Describe the exact cleaning changes you want, or choose rules below.'); return; }
  invalidateCleaningDraft(); setExecutionBusy(true); executionStatus('Preparing proposed rules with your selected model…');
  try { showCleaningDraft(await cleaningPost('/api/research/suggest-cleaning', {instruction, model: session.model})); }
  catch (error) { executionStatus(error.message); }
  finally { setExecutionBusy(false); }
}
function downloadExecutionBytes(filename, encoded, mime) {
  const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0)); download(filename, bytes, mime);
}
function renderCleaningResult(result) {
  const area = $('#execution-result'); area.replaceChildren();
  if (result.status !== 'completed') {
    area.append(element('p', `${result.platform} run failed. No cleaned output was accepted.`, 'execution-error'), element('pre', result.output, 'execution-console'));
    return;
  }
  area.append(element('h4', 'Execution results'), element('p', `${result.platform} completed · ${result.rows_before} → ${result.rows_after} rows · ${result.duration_seconds}s. Original upload unchanged.`, 'execution-result-summary'));
  const actions = element('div', null, 'execution-actions');
  for (const [label, filename, data, mime] of [
    ['Download cleaned CSV', 'cleaned.csv', result.cleaned_csv_base64, 'text/csv;charset=utf-8'],
    ['Download code + data + audit', 'research-run.zip', result.bundle_base64, 'application/zip']
  ]) { const button = element('button', label); button.type = 'button'; button.onclick = () => downloadExecutionBytes(filename, data, mime); actions.append(button); }
  area.append(actions, element('p', 'Downloads include full data, including identifiers. Results are held for this page session; download before refreshing. This is a cleaning run, not an inferential analysis.', 'hint'));
  if (result.audit.length) area.append(table(['Step', 'Action', 'Changed cells', 'Removed rows', 'Before', 'After'], result.audit.map(r => [r.step, r.operation, r.affected_cells, r.removed_rows, r.before_rows, r.after_rows])));
  const quality = element('details'); quality.open = true; quality.append(element('summary', 'Missing values before and after'));
  quality.append(table(['Column', 'Before: blanks', 'After: blanks', 'After: distinct nonempty'], result.summary_before.map((row, i) => [row.column, row.empty_cells, result.summary_after[i]?.empty_cells, result.summary_after[i]?.distinct_nonempty]))); area.append(quality);
  for (const [title, rows] of [['Before cleaning · first 10 rows', result.preview_before], ['After cleaning · first 10 rows', result.preview_after]]) {
    const preview = element('details'); preview.open = true; preview.append(element('summary', title), table(result.columns, rows)); area.append(preview);
  }
  area.append(element('p', 'Likely identifiers are masked in previews. This is not a guarantee of anonymization.', 'hint'));
  const console = element('details'); console.append(element('summary', 'Execution output & environment'), element('pre', result.output + '\n' + result.environment, 'execution-console')); area.append(console);
}
async function runCleaning() {
  if (!cleaningDraft || generating || inspecting || window.researchExecution.busy) return;
  setExecutionBusy(true); executionStatus(`Running ${cleaningDraft.platform} on a copy of the original upload…`);
  $('#execution-result').replaceChildren(); window.researchExecution.runId = null;
  try {
    const result = await cleaningPost('/api/research/run', {rules: cleaningDraft.rules, draft_sha256: cleaningDraft.draft_sha256, approved: true});
    cleaningResult = result; renderCleaningResult(result);
    if (result.status === 'completed') {
      window.researchExecution.runId = result.run_id || null;
      $('#execution-code-label').textContent = `${result.platform} code · Executed successfully`;
      session.record.execution_notes = `${result.platform} built-in cleaning completed at ${new Date().toISOString()}. ${result.rows_before} to ${result.rows_after} rows. Dataset SHA-256: ${result.dataset_sha256}. Recipe: ${result.draft_sha256}. Download the run bundle for exact code, environment, exclusions and audit.`;
      save(); renderRecord();
      executionStatus('Run complete. Review the results and download the cleaned CSV or reproducibility bundle.');
    } else { $('#execution-code-label').textContent = `${result.platform} code · Execution failed`; executionStatus('Execution failed. See the runtime output below.'); }
  } catch (error) { executionStatus(error.message); $('#execution-code-label').textContent = 'No completed result from this attempt'; }
  finally { setExecutionBusy(false); }
}
$('#execution-refresh').onclick = checkExecutionRuntimes;
$('#cleaning-suggest').onclick = suggestCleaning;
$('#cleaning-build').onclick = () => buildCleaningDraft(selectedCleaningRules());
$('#execution-run').onclick = runCleaning;
$('#execution-download-code').onclick = () => { if (cleaningDraft) download(cleaningDraft.platform === 'Python' ? 'cleaning.py' : 'cleaning.R', cleaningDraft.code, 'text/plain;charset=utf-8'); };
for (const id of ['#clean-trim', '#clean-drop-missing', '#clean-duplicates', '#clean-missing', '#cleaning-request']) $(id).addEventListener('input', invalidateCleaningDraft);
window.addEventListener('research-context-changed', syncExecutionContext);
checkExecutionRuntimes(); syncExecutionContext();
