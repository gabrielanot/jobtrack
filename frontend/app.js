/* ==========================================================================
   JobTrack frontend
   Plain JavaScript, no build step. The page is a set of <section class="page">
   elements switched by the URL hash (#/jobs), so the back button, reloads and
   bookmarks work. Interactions are wired by event delegation on data-action
   attributes rather than inline onclick handlers.
   ========================================================================== */

'use strict';

// Stages grouped for the dashboard. Values are stable identifiers (see backend/app/domain.py).
const IN_PROGRESS_STAGES = ['applied', 'screening', 'interviewing'];
const OFFER_STAGES = ['offer', 'accepted'];

const ROUTES = ['dashboard', 'jobs', 'resumes', 'ats', 'cover-letter', 'settings'];
const WELCOME_HIDDEN_KEY = 'jobtrack.welcomeHidden';

const state = {
    meta: { stages: [], interview_types: [], interview_outcomes: [], ai_enabled: false, ai_problem: null, ai_problem_code: null },
    jobs: [],
    resumes: [],
    jobsWithDescriptions: [],
    resumeText: new Map(),        // resume id -> extracted text, fetched on demand
    detailsJob: null,             // job shown in the details dialog
    reopenDetailsAfterEdit: false,
    pending: {},                  // preselections handed to the AI tools: { tool, jobId, resumeId }
    atsLoadedResume: null,        // { id, text } of the saved resume loaded into the match form
    firstRoute: true,
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

// ==========================================================================
// Boot
// ==========================================================================

document.addEventListener('DOMContentLoaded', async () => {
    initTheme();
    initNavigation();
    initDialogs();
    initJobsPage();
    initJobForm();
    initDetails();
    initResumes();
    initAts();
    initCoverLetter();
    initSettings();
    document.addEventListener('click', onActionClick);

    await loadMeta();
    route();
});

async function loadMeta() {
    try {
        state.meta = await api('/api/meta');
        setAiAvailability(state.meta.ai_enabled, state.meta.ai_problem_code, state.meta.ai_problem);
    } catch (error) {
        // api() already reported an unreachable server
    }
}

// ==========================================================================
// API
// ==========================================================================

/** JSON in, JSON out. Errors carry the server's message when it sent one. */
async function api(path, method = 'GET', body) {
    let response;
    try {
        response = await fetch(path, {
            method,
            headers: body !== undefined && !(body instanceof FormData) ? { 'Content-Type': 'application/json' } : undefined,
            body: body instanceof FormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
        });
    } catch (networkError) {
        setOffline(true);
        throw new Error("Can't reach the JobTrack server");
    }
    setOffline(false);

    if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(describeError(error.detail, response.status));
    }
    return response.status === 204 ? null : response.json();
}

function describeError(detail, status) {
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg;
    return status >= 500 ? 'Something went wrong on the server. Please try again.' : 'The request was not accepted.';
}

function setOffline(offline) {
    $('#offline-banner').hidden = !offline;
    if (offline) setAiStatus('offline', 'Server offline');
    else if ($('#ai-status').dataset.state === 'offline') setAiAvailability(state.meta.ai_enabled, state.meta.ai_problem_code, state.meta.ai_problem);
}

// ==========================================================================
// Navigation
// ==========================================================================

function initNavigation() {
    // Only "#/page" hashes are routes; others (like the skip link's #main) are in-page anchors.
    window.addEventListener('hashchange', () => { if (location.hash.startsWith('#/')) route(); });
    $('.skip-link').addEventListener('click', event => {
        event.preventDefault();
        $('.page:not([hidden]) h1').focus();
    });

    const toggle = $('#nav-toggle');
    toggle.addEventListener('click', () => setNavOpen(toggle.getAttribute('aria-expanded') !== 'true'));
    $('#nav-backdrop').addEventListener('click', () => setNavOpen(false));
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && $('#sidebar').classList.contains('open')) {
            setNavOpen(false);
            toggle.focus();
        }
    });
}

function setNavOpen(open) {
    $('#sidebar').classList.toggle('open', open);
    $('#nav-backdrop').classList.toggle('open', open);
    $('#nav-toggle').setAttribute('aria-expanded', String(open));
    $('#nav-toggle').setAttribute('aria-label', open ? 'Close navigation' : 'Open navigation');
    // While the drawer covers the page, keep keyboard and screen reader focus out of it
    $('#main').inert = open;
    if (open) $('#sidebar .nav-link[aria-current="page"]')?.focus();
}

function currentRoute() {
    const name = location.hash.replace(/^#\/?/, '');
    return ROUTES.includes(name) ? name : 'dashboard';
}

function navigate(name) {
    if (currentRoute() === name && location.hash) route();
    else location.hash = `#/${name}`;
}

function route() {
    const name = currentRoute();

    $$('.page').forEach(page => { page.hidden = page.id !== `page-${name}`; });
    $$('.nav-link[data-route]').forEach(link => {
        if (link.dataset.route === name) link.setAttribute('aria-current', 'page');
        else link.removeAttribute('aria-current');
    });

    const page = $(`#page-${name}`);
    document.title = `${page.dataset.title} · JobTrack`;
    setNavOpen(false);

    // Move focus to the new page's heading so screen reader and keyboard users
    // land on the content, but not on first load, where the browser default is right.
    if (!state.firstRoute) {
        $('h1', page).focus();
        window.scrollTo(0, 0);
    }
    state.firstRoute = false;

    const loaders = {
        dashboard: loadDashboard,
        jobs: loadJobs,
        resumes: loadResumes,
        ats: loadAtsOptions,
        'cover-letter': loadCoverLetterOptions,
        settings: loadSettings,
    };
    loaders[name]();
}

// ==========================================================================
// Theme
// ==========================================================================

function initTheme() {
    const button = $('#theme-toggle');
    const render = () => {
        const dark = document.documentElement.dataset.theme === 'dark';
        button.setAttribute('aria-pressed', String(dark));
        $('use', button).setAttribute('href', dark ? '#i-sun' : '#i-moon');
    };
    button.addEventListener('click', () => {
        const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
        document.documentElement.dataset.theme = next;
        try { localStorage.setItem('jobtrack-theme', next); } catch (e) { /* private mode */ }
        render();
    });
    render();
}

// ==========================================================================
// AI availability
// ==========================================================================

function setAiStatus(stateName, text) {
    const status = $('#ai-status');
    status.dataset.state = stateName;
    status.textContent = text;
}

// The server's explanation of why the AI features are off, or null to keep the
// page's own wording. A missing key keeps the page's wording, which says where
// to add one; anything else (such as an unsupported model) is shown as sent.
function aiProblemText(problemCode, problem) {
    return problemCode && problemCode !== 'no_key' && problem ? problem : null;
}

function setAiAvailability(enabled, problemCode = null, problem = null) {
    state.meta.ai_enabled = enabled;
    state.meta.ai_problem_code = enabled ? null : problemCode;
    state.meta.ai_problem = enabled ? null : problem;
    setAiStatus(enabled ? 'on' : 'off', enabled ? 'AI features on' : 'AI features off');
    $$('[data-ai-banner]').forEach(banner => { banner.hidden = enabled; });
    // Each AI-off message holds the page's own wording (data-ai-default) and a
    // part for the server's reason (data-ai-reason). Only the text slot inside
    // the latter (data-ai-problem) is written, as text, so links stay intact.
    const reason = enabled ? null : aiProblemText(problemCode, problem);
    $$('[data-ai-off]').forEach(message => {
        $('[data-ai-default]', message).hidden = Boolean(reason);
        $('[data-ai-reason]', message).hidden = !reason;
        $('[data-ai-problem]', message).textContent = reason || '';
    });
    $$('[data-ai-action]').forEach(button => { button.disabled = !enabled; });
    // Without AI the URL import can't work: say where to turn it on instead of showing a dead field
    $$('#import-box .label, #import-box .import-row, #job-import-hint').forEach(element => { element.hidden = !enabled; });
    $('#job-import-off').hidden = enabled;
}

// ==========================================================================
// Global click actions
// ==========================================================================

function onActionClick(event) {
    const target = event.target.closest('[data-action]');
    if (target?.tagName === 'A') event.preventDefault();
    if (!target) return;
    const id = Number(target.dataset.id);

    const actions = {
        'add-job': () => openJobForm(null, target),
        'open-job': () => openDetails(id, target),
        'edit-job': () => openJobForm(id, target),
        'delete-job': () => deleteJob(id, target),
        'clear-filters': clearJobFilters,
        'edit-current-job': editCurrentJob,
        'delete-current-job': () => deleteJob(state.detailsJob.id, target),
        'delete-interview': () => deleteInterview(id),
        'delete-contact': () => deleteContact(id),
        'job-to-ats': () => sendJobToTool('ats', id),
        'job-to-cl': () => sendJobToTool('cover-letter', id),
        'import-url': importFromUrl,
        'view-resume': () => viewResume(id, target),
        'resume-to-ats': () => sendResumeToTool('ats', id),
        'resume-to-cl': () => sendResumeToTool('cover-letter', id),
        'delete-resume': () => deleteResume(id, target),
        'copy-content': () => copyText($('#content-text').textContent),
        'copy-letter': () => copyText($('#cl-output').value),
        'download-letter': downloadLetter,
        'hide-welcome': hideWelcome,
        'go-settings': goToSettingsFromJobForm,
        'remove-api-key': removeApiKey,
        'open-data-folder': openDataFolder,
        'copy-data-folder': () => copyText($('#settings-data-folder').textContent),
    };
    actions[target.dataset.action]?.();
}

// ==========================================================================
// Dashboard
// ==========================================================================

async function loadDashboard() {
    try {
        const [stats, jobs, interviews] = await Promise.all([
            api('/api/stats'),
            api('/api/jobs'),
            api(`/api/interviews?scheduled_from=${encodeURIComponent(localIsoNow())}`),
        ]);
        state.jobs = jobs;

        const welcomeShown = renderWelcome(stats);
        const empty = stats.total_jobs === 0;
        // A brand-new install shows only the checklist; once it's hidden, the empty dashboard explains itself
        $('#dashboard-content').hidden = empty && welcomeShown;

        const count = stages => stages.reduce((sum, stage) => sum + (stats.by_status[stage] || 0), 0);
        const open = jobs.filter(job => !isClosed(job.status)).length;
        const upcoming = interviews.filter(interview => interview.outcome === 'pending');

        $('#stat-total').textContent = stats.total_jobs;
        $('#stat-total-hint').textContent = `${open} still open`;
        $('#stat-active').textContent = count(IN_PROGRESS_STAGES);
        $('#stat-interviews').textContent = upcoming.length;
        $('#stat-offers').textContent = count(OFFER_STAGES);
        $('#stat-offers-hint').textContent = stats.by_status.accepted ? `${stats.by_status.accepted} accepted` : 'Awaiting your decision';

        renderUpcoming(upcoming.slice(0, 5));
        renderFunnel(stats.funnel || []);
        renderRecent(jobs.slice(0, 5));
    } catch (error) {
        toast(`Couldn't load the dashboard: ${error.message}`, 'error');
    }
}

/** Show the first-start checklist until the user has a job they applied to, or hides it. Returns whether it shows. */
function renderWelcome(stats) {
    const steps = {
        job: stats.total_jobs > 0,
        applied: ((stats.funnel || [])[0]?.count || 0) > 0,
        ai: state.meta.ai_enabled,
    };
    Object.entries(steps).forEach(([step, done]) => {
        const item = $(`#welcome [data-step="${step}"]`);
        item.classList.toggle('done', done);
        $('.step-state', item).textContent = done ? '(done)' : '(to do)';
    });
    let dismissed = false;
    try { dismissed = localStorage.getItem(WELCOME_HIDDEN_KEY) === 'yes'; } catch (e) { /* private mode */ }
    const show = !(steps.job && steps.applied) && !dismissed;
    $('#welcome').hidden = !show;
    return show;
}

function hideWelcome() {
    try { localStorage.setItem(WELCOME_HIDDEN_KEY, 'yes'); } catch (e) { /* private mode */ }
    $('#welcome').hidden = true;
    $('#dashboard-content').hidden = false;
    toast('Checklist hidden. You can find everything in the menu.', 'info');
    $('#h-dashboard').focus();
}

function renderUpcoming(interviews) {
    const list = $('#upcoming-interviews');
    if (interviews.length === 0) {
        list.innerHTML = `<li class="empty">
            <p class="empty-title">No interviews scheduled</p>
            <p>Log one from a job's details and it will show up here.</p>
        </li>`;
        return;
    }
    list.innerHTML = interviews.map(interview => {
        const date = parseDate(interview.interview_date);
        return `<li>
            <button type="button" class="item-row" data-action="open-job" data-id="${interview.job_id}">
                <span class="date-chip" aria-hidden="true">
                    <span class="m">${date.toLocaleDateString(undefined, { month: 'short' })}</span>
                    <span class="d">${date.getDate()}</span>
                </span>
                <span class="item-main">
                    <span class="item-title">${esc(interview.company)}</span>
                    <span class="item-sub">${esc(labelFor(state.meta.interview_types, interview.interview_type))} · ${esc(interview.position)}</span>
                </span>
                <span class="item-aside">${esc(formatDateTime(interview.interview_date))}</span>
            </button>
        </li>`;
    }).join('');
}

function renderFunnel(steps) {
    const top = Math.max(1, ...steps.map(step => step.count));
    $('#funnel-steps').innerHTML = steps.map(step => {
        const share = step.conversion === null ? '' : `, ${Math.round(step.conversion * 100)}% of the previous step`;
        return `<li>
            <div class="funnel-head">
                <span class="funnel-label">${esc(step.label)}</span>
                <span class="funnel-num">${step.count}${share ? `<span aria-hidden="true"> · ${Math.round(step.conversion * 100)}%</span><span class="visually-hidden">${share}</span>` : ''}</span>
            </div>
            <div class="funnel-track" aria-hidden="true"><div class="funnel-bar" style="width: ${(step.count / top) * 100}%"></div></div>
        </li>`;
    }).join('');
}

function renderRecent(jobs) {
    $('#recent-jobs').innerHTML = jobs.map(job => `<li>
        <button type="button" class="item-row" data-action="open-job" data-id="${job.id}">
            <span class="item-main">
                <span class="item-title">${esc(job.company)}</span>
                <span class="item-sub">${esc(job.position)}${job.location ? ` · ${esc(job.location)}` : ''}</span>
            </span>
            ${stageBadge(job.status)}
            <span class="item-aside">${esc(formatDate(job.date_added))}</span>
        </button>
    </li>`).join('');
}

// ==========================================================================
// Jobs list
// ==========================================================================

function initJobsPage() {
    $('#jobs-search').addEventListener('input', renderJobs);
    $('#jobs-filter').addEventListener('change', renderJobs);

    // Status changes straight from the table
    $('#jobs-list').addEventListener('change', event => {
        const select = event.target.closest('select[data-status-for]');
        if (select) changeStatus(Number(select.dataset.statusFor), select.value, select);
    });
}

async function loadJobs() {
    const tbody = $('#jobs-list');
    if (state.jobs.length === 0) tbody.innerHTML = '<tr><td colspan="7" class="empty-cell"><p class="empty">Loading…</p></td></tr>';
    try {
        state.jobs = await api('/api/jobs');
        renderJobFilterOptions();
        renderJobs();
    } catch (error) {
        tbody.innerHTML = `<tr><td colspan="7" class="empty-cell"><div class="empty"><p class="empty-title">Couldn't load your jobs</p><p>${esc(error.message)}</p></div></td></tr>`;
    }
}

function renderJobFilterOptions() {
    const select = $('#jobs-filter');
    const current = select.value || 'all';
    const counts = {};
    state.jobs.forEach(job => { counts[job.status] = (counts[job.status] || 0) + 1; });
    const open = state.jobs.filter(job => !isClosed(job.status)).length;

    select.innerHTML = `
        <option value="all">All statuses (${state.jobs.length})</option>
        <option value="open">Open (${open})</option>
        <option value="closed">Closed (${state.jobs.length - open})</option>
        <optgroup label="Status">
            ${state.meta.stages.map(stage => `<option value="${esc(stage.value)}">${esc(stage.label)} (${counts[stage.value] || 0})</option>`).join('')}
        </optgroup>`;
    select.value = [...select.options].some(option => option.value === current) ? current : 'all';
}

function filteredJobs() {
    const query = $('#jobs-search').value.trim().toLowerCase();
    const filter = $('#jobs-filter').value || 'all';
    return state.jobs.filter(job => {
        if (filter === 'open' && isClosed(job.status)) return false;
        if (filter === 'closed' && !isClosed(job.status)) return false;
        if (!['all', 'open', 'closed'].includes(filter) && job.status !== filter) return false;
        if (!query) return true;
        return [job.company, job.position, job.location].some(value => (value || '').toLowerCase().includes(query));
    });
}

function renderJobs() {
    const tbody = $('#jobs-list');
    const jobs = filteredJobs();
    const filtering = jobs.length !== state.jobs.length;

    $('#jobs-count').textContent = state.jobs.length === 0 ? '' : filtering
        ? `Showing ${jobs.length} of ${state.jobs.length} jobs`
        : `${state.jobs.length} ${state.jobs.length === 1 ? 'job' : 'jobs'}`;

    if (state.jobs.length === 0) {
        tbody.innerHTML = `<tr><td colspan="7" class="empty-cell"><div class="empty">
            <svg class="icon" aria-hidden="true"><use href="#i-briefcase"/></svg>
            <p class="empty-title">No jobs yet</p>
            <p>Add the roles you're applying to and track each one from wishlist to offer.</p>
            <div class="btn-row"><button type="button" class="btn btn-primary" data-action="add-job">Add your first job</button></div>
        </div></td></tr>`;
        return;
    }
    if (jobs.length === 0) {
        tbody.innerHTML = `<tr><td colspan="7" class="empty-cell"><div class="empty">
            <p class="empty-title">No jobs match these filters</p>
            <div class="btn-row"><button type="button" class="btn btn-secondary" data-action="clear-filters">Clear filters</button></div>
        </div></td></tr>`;
        return;
    }

    tbody.innerHTML = jobs.map(job => {
        const name = jobName(job);
        return `<tr>
            <td class="primary-cell">
                <button type="button" class="link-button" data-action="open-job" data-id="${job.id}" aria-label="${esc(job.company)}, ${esc(job.position)}: open details">${esc(job.company)}</button>
                <div class="cell-sub">${esc(job.position)}${job.job_description ? ' <span class="tag-muted"><abbr title="Job description">JD</abbr> saved</span>' : ''}</div>
            </td>
            <td data-label="Location" class="muted">${esc(job.location || '—')}</td>
            <td data-label="Salary" class="nowrap">${esc(formatSalary(job.salary_min, job.salary_max))}</td>
            <td data-label="Status">
                <select class="status-select status-${cssToken(job.status)}" data-status-for="${job.id}" aria-label="Status of ${esc(name)}">${stageOptions(job.status)}</select>
            </td>
            <td data-label="Applied" class="nowrap muted">${dateCell(job.date_applied)}</td>
            <td data-label="Added" class="nowrap muted">${dateCell(job.date_added)}</td>
            <td class="actions">
                <div class="btn-row">
                    <button type="button" class="btn btn-ghost btn-icon btn-sm" data-action="edit-job" data-id="${job.id}" aria-label="Edit ${esc(name)}" title="Edit">
                        <svg class="icon icon-sm" aria-hidden="true"><use href="#i-edit"/></svg>
                    </button>
                    <button type="button" class="btn btn-danger-ghost btn-icon btn-sm" data-action="delete-job" data-id="${job.id}" aria-label="Delete ${esc(name)}" title="Delete">
                        <svg class="icon icon-sm" aria-hidden="true"><use href="#i-trash"/></svg>
                    </button>
                </div>
            </td>
        </tr>`;
    }).join('');
}

function clearJobFilters() {
    $('#jobs-search').value = '';
    $('#jobs-filter').value = 'all';
    renderJobs();
    $('#jobs-search').focus();
}

async function changeStatus(jobId, status, select) {
    const job = state.jobs.find(item => item.id === jobId) || state.detailsJob;
    try {
        const updated = await api(`/api/jobs/${jobId}`, 'PUT', { status });
        replaceJob(updated);
        toast(`${jobName(updated)} moved to ${labelFor(state.meta.stages, status)}`, 'success');
    } catch (error) {
        toast(`Couldn't change the status: ${error.message}`, 'error');
        if (select && job) select.value = job.status;
    }

    // Re-render, keeping keyboard focus on the select the user was using
    const hadFocus = document.activeElement === select;
    const fromDetails = select?.id === 'details-status';
    if (!$('#page-jobs').hidden) {
        renderJobFilterOptions();
        renderJobs();
        if (hadFocus && !fromDetails) $(`#jobs-list select[data-status-for="${jobId}"]`)?.focus();
    } else {
        refreshCurrentPage();
    }
    if (state.detailsJob?.id === jobId) {
        renderDetailsMeta();
        await loadTimeline();
        if (hadFocus && fromDetails) $('#details-status')?.focus();
    }
}

function replaceJob(updated) {
    const index = state.jobs.findIndex(job => job.id === updated.id);
    if (index >= 0) state.jobs[index] = updated;
    if (state.detailsJob?.id === updated.id) state.detailsJob = updated;
}

async function deleteJob(jobId, opener) {
    const job = state.jobs.find(item => item.id === jobId) || state.detailsJob;
    const ok = await confirmDialog({
        title: 'Delete this job?',
        message: `${jobName(job)} will be deleted, with its interviews, contacts and status history. This can't be undone.`,
        confirm: 'Delete job',
    });
    if (!ok) return opener?.focus();

    try {
        await api(`/api/jobs/${jobId}`, 'DELETE');
        state.jobs = state.jobs.filter(item => item.id !== jobId);
        if (state.detailsJob?.id === jobId) closeDialog('details-dialog', false);
        toast(`Deleted ${jobName(job)}`, 'success');
        refreshCurrentPage();
        // The row is gone: put focus somewhere predictable
        $(`#${$('.page:not([hidden])').id} h1`).focus();
    } catch (error) {
        toast(`Couldn't delete the job: ${error.message}`, 'error');
    }
}

function refreshCurrentPage() {
    const name = currentRoute();
    if (name === 'dashboard') loadDashboard();
    if (name === 'jobs') loadJobs();
}

// ==========================================================================
// Add / edit job
// ==========================================================================

let jobFormDirty = false;

function initJobForm() {
    const form = $('#job-form');
    form.addEventListener('submit', event => { event.preventDefault(); saveJob(); });
    form.addEventListener('input', () => { jobFormDirty = true; });
    $('#job-import-url').addEventListener('keydown', event => {
        if (event.key === 'Enter') { event.preventDefault(); importFromUrl(); }
    });

    // Ask before throwing away typed-in changes
    const dialog = $('#job-dialog');
    dialog.addEventListener('cancel', async event => {
        if (!jobFormDirty) return;
        event.preventDefault();
        if (await confirmDialog({ title: 'Discard changes?', message: "The changes you made to this job haven't been saved.", confirm: 'Discard' })) {
            closeDialog('job-dialog');
        }
    });
}

async function goToSettingsFromJobForm() {
    if (jobFormDirty && !await confirmDialog({ title: 'Discard changes?', message: "The job you started hasn't been saved.", confirm: 'Discard and open Settings' })) return;
    jobFormDirty = false;
    closeDialog('job-dialog', false);
    navigate('settings');
}

async function openJobForm(jobId, opener) {
    const form = $('#job-form');
    form.reset();
    clearErrors(form);
    $('#job-id').value = '';

    let job = null;
    if (jobId) {
        try {
            job = await api(`/api/jobs/${jobId}`);
        } catch (error) {
            return toast(`Couldn't open the job: ${error.message}`, 'error');
        }
    }

    $('#job-dialog-title').textContent = job ? `Edit ${jobName(job)}` : 'Add job';
    $('#save-job-btn').textContent = job ? 'Save changes' : 'Save job';
    $('#import-box').hidden = Boolean(job);
    $('#job-status').innerHTML = stageOptions(job ? job.status : 'wishlist');

    if (job) {
        $('#job-id').value = job.id;
        setValues({
            'job-company': job.company,
            'job-position': job.position,
            'job-location': job.location,
            'job-salary-min': job.salary_min,
            'job-salary-max': job.salary_max,
            'job-url': job.job_url,
            'job-date-applied': job.date_applied,
            'job-description': job.job_description,
            'job-notes': job.notes,
        });
    }
    form.dataset.loadedDateApplied = job?.date_applied || '';
    jobFormDirty = false;

    openDialog('job-dialog', opener);
    (job ? $('#job-company') : state.meta.ai_enabled ? $('#job-import-url') : $('#job-company')).focus();
}

async function importFromUrl() {
    const input = $('#job-import-url');
    const url = input.value.trim();
    clearErrors($('#import-box'));
    if (!url || !input.checkValidity()) {
        toast('Enter the full address of the job posting, starting with https://', 'error');
        return input.focus();
    }

    const button = $('#import-btn');
    setBusy(button, true, 'Reading posting…');
    try {
        const data = await api('/api/ats/extract-from-url', 'POST', { url });
        const filled = setValues({
            'job-company': data.company,
            'job-position': data.position,
            'job-location': data.location,
            'job-salary-min': data.salary_min,
            'job-salary-max': data.salary_max,
            'job-description': data.job_description,
        }, { onlyIfPresent: true });
        $('#job-url').value = url;
        jobFormDirty = true;
        toast(filled ? `Filled in ${filled} ${filled === 1 ? 'field' : 'fields'} from the posting. Check them before saving.` : 'Nothing could be read from that page. Fill in the details yourself.', filled ? 'success' : 'info');
        $('#job-company').focus();
    } catch (error) {
        toast(`Couldn't import the posting: ${error.message}`, 'error');
        input.focus();
    } finally {
        setBusy(button, false);
    }
}

async function saveJob() {
    const form = $('#job-form');
    clearErrors(form);

    const company = $('#job-company').value.trim();
    const position = $('#job-position').value.trim();
    const salaryMin = numberOrNull($('#job-salary-min').value);
    const salaryMax = numberOrNull($('#job-salary-max').value);
    const url = $('#job-url');

    const errors = [];
    if (!company) errors.push(['job-company', 'Enter the company name.']);
    if (!position) errors.push(['job-position', 'Enter the position.']);
    if (salaryMin !== null && salaryMax !== null && salaryMax < salaryMin) errors.push(['job-salary-max', 'Must be at least the "from" amount.']);
    if (url.value.trim() && !url.checkValidity()) errors.push(['job-url', 'Enter a full address, starting with https://']);
    if (showErrors(errors)) return;

    const id = $('#job-id').value;
    const data = {
        company,
        position,
        location: $('#job-location').value.trim() || null,
        job_url: url.value.trim() || null,
        salary_min: salaryMin,
        salary_max: salaryMax,
        notes: $('#job-notes').value.trim() || null,
        job_description: $('#job-description').value.trim() || null,
    };

    // A status saved before the list was validated can't be sent back; leave it untouched
    const status = $('#job-status').value;
    if (isKnownStage(status)) data.status = status;

    // Send the applied date only when the user changed it, so the server can
    // still fill it in when the status leaves Wishlist.
    const dateApplied = $('#job-date-applied').value;
    if (dateApplied !== form.dataset.loadedDateApplied) data.date_applied = dateApplied || null;

    const button = $('#save-job-btn');
    setBusy(button, true, 'Saving…');
    try {
        const saved = await api(id ? `/api/jobs/${id}` : '/api/jobs', id ? 'PUT' : 'POST', data);
        jobFormDirty = false;
        // When the edit started from the details dialog, its close handler reopens it
        closeDialog('job-dialog', !state.reopenDetailsAfterEdit);
        toast(id ? `Saved changes to ${jobName(saved)}` : `Added ${jobName(saved)}`, 'success');
        refreshCurrentPage();
    } catch (error) {
        toast(`Couldn't save the job: ${error.message}`, 'error');
    } finally {
        setBusy(button, false);
    }
}

// ==========================================================================
// Job details: interviews, contacts, history
// ==========================================================================

function initDetails() {
    $('#interview-form').addEventListener('submit', event => { event.preventDefault(); addInterview(); });
    $('#contact-form').addEventListener('submit', event => { event.preventDefault(); addContact(); });

    $('#details-interviews').addEventListener('change', event => {
        const select = event.target.closest('select[data-outcome-for]');
        if (select) updateOutcome(Number(select.dataset.outcomeFor), select.value, select);
    });
    $('#details-meta').addEventListener('change', event => {
        if (event.target.id === 'details-status') changeStatus(state.detailsJob.id, event.target.value, event.target);
    });
    $('#details-dialog').addEventListener('close', () => {
        if (!state.reopenDetailsAfterEdit) state.detailsJob = null;
    });
}

async function openDetails(jobId, opener) {
    try {
        state.detailsJob = await api(`/api/jobs/${jobId}`);
    } catch (error) {
        return toast(`Couldn't open the job: ${error.message}`, 'error');
    }
    if (opener) state.detailsOpener = opener;
    const job = state.detailsJob;

    $('#details-title').textContent = job.company;
    $('#details-subtitle').textContent = [job.position, job.location].filter(Boolean).join(' · ');
    renderDetailsMeta();

    $('#details-ai').innerHTML = job.job_description ? `
        <button type="button" class="btn btn-secondary btn-sm" data-action="job-to-ats" data-id="${job.id}" ${state.meta.ai_enabled ? '' : 'disabled'}>
            <svg class="icon icon-sm" aria-hidden="true"><use href="#i-target"/></svg>Check resume match
        </button>
        <button type="button" class="btn btn-secondary btn-sm" data-action="job-to-cl" data-id="${job.id}" ${state.meta.ai_enabled ? '' : 'disabled'}>
            <svg class="icon icon-sm" aria-hidden="true"><use href="#i-pen"/></svg>Write cover letter
        </button>` : '';

    $('#details-notes-section').hidden = !job.notes;
    $('#details-notes').textContent = job.notes || '';
    $('#details-jd-section').hidden = !job.job_description;
    $('#details-jd').textContent = job.job_description || '';
    $('#details-jd-section details').open = false;

    $('#interview-type').innerHTML = optionTags(state.meta.interview_types);
    $('#interview-form').reset();
    $('#contact-form').reset();

    try {
        await Promise.all([loadInterviews(), loadContacts(), loadTimeline()]);
    } catch (error) {
        toast(`Some details couldn't be loaded: ${error.message}`, 'error');
    }
    if (!$('#details-dialog').open) openDialog('details-dialog', state.detailsOpener);
}

function renderDetailsMeta() {
    const job = state.detailsJob;
    $('#details-meta').innerHTML = `
        <div class="field">
            <label class="label" for="details-status">Status</label>
            <select class="status-select status-${cssToken(job.status)}" id="details-status">${stageOptions(job.status)}</select>
        </div>
        <span>Added ${esc(formatDate(job.date_added))}</span>
        <span>${job.date_applied ? `Applied ${esc(formatDate(job.date_applied))}` : 'Not applied yet'}</span>
        ${job.salary_min || job.salary_max ? `<span>${esc(formatSalary(job.salary_min, job.salary_max))}</span>` : ''}
        ${safeUrl(job.job_url) ? `<a href="${esc(job.job_url)}" target="_blank" rel="noopener noreferrer">View posting<span class="visually-hidden"> (opens in a new tab)</span></a>` : ''}`;
}

function editCurrentJob() {
    state.reopenDetailsAfterEdit = true;
    const id = state.detailsJob.id;
    closeDialog('details-dialog', false);
    openJobForm(id, state.detailsOpener);
    // If the edit is cancelled, return to the details instead of the page
    $('#job-dialog').addEventListener('close', function back() {
        $('#job-dialog').removeEventListener('close', back);
        if (state.reopenDetailsAfterEdit) {
            state.reopenDetailsAfterEdit = false;
            openDetails(id);
        }
    });
}

async function loadInterviews() {
    const interviews = await api(`/api/jobs/${state.detailsJob.id}/interviews`);
    $('#details-interview-count').textContent = interviews.length ? `(${interviews.length})` : '';
    const tbody = $('#details-interviews');

    if (interviews.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="empty-cell"><p class="empty">No interviews logged yet. Add the first one below.</p></td></tr>';
        return;
    }
    tbody.innerHTML = interviews.map(interview => {
        const what = `${labelFor(state.meta.interview_types, interview.interview_type)} interview on ${formatDateTime(interview.interview_date)}`;
        return `<tr>
            <td data-label="When" class="nowrap">${esc(formatDateTime(interview.interview_date))}</td>
            <td data-label="Type">${esc(labelFor(state.meta.interview_types, interview.interview_type))}</td>
            <td data-label="Outcome">
                <select class="status-select outcome-${cssToken(interview.outcome)}" data-outcome-for="${interview.id}" aria-label="Outcome of ${esc(what)}">${optionTags(state.meta.interview_outcomes, interview.outcome)}</select>
            </td>
            <td data-label="Notes" class="muted">${esc(interview.notes || '—')}</td>
            <td class="actions">
                <button type="button" class="btn btn-danger-ghost btn-icon btn-sm" data-action="delete-interview" data-id="${interview.id}" aria-label="Delete ${esc(what)}" title="Delete">
                    <svg class="icon icon-sm" aria-hidden="true"><use href="#i-trash"/></svg>
                </button>
            </td>
        </tr>`;
    }).join('');
}

async function addInterview() {
    const date = $('#interview-date');
    if (!date.value) {
        toast('Choose the date and time of the interview', 'error');
        return date.focus();
    }
    const ok = await detailsChange(loadInterviews, 'Interview added', () => api(`/api/jobs/${state.detailsJob.id}/interviews`, 'POST', {
        interview_date: date.value,
        interview_type: $('#interview-type').value,
        notes: $('#interview-notes').value.trim() || null,
    }));
    if (ok) { $('#interview-form').reset(); date.focus(); }
}

async function updateOutcome(interviewId, outcome, select) {
    await detailsChange(loadInterviews, `Outcome set to ${labelFor(state.meta.interview_outcomes, outcome)}`, () => api(`/api/interviews/${interviewId}`, 'PUT', { outcome }));
    $(`#details-interviews select[data-outcome-for="${interviewId}"]`)?.focus();
}

async function deleteInterview(interviewId) {
    if (!await confirmDialog({ title: 'Delete this interview?', message: "It will be removed from this job's history.", confirm: 'Delete interview' })) return;
    await detailsChange(loadInterviews, 'Interview deleted', () => api(`/api/interviews/${interviewId}`, 'DELETE'));
    $('#h-details-interviews').scrollIntoView({ block: 'nearest' });
    $('#interview-date').focus();
}

async function loadTimeline() {
    const history = await api(`/api/jobs/${state.detailsJob.id}/history`);
    $('#details-timeline').innerHTML = history.length ? history.slice().reverse().map(change => `<li>
        <time class="timeline-date" datetime="${esc(change.changed_at)}">${esc(formatDateTime(change.changed_at))}</time>
        ${change.from_status ? `${stageBadge(change.from_status)} <span aria-hidden="true">→</span><span class="visually-hidden">to</span>` : '<span class="visually-hidden">Created as</span>'}
        ${stageBadge(change.to_status)}
    </li>`).join('') : '<li class="muted">No changes recorded.</li>';
}

async function loadContacts() {
    const contacts = await api(`/api/jobs/${state.detailsJob.id}/contacts`);
    $('#details-contact-count').textContent = contacts.length ? `(${contacts.length})` : '';
    const tbody = $('#details-contacts');

    if (contacts.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="empty-cell"><p class="empty">No contacts yet. Add the recruiter or hiring manager below.</p></td></tr>';
        return;
    }
    tbody.innerHTML = contacts.map(contact => `<tr>
        <td data-label="Name"><strong>${esc(contact.name)}</strong></td>
        <td data-label="Role" class="muted">${esc(contact.role || '—')}</td>
        <td data-label="Email">${contact.email ? `<a href="mailto:${esc(contact.email)}">${esc(contact.email)}</a>` : '—'}</td>
        <td data-label="Phone">${contact.phone ? `<a href="tel:${esc(contact.phone.replace(/[^\d+]/g, ''))}">${esc(contact.phone)}</a>` : '—'}</td>
        <td class="actions">
            <button type="button" class="btn btn-danger-ghost btn-icon btn-sm" data-action="delete-contact" data-id="${contact.id}" aria-label="Delete contact ${esc(contact.name)}" title="Delete">
                <svg class="icon icon-sm" aria-hidden="true"><use href="#i-trash"/></svg>
            </button>
        </td>
    </tr>`).join('');
}

async function addContact() {
    const name = $('#contact-name');
    const email = $('#contact-email');
    if (!name.value.trim()) {
        toast("Enter the contact's name", 'error');
        return name.focus();
    }
    if (email.value && !email.checkValidity()) {
        toast('That email address looks incomplete', 'error');
        return email.focus();
    }
    const ok = await detailsChange(loadContacts, 'Contact added', () => api(`/api/jobs/${state.detailsJob.id}/contacts`, 'POST', {
        name: name.value.trim(),
        role: $('#contact-role').value.trim() || null,
        email: email.value.trim() || null,
        phone: $('#contact-phone').value.trim() || null,
    }));
    if (ok) { $('#contact-form').reset(); name.focus(); }
}

async function deleteContact(contactId) {
    if (!await confirmDialog({ title: 'Delete this contact?', message: 'Their details will be removed from this job.', confirm: 'Delete contact' })) return;
    await detailsChange(loadContacts, 'Contact deleted', () => api(`/api/contacts/${contactId}`, 'DELETE'));
    $('#contact-name').focus();
}

/** Run a change from the details dialog, then refresh the affected list. Returns whether it worked. */
async function detailsChange(reload, successMessage, request) {
    let ok = false;
    try {
        await request();
        toast(successMessage, 'success');
        ok = true;
        refreshCurrentPage();
    } catch (error) {
        toast(error.message, 'error');
    }
    await reload().catch(() => {});
    return ok;
}

// ==========================================================================
// Resumes
// ==========================================================================

function initResumes() {
    const input = $('#resume-file');
    const zone = $('#dropzone');
    input.addEventListener('change', () => { if (input.files[0]) uploadResume(input.files[0]); });

    ['dragenter', 'dragover'].forEach(name => zone.addEventListener(name, event => {
        event.preventDefault();
        zone.classList.add('drag-over');
    }));
    ['dragleave', 'drop'].forEach(name => zone.addEventListener(name, event => {
        event.preventDefault();
        zone.classList.remove('drag-over');
    }));
    zone.addEventListener('drop', event => {
        const file = event.dataTransfer.files[0];
        if (file) uploadResume(file);
    });
}

async function loadResumes() {
    try {
        state.resumes = await api('/api/resumes');
    } catch (error) {
        $('#resumes-list').innerHTML = `<tr><td colspan="5" class="empty-cell"><div class="empty"><p class="empty-title">Couldn't load your resumes</p><p>${esc(error.message)}</p></div></td></tr>`;
        return;
    }
    const tbody = $('#resumes-list');
    if (state.resumes.length === 0) {
        tbody.innerHTML = `<tr><td colspan="5" class="empty-cell"><div class="empty">
            <p class="empty-title">No resumes yet</p>
            <p>Upload one above to use it in Resume match and Cover letter.</p>
        </div></td></tr>`;
        return;
    }
    tbody.innerHTML = state.resumes.map(resume => `<tr>
        <td class="primary-cell"><button type="button" class="link-button" data-action="view-resume" data-id="${resume.id}" aria-label="${esc(resume.filename)}: view text">${esc(resume.filename)}</button></td>
        <td data-label="Type">${typeBadge(resume.file_type)}</td>
        <td data-label="Uploaded" class="nowrap muted">${dateCell(resume.upload_date)}</td>
        <td data-label="Last match" class="muted">${resume.ats_score === null || resume.ats_score === undefined ? '—' : `${resume.ats_score} / 100`}</td>
        <td class="actions">
            <div class="btn-row">
                <button type="button" class="btn btn-secondary btn-sm" data-action="resume-to-ats" data-id="${resume.id}" aria-label="Check match with ${esc(resume.filename)}" ${state.meta.ai_enabled ? '' : 'disabled'}>Check match</button>
                <button type="button" class="btn btn-secondary btn-sm" data-action="resume-to-cl" data-id="${resume.id}" aria-label="Write cover letter with ${esc(resume.filename)}" ${state.meta.ai_enabled ? '' : 'disabled'}>Cover letter</button>
                <button type="button" class="btn btn-danger-ghost btn-icon btn-sm" data-action="delete-resume" data-id="${resume.id}" aria-label="Delete ${esc(resume.filename)}" title="Delete">
                    <svg class="icon icon-sm" aria-hidden="true"><use href="#i-trash"/></svg>
                </button>
            </div>
        </td>
    </tr>`).join('');
}

async function uploadResume(file) {
    const extension = `.${file.name.split('.').pop().toLowerCase()}`;
    if (!['.pdf', '.docx', '.txt'].includes(extension)) {
        return toast(`${file.name} isn't a PDF, DOCX or TXT file`, 'error');
    }
    if (file.size > 10 * 1024 * 1024) {
        return toast(`${file.name} is larger than 10 MB`, 'error');
    }

    const zone = $('#dropzone');
    const title = $('#dropzone-title');
    zone.classList.add('busy');
    zone.setAttribute('aria-busy', 'true');
    title.textContent = `Uploading ${file.name}…`;

    try {
        const form = new FormData();
        form.append('file', file);
        const result = await api('/api/resumes/upload', 'POST', form);
        toast(`Uploaded ${result.filename}. Read ${result.content_length.toLocaleString()} characters of text.`, 'success');
        loadResumes();
    } catch (error) {
        toast(`Couldn't upload ${file.name}: ${error.message}`, 'error');
    } finally {
        zone.classList.remove('busy');
        zone.removeAttribute('aria-busy');
        title.textContent = 'Choose a file or drop it here';
        $('#resume-file').value = '';
    }
}

async function resumeText(id) {
    if (!state.resumeText.has(id)) {
        const data = await api(`/api/resumes/${id}/content`);
        state.resumeText.set(id, data.content || '');
    }
    return state.resumeText.get(id);
}

async function viewResume(id, opener) {
    try {
        const text = await resumeText(id);
        const resume = state.resumes.find(item => item.id === id);
        $('#content-title').textContent = resume ? resume.filename : 'Resume';
        $('#content-text').textContent = text || 'No text could be extracted from this file.';
        openDialog('content-dialog', opener);
    } catch (error) {
        toast(`Couldn't load the resume: ${error.message}`, 'error');
    }
}

async function deleteResume(id, opener) {
    const resume = state.resumes.find(item => item.id === id);
    const ok = await confirmDialog({
        title: 'Delete this resume?',
        message: `${resume.filename} and its stored file will be deleted. This can't be undone.`,
        confirm: 'Delete resume',
    });
    if (!ok) return opener?.focus();
    try {
        await api(`/api/resumes/${id}`, 'DELETE');
        state.resumeText.delete(id);
        toast(`Deleted ${resume.filename}`, 'success');
        await loadResumes();
        $('#h-resumes').focus();
    } catch (error) {
        toast(`Couldn't delete the resume: ${error.message}`, 'error');
    }
}

function sendResumeToTool(tool, resumeId) {
    state.pending = { tool, resumeId };
    navigate(tool);
}

function sendJobToTool(tool, jobId) {
    state.pending = { tool, jobId };
    closeDialog('details-dialog', false);
    navigate(tool);
}

// ==========================================================================
// Shared pickers for the AI tools
// ==========================================================================

async function loadToolOptions() {
    const [jobs, resumes] = await Promise.all([api('/api/jobs/with-descriptions'), api('/api/resumes')]);
    state.jobsWithDescriptions = jobs;
    state.resumes = resumes;

    $$('select[data-job-select]').forEach(select => {
        const current = select.value;
        select.innerHTML = jobs.length
            ? `<option value="">Choose a saved job…</option>${jobs.map(job => `<option value="${job.id}">${esc(job.company)} — ${esc(job.position)}</option>`).join('')}`
            : '<option value="">No saved jobs with a description yet</option>';
        select.disabled = jobs.length === 0;
        select.value = current;
    });
}

function takePending(tool) {
    if (state.pending.tool !== tool) return {};
    const pending = state.pending;
    state.pending = {};
    return pending;
}

function fillFromJob(prefix, jobId) {
    const job = state.jobsWithDescriptions.find(item => item.id === jobId);
    if (!job) return;
    $(`#${prefix}-job-select`).value = String(jobId);
    $(`#${prefix}-job-desc`).value = job.job_description || '';
    const company = $(`#${prefix}-company`);
    if (company) company.value = job.company || '';
}

// ==========================================================================
// Resume match (ATS)
// ==========================================================================

function initAts() {
    $('#ats-form').addEventListener('submit', event => { event.preventDefault(); analyzeAts(); });
    $('#ats-job-select').addEventListener('change', event => {
        if (event.target.value) fillFromJob('ats', Number(event.target.value));
    });
    $('#ats-resume-select').addEventListener('change', event => loadAtsResume(Number(event.target.value)));
}

async function loadAtsOptions() {
    try {
        await loadToolOptions();
    } catch (error) {
        return toast(`Couldn't load your jobs and resumes: ${error.message}`, 'error');
    }
    const select = $('#ats-resume-select');
    const current = select.value;
    select.innerHTML = state.resumes.length
        ? `<option value="">Choose a saved resume…</option>${state.resumes.map(resume => `<option value="${resume.id}">${esc(resume.filename)}</option>`).join('')}`
        : '<option value="">No resumes uploaded yet</option>';
    select.disabled = state.resumes.length === 0;
    select.value = current;

    const pending = takePending('ats');
    if (pending.jobId) fillFromJob('ats', pending.jobId);
    if (pending.resumeId) {
        select.value = String(pending.resumeId);
        await loadAtsResume(pending.resumeId);
    }
}

async function loadAtsResume(id) {
    if (!id) { state.atsLoadedResume = null; return; }
    try {
        const text = await resumeText(id);
        $('#ats-resume').value = text;
        state.atsLoadedResume = { id, text };
    } catch (error) {
        toast(`Couldn't load the resume: ${error.message}`, 'error');
    }
}

async function analyzeAts() {
    const form = $('#ats-form');
    clearErrors(form);
    const jobDescription = $('#ats-job-desc').value.trim();
    const resume = $('#ats-resume').value.trim();
    if (showErrors([
        !jobDescription && ['ats-job-desc', 'Choose a saved job or paste the job description.'],
        !resume && ['ats-resume', 'Choose a saved resume or paste your resume text.'],
    ].filter(Boolean))) return;

    // Only record the score on the saved resume if its text was analyzed unchanged
    const loaded = state.atsLoadedResume;
    const resumeId = loaded && loaded.text.trim() === resume ? loaded.id : null;

    const button = $('button[type="submit"]', form);
    setBusy(button, true, 'Checking match…');
    $('#ats-results').setAttribute('aria-busy', 'true');
    try {
        const result = await api('/api/analyze-ats', 'POST', { resume_text: resume, job_description: jobDescription, resume_id: resumeId });
        renderAtsResults(result);
    } catch (error) {
        toast(`Couldn't check the match: ${error.message}`, 'error');
    } finally {
        setBusy(button, false);
        $('#ats-results').removeAttribute('aria-busy');
    }
}

function renderAtsResults(result) {
    const score = Math.max(0, Math.min(100, Math.round(result.score || 0)));
    const verdict = score >= 75 ? ['good', 'Strong match'] : score >= 50 ? ['fair', 'Partial match'] : ['poor', 'Weak match'];

    $('#ats-placeholder').hidden = true;
    $('#ats-results').hidden = false;
    $('#ats-score').className = `score ${verdict[0]}`;
    $('#ats-score-number').textContent = score;
    $('#ats-verdict').textContent = verdict[1];
    $('#ats-score-text').textContent = `Score ${score} out of 100.`;
    $('#ats-summary').textContent = result.summary || '';

    const arc = $('#ats-score-arc');
    const length = 2 * Math.PI * 50;
    arc.style.strokeDashoffset = String(length);
    requestAnimationFrame(() => { arc.style.strokeDashoffset = String(length * (1 - score / 100)); });

    const keywords = result.missing_keywords || [];
    $('#ats-keywords').innerHTML = keywords.length
        ? keywords.map(keyword => `<li>${esc(keyword)}</li>`).join('')
        : '<li class="muted" style="background:none;color:var(--text-2);padding:0">None. Your resume covers the key terms.</li>';

    const suggestions = result.suggestions || [];
    $('#ats-suggestions').innerHTML = suggestions.length
        ? suggestions.map(suggestion => `<li>${esc(suggestion)}</li>`).join('')
        : '<li>No changes suggested.</li>';

    $('#h-ats-results').focus();
}

// ==========================================================================
// Cover letter
// ==========================================================================

function initCoverLetter() {
    $('#cl-form').addEventListener('submit', event => { event.preventDefault(); generateCoverLetter(); });
    $('#cl-job-select').addEventListener('change', event => {
        if (event.target.value) fillFromJob('cl', Number(event.target.value));
    });
    $('#cl-resume-choices').addEventListener('change', combineSelectedResumes);
}

async function loadCoverLetterOptions() {
    try {
        await loadToolOptions();
    } catch (error) {
        return toast(`Couldn't load your jobs and resumes: ${error.message}`, 'error');
    }

    const container = $('#cl-resume-choices');
    const checked = new Set($$('input:checked', container).map(input => Number(input.value)));
    container.innerHTML = state.resumes.length ? `
        <div class="field">
            <span class="label" id="cl-resume-choices-label">Saved resumes <span class="opt">(tick one or more)</span></span>
            <div class="choice-list" role="group" aria-labelledby="cl-resume-choices-label">
                ${state.resumes.map(resume => `<label class="choice">
                    <input type="checkbox" value="${resume.id}" ${checked.has(resume.id) ? 'checked' : ''}>
                    <span class="choice-title">${esc(resume.filename)}</span>
                    ${typeBadge(resume.file_type)}
                </label>`).join('')}
            </div>
        </div>
        <div class="or-divider" aria-hidden="true">or</div>`
        : '<p class="hint" style="margin-bottom: 1rem;">No resumes uploaded yet. <a href="#/resumes">Upload one</a>, or paste your resume below.</p>';

    const pending = takePending('cover-letter');
    if (pending.jobId) fillFromJob('cl', pending.jobId);
    if (pending.resumeId) {
        const box = $(`input[value="${pending.resumeId}"]`, container);
        if (box) { box.checked = true; combineSelectedResumes(); }
    }
}

async function combineSelectedResumes() {
    const ids = $$('#cl-resume-choices input:checked').map(input => Number(input.value));
    try {
        const texts = await Promise.all(ids.map(resumeText));
        $('#cl-resume').value = ids.length === 1 ? texts[0] : ids.map((id, index) => {
            const resume = state.resumes.find(item => item.id === id);
            return `=== ${resume ? resume.filename : `Resume ${id}`} ===\n${texts[index]}`;
        }).join('\n\n');
    } catch (error) {
        toast(`Couldn't load a resume: ${error.message}`, 'error');
    }
}

async function generateCoverLetter() {
    const form = $('#cl-form');
    clearErrors(form);
    const company = $('#cl-company').value.trim();
    const jobDescription = $('#cl-job-desc').value.trim();
    const resume = $('#cl-resume').value.trim();
    if (showErrors([
        !company && ['cl-company', 'Enter the company name.'],
        !jobDescription && ['cl-job-desc', 'Choose a saved job or paste the job description.'],
        !resume && ['cl-resume', 'Tick a saved resume or paste your resume text.'],
    ].filter(Boolean))) return;

    const button = $('button[type="submit"]', form);
    setBusy(button, true, 'Writing…');
    try {
        const result = await api('/api/generate-cover-letter', 'POST', {
            resume_text: resume,
            job_description: jobDescription,
            company_name: company,
            tone: $('input[name="tone"]:checked', form).value,
        });
        $('#cl-placeholder').hidden = true;
        $('#cl-results').hidden = false;
        $('#cl-output').value = result.cover_letter;
        $('#cl-results').dataset.company = company;
        $('#h-cl-results').focus();
    } catch (error) {
        toast(`Couldn't write the cover letter: ${error.message}`, 'error');
    } finally {
        setBusy(button, false);
    }
}

function downloadLetter() {
    const company = $('#cl-results').dataset.company || 'company';
    const blob = new Blob([$('#cl-output').value], { type: 'text/plain;charset=utf-8' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `Cover letter - ${company.replace(/[\\/:*?"<>|]/g, '')}.txt`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

// ==========================================================================
// Settings
// ==========================================================================

function initSettings() {
    $('#api-key-form').addEventListener('submit', event => { event.preventDefault(); saveApiKey(); });
    const reveal = $('#api-key-reveal');
    reveal.addEventListener('click', () => {
        const show = reveal.getAttribute('aria-pressed') !== 'true';
        $('#api-key-input').type = show ? 'text' : 'password';
        reveal.setAttribute('aria-pressed', String(show));
        reveal.setAttribute('aria-label', show ? 'Hide key' : 'Show key');
        reveal.title = show ? 'Hide key' : 'Show key';
    });
}

async function loadSettings() {
    try {
        renderSettings(await api('/api/settings'));
    } catch (error) {
        setText('#settings-ai-text', `Couldn't load settings: ${error.message}`);
    }
    detectDesktop();
}

function renderSettings(settings) {
    const ai = settings.ai;
    setAiAvailability(ai.configured, ai.problem_code, ai.problem);

    $('#settings-ai-status').dataset.state = ai.configured ? 'on' : 'off';
    // A key alone may not be enough (e.g. an unsupported model), so say why they are off.
    setText('#settings-ai-text', ai.configured ? 'The AI features are on'
        : aiProblemText(ai.problem_code, ai.problem) || 'The AI features are off');

    $('#settings-ai-facts').hidden = !ai.source;
    setText('#settings-key-desc', ai.source === 'app'
        ? `Saved in JobTrack, ending in …${ai.key_ending}`
        : 'Set up on this computer outside JobTrack. A key saved here replaces it.');
    setText('#settings-model', ai.model || '—');

    $('#api-key-label').textContent = ai.source === 'app' ? 'Replace the saved key' : 'Anthropic API key';
    $('#api-key-remove-row').hidden = ai.source !== 'app';
    setText('#settings-data-folder', settings.data_folder);
}

async function saveApiKey() {
    const input = $('#api-key-input');
    clearErrors($('#api-key-form'));
    const key = input.value.trim();
    if (!key) return showErrors([['api-key-input', 'Paste your API key first.']]);

    const button = $('#api-key-save');
    setBusy(button, true, 'Checking key…');
    try {
        const result = await api('/api/settings/api-key', 'PUT', { api_key: key });
        input.value = '';
        input.type = 'password';
        $('#api-key-reveal').setAttribute('aria-pressed', 'false');
        renderSettings(result);
        const saved = keySavedToast(result);
        toast(saved.message, saved.type);
    } catch (error) {
        // A rejected key is a problem with what was typed: show it on the field
        showErrors([['api-key-input', error.message]]);
    } finally {
        setBusy(button, false);
    }
}

// What to tell the user after a key was saved. Saving a key does not always
// turn the AI features on (the model may be unsupported), so the message
// follows what the server reports, not just whether the key was accepted.
function keySavedToast(result) {
    if (!result.ai.configured) {
        return { message: `Key saved, but the AI features are still off. ${result.ai.problem || ''}`.trim(), type: 'error' };
    }
    if (!result.verified) {
        return { message: "Key saved, but Anthropic couldn't be reached to check it. Check your internet connection.", type: 'info' };
    }
    return { message: 'Key saved. The AI features are on.', type: 'success' };
}

async function removeApiKey() {
    const ok = await confirmDialog({
        title: 'Remove the saved key?',
        message: 'Resume match, cover letters and job import stop working until you add a key again.',
        confirm: 'Remove key',
    });
    if (!ok) return $('[data-action="remove-api-key"]').focus();
    try {
        renderSettings(await api('/api/settings/api-key', 'DELETE'));
        toast('Saved key removed', 'success');
        $('#api-key-input').focus();
    } catch (error) {
        toast(`Couldn't remove the key: ${error.message}`, 'error');
    }
}

/**
 * "Open data folder" only works in the desktop app, which adds a POST route for it.
 * Asking that address with GET answers 405 where the route exists and 404 where
 * it doesn't, so the button only shows when it can work, without opening anything.
 */
async function detectDesktop() {
    if (state.isDesktop === undefined) {
        try {
            state.isDesktop = (await fetch('/api/desktop/open-data-folder')).status === 405;
        } catch (error) {
            state.isDesktop = false;
        }
    }
    $('#open-folder-btn').hidden = !state.isDesktop;
}

async function openDataFolder() {
    try {
        await api('/api/desktop/open-data-folder', 'POST');
    } catch (error) {
        toast("Couldn't open the folder. Copy its path and open it in your file manager.", 'error');
    }
}

function setText(selector, text) {
    $(selector).textContent = text;
}

// ==========================================================================
// Dialogs
// ==========================================================================

const dialogOpeners = new Map();

function initDialogs() {
    $$('dialog.dialog').forEach(dialog => {
        dialog.addEventListener('click', event => {
            if (event.target.closest('[data-close]')) {
                // Route the close through 'cancel' so unsaved-change checks run
                const cancel = new Event('cancel', { cancelable: true });
                if (dialog.dispatchEvent(cancel)) closeDialog(dialog.id);
                return;
            }
            // Clicking the backdrop closes read-only dialogs, never forms
            if (event.target === dialog && !dialog.querySelector('form.dialog-form')) closeDialog(dialog.id);
        });
        dialog.addEventListener('close', () => {
            const opener = dialogOpeners.get(dialog.id);
            dialogOpeners.delete(dialog.id);
            if (!dialog.dataset.keepFocus) restoreFocus(opener);
            delete dialog.dataset.keepFocus;
        });
    });
}

/**
 * Return focus to the control that opened a dialog. Lists re-render while a
 * dialog is open, so fall back to the same action on the same item, then to
 * the page heading, rather than letting focus drop to the top of the page.
 */
function restoreFocus(opener) {
    if (opener?.isConnected) return opener.focus();
    const { action, id } = opener?.dataset || {};
    const twin = action && $(`.page:not([hidden]) [data-action="${action}"]${id ? `[data-id="${id}"]` : ''}`);
    (twin || $('.page:not([hidden]) h1')).focus();
}

function openDialog(id, opener) {
    const dialog = document.getElementById(id);
    dialogOpeners.set(id, opener || document.activeElement);
    if (!dialog.open) dialog.showModal();
}

/** Close a dialog. Pass restoreFocus=false when another dialog opens right after. */
function closeDialog(id, restoreFocus = true) {
    const dialog = document.getElementById(id);
    if (!dialog.open) return;
    if (!restoreFocus) dialog.dataset.keepFocus = 'true';
    dialog.close();
}

function confirmDialog({ title, message, confirm = 'Delete' }) {
    const dialog = $('#confirm-dialog');
    $('#confirm-title').textContent = title;
    $('#confirm-message').textContent = message;
    $('#confirm-ok').textContent = confirm;

    return new Promise(resolve => {
        const finish = result => {
            $('#confirm-ok').removeEventListener('click', onOk);
            $('#confirm-cancel').removeEventListener('click', onCancel);
            dialog.removeEventListener('close', onClose);
            dialog.dataset.keepFocus = 'true';
            if (dialog.open) dialog.close();
            resolve(result);
        };
        const onOk = () => finish(true);
        const onCancel = () => finish(false);
        const onClose = () => finish(false);
        $('#confirm-ok').addEventListener('click', onOk);
        $('#confirm-cancel').addEventListener('click', onCancel);
        dialog.addEventListener('close', onClose);
        dialog.showModal();
        // Safer default: focus Cancel, not the destructive action
        $('#confirm-cancel').focus();
    });
}

// ==========================================================================
// Feedback
// ==========================================================================

function toast(message, type = 'info') {
    const region = type === 'error' ? $('#toasts-alert') : $('#toasts-polite');
    const item = document.createElement('div');
    item.className = `toast ${type}`;
    item.innerHTML = `<p></p><button type="button" class="btn btn-ghost btn-icon btn-sm" aria-label="Dismiss"><svg class="icon icon-sm" aria-hidden="true"><use href="#i-x"/></svg></button>`;
    $('p', item).textContent = message;
    $('button', item).addEventListener('click', () => item.remove());
    region.appendChild(item);

    // Errors stay until dismissed or replaced; confirmations fade after a while.
    // Pause the timer while the pointer or focus is on the toast.
    if (type !== 'error') {
        let timer;
        const start = () => { timer = setTimeout(() => item.remove(), 6000); };
        const stop = () => clearTimeout(timer);
        item.addEventListener('mouseenter', stop);
        item.addEventListener('mouseleave', start);
        item.addEventListener('focusin', stop);
        item.addEventListener('focusout', start);
        start();
    }
    // Keep at most three on screen
    const all = $$('.toast', $('#toasts'));
    all.slice(0, Math.max(0, all.length - 3)).forEach(old => old.remove());
}

function setBusy(button, busy, label) {
    if (busy) {
        button.dataset.idleHtml = button.innerHTML;
        button.disabled = true;
        button.setAttribute('aria-busy', 'true');
        button.innerHTML = `<span class="spinner" aria-hidden="true"></span><span>${esc(label)}</span>`;
    } else if (button.dataset.idleHtml) {
        button.innerHTML = button.dataset.idleHtml;
        delete button.dataset.idleHtml;
        button.removeAttribute('aria-busy');
        button.disabled = button.hasAttribute('data-ai-action') && !state.meta.ai_enabled;
    }
}

async function copyText(text) {
    try {
        await navigator.clipboard.writeText(text);
        toast('Copied to clipboard', 'success');
    } catch (error) {
        toast("Couldn't copy. Select the text and copy it yourself.", 'error');
    }
}

/** Show inline errors for [fieldId, message] pairs and focus the first. Returns whether any were shown. */
function showErrors(errors) {
    errors.forEach(([id, message]) => {
        const input = document.getElementById(id);
        input.setAttribute('aria-invalid', 'true');
        const error = document.getElementById(`${id}-error`);
        if (error) { error.textContent = message; error.hidden = false; }
    });
    if (errors.length) document.getElementById(errors[0][0]).focus();
    return errors.length > 0;
}

function clearErrors(root) {
    $$('[aria-invalid="true"]', root).forEach(input => input.removeAttribute('aria-invalid'));
    $$('.field-error', root).forEach(error => { error.hidden = true; error.textContent = ''; });
}

// ==========================================================================
// Rendering helpers
// ==========================================================================

/** Escape for element text and quoted attribute values. */
function esc(text) {
    if (text === null || text === undefined) return '';
    const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
    return String(text).replace(/[&<>"']/g, char => entities[char]);
}

/** Reduce a stored value to characters that are safe inside a class name. */
function cssToken(value) {
    return String(value || '').replace(/[^a-z0-9_-]/gi, '');
}

function safeUrl(url) {
    return typeof url === 'string' && /^https?:\/\//i.test(url);
}

function jobName(job) {
    return job ? `${job.position} at ${job.company}` : 'This job';
}

function optionTags(options, selected) {
    return options.map(option => `<option value="${esc(option.value)}"${option.value === selected ? ' selected' : ''}>${esc(option.label)}</option>`).join('');
}

function isKnownStage(value) {
    return state.meta.stages.some(stage => stage.value === value);
}

function isClosed(value) {
    return state.meta.stages.some(stage => stage.value === value && stage.closed);
}

/** Stage options, plus the job's current status when it predates the validated list. */
function stageOptions(current) {
    const legacy = current && !isKnownStage(current)
        ? `<option value="${esc(current)}" selected disabled>${esc(current)}</option>`
        : '';
    return legacy + optionTags(state.meta.stages, current);
}

function stageBadge(status) {
    return `<span class="badge status-${cssToken(status)}">${esc(labelFor(state.meta.stages, status))}</span>`;
}

function typeBadge(type) {
    const value = cssToken(type || 'txt').toLowerCase();
    return `<span class="badge type-${value}">${value.toUpperCase()}</span>`;
}

function labelFor(options, value) {
    const match = options.find(option => option.value === value);
    return match ? match.label : value;
}

/** Set form fields by id; returns how many were filled. */
function setValues(values, { onlyIfPresent = false } = {}) {
    let filled = 0;
    Object.entries(values).forEach(([id, value]) => {
        const present = value !== null && value !== undefined && value !== '';
        if (onlyIfPresent && !present) return;
        document.getElementById(id).value = present ? value : '';
        if (present) filled += 1;
    });
    return filled;
}

function numberOrNull(value) {
    const number = parseInt(value, 10);
    return Number.isFinite(number) ? number : null;
}

// ==========================================================================
// Formatting
// ==========================================================================

const salaryFormat = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', notation: 'compact', maximumFractionDigits: 0 });

function formatSalary(min, max) {
    if (!min && !max) return '—';
    if (min && max) return `${salaryFormat.format(min)} – ${salaryFormat.format(max)}`;
    return min ? `From ${salaryFormat.format(min)}` : `Up to ${salaryFormat.format(max)}`;
}

/** Dates without a time are calendar days: parse them as local, not UTC, so they
 *  never show as the previous day west of Greenwich. */
function parseDate(value) {
    return new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T00:00:00` : value);
}

function formatDate(value) {
    if (!value) return '—';
    const date = parseDate(value);
    const sameYear = date.getFullYear() === new Date().getFullYear();
    return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: sameYear ? undefined : 'numeric' });
}

function formatDateTime(value) {
    if (!value) return '—';
    return parseDate(value).toLocaleString(undefined, { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' });
}

function dateCell(value) {
    if (!value) return '—';
    const full = parseDate(value).toLocaleDateString(undefined, { dateStyle: 'long' });
    return `<time datetime="${esc(value)}" title="${esc(full)}">${esc(formatDate(value))}</time>`;
}

/** The current local time as a timezone-less ISO string, matching how interview times are stored. */
function localIsoNow() {
    const now = new Date();
    return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
}
