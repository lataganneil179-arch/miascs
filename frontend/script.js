/* ==========================================
   MIASCS - MONTALBAN INFIRMARY
   Patient portal – FastAPI + Firebase Firestore
========================================== */

// 1. CONFIGURATION
const viteEnv = import.meta.env || {};
const configuredApiUrl = viteEnv.VITE_API_URL?.trim();
const API_URL = (
    configuredApiUrl || (
        viteEnv.DEV || ["localhost", "127.0.0.1"].includes(location.hostname)
            ? "http://127.0.0.1:8000"
            : "https://miascs.onrender.com"
    )
).replace(/\/+$/, "");

// Endpoints the backend needs for editing the profile / password.
const PROFILE_ENDPOINT = '/api/me';            // PATCH
const PASSWORD_ENDPOINT = '/api/me/password';  // POST
// Set the infirmary's number (e.g. '+63 2 1234 5678') to make "Contact Us" dial it.
const CLINIC_PHONE = '+639 7504 39093';

const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];

const PATIENT_TOKEN_KEY = 'miascsPatientToken';
let authToken = sessionStorage.getItem(PATIENT_TOKEN_KEY);
let currentPatient = null;
let pendingVerificationEmail = '';
let pendingPasswordResetEmail = '';

// 2. ICONS
const IC = {
    home: '<path d="M3 11l9-8 9 8v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',
    cal: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    file: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>',
    phone: '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z"/>',
    chev: '<path d="M9 6l6 6-6 6"/>',
    arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
    bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
    mega: '<path d="M3 11v2a1 1 0 0 0 1 1h2l5 4V6L6 10H4a1 1 0 0 0-1 1z"/><path d="M15 9a4 4 0 0 1 0 6M18 6a8 8 0 0 1 0 12"/>',
    steth: '<path d="M6 3v6a4 4 0 0 0 8 0V3"/><path d="M10 13v2a5 5 0 0 0 10 0v-2"/><circle cx="20" cy="11" r="2"/>',
    tooth: '<path d="M8 3c-3 0-5 2-5 5 0 5 2 5 3 9 .5 2 1 4 2 4s1-4 3-4 2 4 3 4 1.5-2 2-4c1-4 3-4 3-9 0-3-2-5-5-5-2 0-3 1-4 1S10 3 8 3z"/>',
    eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    records: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M12 10v6M9 13h6"/>',
    users: '<circle cx="9" cy="8" r="3.5"/><path d="M2 20c0-4 3-6 7-6s7 2 7 6"/><path d="M16 5a3 3 0 0 1 0 6M18 14c2 .5 4 2 4 6"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    out: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5M21 12H9"/>',
    refresh: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>'
};

const icons = () => {
    $$('i[data-i]').forEach(e => {
        e.innerHTML = `<svg viewBox="0 0 24 24">${IC[e.dataset.i] || ''}</svg>`;
    });
};

// 3. TOAST
let tt;
const toast = message => {
    const t = $('#toast');
    t.textContent = message;
    t.classList.add('show');
    clearTimeout(tt);
    tt = setTimeout(() => t.classList.remove('show'), 2800);
};

// 4. SCREEN NAVIGATION
const S = ['login', 'register', 'verify-email', 'forgot-password', 'home', 'appointments', 'records', 'notifications',
    'certificates', 'profile', 'personal', 'security'];
const PUBLIC = ['login', 'register', 'verify-email', 'forgot-password'];
// Which nav item stays highlighted for sub-screens
const PARENT = { personal: 'profile', security: 'profile' };
const TITLES = {
    home: 'PATIENT DASHBOARD', appointments: 'MY APPOINTMENTS', records: 'MY RECORDS',
    notifications: 'NOTIFICATIONS', certificates: 'CERTIFICATE REQUESTS', profile: 'MY PROFILE',
    personal: 'PERSONAL INFORMATION', security: 'PASSWORD & SECURITY'
};

const show = n => {
    if (!S.includes(n)) n = 'login';
    if (!authToken && !PUBLIC.includes(n)) n = 'login';

    S.forEach(s => {
        $('#' + s).hidden = s !== n;
    });

    $('#nav').hidden = PUBLIC.includes(n);
    $('#pageTitle').textContent = TITLES[n] || 'PATIENT DASHBOARD';

    const active = PARENT[n] || n;
    $$('#nav button[data-go]').forEach(b => {
        b.classList.toggle('on', b.dataset.go === active);
    });

    if (n === 'records') renderRecords();
    if (n === 'notifications') renderNotifications();
    if (n === 'personal') fillPersonalForm();
    if (n === 'security') $('#passwordForm').reset();
    if (n === 'forgot-password') {
        pendingPasswordResetEmail = '';
        $('#forgotPasswordForm').hidden = false;
        $('#resetPasswordStep').hidden = true;
        $('#forgotEmail').value = $('#u').value.includes('@') ? $('#u').value.trim() : '';
        $('#resetPasswordForm').reset();
    }

    scrollTo(0, 0);
};

const go = n => {
    location.hash = n;
};

addEventListener('hashchange', () => {
    show(location.hash.slice(1));
});

const updateClock = () => {
    $('#todayChip').textContent = new Date().toLocaleString('en-US', {
        weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'
    });
};

// 5. HELPERS + STATE
let appointments = [];
let certificateRequests = [];
let announcements = [];
let queue = null;
let tab = 'up';
let newsAll = false;
let dashboardRefreshInProgress = false;

const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, character => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
}[character]));

const errorMessage = (result, fallback) => {
    if (typeof result.detail === 'string') return result.detail;
    if (Array.isArray(result.detail)) {
        return result.detail.map(item => item.msg).join(', ');
    }
    return fallback;
};

const parseDay = value => new Date(String(value).slice(0, 10) + 'T00:00:00');

const fmtDate = value => {
    const d = parseDay(value);
    return isNaN(d) ? String(value).slice(0, 10)
        : d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' });
};

const fmtDateLong = value => {
    const d = parseDay(value);
    return isNaN(d) ? String(value).slice(0, 10)
        : d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
};

const fmtTimestampDate = value => {
    const d = new Date(value);
    return isNaN(d) ? fmtDateLong(value)
        : d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
};

const fmtTime = value => {
    const m = /^(\d{1,2}):(\d{2})/.exec(value || '');
    if (!m || /[ap]m/i.test(value)) return value || '';
    let h = Number(m[1]);
    const suffix = h >= 12 ? 'PM' : 'AM';
    h = h % 12 || 12;
    return `${h}:${m[2]} ${suffix}`;
};

const fmtStamp = value => {
    const d = new Date(value);
    return isNaN(d) ? '' : d.toLocaleString('en-PH', {
        month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit'
    });
};

const deptIcon = department =>
    /dental|dentist/i.test(department) ? 'tooth'
        : /eye|optha|optom/i.test(department) ? 'eye'
        : 'steth';

const timeGreeting = () => {
    const h = new Date().getHours();
    return h < 12 ? 'Good morning,' : h < 18 ? 'Good afternoon,' : 'Good evening,';
};

async function readApiResponse(response, fallback) {
    const body = await response.text();
    let result;

    try {
        result = body ? JSON.parse(body) : {};
    } catch {
        throw new Error(
            `${fallback} Server returned a non-JSON response (HTTP ${response.status}).`
        );
    }

    if (!response.ok) {
        throw new Error(errorMessage(result, fallback));
    }

    return result;
}

async function apiSend(method, path, body, fallback) {
    const response = await fetch(`${API_URL}${path}`, {
        method,
        headers: {
            'Authorization': `Bearer ${authToken}`,
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        },
        body: JSON.stringify(body)
    });
    if (response.status === 404 || response.status === 405) {
        throw new Error('This feature is not available on the server yet. Please contact the administrator.');
    }
    return readApiResponse(response, fallback);
}

const networkMessage = (error, fallback) =>
    error instanceof TypeError
        ? 'Unable to reach the server. Check that the backend is running and VITE_API_URL is configured.'
        : error.message || fallback;

// 6. NOTIFICATIONS (built from the patient's own data)
const hashText = s => [...String(s)].reduce((h, c) => (h * 31 + c.charCodeAt(0)) | 0, 0);

const readKey = () => `miascsRead:${currentPatient?.patientCode || currentPatient?.username || 'patient'}`;

const getRead = () => {
    try {
        return new Set(JSON.parse(localStorage.getItem(readKey()) || '[]'));
    } catch {
        return new Set();
    }
};

const saveRead = set => {
    try {
        localStorage.setItem(readKey(), JSON.stringify([...set]));
    } catch { /* storage unavailable */ }
};

function buildNotifications() {
    const items = [];
    const labels = {
        pending: ['Booking request sent', 'Waiting for confirmation', 'cal'],
        confirmed: ['Appointment confirmed', '', 'cal'],
        cancelled: ['Appointment cancelled', '', 'x'],
        completed: ['Visit completed', '', 'steth']
    };

    appointments.forEach(a => {
        const when = a.updatedAt || a.createdAt || a.date;
        const where = `${a.department} with ${a.doctorName} · ${fmtDate(a.date)}, ${fmtTime(a.time)}`;
        const label = labels[a.status];
        if (label) {
            items.push({
                id: `appt:${a.id}:${a.status}`,
                title: label[0],
                body: label[1] ? `${label[1]}: ${where}` : where,
                time: when,
                icon: label[2]
            });
        }
        if (a.adminMessage) {
            items.push({
                id: `msg:${a.id}:${hashText(a.adminMessage)}`,
                title: 'Message from the clinic',
                body: a.adminMessage,
                time: when,
                icon: 'mega'
            });
        }
    });

    certificateRequests.forEach(r => {
        items.push({
            id: `cert:${r.id ?? r.requestedAt}:${r.status}`,
            title: `Certificate request ${r.status}`,
            body: r.certificateType,
            time: r.requestedAt,
            icon: 'file'
        });
    });

    announcements.forEach(n => {
        items.push({
            id: `ann:${n.id ?? n.title}`,
            title: n.title,
            body: n.body || '',
            time: n.publishedAt,
            icon: 'mega'
        });
    });

    const stamp = item => {
        const t = new Date(item.time).getTime();
        return isNaN(t) ? 0 : t;
    };
    return items.sort((a, b) => stamp(b) - stamp(a));
}

function updateBell() {
    const read = getRead();
    const unread = buildNotifications().filter(item => !read.has(item.id)).length;
    const label = unread > 9 ? '9+' : String(unread);
    [$('#bellDot'), $('#navDot')].forEach(el => {
        el.hidden = unread === 0;
        el.textContent = label;
    });
}

function renderNotifications() {
    const items = buildNotifications();
    const read = getRead();
    const unread = items.filter(item => !read.has(item.id)).length;

    $('#notifCount').textContent = items.length
        ? `${unread} unread · ${items.length} total`
        : '';
    $('#markAllRead').hidden = unread === 0;

    $('#notifList').innerHTML = items.length
        ? items.map(item => `
            <button class="nt ${read.has(item.id) ? '' : 'unread'}" data-nid="${escapeHtml(item.id)}">
                <span class="nic"><i data-i="${item.icon}"></i></span>
                <div class="nb">
                    <b>${escapeHtml(item.title)}</b>
                    ${item.body ? `<p>${escapeHtml(item.body)}</p>` : ''}
                    <small>${escapeHtml(fmtStamp(item.time))}</small>
                </div>
            </button>
        `).join('')
        : '<p class="empty">You have no notifications yet.</p>';

    icons();
    updateBell();
}

// 7. ANNOUNCEMENTS (Latest News)
function renderAnnouncements() {
    const pinnedAnnouncement = announcements.find(announcement => announcement.pinned);
    const pinnedElement = $('#pinnedAnnouncement');
    pinnedElement.hidden = !pinnedAnnouncement;
    pinnedElement.innerHTML = pinnedAnnouncement
        ? `<em>PINNED</em><span>${escapeHtml(pinnedAnnouncement.title)}</span>`
        : '';

    $('#newsToggle').hidden = announcements.length <= 3;
    $('#newsToggle').textContent = newsAll ? 'Show less' : 'See All ›';

    const list = $('#announcementsList');
    list.innerHTML = announcements.length
        ? announcements.slice(0, newsAll ? announcements.length : 3).map(announcement => `
                <article class="ann">
                    <span class="nic"><i data-i="mega"></i></span>
                    <div class="nb">
                        <h4>${escapeHtml(announcement.title)}</h4>
                        <p>${escapeHtml(fmtStamp(announcement.publishedAt))}</p>
                    </div>
                </article>
            `).join('')
        : '<div class="ann"><p class="empty">No announcements yet.</p></div>';
    icons();
    updateBell();
}

async function loadAnnouncements() {
    const response = await fetch(`${API_URL}/api/announcements`, {
        headers: { 'Accept': 'application/json' }
    });
    announcements = await readApiResponse(response, 'Unable to load announcements.');
    renderAnnouncements();
}

// 8. APPOINTMENTS
const statusLabel = status =>
    status === 'pending' ? 'Pending'
        : status === 'cancelled' ? 'Cancelled'
        : status === 'completed' ? 'Completed'
        : 'Confirmed';

const statusClass = status =>
    status === 'pending' ? 'pending' : status === 'cancelled' ? 'x' : '';

function setTab(key) {
    tab = key;
    $$('#tabs button').forEach(x => {
        x.classList.toggle('on', x.dataset.k === key);
    });
    renderList();
}

function renderList() {
    const statuses = {
        up: ['pending', 'confirmed'],
        past: ['completed'],
        cx: ['cancelled']
    };
    const L = appointments
        .filter(appointment => statuses[tab].includes(appointment.status))
        .sort((a, b) => `${a.date}${a.time}`.localeCompare(`${b.date}${b.time}`));

    const T = {
        up: 'Your upcoming visits',
        past: 'Your past visits',
        cx: 'Your cancelled visits'
    };

    $('#ctitle').textContent = T[tab];
    $('#ccount').textContent = L.length + (L.length === 1 ? ' appointment' : ' appointments');

    $('#list').innerHTML = L.length
        ? L.map(a => {
            const open = ['pending', 'confirmed'].includes(a.status);
            const details = `<button data-detail-id="${escapeHtml(a.id)}">View Details <i data-i="arrow"></i></button>`;
            const cancel = `<button data-cancel-id="${escapeHtml(a.id)}"><i data-i="x"></i>Cancel</button>`;
            const resched = `<button data-resched-id="${escapeHtml(a.id)}"><i data-i="cal"></i>Reschedule</button>`;
            const one = details.replace('<button', '<button class="one"');
            const actions = open
                ? resched + cancel + one
                : a.status === 'completed' || a.status === 'cancelled'
                ? one
                : '';
            return `
            <div class="ap" data-appointment-id="${escapeHtml(a.id)}">
                <div class="apH">
                    <span class="dic"><i data-i="${deptIcon(a.department)}"></i></span>
                    <div class="apI">
                        <div class="apT">
                            <b>${escapeHtml(a.department)}</b>
                            <span class="st ${statusClass(a.status)}">${statusLabel(a.status)}</span>
                        </div>
                        <p>${escapeHtml(fmtDate(a.date))} · ${escapeHtml(fmtTime(a.time))}</p>
                        <small>${escapeHtml(a.doctorName)}${open && a.queueNumber ? ` · Queue #${escapeHtml(a.queueNumber)}` : ''}</small>
                    </div>
                </div>
                ${a.adminMessage ? `
                    <div class="appointment-message">
                        <b>Message from the clinic</b>
                        <p>${escapeHtml(a.adminMessage)}</p>
                    </div>
                ` : ''}
                ${actions ? `<div class="acts">${actions}</div>` : ''}
            </div>`;
        }).join('')
        : '<p class="empty">No appointments here yet.</p>';

    const H = completedVisits().slice(0, 3);

    $('#historyHead').hidden = !H.length;
    $('#history').innerHTML = H.map(a => `
        <div class="hrow">
            <span class="dic"><i data-i="${deptIcon(a.department)}"></i></span>
            <div class="hi">
                <b>${escapeHtml(a.department)}</b>
                <small>${escapeHtml(fmtDateLong(a.date))} · ${escapeHtml(fmtTime(a.time))}</small>
            </div>
            <span class="st">Completed</span>
        </div>
    `).join('');

    icons();
    renderNext();
    updateBell();
}

const completedVisits = () => appointments
    .filter(appointment => appointment.status === 'completed')
    .sort((a, b) => `${b.date}${b.time}`.localeCompare(`${a.date}${a.time}`));

async function loadAppointments() {
    const response = await fetch(`${API_URL}/api/appointments`, {
        headers: {
            'Authorization': `Bearer ${authToken}`,
            'Accept': 'application/json'
        }
    });
    const result = await response.json();

    if (!response.ok) {
        throw new Error(errorMessage(result, 'Unable to load appointments.'));
    }

    appointments = result;
    renderList();
}

async function loadQueue() {
    const response = await fetch(`${API_URL}/api/queue`, {
        headers: {
            'Authorization': `Bearer ${authToken}`,
            'Accept': 'application/json'
        }
    });
    queue = await readApiResponse(response, 'Unable to load the queue.');
    renderNext();
}

function openDetail(id) {
    const a = appointments.find(item => String(item.id) === String(id));
    if (!a) return;
    const rows = [
        ['Department', a.department],
        ['Doctor', a.doctorName],
        ['Date', fmtDateLong(a.date)],
        ['Time', fmtTime(a.time)],
        ['Status', statusLabel(a.status)],
        ...(a.queueNumber ? [['Queue number', '#' + a.queueNumber]] : []),
        ...(a.adminMessage ? [['Clinic message', a.adminMessage]] : [])
    ];
    $('#dtBody').innerHTML = rows.map(([k, v]) =>
        `<div class="dr"><span>${escapeHtml(k)}</span><b>${escapeHtml(v)}</b></div>`
    ).join('');
    const dialog = $('#detailDialog');
    if (!dialog.open) dialog.showModal();
}

$('#dtClose').addEventListener('click', () => $('#detailDialog').close());
$('#detailDialog').addEventListener('click', e => {
    if (e.target === e.currentTarget) e.currentTarget.close();
});

// 9. CERTIFICATES
const certRow = request => `
    <div class="certificate-row">
        <div><b>${escapeHtml(request.certificateType)}</b><small>Requested: ${escapeHtml(request.requestedAt.slice(0, 10))}</small>
        ${request.claimDate ? `<small>Available to claim: ${escapeHtml(request.claimDate)}</small>` : ''}</div>
        ${request.completedAt ? `<small>Completed: ${escapeHtml(fmtTimestampDate(request.completedAt))}</small>` : ''}</div>
        <span class="st ${request.status === 'rejected' ? 'x' : request.status === 'pending' ? 'pending' : ''}">${escapeHtml(request.status)}</span>
    </div>
`;

function renderCertificateRequests() {
    $('#myCertificateRequests').innerHTML = certificateRequests.length
        ? certificateRequests.map(certRow).join('')
        : '<p class="empty">You have not submitted any certificate requests.</p>';
    updateBell();
}

async function loadCertificateRequests() {
    const response = await fetch(`${API_URL}/api/certificate-requests`, {
        headers: {
            'Authorization': `Bearer ${authToken}`,
            'Accept': 'application/json'
        }
    });
    const result = await readApiResponse(response, 'Unable to load certificate requests.');
    certificateRequests = result;
    renderCertificateRequests();
}

// 10. RECORDS
function renderRecords() {
    const p = currentPatient || {};
    const name = p.name || p.username || 'Patient';
    const field = (label, value) => `<div><dt>${label}</dt><dd>${escapeHtml(value || '—')}</dd></div>`;
    const visitHistory = [
        ...completedVisits().map(appointment => ({
            kind: 'appointment',
            sortDate: `${appointment.date.slice(0, 10)}T${appointment.time}`,
            appointment
        })),
        ...certificateRequests
            .filter(request => request.status === 'completed')
            .map(request => ({
                kind: 'certificate',
                sortDate: request.completedAt || request.claimDate || request.requestedAt,
                request
            }))
    ].sort((a, b) => new Date(b.sortDate).getTime() - new Date(a.sortDate).getTime());

    $('#recSummary').innerHTML = `
        <div class="rs">
            <div class="av">${escapeHtml(name.slice(0, 2).toUpperCase())}</div>
            <div><h3>${escapeHtml(name)}</h3><small>Patient ID: ${escapeHtml(p.patientCode || '—')}</small></div>
        </div>
        <dl>
            ${field('Email', p.email)}
            ${field('Mobile number', p.phone)}
            ${field('Completed visits and certificates', String(visitHistory.length))}
            ${field('Certificate requests', String(certificateRequests.length))}
        </dl>
    `;

    $('#recVisitsCount').textContent = `${visitHistory.length} record${visitHistory.length === 1 ? '' : 's'}`;
    $('#recVisits').innerHTML = visitHistory.length
        ? visitHistory.map(record => record.kind === 'appointment' ? `
            <div class="hrow">
                <span class="dic"><i data-i="${deptIcon(record.appointment.department)}"></i></span>
                <div class="hi">
                    <b>${escapeHtml(record.appointment.department)}</b>
                    <small>${escapeHtml(record.appointment.doctorName)} · ${escapeHtml(fmtDateLong(record.appointment.date))}, ${escapeHtml(fmtTime(record.appointment.time))}</small>
                    ${record.appointment.adminMessage ? `<span class="hm">${escapeHtml(record.appointment.adminMessage)}</span>` : ''}
                </div>
                <span class="st">Completed</span>
            </div>
        ` : `
            <div class="hrow">
                <span class="dic"><i data-i="file"></i></span>
                <div class="hi">
                    <b>Certificate collected</b>
                    <small>${escapeHtml(record.request.certificateType)} · ${escapeHtml(record.request.completedAt ? fmtTimestampDate(record.request.completedAt) : fmtDateLong(record.request.claimDate || record.request.requestedAt))}</small>
                </div>
                <span class="st">Completed</span>
            </div>
        `).join('')
        : '<p class="empty">No visit or certificate records yet.</p>';

    $('#recCerts').innerHTML = certificateRequests.length
        ? certificateRequests.map(certRow).join('')
        : '<p class="empty">You have not requested any certificates.</p>';

    icons();
}

// 11. REFRESH
async function refreshPortalData(notify = false) {
    if (!authToken || dashboardRefreshInProgress) return [];

    dashboardRefreshInProgress = true;
    const tasks = [
        loadAppointments(),
        loadCertificateRequests(),
        loadAnnouncements(),
        loadQueue()
    ];
    if (!$('#bookingForm').hidden) tasks.push(loadDoctors());

    try {
        const results = await Promise.allSettled(tasks);
        const errors = results
            .filter(result => result.status === 'rejected')
            .map(result => result.reason);
        errors.forEach(error => console.error('Dashboard refresh error:', error));

        if (errors.some(error => error.message === 'Not authenticated')) {
            authToken = null;
            sessionStorage.removeItem(PATIENT_TOKEN_KEY);
            show('login');
            toast('Your session has expired. Please log in again.');
        } else if (notify && errors.length) {
            toast(errors[0].message || 'Unable to refresh dashboard data.');
        } else if (notify) {
            toast('Dashboard refreshed.');
        }

        if (!$('#records').hidden) renderRecords();
        if (!$('#notifications').hidden) renderNotifications();

        return errors;
    } finally {
        dashboardRefreshInProgress = false;
    }
}

// 12. NEXT APPOINTMENT + QUEUE STATUS
// Scheduled time of an appointment as a timestamp (handles "23:14" and "11:14 PM").
const scheduledTime = a => {
    if (!a) return NaN;
    const m = /^(\d{1,2}):(\d{2})\s*([AP]M)?/i.exec(String(a.time || '').trim());
    if (!m) return NaN;
    let h = Number(m[1]);
    const ap = m[3]?.toUpperCase();
    if (ap === 'PM' && h < 12) h += 12;
    if (ap === 'AM' && h === 12) h = 0;
    const [y, mo, d] = String(a.date).slice(0, 10).split('-').map(Number);
    return new Date(y, mo - 1, d, h, Number(m[2])).getTime();
};

const fmtCountdown = ms => {
    const t = Math.max(Math.floor(ms / 1000), 0);
    const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
    const mm = String(m).padStart(2, '0'), ss = String(s).padStart(2, '0');
    return h ? `${h}:${mm}:${ss}` : `${m}:${ss}`;
};

const fmtWait = ms => {
    const mins = Math.max(Math.ceil(ms / 60000), 1);
    if (mins < 60) return `≈ ${mins} min`;
    const h = Math.floor(mins / 60), m = mins % 60;
    return m ? `≈ ${h} hr ${m} min` : `≈ ${h} hr`;
};

let waitTimer = null;
let readySince = null;
let readyKey = null;

const fmtClock = ms => {
    const total = Math.floor(Math.abs(ms) / 1000);
    return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
};

const stopWaitCountdown = () => {
    clearInterval(waitTimer);
    waitTimer = null;
};

let waitAnchor = { sig: null, target: NaN };

const startWaitCountdown = ({ estimatedAt, scheduledAt, isTurn, key, sig }) => {
    stopWaitCountdown();
    const el = $('#estWait');
    if (!el) return;

    if (readyKey !== key) { readyKey = key; readySince = null; }

    // Fix the target until the queue or the appointment really changes.
    if (waitAnchor.sig !== sig) {
        const fresh = estimatedAt ? new Date(estimatedAt).getTime() : NaN;
        const candidates = [fresh, scheduledAt].filter(n => !isNaN(n));
        waitAnchor = { sig, target: candidates.length ? Math.max(...candidates) : NaN };
    }
    const target = waitAnchor.target;

    const tick = () => {
        const now = Date.now();
        const timeUp = !isNaN(target) && target <= now;

        if (timeUp || (isTurn && isNaN(target))) {
            if (readySince === null) readySince = isNaN(target) ? now : target;
            el.textContent = `Ready · +${fmtClock(now - readySince)}`;
            el.classList.add('ready');
            return;
        }

        el.classList.remove('ready');
        readySince = null;
        if (!isNaN(target)) el.textContent = fmtWait(target - now);
    };

    tick();
    waitTimer = setInterval(tick, 1000);
};

function renderNext() {
    const a = appointments
        .filter(appointment => ['pending', 'confirmed'].includes(appointment.status))
        .sort((left, right) =>
            `${left.date}${left.time}`.localeCompare(`${right.date}${right.time}`)
        )[0];

    const isPending = a?.status === 'pending';
    $('#next').innerHTML = a
        ? `
            <div class="ch">
                <h3>Next Appointment</h3>
                <span class="badge ${isPending ? 'pending' : ''}">${isPending ? 'Pending' : 'Confirmed'}</span>
            </div>
            <div class="date">
                <span class="cal"><i data-i="cal"></i></span>
                <div>
                    <b>${escapeHtml(fmtDate(a.date))} · ${escapeHtml(fmtTime(a.time))}</b>
                    <span>${escapeHtml(a.doctorName)} · ${escapeHtml(a.department)}</span>
                </div>
            </div>
            <button class="vd" data-detail-id="${escapeHtml(a.id)}">View Details <i data-i="arrow"></i></button>
        `
        : `
            <div class="ch"><h3>Next Appointment</h3></div>
            <p class="empty">You have no appointments yet. Book one when you're ready.</p>
            <button class="btn" type="button" data-book>Book an appointment</button>
        `;

    const q = queue || {};
    const pick = (camel, snake) => q[camel] ?? q[snake];
    const live = Boolean(pick('isLive', 'is_live'));
    const hasTicket = Boolean(pick('hasTicket', 'has_ticket')) && !isPending;
    const nowServing = Number(pick('nowServing', 'now_serving') || 0);
    const yourNumber = Number(pick('yourNumber', 'your_number') || 0);
    const ahead = Number(pick('patientsAhead', 'patients_ahead') || 0);
    const wait = Number(pick('estimatedWaitMins', 'estimated_wait_mins') || 0);
    const estimatedAt = pick('estimatedAt', 'estimated_at');
    const ticketAppt = appointments.find(x => x.status === 'confirmed' && Number(x.queueNumber) === yourNumber) || a;
    const scheduledAt = scheduledTime(ticketAppt);
    const due = isNaN(scheduledAt) || scheduledAt <= Date.now();

    const note = isPending
        ? 'Waiting for admin confirmation.'
        : !live
        ? 'The queue is not live right now.'
        : !hasTicket
        ? 'Book an appointment to get a queue number.'
        : ahead === 0 && due
        ? "You're ready. Please wait for the admin to call you."
        : ahead <= 3
        ? "You're next soon!"
        : 'Please wait to be called.';

    $('#queueStatus').innerHTML = `
        <div class="ch">
            <span class="ic"><i data-i="users"></i></span>
            <h3>Queue Status</h3>
        </div>
        <div class="qrow">
            <div><small>Now Serving</small><b>${live ? '#' + nowServing : '—'}</b></div>
            <div><small>Your Number</small><b>${hasTicket && yourNumber ? '#' + yourNumber : '—'}</b></div>
            <div class="est"><small>Est. Wait</small><b id="estWait">${live && hasTicket ? (ahead === 0 ? 'Ready' : wait ? '≈ ' + wait + ' min' : 'Now') : '—'}</b></div>
        </div>
        <div class="qnote"><i data-i="mega"></i>${escapeHtml(note)}</div>
    `;

    icons();

    if (live && hasTicket) {
        startWaitCountdown({
            estimatedAt,
            scheduledAt,
            isTurn: ahead === 0,
            key: yourNumber,
            sig: `${yourNumber}:${nowServing}:${ahead}:${a?.id}:${a?.date}:${a?.time}`
        });
    } else {
        stopWaitCountdown();
    }
}

// 13. BOOKING
async function openBookingForm() {
    const form = $('#bookingForm');
    form.hidden = false;

    const date = new Date();
    date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
    $('#bookDate').min = date.toISOString().slice(0, 10);

    await loadDoctors();
}

async function loadDoctors() {
    const response = await fetch(`${API_URL}/api/departments`, {
        headers: { 'Accept': 'application/json' }
    });
    const departments = await response.json();

    if (!response.ok) {
        throw new Error(errorMessage(departments, 'Unable to load doctors.'));
    }

    const doctorSelect = $('#bookDoctor');
    const selectedDoctor = doctorSelect.value;
    doctorSelect.length = 1;
    departments.forEach(department => {
        (department.doctors || []).forEach(doctor => {
            doctorSelect.add(new Option(
                `${doctor.name} - ${department.name}`,
                doctor.id
            ));
        });
    });
    if ([...doctorSelect.options].some(option => option.value === selectedDoctor)) {
        doctorSelect.value = selectedDoctor;
    }

    if (!doctorSelect.options.length || doctorSelect.options.length === 1) {
        toast('No doctors are available for booking right now.');
    }
}

$('#bookingForm').addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const submitButton = form.querySelector('button[type="submit"]');
    submitButton.disabled = true;

    try {
        const response = await fetch(`${API_URL}/api/appointments`, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${authToken}`,
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            },
            body: JSON.stringify({
                doctor_id: $('#bookDoctor').value,
                date: $('#bookDate').value,
                time: $('#bookTime').value
            })
        });
        const result = await response.json();

        if (!response.ok) {
            throw new Error(errorMessage(result, 'Unable to book appointment.'));
        }

        appointments.push(result);
        form.reset();
        form.hidden = true;
        setTab('up');
        toast('Booking request sent. Please wait for admin confirmation.');
    } catch (error) {
        console.error('Appointment booking error:', error);
        toast(error.message || 'Unable to book appointment.');
    } finally {
        submitButton.disabled = false;
    }
});

$('#cancelBooking').addEventListener('click', () => {
    $('#bookingForm').hidden = true;
});

async function cancelAppointment(appointmentId) {
    const response = await fetch(
        `${API_URL}/api/appointments/${encodeURIComponent(appointmentId)}/cancel`,
        {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${authToken}`,
                'Accept': 'application/json'
            }
        }
    );
    const result = await response.json();

    if (!response.ok) {
        throw new Error(errorMessage(result, 'Unable to cancel appointment.'));
    }

    appointments = appointments.map(appointment =>
        appointment.id === appointmentId ? result : appointment
    );
    renderList();
    toast('Appointment cancelled.');
}

// 13b. RESCHEDULE
let reschedulingId = null;

function openReschedule(id) {
    const a = appointments.find(item => String(item.id) === String(id));
    if (!a) return;
    reschedulingId = a.id;
    $('#rsFor').textContent = `${a.department} with ${a.doctorName}`;
    const today = new Date();
    today.setMinutes(today.getMinutes() - today.getTimezoneOffset());
    $('#rsDate').min = today.toISOString().slice(0, 10);
    $('#rsDate').value = String(a.date).slice(0, 10);
    $('#rsTime').value = String(a.time || '').slice(0, 5);
    const dialog = $('#reschedDialog');
    if (!dialog.open) dialog.showModal();
}

$('#rsClose').addEventListener('click', () => $('#reschedDialog').close());
$('#reschedDialog').addEventListener('click', e => {
    if (e.target === e.currentTarget) e.currentTarget.close();
});

$('#reschedForm').addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity() || reschedulingId == null) return;

    const submitButton = form.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    try {
        const result = await apiSend(
            'PATCH',
            `/api/appointments/${encodeURIComponent(reschedulingId)}`,
            { date: $('#rsDate').value, time: $('#rsTime').value },
            'Unable to reschedule appointment.'
        );
        appointments = appointments.map(item =>
            String(item.id) === String(reschedulingId) ? result : item
        );
        $('#reschedDialog').close();
        renderList();
        loadQueue().catch(() => {});
        toast('Rescheduled. Waiting for the clinic to confirm your new schedule.');
    } catch (error) {
        console.error('Reschedule error:', error);
        toast(networkMessage(error, 'Unable to reschedule appointment.'));
    } finally {
        submitButton.disabled = false;
    }
});

// 14. GENERAL CLICK EVENTS
document.addEventListener('click', e => {

    const book = e.target.closest('[data-book]');

    if (book) {
        e.preventDefault();
        go('appointments');
        openBookingForm().catch(error => {
            console.error('Doctor loading error:', error);
            toast(error.message || 'Unable to load doctors.');
        });
        return;
    }

    const contact = e.target.closest('[data-contact]');

    if (contact) {
        if (CLINIC_PHONE) {
            location.href = `tel:${CLINIC_PHONE.replace(/[^+\d]/g, '')}`;
        } else {
            toast('The infirmary contact number has not been set yet.');
        }
        return;
    }

    const resched = e.target.closest('[data-resched-id]');

    if (resched) {
        openReschedule(resched.dataset.reschedId);
        return;
    }

    const detail = e.target.closest('[data-detail-id]');

    if (detail) {
        openDetail(detail.dataset.detailId);
        return;
    }

    const notification = e.target.closest('[data-nid]');

    if (notification) {
        const read = getRead();
        read.add(notification.dataset.nid);
        saveRead(read);
        renderNotifications();
        return;
    }

    const t = e.target.closest('[data-t]');

    if (t) {
        e.preventDefault();
        toast(t.dataset.t);
    }

    const g = e.target.closest('[data-go]');

    if (g) {
        go(g.dataset.go);
    }

    const c = e.target.closest('[data-cancel-id]');

    if (c) {
        cancelAppointment(c.dataset.cancelId).catch(error => {
            console.error('Appointment cancellation error:', error);
            toast(error.message || 'Unable to cancel appointment.');
        });
    }
});

$('#markAllRead').addEventListener('click', () => {
    const read = getRead();
    buildNotifications().forEach(item => read.add(item.id));
    saveRead(read);
    renderNotifications();
});

$('#newsToggle').addEventListener('click', e => {
    e.preventDefault();
    newsAll = !newsAll;
    renderAnnouncements();
});

// 15. APPOINTMENT TABS
$('#tabs').addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    setTab(b.dataset.k);
});

$('#seeAllHistory').addEventListener('click', e => {
    e.preventDefault();
    setTab('past');
});

// 16. SHOW / HIDE PASSWORD (login)
$('#show').onclick = () => {
    const p = $('#pw');
    const h = p.type === 'password';
    p.type = h ? 'text' : 'password';
    $('#show').textContent = h ? 'Hide' : 'Show';
};

// 17. PATIENT REGISTRATION
function passwordStrength(password) {
    if (!password) return { level: 0, label: 'Use 12+ characters with uppercase, lowercase, number, and symbol.' };

    let score = 0;
    if (password.length >= 12) score++;
    if (/[a-z]/.test(password)) score++;
    if (/[A-Z]/.test(password)) score++;
    if (/[0-9]/.test(password)) score++;
    if (/[^A-Za-z0-9]/.test(password)) score++;

    const level = score <= 2 ? 1 : score === 3 ? 2 : score === 4 ? 3 : 4;
    const labels = {
        1: 'Weak password',
        2: 'Fair password',
        3: 'Good password',
        4: 'Strong password'
    };
    return { level, label: labels[level] };
}

async function requestPasswordResetCode(email, button) {
    button.disabled = true;
    const originalText = button.textContent;
    button.textContent = 'Sending...';
    try {
        const response = await fetch(`${API_URL}/api/auth/forgot-password`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            },
            body: JSON.stringify({ email })
        });
        await readApiResponse(response, 'Unable to request a password reset code.');
        pendingPasswordResetEmail = email;
        $('#forgotPasswordForm').hidden = false;
        $('#resetPasswordStep').hidden = false;
        $('#resetCode').focus();
        toast('If an eligible account exists, a reset code was sent to its email.');
    } catch (error) {
        toast(networkMessage(error, 'Unable to request a password reset code.'));
    } finally {
        button.disabled = false;
        button.textContent = originalText;
    }
}

$('#forgotPasswordForm').addEventListener('submit', event => {
    event.preventDefault();
    const email = $('#forgotEmail').value.trim().toLowerCase();
    if (!$('#forgotPasswordForm').reportValidity()) return;
    requestPasswordResetCode(email, $('#requestResetCode'));
});

$('#resetPasswordForm').addEventListener('submit', async event => {
    event.preventDefault();
    const code = $('#resetCode').value.trim();
    const password = $('#resetNewPassword').value;
    const confirmation = $('#resetConfirmPassword').value;
    const passwordInput = $('#resetNewPassword');
    const confirmInput = $('#resetConfirmPassword');
    passwordInput.setCustomValidity('');
    confirmInput.setCustomValidity('');
    if (!event.currentTarget.reportValidity()) return;
    if (!pendingPasswordResetEmail) {
        toast('Request a password reset code first.');
        return;
    }
    if (!/^\d{6}$/.test(code)) {
        $('#resetCode').setCustomValidity('Enter the 6-digit code from your email.');
        $('#resetCode').reportValidity();
        return;
    }
    if (passwordStrength(password).level < 4) {
        passwordInput.setCustomValidity(
            'Use at least 12 characters with uppercase, lowercase, a number, and a symbol.'
        );
        passwordInput.reportValidity();
        return;
    }
    if (password !== confirmation) {
        confirmInput.setCustomValidity('Passwords do not match.');
        confirmInput.reportValidity();
        return;
    }

    const button = $('#confirmPasswordReset');
    button.disabled = true;
    button.textContent = 'Changing password...';
    try {
        const response = await fetch(`${API_URL}/api/auth/reset-password`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            },
            body: JSON.stringify({
                email: pendingPasswordResetEmail,
                code,
                newPassword: password
            })
        });
        await readApiResponse(response, 'Unable to change your password.');
        $('#u').value = pendingPasswordResetEmail;
        pendingPasswordResetEmail = '';
        $('#forgotPasswordForm').reset();
        $('#resetPasswordForm').reset();
        toast('Password changed. Log in with your new password.');
        go('login');
    } catch (error) {
        toast(networkMessage(error, 'Unable to change your password.'));
    } finally {
        button.disabled = false;
        button.textContent = 'Change password';
    }
});

$('#resendPasswordReset').addEventListener('click', () => {
    if (!pendingPasswordResetEmail) {
        toast('Enter your email address to request a reset code.');
        return;
    }
    requestPasswordResetCode(pendingPasswordResetEmail, $('#resendPasswordReset'));
});

$('#regPassword').addEventListener('input', () => {
    $('#regPassword').setCustomValidity('');
    $('#regConfirm').setCustomValidity('');
    const result = passwordStrength($('#regPassword').value);
    $('.password-meter-bars').dataset.level = String(result.level);
    $('#passwordStrength').dataset.level = String(result.level);
    $('#passwordStrength').textContent = result.label;
});

$('#regConfirm').addEventListener('input', () => {
    $('#regConfirm').setCustomValidity('');
});

$('#registerForm').addEventListener('submit', async e => {

    e.preventDefault();

    if (location.protocol === 'file:') {
        toast('Open MIASCS from its local web server, not from a file URL.');
        return;
    }

    const form = e.currentTarget;

    const password = $('#regPassword').value;
    const confirm = $('#regConfirm').value;

    $('#regPassword').setCustomValidity('');
    $('#regConfirm').setCustomValidity('');
    if (!form.reportValidity()) return;

    if (password !== confirm) {
        $('#regConfirm').setCustomValidity('Passwords do not match.');
        $('#regConfirm').reportValidity();
        return;
    }

    $('#regConfirm').setCustomValidity('');
    const strength = passwordStrength(password);
    if (strength.level < 4) {
        $('#regPassword').setCustomValidity(
            'Use a strong password: at least 12 characters with uppercase, lowercase, number, and symbol.'
        );
        $('#regPassword').reportValidity();
        return;
    }
    $('#regPassword').setCustomValidity('');

    const patientData = {
        name: $('#regName').value.trim(),
        email: $('#regEmail').value.trim(),
        username: $('#regUser').value.trim(),
        phone: $('#regPhone').value.trim(),
        password: password
    };

    const submitButton = form.querySelector('button[type="submit"]');

    submitButton.disabled = true;
    submitButton.textContent = 'Creating Account...';

    try {

        const response = await fetch(`${API_URL}/api/auth/register`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            },
            body: JSON.stringify(patientData)
        });

        const result = await readApiResponse(response, 'Registration failed.');

        pendingVerificationEmail = String(result.email || patientData.email).trim().toLowerCase();
        $('#verifyEmailText').textContent = pendingVerificationEmail;
        $('#verifyCode').value = '';
        toast('Account created. Check your email shortly for the verification code.');
        form.reset();
        go('verify-email');

    } catch (error) {

        console.error('Registration error:', error);
        toast(networkMessage(error, 'Registration failed.'));

    } finally {

        submitButton.disabled = false;
        submitButton.textContent = 'Create Patient Account';
    }
});

$('#verifyEmailForm').addEventListener('submit', async e => {
    e.preventDefault();
    if (!pendingVerificationEmail) {
        toast('Please register with a valid email address first.');
        go('register');
        return;
    }

    const code = $('#verifyCode').value.trim();
    if (!/^\d{6}$/.test(code)) {
        toast('Enter the 6-digit verification code.');
        return;
    }

    const button = $('#verifyEmailButton');
    button.disabled = true;
    button.textContent = 'Verifying...';
    try {
        const response = await fetch(`${API_URL}/api/auth/verify-email`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            },
            body: JSON.stringify({ email: pendingVerificationEmail, code })
        });
        await readApiResponse(response, 'Unable to verify email.');
        toast('Email verified! You can now log in.');
        $('#u').value = pendingVerificationEmail;
        pendingVerificationEmail = '';
        go('login');
    } catch (error) {
        toast(networkMessage(error, 'Unable to verify email.'));
    } finally {
        button.disabled = false;
        button.textContent = 'Verify Email';
    }
});

$('#resendVerification').addEventListener('click', async () => {
    if (!pendingVerificationEmail) {
        toast('Please register with a valid email address first.');
        go('register');
        return;
    }

    const button = $('#resendVerification');
    button.disabled = true;
    try {
        const response = await fetch(`${API_URL}/api/auth/resend-code`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            },
            body: JSON.stringify({ email: pendingVerificationEmail })
        });
        await readApiResponse(response, 'Unable to resend verification code.');
        toast('A new verification code was sent.');
    } catch (error) {
        toast(networkMessage(error, 'Unable to resend verification code.'));
    } finally {
        button.disabled = false;
    }
});

$('#regConfirm').addEventListener('input', () => {
    $('#regConfirm').setCustomValidity('');
});

// 18. PATIENT LOGIN
$('#loginBtn').onclick = async () => {

    const identifier = $('#u').value.trim();
    const password = $('#pw').value;

    if (!identifier || !password) {
        toast('Please enter your username and password.');
        return;
    }

    if (location.protocol === 'file:') {
        toast('Open MIASCS from its local web server, not from a file URL.');
        return;
    }

    const loginButton = $('#loginBtn');

    loginButton.disabled = true;
    loginButton.textContent = 'Logging in...';

    try {

        const response = await fetch(`${API_URL}/api/auth/login`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            },
            body: JSON.stringify({ identifier, password })
        });

        const result = await readApiResponse(response, 'Invalid login credentials.');

        authToken = result.token;
        sessionStorage.setItem(PATIENT_TOKEN_KEY, authToken);

        appointments = [];
        const patient = result.patient;

        renderPatientProfile(patient, patient.username || identifier);
        renderList();

        go('home');

        toast('Login successful!');
        await refreshPortalData();

    } catch (error) {

        console.error('Login error:', error);
        toast(networkMessage(error, 'Unable to log in.'));

    } finally {

        loginButton.disabled = false;
        loginButton.textContent = 'Login';
    }
};

function renderPatientProfile(patient, fallbackUsername = '') {
    currentPatient = patient;
    const username = patient.username || fallbackUsername;
    const displayName = patient.name || username;
    $('#greetTime').textContent = timeGreeting();
    $('#greetName').textContent = displayName;
    $('#profileUsername').textContent = displayName;
    $('#patientCode').textContent = `@${username} · Patient ID: ${patient.patientCode}`;
    $$('[data-account-initials]').forEach(element => {
        element.textContent = displayName.slice(0, 2).toUpperCase();
    });
}

async function setArchived(id, archived) {
  await fetch(`${API_URL}/api/appointments/${id}/archive`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${authToken}` },
    body: JSON.stringify({ archived }),
  });
  await refreshPortalData();
}

async function deleteAppointment(id) {
  if (!confirm('Permanently delete this appointment? This cannot be undone.')) return;
  await fetch(`${API_URL}/api/appointments/${id}`, {
    method: 'DELETE',
    headers: { Authorization: `Bearer ${authToken}` },
  });
  await refreshPortalData();
}

async function restorePatientSession() {
    if (!authToken) return;

    try {
        const response = await fetch(`${API_URL}/api/me`, {
            headers: {
                'Authorization': `Bearer ${authToken}`,
                'Accept': 'application/json'
            }
        });
        const patient = await readApiResponse(response, 'Unable to restore your session.');
        renderPatientProfile(patient, patient.username);
        const target = location.hash.slice(1);
        show(S.includes(target) && !PUBLIC.includes(target) ? target : 'home');
        if (PUBLIC.includes(target) || !S.includes(target)) go('home');
        await refreshPortalData();
    } catch (error) {
        console.error('Session restore error:', error);
        if (error.message === 'Not authenticated') {
            authToken = null;
            sessionStorage.removeItem(PATIENT_TOKEN_KEY);
            show('login');
            toast('Your session has expired. Please log in again.');
            return;
        }
        toast(error.message || 'Unable to restore your session.');
    }
}

// 19. PERSONAL INFORMATION (edit profile)
const OPTIONAL_FIELDS = { address: '#pAddress', dob: '#pDob', sex: '#pSex' };

function fillPersonalForm() {
    const p = currentPatient || {};
    $('#pName').value = p.name || '';
    $('#pUser').value = p.username || '';
    $('#pEmail').value = p.email || '';
    $('#pPhone').value = p.phone || '';
    Object.entries(OPTIONAL_FIELDS).forEach(([key, selector]) => {
        const wrap = $(`[data-opt="${key}"]`);
        wrap.hidden = p[key] === undefined;
        $(selector).value = key === 'dob' ? String(p[key] || '').slice(0, 10) : (p[key] || '');
    });
}

$('#personalReset').addEventListener('click', fillPersonalForm);

$('#personalForm').addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity()) return;

    const payload = {
        name: $('#pName').value.trim(),
        email: $('#pEmail').value.trim(),
        phone: $('#pPhone').value.trim()
    };
    Object.entries(OPTIONAL_FIELDS).forEach(([key, selector]) => {
        if (!$(`[data-opt="${key}"]`).hidden) payload[key] = $(selector).value.trim();
    });

    const submitButton = form.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    submitButton.textContent = 'Saving…';
    try {
        const result = await apiSend('PATCH', PROFILE_ENDPOINT, payload, 'Unable to update your profile.');
        const saved = result?.patient || result || {};
        renderPatientProfile({ ...currentPatient, ...payload, ...saved }, currentPatient.username);
        fillPersonalForm();
        toast('Profile updated.');
    } catch (error) {
        console.error('Profile update error:', error);
        toast(networkMessage(error, 'Unable to update your profile.'));
    } finally {
        submitButton.disabled = false;
        submitButton.textContent = 'Save changes';
    }
});

// 20. PASSWORD & SECURITY
$('#showPw').addEventListener('change', e => {
    ['#curPw', '#newPw', '#newPw2'].forEach(selector => {
        $(selector).type = e.currentTarget.checked ? 'text' : 'password';
    });
});

$('#newPw2').addEventListener('input', () => $('#newPw2').setCustomValidity(''));

$('#passwordForm').addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity()) return;

    const current = $('#curPw').value;
    const next = $('#newPw').value;

    if (next !== $('#newPw2').value) {
        $('#newPw2').setCustomValidity('Passwords do not match.');
        $('#newPw2').reportValidity();
        return;
    }
    if (next === current) {
        toast('Your new password must be different from your current one.');
        return;
    }

    const submitButton = form.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    submitButton.textContent = 'Updating…';
    try {
        await apiSend('POST', PASSWORD_ENDPOINT, {
            current_password: current,
            new_password: next
        }, 'Unable to update your password.');
        form.reset();
        $('#showPw').checked = false;
        ['#curPw', '#newPw', '#newPw2'].forEach(selector => { $(selector).type = 'password'; });
        toast('Password updated successfully.');
    } catch (error) {
        console.error('Password update error:', error);
        toast(networkMessage(error, 'Unable to update your password.'));
    } finally {
        submitButton.disabled = false;
        submitButton.textContent = 'Update password';
    }
});

// 21. LOGOUT
function doLogout() {
    authToken = null;
    currentPatient = null;
    sessionStorage.removeItem(PATIENT_TOKEN_KEY);
    appointments = [];
    certificateRequests = [];
    announcements = [];
    queue = null;
    stopWaitCountdown();                         
    waitAnchor = { sig: null, target: NaN };     
    readySince = null;                           
    renderList();
    renderCertificateRequests();
    $('#bookingForm').hidden = true;
    $('#pw').value = '';
    go('login');
    toast('You have been logged out.');
}

['#logout', '#navLogout', '#secLogout'].forEach(selector => {
    $(selector).onclick = doLogout;
});

$('#refreshHome').addEventListener('click', async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
        await refreshPortalData(true);
    } finally {
        button.disabled = false;
    }
});

const refreshWhenVisible = () => {
    if (authToken && !document.hidden) refreshPortalData();
};

document.addEventListener('visibilitychange', refreshWhenVisible);
window.addEventListener('focus', refreshWhenVisible);
setInterval(refreshWhenVisible, 15_000);

// 22. CERTIFICATE REQUESTS
$('#certificateForm').addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity()) return;

    const submitButton = form.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    submitButton.textContent = 'Submitting…';
    try {
        const response = await fetch(`${API_URL}/api/certificate-requests`, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${authToken}`,
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            },
            body: JSON.stringify({
                certificateType: $('#certificateType').value
            })
        });
        await readApiResponse(response, 'Unable to submit your certificate request.');
        form.reset();
        await loadCertificateRequests();
        toast('Certificate request submitted.');
    } catch (error) {
        console.error('Certificate request submission error:', error);
        toast(networkMessage(error, 'Unable to submit your certificate request.'));
    } finally {
        submitButton.disabled = false;
        submitButton.textContent = 'Submit Request';
    }
});

// 23. APPOINTMENT REMINDERS (saved on this device)
const REMINDER_KEY = 'miascsReminders';
try {
    if (localStorage.getItem(REMINDER_KEY) === 'off') $('#rem').setAttribute('aria-checked', 'false');
} catch { /* storage unavailable */ }

$('#rem').onclick = e => {
    const on = e.currentTarget.getAttribute('aria-checked') !== 'true';
    e.currentTarget.setAttribute('aria-checked', on);
    try { localStorage.setItem(REMINDER_KEY, on ? 'on' : 'off'); } catch { /* ignore */ }
    toast(on ? 'Reminders turned on' : 'Reminders turned off');
};

// 24. INITIALIZE
icons();
updateClock();
setInterval(updateClock, 30000);
renderList();
renderCertificateRequests();
renderAnnouncements();
show(authToken ? 'login' : (location.hash.slice(1) || 'login'));
restorePatientSession();
