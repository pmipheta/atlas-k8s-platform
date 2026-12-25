'use strict';
const STATUS_RANK = { investigating: 0, identified: 1, monitoring: 2, resolved: 3 };
const STATUSES = ['investigating', 'identified', 'monitoring', 'resolved'];
const SEVERITIES = ['sev1', 'sev2', 'sev3', 'sev4'];
const SERVICE_ID = /^[a-z][a-z0-9-]{1,31}$/;
const AUTH_STORAGE_KEY = 'atlas-admin-basic';
function storedAdminToken() { try { return window.sessionStorage.getItem(AUTH_STORAGE_KEY) || ''; } catch (_) { return ''; } }
function storeAdminToken(token) { try { if (token) window.sessionStorage.setItem(AUTH_STORAGE_KEY, token); else window.sessionStorage.removeItem(AUTH_STORAGE_KEY); } catch (_) { /* Storage can be disabled; the in-memory session still works. */ } }
const state = { services: [], incidents: [], selectedId: null, loading: true, version: '', admin: false, authToken: storedAdminToken() };
const byId = id => document.getElementById(id);
let noticeTimer = 0;

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
function label(value) { return value ? value.charAt(0).toUpperCase() + value.slice(1) : ''; }
function formatDate(value, compact) {
  try {
    const options = compact ? { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' } : { dateStyle: 'medium', timeStyle: 'short' };
    return new Intl.DateTimeFormat(undefined, options).format(new Date(value));
  } catch (_) { return value || ''; }
}
function badge(kind, value) {
  const node = make('span', 'badge ' + kind + ' ' + kind + '-' + value + ' ' + value, kind === 'severity' ? value.toUpperCase() : label(value));
  return node;
}
async function api(path, options) {
  const init = Object.assign({ credentials: 'same-origin', headers: {} }, options || {});
  init.headers = Object.assign({}, init.headers);
  if (state.authToken) init.headers.Authorization = 'Basic ' + state.authToken;
  if (init.body) init.headers['Content-Type'] = 'application/json';
  const response = await fetch(path, init);
  let body = null;
  try { body = await response.json(); } catch (_) { body = null; }
  if (!response.ok) {
    const fallback = response.status === 401 ? 'Admin sign-in is required to make changes.' : 'Request failed (' + response.status + ')';
    const error = new Error((body && body.error) || fallback); error.status = response.status; throw error;
  }
  return body;
}
async function probeAdmin(token) {
  const headers = {};
  if (token) headers.Authorization = 'Basic ' + token;
  try {
    const response = await fetch('/api/v1/admin/session', { credentials: 'same-origin', headers: headers, cache: 'no-store' });
    if (!response.ok) return false;
    const body = await response.json();
    return body.authenticated === true;
  } catch (_) { return false; }
}
async function restoreAdmin() {
  if (!state.authToken) { state.admin = false; return; }
  if (await probeAdmin(state.authToken)) { state.admin = true; return; }
  state.authToken = ''; storeAdminToken(''); state.admin = false;
}
function renderAccess() {
  const admin = state.admin;
  const badge = byId('access-badge');
  badge.textContent = admin ? 'Admin mode' : 'Read-only demo';
  badge.className = 'access-badge ' + (admin ? 'admin' : 'readonly');
  byId('access-note').hidden = admin;
  byId('admin-toggle').textContent = admin ? 'Sign out' : 'Admin sign in';
  byId('open-service-dialog').hidden = !admin;
  byId('open-incident-dialog').hidden = !admin;
}
function showNotice(message, isError) {
  const box = byId('notice');
  box.textContent = message;
  box.classList.toggle('error', Boolean(isError));
  box.hidden = false;
  window.clearTimeout(noticeTimer);
  if (!isError) noticeTimer = window.setTimeout(() => { box.hidden = true; }, 6500);
}
function setConnection(ok) {
  byId('connection').textContent = ok ? 'Connected' : 'Unavailable';
  byId('connection-dot').className = 'status-dot ' + (ok ? 'ready' : 'down');
}

function renderSummary() {
  const resolved = state.incidents.filter(item => item.status === 'resolved').length;
  byId('stat-open').textContent = String(state.incidents.length - resolved);
  byId('stat-resolved').textContent = String(resolved);
  byId('stat-services').textContent = String(state.services.length);
}
function serviceName(id) {
  const service = state.services.find(item => item.id === id);
  return service ? service.name : id;
}
function renderServices() {
  const list = byId('service-list');
  clear(list);
  if (!state.services.length) { list.append(make('li', 'empty', state.admin ? 'No services yet. Register one to open an incident.' : 'No services yet. An administrator can register one to open an incident.')); }
  for (const service of state.services) {
    const chip = make('li', 'service-chip');
    chip.append(make('strong', '', service.id), document.createTextNode(service.name));
    list.append(chip);
  }
  const target = byId('incident-service');
  const previous = target.value;
  clear(target);
  if (!state.services.length) {
    const empty = make('option', '', 'Register a service first'); empty.value = ''; target.append(empty);
  } else {
    const placeholder = make('option', '', 'Select a service'); placeholder.value = ''; target.append(placeholder);
    for (const service of state.services) {
      const option = make('option', '', service.id + ' — ' + service.name); option.value = service.id; target.append(option);
    }
    if (state.services.some(item => item.id === previous)) target.value = previous;
  }
}
function filteredIncidents() {
  const query = byId('filter-search').value.trim().toLowerCase();
  const status = byId('filter-status').value;
  const severity = byId('filter-severity').value;
  return state.incidents.filter(item => {
    if (status === 'open' && item.status === 'resolved') return false;
    if (status && status !== 'open' && item.status !== status) return false;
    if (severity && item.severity !== severity) return false;
    if (!query) return true;
    return [item.title, item.id, item.service_id, serviceName(item.service_id)].some(value => value.toLowerCase().includes(query));
  });
}
function renderRows() {
  const rows = byId('incident-rows');
  clear(rows);
  const incidents = filteredIncidents();
  byId('result-count').textContent = state.loading ? 'Loading…' : incidents.length + ' of ' + state.incidents.length + ' incidents';
  if (state.loading) {
    const tr = make('tr'); const td = make('td', 'table-empty', 'Loading incidents…'); td.colSpan = 4; tr.append(td); rows.append(tr); return;
  }
  if (!state.incidents.length) {
    const tr = make('tr'); const td = make('td', 'table-empty', state.admin ? 'No incidents recorded yet. Open an incident to start a response timeline.' : 'No incidents recorded yet. An administrator can open one to start a response timeline.'); td.colSpan = 4; tr.append(td); rows.append(tr); return;
  }
  if (!incidents.length) {
    const tr = make('tr'); const td = make('td', 'table-empty', 'No incidents match these filters. Adjust search or filters to see more.'); td.colSpan = 4; tr.append(td); rows.append(tr); return;
  }
  for (const incident of incidents) {
    const row = make('tr', 'incident-row');
    row.tabIndex = 0; row.dataset.id = incident.id;
    row.setAttribute('aria-selected', incident.id === state.selectedId ? 'true' : 'false');
    const severityCell = make('td'); severityCell.append(badge('severity', incident.severity));
    const titleCell = make('td');
    titleCell.append(make('span', 'incident-title', incident.title), make('span', 'incident-sub', incident.id + ' · ' + serviceName(incident.service_id)));
    const statusCell = make('td'); statusCell.append(badge('status', incident.status));
    const timeCell = make('td'); timeCell.append(make('time', 'time-text', formatDate(incident.updated_at, true)));
    if (incident.updated_at) timeCell.firstChild.dateTime = incident.updated_at;
    row.append(severityCell, titleCell, statusCell, timeCell);
    row.addEventListener('click', () => selectIncident(incident.id));
    row.addEventListener('keydown', event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectIncident(incident.id); } });
    rows.append(row);
  }
}
function detailField(id, labelText, control) {
  const field = make('label', 'field'); field.htmlFor = id;
  field.append(make('span', '', labelText), control); return field;
}
function renderDetail() {
  const empty = byId('empty-detail'); const content = byId('detail-content');
  const incident = state.incidents.find(item => item.id === state.selectedId);
  if (!incident) { empty.hidden = false; content.hidden = true; clear(content); return; }
  empty.hidden = true; content.hidden = false; clear(content);
  const top = make('div', 'detail-top'); const headings = make('div');
  const title = make('h2', '', incident.title); title.id = 'detail-title';
  headings.append(title, make('div', 'detail-badges'));
  headings.lastChild.append(badge('severity', incident.severity), badge('status', incident.status));
  const meta = make('p', 'detail-meta', serviceName(incident.service_id) + ' · ' + incident.id + ' · opened ' + formatDate(incident.created_at));
  top.append(headings, make('span', 'mono muted small', 'DETAIL'));
  content.append(top, meta);

  const timeline = make('ol', 'timeline'); timeline.setAttribute('aria-label', 'Incident response timeline');
  for (const update of incident.updates || []) {
    const item = make('li'); const head = make('div', 'update-head');
    head.append(badge('status', update.status));
    const stamp = make('time', '', formatDate(update.created_at)); stamp.dateTime = update.created_at; head.append(stamp);
    item.append(head, make('div', 'update-message', update.message)); timeline.append(item);
  }
  content.append(timeline);

  if (incident.status !== 'resolved' && !state.admin) {
    content.append(make('p', 'hint', 'Public read-only preview. Sign in as an administrator to append a response update.'));
  } else if (incident.status !== 'resolved') {
    const form = make('form', 'detail-form'); form.id = 'update-form'; form.noValidate = true;
    const heading = make('h3', '', 'Append a response update'); heading.id = 'update-form-title'; form.setAttribute('aria-labelledby', 'update-form-title');
    const summary = make('div', 'error-summary'); summary.id = 'update-error-summary'; summary.hidden = true; summary.tabIndex = -1; summary.setAttribute('role', 'alert');
    const summaryTitle = make('h3', '', 'There is a problem'); summary.append(summaryTitle, make('ul'));
    const grid = make('div', 'form-grid');
    const statusSelect = make('select'); statusSelect.id = 'update-status'; statusSelect.name = 'status';
    const start = STATUS_RANK[incident.status] || 0;
    for (const target of STATUSES.slice(start)) { const option = make('option', '', label(target)); option.value = target; statusSelect.append(option); }
    const messageInput = make('textarea'); messageInput.id = 'update-message'; messageInput.name = 'message'; messageInput.required = true; messageInput.maxLength = 2000; messageInput.rows = 2; messageInput.placeholder = 'What changed, and what are we observing?';
    messageInput.setAttribute('aria-describedby', 'update-message-error');
    const messageError = make('small', 'field-error', ''); messageError.id = 'update-message-error'; messageError.hidden = true;
    const msgField = detailField('update-message', 'Response note (required)', messageInput); msgField.append(messageError);
    grid.append(detailField('update-status', 'Move incident to', statusSelect), msgField);
    const submit = make('button', 'btn btn-primary', 'Append update'); submit.type = 'submit';
    form.append(heading, summary, grid, submit);
    form.addEventListener('submit', async event => {
      event.preventDefault(); hideSummary(summary);
      const message = messageInput.value.trim();
      if (!message || message.length > 2000) {
        messageInput.setAttribute('aria-invalid', 'true'); messageError.textContent = !message ? 'Enter a response note.' : 'Response note must be at most 2000 characters.'; messageError.hidden = false;
        showSummary(summary, [{ text: messageError.textContent, field: messageInput }]); return;
      }
      messageInput.setAttribute('aria-invalid', 'false'); messageError.hidden = true;
      if (!state.admin) { showSummary(summary, [{ text: 'Admin sign in is required to append updates.', field: null }]); return; }
      setBusy(form, true);
      try {
        await api('/api/v1/incidents/' + encodeURIComponent(incident.id) + '/updates', { method: 'POST', body: JSON.stringify({ status: statusSelect.value, message: message }) });
        showNotice('Timeline updated for ' + incident.id + '.', false);
        await refresh();
      } catch (error) { showSummary(summary, [{ text: error.message, field: null }]); setBusy(form, false); }
    });
    content.append(form);
  } else {
    content.append(make('p', 'hint', 'Resolved incidents are terminal. The full timeline remains available for review.'));
  }
}
function selectIncident(id) {
  state.selectedId = id; renderRows(); renderDetail();
  if (window.matchMedia('(max-width: 1120px)').matches) byId('detail-panel').scrollIntoView({ block: 'nearest' });
}

function hideSummary(summary) { summary.hidden = true; const list = summary.querySelector('ul'); if (list) clear(list); }
function showSummary(summary, items) {
  const list = summary.querySelector('ul'); clear(list);
  for (const item of items) {
    const li = make('li');
    if (item.field) { const link = make('a', '', item.text); link.href = '#' + item.field.id; link.addEventListener('click', event => { event.preventDefault(); item.field.focus(); }); li.append(link); }
    else li.textContent = item.text;
    list.append(li);
  }
  summary.hidden = false; summary.focus();
}
function setFieldError(form, fieldId, message) {
  const input = byId(fieldId); const error = byId(fieldId + '-error');
  if (input) input.setAttribute('aria-invalid', message ? 'true' : 'false');
  if (error) { error.textContent = message || ''; error.hidden = !message; }
  return { text: message || '', field: input };
}
function setBusy(form, busy) { for (const button of form.querySelectorAll('button')) button.disabled = busy; }

function validateServiceField(fieldId) {
  const form = byId('service-form'); let message = '';
  if (fieldId === 'service-id') { const value = byId(fieldId).value.trim(); message = !value ? 'Enter a service identifier.' : !SERVICE_ID.test(value) ? 'Use 2–32 lowercase letters, digits, or hyphens; start with a letter.' : ''; }
  if (fieldId === 'service-name') { const value = byId(fieldId).value.trim(); message = value.length < 2 ? 'Enter a display name of at least 2 characters.' : value.length > 80 ? 'Display name must be at most 80 characters.' : ''; }
  if (fieldId === 'service-description') { message = byId(fieldId).value.trim().length > 280 ? 'Description must be at most 280 characters.' : ''; }
  setFieldError(form, fieldId, message); return message;
}
function validateServiceForm() {
  return ['service-id', 'service-name', 'service-description'].map(id => ({ text: validateServiceField(id), field: byId(id) })).filter(item => item.text);
}
function validateIncidentField(fieldId) {
  const form = byId('incident-form'); let message = '';
  if (fieldId === 'incident-service') { message = !byId(fieldId).value ? 'Select the affected service.' : ''; }
  if (fieldId === 'incident-title') { const value = byId(fieldId).value.trim(); message = value.length < 3 ? 'Enter a title of at least 3 characters.' : value.length > 120 ? 'Title must be at most 120 characters.' : ''; }
  if (fieldId === 'incident-message') { message = byId(fieldId).value.trim().length > 2000 ? 'Opening message must be at most 2000 characters.' : ''; }
  setFieldError(form, fieldId, message); return message;
}
function validateIncidentForm() {
  return ['incident-service', 'incident-title', 'incident-message'].map(id => ({ text: validateIncidentField(id), field: byId(id) })).filter(item => item.text);
}
function prepareSummary(form, fieldIds) {
  for (const id of fieldIds) setFieldError(form, id, '');
  const summary = byId(form.id === 'service-form' ? 'service-error-summary' : 'incident-error-summary'); hideSummary(summary); return summary;
}
function incidentPayload(form) {
  const data = new FormData(form); const body = {};
  for (const [key, value] of data.entries()) if (typeof value === 'string') body[key] = value.trim();
  return body;
}
function openDialog(dialog) { byId('incident-service').blur(); if (typeof dialog.showModal === 'function') dialog.showModal(); else dialog.setAttribute('open', ''); }
function bindDialogs() {
  const serviceDialog = byId('service-dialog'), incidentDialog = byId('incident-dialog');
  byId('open-service-dialog').addEventListener('click', () => openDialog(serviceDialog));
  byId('open-incident-dialog').addEventListener('click', () => {
    prepareSummary(byId('incident-form'), ['incident-service', 'incident-title', 'incident-message']);
    openDialog(incidentDialog);
    if (!state.services.length) showSummary(byId('incident-error-summary'), [{ text: 'Register a service before opening an incident.', field: null }]);
  });
  for (const dialog of [serviceDialog, incidentDialog]) {
    for (const button of dialog.querySelectorAll('.dialog-close')) button.addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
  }
}
function bindFilters() {
  for (const id of ['filter-search', 'filter-status', 'filter-severity']) byId(id).addEventListener(id === 'filter-search' ? 'input' : 'change', renderRows);
  byId('refresh').addEventListener('click', () => refresh());
}
function bindForms() {
  const serviceForm = byId('service-form'), incidentForm = byId('incident-form');
  for (const id of ['service-id', 'service-name', 'service-description']) {
    byId(id).addEventListener('blur', () => validateServiceField(id));
    byId(id).addEventListener('input', () => { document.getElementById(id + '-error').hidden = true; byId(id).setAttribute('aria-invalid', 'false'); });
  }
  for (const id of ['incident-title', 'incident-message']) {
    byId(id).addEventListener('blur', () => validateIncidentField(id));
    byId(id).addEventListener('input', () => { document.getElementById(id + '-error').hidden = true; byId(id).setAttribute('aria-invalid', 'false'); });
  }
  byId('incident-service').addEventListener('change', () => validateIncidentField('incident-service'));
  serviceForm.addEventListener('submit', async event => {
    event.preventDefault();
    const summary = prepareSummary(serviceForm, ['service-id', 'service-name', 'service-description']);
    if (!state.admin) { showSummary(summary, [{ text: 'Admin sign in is required to register a service.', field: null }]); return; }
    let fields = validateServiceForm();
    if (!fields.length) {
      const body = incidentPayload(serviceForm);
      fields = [];
      if (!SERVICE_ID.test(body.id || '')) fields.push({ text: 'Identifier format is invalid.', field: byId('service-id') });
      if ((body.name || '').length < 2) fields.push({ text: 'Display name is required.', field: byId('service-name') });
      if (fields.length) { showSummary(summary, fields); return; }
      setBusy(serviceForm, true);
      try {
        await api('/api/v1/services', { method: 'POST', body: JSON.stringify(body) });
        showNotice('Service ' + body.id + ' registered.', false); serviceForm.reset(); await refresh(); byId('service-dialog').close();
      } catch (error) { showSummary(summary, [{ text: error.message, field: null }]); } finally { setBusy(serviceForm, false); }
    } else {
      showSummary(summary, fields);
    }
  });
  incidentForm.addEventListener('submit', async event => {
    event.preventDefault();
    const summary = prepareSummary(incidentForm, ['incident-service', 'incident-title', 'incident-message']);
    if (!state.admin) { showSummary(summary, [{ text: 'Admin sign in is required to open an incident.', field: null }]); return; }
    const errors = validateIncidentForm();
    if (errors.length) { showSummary(summary, errors); return; }
    const body = incidentPayload(incidentForm);
    setBusy(incidentForm, true);
    try {
      const created = await api('/api/v1/incidents', { method: 'POST', body: JSON.stringify(body) });
      incidentForm.reset(); state.selectedId = created.id; showNotice('Incident ' + created.id + ' opened.', false); await refresh(); byId('incident-dialog').close();
    } catch (error) { showSummary(summary, [{ text: error.message, field: null }]); } finally { setBusy(incidentForm, false); }
  });
}
function bindAdmin() {
  const dialog = byId('admin-dialog'), form = byId('admin-form'), error = byId('admin-error');
  const username = byId('admin-username'), password = byId('admin-password');
  const clearError = () => { error.hidden = true; error.textContent = ''; username.setAttribute('aria-invalid', 'false'); password.setAttribute('aria-invalid', 'false'); };
  byId('admin-toggle').addEventListener('click', () => {
    if (state.admin) {
      state.admin = false; state.authToken = ''; storeAdminToken('');
      for (const item of [byId('service-dialog'), byId('incident-dialog'), dialog]) if (item.open) item.close();
      renderAccess(); renderServices(); renderRows(); renderDetail();
      showNotice('Signed out. The console is back in public read-only mode.', false);
      return;
    }
    form.reset(); clearError(); openDialog(dialog); username.focus();
  });
  for (const button of dialog.querySelectorAll('.dialog-close')) button.addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
  username.addEventListener('input', clearError); password.addEventListener('input', clearError);
  form.addEventListener('submit', async event => {
    event.preventDefault(); clearError();
    const user = username.value.trim(), secret = password.value;
    if (!user) { username.setAttribute('aria-invalid', 'true'); username.focus(); }
    if (!secret) { password.setAttribute('aria-invalid', 'true'); if (user) password.focus(); else username.focus(); }
    if (!user || !secret) { error.textContent = 'Enter both username and password.'; error.hidden = false; return; }
    let token;
    try { token = window.btoa(user + ':' + secret); } catch (_) { error.textContent = 'Use printable ASCII credentials.'; error.hidden = false; return; }
    setBusy(form, true);
    try {
      if (!(await probeAdmin(token))) {
        error.textContent = 'Incorrect username or password.'; error.hidden = false;
        password.setAttribute('aria-invalid', 'true'); password.focus(); return;
      }
      state.authToken = token; state.admin = true; storeAdminToken(token);
      form.reset(); dialog.close(); renderAccess(); renderSummary(); renderServices(); renderRows(); renderDetail();
      showNotice('Admin mode enabled for this browser tab. Actions will require your session.', false);
    } finally { setBusy(form, false); }
  });
}
async function refresh() {
  state.loading = true; byId('refresh').disabled = true; byId('refresh').setAttribute('aria-busy', 'true'); byId('load-error').hidden = true; renderRows(); renderSummary();
  try {
    const [root, services, incidents] = await Promise.all([api('/'), api('/api/v1/services'), api('/api/v1/incidents')]);
    state.version = root.version || ''; state.services = services.services || []; state.incidents = incidents.incidents || [];
    if (state.selectedId && !state.incidents.some(item => item.id === state.selectedId)) state.selectedId = null;
    byId('service-version').textContent = 'version ' + state.version;
    setConnection(true); renderSummary(); renderServices(); renderRows(); renderDetail();
  } catch (error) {
    setConnection(false); byId('load-error').textContent = 'Could not load console data: ' + error.message + '. Check your connection, then refresh.'; byId('load-error').hidden = false;
    if (!state.incidents.length && !state.services.length) { clear(byId('incident-rows')); const tr = make('tr'); const td = make('td', 'table-empty', 'Incident data is unavailable.'); td.colSpan = 4; tr.append(td); byId('incident-rows').append(tr); }
  } finally { state.loading = false; byId('refresh').disabled = false; byId('refresh').removeAttribute('aria-busy'); renderRows(); }
}
document.addEventListener('DOMContentLoaded', async () => { bindDialogs(); bindFilters(); bindForms(); bindAdmin(); renderAccess(); await restoreAdmin(); renderAccess(); await refresh(); });
