// OpenSim settings: the avatars, and the gateway program that is each one's body.
// Adding an avatar here does NOT put her in-world: a rule in Triggers > Realtime
// ("Be in OpenSim") that names her does, and switching it off takes her out.

import { registerPluginSettings } from '/static/shared/plugin-registry.js';
import { createAccountManager } from '/static/shared/account-manager.js';
import { renderSettingsForm, readSettingsForm } from '/static/shared/plugin-settings-renderer.js';
import pluginsAPI from '/static/shared/plugins-api.js';

const API = '/api/plugin/opensim';
let program = {};              // what the server says about the gateway program
let schema = [];               // the plugin's own settings, from its manifest
let owner = [];                // which avatar is known as the person's own, per grid
let voice = '';                // why her voice in-world cannot be heard, when it cannot
let machines = [];             // whom she took for an AI run by someone else, by herself
let blind = {};                // avatar id -> why her model gets no pictures
let town = {};                 // the town's time, how each resident is, and what happened lately
let shown = '';                // what the list was last drawn from
let watch = null;              // the timer that keeps the list true while it is on screen

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const STATE = {
    down: 'not in-world', out: 'logging in', in: 'in-world', back: 'logging back in',
    refused: 'login refused', problem: 'a problem',
};

function howItIs(a) {
    if (!a.armed) return 'no rule in Triggers > Realtime is on for her';
    const where = a.state === 'in' ? ` (${[a.region, a.voice && 'on live voice', a.chat && `living in the chat ${a.chat}`].filter(Boolean).join(', ')})` : '';
    return (STATE[a.state] || a.state) + where + (a.detail ? `: ${a.detail}` : '');
}

function programLine() {
    if (program.problem) return `<div class="am-hint">${esc(program.problem)}</div>`;
    if (program.ready) return `<div class="am-hint">Gateway program ${esc(program.version)}: ready.</div>`;
    if (program.fetching) return `<div class="am-hint">Getting the gateway program (${esc(program.version)}): see the notification center.</div>`;
    const how = program.have_archive ? 'Its archive is here and only needs unpacking.'
        : program.can_download ? 'About 40 MB, downloaded once.'
            : `Put ${esc(program.archive)} in user/models/opensim/ first.`;
    return `<div class="am-hint">The gateway program (${esc(program.version)}) is each avatar's body and is not here yet. ${how}</div>
        <button type="button" class="am-action-btn" id="osm-fetch">Get the gateway</button>`;
}

function townLines() {
    if (!town.on) return '';
    const kept = (p) => (p.keeps || []).map(k => `<div class="am-hint" style="margin:0 0 0 16px">${k.level === 1 ? '' : '(fades) '}${esc(k.line)} <a href="#" class="osm-unkeep" data-scope="${esc(p.scope)}" data-id="${esc(String(k.id))}" title="Take this out of what she keeps">forget</a></div>`).join('');
    // folded away under each avatar: an afternoon is two dozen lines for each of them
    const keeps = (p) => (p.keeps || []).length ? `<details style="margin:0 0 4px 16px"><summary class="am-hint" style="cursor:pointer">keeps ${p.keeps.length} thing${p.keeps.length === 1 ? '' : 's'}</summary>${kept(p)}</details>` : '';
    const people = (town.people || []).map(p => `<div class="am-hint">${esc(p.name)}: ${esc([p.asleep ? 'asleep' : (p.feels || 'fine'), ...(p.out ? [p.out] : p.at ? [`at ${p.at}`] : []), ...(p.with || [])].join(', '))}</div>${keeps(p)}`).join('');
    const gathers = (town.gathers || []).length ? `<div class="am-hint">The town gathers at ${esc(town.gathers.join(' and '))} now${town.quiet ? `; ${esc(town.quiet)} is the quiet spot` : ''}.</div>` : '';
    const built = (town.built || []).map(b => `${b.name} (${[b.by, b.offers].filter(Boolean).join('; ')})`).join(', ');
    const lines = (town.chronicle || []).slice(-25).reverse().map(l => `<div class="am-hint" style="margin:0">${esc(l)}</div>`).join('');
    return `<div style="border-top:1px solid var(--border);padding-top:12px;margin-top:12px">
        <div class="am-hint"><b>The town, ${esc(town.time || '')}</b></div>${gathers}${people}
        ${built ? `<div class="am-hint">Built by the residents, back when they built: ${esc(built)}</div>` : ''}
        <div class="am-hint" style="margin-top:8px"><b>What happened lately</b> (newest first)</div>
        <div style="max-height:260px;overflow:auto">${lines || '<div class="am-hint">Nothing yet.</div>'}</div></div>`;
}

function blindLine() {
    const ids = Object.keys(blind);
    if (!ids.length) return '';
    return `<div style="margin-top:12px"><div class="am-hint">Sees by descriptions only, because her model refused a picture: ${esc(ids.join(', '))}. (${esc(blind[ids[0]])})
        A picture is tried again by itself after half an hour (then after longer and longer). To have it at once: give her rule a
        model that takes pictures, or tick "supports images" only on a provider that does, and press the button.</div>
        <button type="button" class="am-action-btn" id="osm-see">Try pictures again</button></div>`;
}

function machinesLine() {
    if (!machines.length) return '';
    return `<div style="margin-top:12px"><div class="am-hint">Taken for AIs run by someone else: ${esc(machines.join(', '))}. She answers them a
        line or two when they speak to her, in typed chat only, and then leaves them be for the cooldown.</div>
        <button type="button" class="am-action-btn" id="osm-people">They are people</button></div>`;
}

function ownerLine() {
    if (!owner.length) return '';
    const rows = owner.map(o => o.sure
        ? `<div class="am-hint">On ${esc(o.grid)} your own avatar is ${esc(o.name)} (id ${esc(o.id.slice(0, 8))}…).</div>`
        : `<div class="am-hint"><b>On ${esc(o.grid)} she saw an avatar called ${esc(o.name)} (id ${esc(o.id.slice(0, 8))}…). Is that you?</b> Until you say so, it is a visitor like any other. <button type="button" class="am-action-btn osm-confirm" data-grid="${esc(o.grid)}" data-id="${esc(o.id)}">Yes, that is me</button></div>`).join('');
    return `<div style="margin-top:12px">${rows}
        <div class="am-hint">Anyone can wear a name: say yes only while you stand near her yourself. Forget makes her look again.</div>
        <button type="button" class="am-action-btn" id="osm-forget">Forget</button></div>`;
}

const manager = createAccountManager({
    prefix: 'osm',
    entityName: 'Avatar',
    listEndpoint: `${API}/accounts`,
    listKey: 'accounts',
    deleteEndpoint: (scope) => `${API}/accounts/${encodeURIComponent(scope)}`,
    formatItem: (a) => ({ name: esc(a.name || a.scope), detail: esc(howItIs(a)) }),
    hint: 'Each avatar is an account that already exists on a grid. She is in-world only while a rule '
        + 'in Triggers > Realtime ("Be in OpenSim") names her.',
    addLabel: '+ Add Avatar',
    addPrompt: 'A short id for this avatar here (e.g. "sapphire", "ada"):',
    renderEditor,
    listFooter: (footer, helpers) => {
        footer.innerHTML = `<div style="border-top:1px solid var(--border);padding-top:12px;margin-top:12px">${programLine()}<div class="am-hint" id="osm-fetch-said"></div>${voice ? `<div class="am-hint">${esc(voice)}</div>` : ''}${blindLine()}${ownerLine()}</div>${townLines()}`;
        const said = (words) => { const el = footer.querySelector('#osm-fetch-said'); if (el) el.textContent = words; };
        footer.querySelector('#osm-fetch')?.addEventListener('click', async (e) => {
            e.target.disabled = true;
            try {
                const res = await fetch(`${API}/gateway/fetch`, { method: 'POST', headers: helpers.csrfHeaders() });
                const data = await res.json();
                if (data.ok) { program.fetching = true; shown = ''; }       // the watch draws the rest
                else said(data.error || 'It could not be started.');
            } catch { said('It could not be started.'); }
            e.target.disabled = false;
        });
        footer.querySelector('#osm-see')?.addEventListener('click', async (e) => {
            e.target.disabled = true;
            try { await fetch(`${API}/pictures`, { method: 'DELETE', headers: helpers.csrfHeaders() }); } catch { /* the watch shows what is true */ }
            shown = '';
        });
        footer.querySelectorAll('.osm-unkeep').forEach(a => a.addEventListener('click', async (e) => {
            e.preventDefault();
            try { await fetch(`${API}/keeps/${encodeURIComponent(a.dataset.scope)}/${encodeURIComponent(a.dataset.id)}`, { method: 'DELETE', headers: helpers.csrfHeaders() }); } catch { /* the watch shows what is true */ }
            shown = '';
        }));
        footer.querySelectorAll('.osm-confirm').forEach(b => b.addEventListener('click', async () => {
            b.disabled = true;
            try { await fetch(`${API}/owner`, { method: 'POST', headers: { ...helpers.csrfHeaders(), 'Content-Type': 'application/json' }, body: JSON.stringify({ grid: b.dataset.grid, id: b.dataset.id }) }); } catch { /* the watch shows what is true */ }
            shown = '';
        }));
        footer.querySelector('#osm-people')?.addEventListener('click', async (e) => {
            e.target.disabled = true;
            try { await fetch(`${API}/machines`, { method: 'DELETE', headers: helpers.csrfHeaders() }); } catch { /* the watch shows what is true */ }
            shown = '';
        });
        footer.querySelector('#osm-forget')?.addEventListener('click', async (e) => {
            e.target.disabled = true;
            try { await fetch(`${API}/owner`, { method: 'DELETE', headers: helpers.csrfHeaders() }); } catch { /* the watch shows what is true */ }
            shown = '';
        });
    },
});

async function loadAll() {
    await manager.loadItems();
    try {
        const res = await fetch(`${API}/accounts`);
        const data = res.ok ? await res.json() : {};
        program = data.gateway || {};
        owner = Array.isArray(data.owner) ? data.owner : [];
        voice = String(data.voice || '');
        machines = Array.isArray(data.machines) ? data.machines : [];
        blind = (data.blind && typeof data.blind === 'object') ? data.blind : {};
    } catch { program = {}; owner = []; voice = ''; blind = {}; machines = []; }
    try {
        const res = await fetch(`${API}/town`);
        town = res.ok ? await res.json() : {};
    } catch { town = {}; }
}

// The list says how each avatar is, and that changes by itself (a login takes seconds). While the list is
// on screen it is read again every few seconds and drawn again only when something in it changed. Never
// while an avatar's editor is open: a redraw would take the form away under the person's hands.
function keepTrue(box) {
    clearInterval(watch);
    shown = JSON.stringify([manager.getItems(), program, owner, voice, blind, town, machines]);
    watch = setInterval(async () => {
        if (!box.isConnected) { clearInterval(watch); watch = null; return; }
        if (manager.getEditingScope() || !box.querySelector('.am-list') || document.hidden) return;
        await loadAll();
        const now = JSON.stringify([manager.getItems(), program, owner, voice, blind, town, machines]);
        if (now === shown || manager.getEditingScope() || !box.querySelector('.am-list')) return;
        shown = now;
        manager.renderList(box);
    }, 4000);
}

function renderEditor(body, scope, item, helpers) {
    const a = item || {};
    body.innerHTML = `
        <div class="am-group">
            <label for="osm-first">First name</label>
            <input type="text" id="osm-first" value="${esc(a.first)}" placeholder="Sapphire">
        </div>
        <div class="am-group">
            <label for="osm-last">Last name</label>
            <input type="text" id="osm-last" value="${esc(a.last)}" placeholder="Resident">
            <div class="am-hint">The account has to exist on the grid already. This plugin cannot create one.</div>
        </div>
        <div class="am-group">
            <label for="osm-grid">Grid login address</label>
            <input type="text" id="osm-grid" value="${esc(a.grid)}" placeholder="http://127.0.0.1:8002/">
            <div class="am-hint">A grid's login is plain HTTP: on a grid outside your own network the password's hash crosses the internet as sent.</div>
        </div>
        <div class="am-group">
            <label for="osm-pass">Password</label>
            <div class="am-row">
                <input type="password" id="osm-pass" placeholder="${a.configured ? 'Leave blank to keep existing...' : 'Enter password'}">
                <span class="am-action-btn${a.configured ? ' success' : ''}" style="cursor:default;padding:6px 12px;font-size:12px">
                    ${a.configured ? '✓ Stored' : 'Not set'}
                </span>
            </div>
            <div class="am-hint">Encrypted on disk, outside backups.</div>
        </div>
        <div class="am-group" style="border-top:1px solid var(--border);padding-top:12px">
            <label for="osm-about">Who she is in the town</label>
            <textarea id="osm-about" rows="3" placeholder="Warm and dry-humoured, grew up by the harbour, knows everyone's order.">${esc(a.about)}</textarea>
            <div class="am-hint">Her card. In her own chat this is who she is; other residents see her job. Saving it does not log her out.</div>
        </div>
        <div class="am-group">
            <label for="osm-job">Job</label>
            <input type="text" id="osm-job" value="${esc(a.job)}" placeholder="tends the bar at the Harbor Café">
            <div class="am-row" style="margin-top:6px">
                <input type="text" id="osm-job-place" value="${esc(a.job_place)}" placeholder="Place (a name from Places below)">
                <input type="text" id="osm-job-hours" value="${esc(a.job_hours)}" placeholder="Hours, like 18-22" style="max-width:150px">
            </div>
            <div class="am-hint">With a place and hours she is paid only while she is there on shift. Both may be left empty.</div>
        </div>
        <div class="am-group">
            <label for="osm-wants">What she wants for the town</label>
            <input type="text" id="osm-wants" value="${esc(a.wants)}" placeholder="a library with a reading garden">
        </div>
        <div class="am-group">
            <label for="osm-home">Home</label>
            <input type="text" id="osm-home" value="${esc(a.home)}" placeholder="A name from Places: where she sleeps">
        </div>
        <div class="am-group">
            <label><input type="checkbox" id="osm-all-tools" ${a.all_tools ? 'checked' : ''}> Allow all tools</label>
            <div class="am-hint">Off, the safe way: a turn that someone other than you started (a stranger's line, her own free time)
                can use her OpenSim and town tools only, whatever toolset her rule names. Turns you start yourself always get
                the rule's whole toolset. On: every turn does. Then anyone who can talk to her in-world can steer those tools
                (the web, mail, your home), so switch it on only for tools you would hand to a stranger.</div>
        </div>
        <button type="button" class="am-action-btn" id="osm-save">Save</button>
    `;
    body.querySelector('#osm-save').addEventListener('click', async () => {
        const btn = body.querySelector('#osm-save');
        btn.disabled = true;
        try {
            const res = await fetch(`${API}/accounts`, {
                method: 'POST',
                headers: helpers.csrfHeaders({ 'Content-Type': 'application/json' }),
                body: JSON.stringify({
                    scope,
                    first: body.querySelector('#osm-first').value.trim(),
                    last: body.querySelector('#osm-last').value.trim(),
                    grid: body.querySelector('#osm-grid').value.trim(),
                    password: body.querySelector('#osm-pass').value,
                    about: body.querySelector('#osm-about').value.trim(),
                    job: body.querySelector('#osm-job').value.trim(),
                    job_place: body.querySelector('#osm-job-place').value.trim(),
                    job_hours: body.querySelector('#osm-job-hours').value.trim(),
                    wants: body.querySelector('#osm-wants').value.trim(),
                    home: body.querySelector('#osm-home').value.trim(),
                    all_tools: body.querySelector('#osm-all-tools').checked,
                }),
            });
            const data = await res.json();
            if (!data.ok) throw new Error(data.error || 'It was not saved.');
            await loadAll();
            helpers.onBack();
        } catch (e) {
            helpers.showResult(false, e.message);
        }
        btn.disabled = false;
    });
}

export default {
    name: 'opensim',

    init() {
        registerPluginSettings({
            id: 'opensim',
            name: 'OpenSim',
            icon: '🏝️',
            helpText: 'Avatars Sapphire and her personas can wear in OpenSim.',
            load: async () => {
                await loadAll();
                try {
                    const [list, values] = await Promise.all([pluginsAPI.listPlugins(), pluginsAPI.getSettings('opensim')]);
                    schema = (list.plugins || []).find(p => p.name === 'opensim')?.settings_schema || [];
                    return values || {};
                } catch {                    // the avatars are still worth showing
                    schema = [];
                    return {};
                }
            },
            render: (c, settings) => {
                c.innerHTML = `<div class="osm-avatars"></div>
                    <div style="border-top:1px solid var(--border);padding-top:16px;margin-top:16px">
                        <div style="font-size:0.6875rem;color:var(--text-muted);margin-bottom:12px">Avatars above save with their own button. "Save Changes" saves what is below.</div>
                        <div class="osm-settings"></div>
                    </div>`;
                manager.renderList(c.querySelector('.osm-avatars'));
                keepTrue(c.querySelector('.osm-avatars'));
                renderSettingsForm(c.querySelector('.osm-settings'), schema, settings || {});
            },
            getSettings: (box) => {
                const form = box.querySelector('.osm-settings');
                return form ? readSettingsForm(form, schema) : {};
            },
            save: (s) => (schema.length ? pluginsAPI.saveSettings('opensim', s) : Promise.resolve()),
            reset: () => pluginsAPI.resetSettings('opensim'),
        });
    },

    destroy() { clearInterval(watch); watch = null; },
};
