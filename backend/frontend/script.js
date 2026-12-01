
/* ==========================================
   MIASCS - MONTALBAN INFIRMARY
   Frontend JavaScript
   FastAPI + Firebase Firestore Integration
========================================== */

// ==========================================
// 1. CONFIGURATION
// ==========================================

const viteEnv = import.meta.env || {};
const configuredApiUrl = viteEnv.VITE_API_URL?.trim();
const API_URL = (
    configuredApiUrl || (
        viteEnv.DEV || ["localhost", "127.0.0.1"].includes(location.hostname)
            ? "http://127.0.0.1:8001"
            : ""
    )
).replace(/\/+$/, "");

const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];

const PATIENT_TOKEN_KEY = 'miascsPatientToken';
let authToken = sessionStorage.getItem(PATIENT_TOKEN_KEY);

// ==========================================
// 2. ICONS
// ==========================================

const IC = {
    home: '<path d="M3 11l9-8 9 8v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',
    cal: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    file: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>',
    phone: '<path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z"/>',
    chev: '<path d="M9 6l6 6-6 6"/>',
    arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    menu: '<path d="M4 6h16M4 12h16M4 18h16"/>'
};

const icons = () => {
    $$('i[data-i]').forEach(e => {
        e.innerHTML = `<svg viewBox="0 0 24 24">${IC[e.dataset.i] || ''}</svg>`;
    });
};

// ==========================================
// 3. TOAST NOTIFICATION
// ==========================================

let tt;

const toast = message => {
    const t = $('#toast');
    t.textContent = message;
    t.classList.add('show');

    clearTimeout(tt);

    tt = setTimeout(() => {
        t.classList.remove('show');
    }, 2500);
};

// ==========================================
// 4. SCREEN NAVIGATION
// ==========================================

const S = [
    'login',
    'register',
    'home',
    'appointments',
    'certificates',
    'profile'
];

const show = n => {
    if (!S.includes(n)) n = 'login';

    S.forEach(s => {
        $('#' + s).hidden = s !== n;
    });

    $('#nav').hidden = !['home', 'appointments', 'certificates', 'profile'].includes(n);

    $$('#nav button').forEach(b => {
        b.classList.toggle('on', b.dataset.go === n);
    });

    scrollTo(0, 0);
};

const go = n => {
    location.hash = n;
};

addEventListener('hashchange', () => {
    show(location.hash.slice(1));
});

// ==========================================
// 5. APPOINTMENTS
// ==========================================

let appointments = [];
let certificateRequests = [];
let announcements = [];
let tab = 'up';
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

function renderAnnouncements() {
    const pinnedAnnouncement = announcements.find(announcement => announcement.pinned);
    const pinnedElement = $('#pinnedAnnouncement');
    pinnedElement.hidden = !pinnedAnnouncement;
    pinnedElement.innerHTML = pinnedAnnouncement
        ? `<em>PINNED</em><span>${escapeHtml(pinnedAnnouncement.title)}</span>`
        : '';

    const list = $('#announcementsList');
    list.innerHTML = announcements.length
        ? announcements.slice(0, 3).map(announcement => {
            const publishedDate = announcement.publishedAt
                ? new Date(announcement.publishedAt).toLocaleDateString('en-PH', {
                    month: 'short',
                    day: 'numeric',
                    year: 'numeric'
                })
                : '';
            return `
                <article class="ann">
                    <div class="m">
                        <span class="tag">${escapeHtml(announcement.category)}</span>
                        <time>${escapeHtml(publishedDate)}</time>
                    </div>
                    <h4>${escapeHtml(announcement.title)}</h4>
                    <p>${escapeHtml(announcement.body)}</p>
                </article>
            `;
        }).join('')
        : '<div class="ann"><p class="empty">No announcements yet.</p></div>';
}

async function loadAnnouncements() {
    const response = await fetch(`${API_URL}/api/announcements`, {
        headers: { 'Accept': 'application/json' }
    });
    announcements = await readApiResponse(response, 'Unable to load announcements.');
    renderAnnouncements();
}

// ==========================================
// 6. RENDER APPOINTMENTS
// ==========================================

function renderList() {
    const statuses = {
        up: ['pending', 'confirmed'],
        past: ['completed'],
        cx: ['cancelled']
    };
    const L = appointments.filter(appointment =>
        statuses[tab].includes(appointment.status)
    );

    const T = {
        up: 'Your upcoming visits',
        past: 'Your past visits',
        cx: 'Your canceled visits'
    };

    $('#ctitle').textContent = T[tab];

    $('#ccount').textContent =
        L.length + (L.length === 1
            ? ' appointment'
            : ' appointments');

    $('#list').innerHTML = L.length
        ? L.map(a => `
            <button class="ap" data-appointment-id="${escapeHtml(a.id)}">
                <div class="t">
                    <div class="av">${escapeHtml(a.doctorName.slice(0, 2).toUpperCase())}</div>
                    <div>
                        <b>${escapeHtml(a.doctorName)}</b>
                        <small>${escapeHtml(a.department)}</small>
                    </div>
                    <i data-i="chev"></i>
                </div>

                <div class="bt">
                    <span>${escapeHtml(a.date.slice(0, 10))} · ${escapeHtml(a.time)}</span>
                    <span class="st ${a.status === 'cancelled' ? 'x' : a.status === 'pending' ? 'pending' : ''}">
                        ${a.status === 'pending' ? 'Waiting for confirmation' : tab === 'cx' ? 'Canceled' : tab === 'past' ? 'Completed' : 'Confirmed'}
                    </span>
                </div>
                ${a.adminMessage ? `
                    <div class="appointment-message">
                        <b>Message from the clinic</b>
                        <p>${escapeHtml(a.adminMessage)}</p>
                    </div>
                ` : ''}
            </button>
        `).join('')
        : '<p class="empty">No appointments here yet.</p>';

    icons();
    renderNext();
}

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

function renderCertificateRequests() {
    const container = $('#myCertificateRequests');
    container.innerHTML = certificateRequests.length
        ? certificateRequests.map(request => `
            <div class="certificate-row">
                <div><b>${escapeHtml(request.certificateType)}</b><small>${escapeHtml(request.requestedAt.slice(0, 10))}</small></div>
                <span class="st ${request.status === 'rejected' ? 'x' : ''}">${escapeHtml(request.status)}</span>
            </div>
        `).join('')
        : '<p class="empty">You have not submitted any certificate requests.</p>';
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

async function refreshPortalData(notify = false) {
    if (!authToken || dashboardRefreshInProgress) return [];

    dashboardRefreshInProgress = true;
    const tasks = [
        loadAppointments(),
        loadCertificateRequests(),
        loadAnnouncements()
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

        return errors;
    } finally {
        dashboardRefreshInProgress = false;
    }
}

// ==========================================
// 7. NEXT APPOINTMENT
// ==========================================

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
                <div class="ic"><i data-i="cal"></i></div>
                <div>
                    <h3>Next Appointment</h3>
                    <small>Your upcoming visit</small>
                </div>
                <span class="badge ${isPending ? 'pending' : ''}">
                    ${isPending ? 'Awaiting confirmation' : 'Confirmed'}
                </span>
            </div>

            <div class="date">
                <div>
                    <b>${escapeHtml(a.date.slice(0, 10))}</b>
                    <span>${escapeHtml(a.time)}</span>
                </div>
            </div>

            <div class="row2">
                <span>Department<b>${escapeHtml(a.department)}</b></span>
                <span style="text-align:right">
                    Doctor<b>${escapeHtml(a.doctorName)}</b>
                </span>
            </div>

            <div class="acts">
                <button data-t="Pick a new date and time for this visit">
                    Reschedule
                </button>
                <button class="cx" data-cancel-id="${escapeHtml(a.id)}">Cancel</button>
            </div>
        `
        : `
            <div class="ch">
                <div class="ic"><i data-i="cal"></i></div>
                <div>
                    <h3>Next Appointment</h3>
                    <small>No upcoming appointments</small>
                </div>
            </div>
            <p class="empty">You have no appointments yet. Book one when you're ready.</p>
            <button class="btn" type="button" data-book>Book an appointment</button>
        `;

    const queueAppointment = a?.status === 'pending'
        ? '<p class="empty">Your booking is waiting for admin confirmation. Your queue number will be assigned after confirmation.</p>'
        : a && a.queueNumber
        ? `<p class="empty">Your appointment ticket is <b>#${escapeHtml(a.queueNumber)}</b>.</p>`
        : '<p class="empty">Your queue number will appear here after you book an appointment.</p>';
    $('#queueStatus').innerHTML = `
        <div class="ch">
            <div class="ic"><i data-i="cal"></i></div>
            <div><h3>Queue Status</h3><small>${a ? escapeHtml(a.department) : 'No appointment yet'}</small></div>
        </div>
        ${queueAppointment}
    `;

    icons();
}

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
        tab = 'up';
        $$('#tabs button').forEach(button => {
            button.classList.toggle('on', button.dataset.k === tab);
        });
        renderList();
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
    toast('Appointment canceled.');
}

// ==========================================
// 8. GENERAL CLICK EVENTS
// ==========================================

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
        return;
    }

    const ap = e.target.closest('.ap');

    if (ap) {
        toast('Queue number and visit details open here');
    }
});

// ==========================================
// 9. APPOINTMENT TABS
// ==========================================

$('#tabs').addEventListener('click', e => {
    const b = e.target.closest('button');

    if (!b) return;

    tab = b.dataset.k;

    $$('#tabs button').forEach(x => {
        x.classList.toggle('on', x === b);
    });

    renderList();
});

// ==========================================
// 10. SHOW / HIDE PASSWORD
// ==========================================

$('#show').onclick = () => {
    const p = $('#pw');

    const h = p.type === 'password';

    p.type = h ? 'text' : 'password';

    $('#show').textContent = h ? 'Hide' : 'Show';
};

// ==========================================
// 11. PATIENT REGISTRATION
// ==========================================

$('#registerForm').addEventListener('submit', async e => {

    e.preventDefault();

    if (location.protocol === 'file:') {
        toast('Open MIASCS from its local web server, not from a file URL.');
        return;
    }

    const form = e.currentTarget;

    const password = $('#regPassword').value;
    const confirm = $('#regConfirm').value;

    // Validate form
    if (!form.reportValidity()) return;

    // Check password confirmation
    if (password !== confirm) {

        $('#regConfirm').setCustomValidity(
            'Passwords do not match.'
        );

        $('#regConfirm').reportValidity();

        return;
    }

    $('#regConfirm').setCustomValidity('');

    // Collect patient information
    const patientData = {
        name: $('#regName').value.trim(),
        email: $('#regEmail').value.trim(),
        username: $('#regUser').value.trim(),
        phone: $('#regPhone').value.trim(),
        password: password
    };

    const submitButton = form.querySelector(
        'button[type="submit"]'
    );

    submitButton.disabled = true;
    submitButton.textContent = 'Creating Account...';

    try {

        const response = await fetch(
            `${API_URL}/api/auth/register`,
            {
                method: 'POST',

                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json'
                },

                body: JSON.stringify(patientData)
            }
        );

        await readApiResponse(response, 'Registration failed.');

        // Successful registration
        toast('Account created successfully!');

        // Automatically fill login username
        $('#u').value = patientData.username;

        // Clear registration fields
        form.reset();

        // Return to login
        setTimeout(() => {
            go('login');
        }, 1200);

    } catch (error) {

        console.error('Registration error:', error);

        toast(
            error instanceof TypeError
                ? 'Unable to reach the server. Check that the backend is running and VITE_API_URL is configured.'
                : error.message || 'Registration failed.'
        );

    } finally {

        submitButton.disabled = false;

        submitButton.textContent = 'Create Patient Account';
    }
});

// Clear password validation
$('#regConfirm').addEventListener('input', () => {
    $('#regConfirm').setCustomValidity('');
});

// ==========================================
// 12. PATIENT LOGIN
// ==========================================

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

        const response = await fetch(
            `${API_URL}/api/auth/login`,
            {
                method: 'POST',

                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json'
                },

                body: JSON.stringify({ identifier, password })
            }
        );

        const result = await readApiResponse(response, 'Invalid login credentials.');

        authToken = result.token;
        sessionStorage.setItem(PATIENT_TOKEN_KEY, authToken);

        appointments = [];
        renderList();
        const patient = result.patient;
        const username = patient.username || identifier;

        renderPatientProfile(patient, username);

        // Open patient dashboard
        go('home');

        toast('Login successful!');
        await refreshPortalData();

    } catch (error) {

        console.error('Login error:', error);

        toast(
            error instanceof TypeError
                ? 'Unable to reach the server. Check that the backend is running and VITE_API_URL is configured.'
                : error.message || 'Unable to log in.'
        );

    } finally {

        loginButton.disabled = false;
        loginButton.textContent = 'Login';
    }
};

function renderPatientProfile(patient, fallbackUsername = '') {
    const username = patient.username || fallbackUsername;
    $('#homeGreeting').textContent = `Welcome, ${username}`;
    $('#profileUsername').textContent = username;
    $('#patientCode').textContent = `Patient ID: ${patient.patientCode}`;
    $$('[data-account-initials]').forEach(element => {
        element.textContent = username.slice(0, 2).toUpperCase();
    });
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
        show('home');
        if (location.hash !== '#home') go('home');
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

// ==========================================
// 13. LOGOUT
// ==========================================

$('#logout').onclick = () => {

    authToken = null;
    sessionStorage.removeItem(PATIENT_TOKEN_KEY);
    appointments = [];
    certificateRequests = [];
    renderList();
    $('#bookingForm').hidden = true;

    $('#pw').value = '';

    go('login');

    toast('You have been logged out.');
};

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
setInterval(refreshWhenVisible, 60_000);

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
        toast(
            error instanceof TypeError
                ? 'Unable to reach the server. Check that the backend is running and VITE_API_URL is configured.'
                : error.message || 'Unable to submit your certificate request.'
        );
    } finally {
        submitButton.disabled = false;
        submitButton.textContent = 'Submit Request';
    }
});

// ==========================================
// 15. APPOINTMENT REMINDERS
// ==========================================

$('#rem').onclick = e => {

    const on =
        e.currentTarget.getAttribute('aria-checked') !== 'true';

    e.currentTarget.setAttribute('aria-checked', on);

    toast(
        on
            ? 'Reminders turned on'
            : 'Reminders turned off'
    );
};

// ==========================================
// 16. INITIALIZE APPLICATION
// ==========================================

icons();

renderList();

show(authToken ? 'login' : (location.hash.slice(1) || 'login'));
restorePatientSession();
