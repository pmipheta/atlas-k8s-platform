'use strict';
const statuses = ['investigating','identified','monitoring','resolved'];
const state = { services: [], incidents: [] };
const ids = { notice: 'notice', status: 'connection', services: 'service-list', incidents: 'incident-list', open: 'stat-open', resolved: 'stat-resolved', count: 'stat-services', select: 'incident-service' };
function byId(id){ return document.getElementById(id); }
function showNotice(message, error){
  const box = byId(ids.notice); box.textContent = message; box.hidden = false;
  box.classList.toggle('error', Boolean(error));
}
function make(tag, className, text){
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}
async function api(path, options){
  const init = Object.assign({ credentials: 'same-origin', headers: {} }, options || {});
  if (init.body) init.headers['Content-Type'] = 'application/json';
  const response = await fetch(path, init);
  let body = null;
  try { body = await response.json(); } catch (_) { body = null; }
  if (!response.ok) throw new Error((body && body.error) || ('Request failed (' + response.status + ')'));
  return body;
}
function formatTime(value){
  try { return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value)); }
  catch (_) { return value || ''; }
}
async function refresh(){
  try {
    const [services, incidents] = await Promise.all([api('/api/v1/services'), api('/api/v1/incidents')]);
    state.services = services.services || []; state.incidents = incidents.incidents || [];
    render(); setConnection(true);
  } catch (error) {
    setConnection(false); showNotice(error.message, true);
  }
}
function setConnection(ok){
  const pill = byId(ids.status); pill.textContent = ok ? 'Connected' : 'Unavailable';
  pill.className = 'status-pill ' + (ok ? 'ready' : 'down');
}
function render(){
  const resolved = state.incidents.filter(item => item.status === 'resolved').length;
  byId(ids.open).textContent = String(state.incidents.length - resolved);
  byId(ids.resolved).textContent = String(resolved);
  byId(ids.count).textContent = String(state.services.length);
  const list = byId(ids.services); list.replaceChildren();
  if (!state.services.length) list.append(make('li', 'empty', 'No services yet.'));
  for (const service of state.services) {
    const item = make('li', 'service-chip'); item.append(make('strong', '', service.id), document.createTextNode(service.name)); list.append(item);
  }
  const select = byId(ids.select); const selected = select.value; select.replaceChildren();
  if (!state.services.length) { const option = make('option','', 'Register a service first'); option.value=''; select.append(option); }
  else {
    const placeholder = make('option','','Select a service'); placeholder.value=''; select.append(placeholder);
    for (const service of state.services) { const option = make('option','',service.id + ' — ' + service.name); option.value = service.id; select.append(option); }
    if (state.services.some(s => s.id === selected)) select.value = selected;
  }
  const feed = byId(ids.incidents); feed.replaceChildren();
  if (!state.incidents.length) { feed.append(make('p','empty padded','No incidents recorded. Your response timeline will appear here.')); return; }
  for (const incident of state.incidents) feed.append(renderIncident(incident));
}
function renderIncident(incident){
  const service = state.services.find(s => s.id === incident.service_id);
  const card = make('article','incident sev' + incident.severity.charAt(3) + (incident.status === 'resolved' ? ' resolved' : ''));
  const head = make('div','incident-head'); const titleWrap = make('div');
  titleWrap.append(make('h3','',incident.title), make('div','incident-meta', (service ? service.name : incident.service_id) + ' · ' + incident.id + ' · ' + formatTime(incident.created_at)));
  const badges = make('div','badges'); badges.append(make('span','badge sev',incident.severity.toUpperCase()), make('span','badge st',incident.status));
  head.append(titleWrap,badges); card.append(head);
  const timeline = make('ol','timeline');
  for (const update of incident.updates || []) {
    const item = make('li'); const top = make('div','update-head');
    top.append(make('span','badge st',update.status), make('span','',formatTime(update.created_at)));
    item.append(top, make('div','update-message',update.message)); timeline.append(item);
  }
  card.append(timeline);
  if (incident.status !== 'resolved') {
    const form = make('form','update-form');
    const messageLabel = make('label','message','Add timeline note'); const message = make('input'); message.required=true; message.maxLength=2000; message.placeholder='What changed or what are we observing?'; messageLabel.append(message);
    const statusLabel = make('label','status','Move to'); const choose = make('select'); const start = statuses.indexOf(incident.status);
    for (const target of statuses.slice(Math.max(0,start))) { const option = make('option','',target.charAt(0).toUpperCase()+target.slice(1)); option.value=target; choose.append(option); }
    statusLabel.append(choose); const submit = make('button','','Append update'); submit.type='submit'; form.append(messageLabel,statusLabel,submit);
    form.addEventListener('submit', async event => {
      event.preventDefault(); submit.disabled=true;
      try {
        await api('/api/v1/incidents/' + encodeURIComponent(incident.id) + '/updates', { method:'POST', body: JSON.stringify({ status: choose.value, message: message.value }) });
        showNotice('Timeline updated for ' + incident.id + '.', false); await refresh();
      } catch (error) { showNotice(error.message, true); submit.disabled=false; }
    });
    card.append(form);
  }
  return card;
}
function setBusy(form, busy){ for (const button of form.querySelectorAll('button')) button.disabled = busy; }
document.addEventListener('DOMContentLoaded', () => {
  const serviceForm = byId('service-form'), incidentForm = byId('incident-form');
  serviceForm.addEventListener('submit', async event => {
    event.preventDefault(); const data = new FormData(serviceForm); setBusy(serviceForm,true);
    try {
      const body = Object.fromEntries(data.entries());
      await api('/api/v1/services', { method:'POST', body: JSON.stringify(body) });
      serviceForm.reset(); showNotice('Service ' + body.id + ' registered.', false); await refresh();
    } catch (error) { showNotice(error.message, true); } finally { setBusy(serviceForm,false); }
  });
  incidentForm.addEventListener('submit', async event => {
    event.preventDefault(); const data = new FormData(incidentForm); setBusy(incidentForm,true);
    try {
      const body = Object.fromEntries(data.entries());
      const created = await api('/api/v1/incidents', { method:'POST', body: JSON.stringify(body) });
      incidentForm.reset(); showNotice('Incident ' + created.id + ' opened.', false); await refresh();
    } catch (error) { showNotice(error.message, true); } finally { setBusy(incidentForm,false); }
  });
  byId('refresh').addEventListener('click', refresh);
  refresh();
});
