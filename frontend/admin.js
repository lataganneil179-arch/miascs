const env = import.meta.env || {};
const configuredApiUrl = env.VITE_API_URL?.trim();
const API_URL = (
  configuredApiUrl ||
  (env.DEV || ["localhost", "127.0.0.1"].includes(location.hostname)
    ? "http://127.0.0.1:8000"
    : "https://miascs.onrender.com")
).replace(/\/+$/, "");

const TOKEN_KEY = "miascsAdminToken";
const ADMIN_KEY = "miascsAdminProfile";
const $ = (selector) => document.querySelector(selector);
function readStoredAdmin() {
  const stored = sessionStorage.getItem(ADMIN_KEY);
  if (!stored) return null;
  try {
    return JSON.parse(stored);
  } catch {
    sessionStorage.removeItem(ADMIN_KEY);
    sessionStorage.removeItem(TOKEN_KEY);
    return null;
  }
}

const state = {
  token: sessionStorage.getItem(TOKEN_KEY),
  admin: readStoredAdmin(),
  dashboard: null,
  queues: [],
  doctors: [],
  appointments: [],
  patients: [],
  certificates: [],
  announcements: [],
  activePage: "dashboard",
  selectedQueue: "",
};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

async function api(path, options = {}, authenticated = true) {
  const headers = new Headers(options.headers || {});
  headers.set("Accept", "application/json");
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (authenticated && state.token) {
    headers.set("Authorization", `Bearer ${state.token}`);
  }

  const response = await fetch(`${API_URL}${path}`, { ...options, headers });
  const text = await response.text();
  let result = {};
  if (text) {
    try {
      result = JSON.parse(text);
    } catch {
      result = { detail: text };
    }
  }
  if (!response.ok) {
    if (response.status === 401 && authenticated && state.token) {
      endSession();
      toast("Your administrator session has expired. Please sign in again.");
    }
    const detail = result.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => typeof item === "string" ? item : item?.msg).filter(Boolean).join("; ")
      : typeof detail === "string" ? detail : "";
    throw new Error(message || `Request failed (${response.status}).`);
  }
  return result;
}

function toast(message) {
  const element = $("#toast");
  element.textContent = message;
  element.classList.add("visible");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => element.classList.remove("visible"), 3500);
}

function showPageError(message = "") {
  const element = $("#pageError");
  element.textContent = message;
  element.hidden = !message;
}

function setSession(admin, token) {
  state.admin = admin;
  state.token = token;
  sessionStorage.setItem(TOKEN_KEY, token);
  sessionStorage.setItem(ADMIN_KEY, JSON.stringify(admin));
  $("#loginScreen").hidden = true;
  $("#adminApp").hidden = false;
  renderAdminProfile();
}

function endSession() {
  state.token = null;
  state.admin = null;
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(ADMIN_KEY);
  $("#adminApp").hidden = true;
  $("#loginScreen").hidden = false;
  $("#adminPassword").value = "";
  $("#loginError").hidden = true;
  closeSidebar();
}

function renderAdminProfile() {
  const admin = state.admin || {};
  const name = admin.name || admin.username || "MIASCS Staff";
  const initials = name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
  $("#topAdminName").textContent = name;
  $("#adminInitials").textContent = initials || "MI";
  $("#greeting").textContent = `${greeting()}, ${name}!`;
  $("#settingsName").textContent = name;
  $("#settingsEmail").textContent = admin.email || "Administrator account";
}

function greeting() {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

function updateClock() {
  $("#topDate").textContent = new Intl.DateTimeFormat("en-PH", {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date());
}

function formatDate(value, options = { month: "short", day: "numeric", year: "numeric" }) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : new Intl.DateTimeFormat("en-PH", options).format(date);
}

function dateInputToday() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function formatClaimDate(value) {
  if (!value) return "—";
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return "—";
  return new Intl.DateTimeFormat("en-PH", { month: "short", day: "numeric", year: "numeric" })
    .format(new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
}

function formatTime(value) {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? ""
    : new Intl.DateTimeFormat("en-PH", { hour: "numeric", minute: "2-digit" }).format(date);
}

function setEmptyRow(colspan, message) {
  return `<tr><td class="empty-state" colspan="${colspan}">${escapeHtml(message)}</td></tr>`;
}

function badge(value) {
  const safe = String(value || "pending").toLowerCase();
  return `<span class="badge ${escapeHtml(safe)}">${escapeHtml(safe)}</span>`;
}

function selectedQueue() {
  return state.queues.find((queue) => queue.id === state.selectedQueue) || state.queues[0] || null;
}

function renderQueueBody(queue) {
  if (!queue) return '<p class="empty-state">No queue data is available yet.</p>';
  const ahead = Math.max(queue.lastIssued - queue.nowServing, 0);
  const ratio = queue.lastIssued > 0
    ? Math.min(100, Math.round((queue.nowServing / queue.lastIssued) * 100))
    : 0;
  return `
    <div class="queue-number-row">
      <div class="queue-number current"><span>Now Serving</span><strong>#${queue.nowServing}</strong></div>
      <div class="queue-number"><span>Last Ticket Issued</span><strong>#${queue.lastIssued}</strong></div>
    </div>
    <div class="queue-meta"><span>${ahead} patient${ahead === 1 ? "" : "s"} waiting</span><span>${queue.isLive ? "Queue is live" : "Queue paused"}</span></div>
    <div class="queue-track" aria-label="${ratio}% of tickets called"><span style="width:${ratio}%"></span></div>`;
}

function renderDashboard() {
  const dashboard = state.dashboard;
  if (dashboard) {
    $("#statPatients").textContent = Number(dashboard.totalPatients).toLocaleString();
    $("#statAppointments").textContent = Number(dashboard.todaysAppointments).toLocaleString();
    $("#statCompleted").textContent = Number(dashboard.completedToday).toLocaleString();
    $("#statRequests").textContent = Number(dashboard.pendingCertificates).toLocaleString();
  }

  const queueSelect = $("#dashboardQueueSelect");
  queueSelect.innerHTML = state.queues.map((queue) =>
    `<option value="${escapeHtml(queue.id)}">${escapeHtml(queue.department)}</option>`
  ).join("");
  if (state.queues.some((queue) => queue.id === state.selectedQueue)) {
    queueSelect.value = state.selectedQueue;
  } else {
    state.selectedQueue = state.queues[0]?.id || "";
    queueSelect.value = state.selectedQueue;
  }
  const activeQueue = selectedQueue();
  $("#dashboardQueueBody").innerHTML = renderQueueBody(activeQueue);
  $("#dashboardCallNext").disabled = !activeQueue || activeQueue.nowServing >= activeQueue.lastIssued;

  const pending = state.certificates.filter((request) => request.status === "pending").slice(0, 4);
  $("#dashboardCertificates").innerHTML = pending.length
    ? pending.map((request) => `
      <tr>
        <td><strong>${escapeHtml(request.patientName)}</strong><small>${escapeHtml(request.patientCode)}</small></td>
        <td>${escapeHtml(request.certificateType)}</td>
        <td>${escapeHtml(formatDate(request.requestedAt, { month: "short", day: "numeric" }))}</td>
        <td>${badge(request.status)}</td>
      </tr>`).join("")
    : setEmptyRow(4, "No pending certificate requests.");

  $("#dashboardAnnouncements").innerHTML = announcementMarkup(state.announcements.slice(0, 3));
}

function announcementMarkup(items, canDelete = false) {
  if (!items.length) return '<p class="empty-state">No announcements have been published.</p>';
  return items.map((item) => `
    <article class="announcement-item">
      <div class="announcement-meta"><span>${escapeHtml(item.category)}</span><time>${escapeHtml(formatDate(item.publishedAt))}</time></div>
      <h3>${escapeHtml(item.title)}${item.pinned ? " · Pinned" : ""}</h3>
      <p>${escapeHtml(item.body)}</p>
      ${canDelete ? `<button class="row-action danger" type="button" data-announcement-delete="${escapeHtml(item.id)}">Delete</button>` : ""}
    </article>`).join("");
}

function renderAppointments() {
  const query = $("#appointmentSearch").value.trim().toLowerCase();
  const items = state.appointments.filter((item) =>
    [item.patientName, item.patientCode, item.doctorName, item.department]
      .some((value) => String(value || "").toLowerCase().includes(query))
  );
  $("#appointmentsTable").innerHTML = items.length
    ? items.map((item) => `
      <tr>
        <td><strong>${escapeHtml(item.patientName)}</strong><small>${escapeHtml(item.patientCode)}</small></td>
        <td><strong>${escapeHtml(item.doctorName)}</strong><small>${escapeHtml(item.department)}</small></td>
        <td>${escapeHtml(formatDate(item.date))}<small>${escapeHtml(item.time)}</small></td>
        <td>${item.queueNumber == null ? "—" : `#${escapeHtml(item.queueNumber)}`}</td>
        <td>${badge(item.status)}</td>
        <td>${item.status === "pending" ? `
          <button class="row-action" type="button" data-appointment-action="confirmed" data-id="${escapeHtml(item.id)}">Confirm booking</button>
          <button class="row-action danger" type="button" data-appointment-action="cancelled" data-id="${escapeHtml(item.id)}">Cancel</button>`
          : item.status === "confirmed" ? `
            <button class="row-action" type="button" data-appointment-action="completed" data-id="${escapeHtml(item.id)}">Complete</button>
            <button class="row-action danger" type="button" data-appointment-action="cancelled" data-id="${escapeHtml(item.id)}">Cancel</button>`
            : ""}
          <button class="row-action" type="button" data-appointment-message="${escapeHtml(item.id)}">${item.adminMessage ? "Edit message" : "Add message"}</button>
          ${item.status === "completed" || item.status === "cancelled" ? `
          <button class="row-action danger" type="button" data-appointment-delete="${escapeHtml(item.id)}">Delete</button>`
            : ""}
        </td>
      </tr>`).join("")
    : setEmptyRow(6, query ? "No matching appointments." : "No appointments found.");
}

function renderPatients() {
  const query = $("#patientSearch").value.trim().toLowerCase();
  const items = state.patients.filter((patient) =>
    [patient.name, patient.email, patient.phone, patient.patientCode,
      patient.emailVerified ? "verified" : "unverified"]
      .some((value) => String(value || "").toLowerCase().includes(query))
  );
  $("#patientsTable").innerHTML = items.length
    ? items.map((patient) => `
      <tr>
        <td><strong>${escapeHtml(patient.name)}</strong><small>${escapeHtml(patient.username)}</small></td>
        <td>${escapeHtml(patient.patientCode || "—")}</td>
        <td>${escapeHtml(patient.email)}<small>${escapeHtml(patient.phone)}</small></td>
        <td>${badge(patient.emailVerified ? "verified" : "unverified")}</td>
        <td>${escapeHtml(formatDate(patient.createdAt))}</td>
        <td>${badge(patient.isActive ? "active" : "inactive")}</td>
        <td>
          <button class="row-action" type="button" data-patient-reset="${escapeHtml(patient.id)}">Reset password</button>
          <button class="row-action ${patient.isActive ? "danger" : ""}" type="button" data-patient-toggle="${escapeHtml(patient.id)}" data-active="${patient.isActive}">${patient.isActive ? "Deactivate" : "Reactivate"}</button>
          <button class="row-action danger" type="button" data-patient-delete="${escapeHtml(patient.id)}">Delete account</button>
        </td>
      </tr>`).join("")
    : setEmptyRow(7, query ? "No matching patients." : "No patient accounts found.");
}

function renderDoctors() {
  $("#doctorsTable").innerHTML = state.doctors.length
    ? state.doctors.map((doctor) => `
      <tr><td><strong>${escapeHtml(doctor.name)}</strong></td>
      <td>${escapeHtml(doctor.department)}</td>
      <td><button class="row-action danger" type="button" data-doctor-delete="${escapeHtml(doctor.id)}">Remove</button></td></tr>`).join("")
    : setEmptyRow(3, "No doctors have been added.");
}

function renderCertificates() {
  $("#certificatesTable").innerHTML = state.certificates.length
    ? state.certificates.map((request) => `
      <tr>
        <td><strong>${escapeHtml(request.patientName)}</strong><small>${escapeHtml(request.patientCode)}</small></td>
        <td>${escapeHtml(request.certificateType)}</td>
        <td>${escapeHtml(formatDate(request.requestedAt))}</td>
        <td>${badge(request.status)}</td>
        <td>${request.claimDate ? escapeHtml(formatClaimDate(request.claimDate)) : "—"}</td>
        <td>${request.status === "pending" ? `
          <label class="claim-date-label">Claim date<input type="date" min="${dateInputToday()}" data-certificate-claim-date="${escapeHtml(request.id)}" aria-label="Claim date for ${escapeHtml(request.patientName)}"></label>
          <button class="row-action" type="button" data-certificate-action="approved" data-id="${escapeHtml(request.id)}">Approve</button>
          <button class="row-action danger" type="button" data-certificate-action="rejected" data-id="${escapeHtml(request.id)}">Reject</button>`
          : request.status === "approved" ? `
          <button class="row-action" type="button" data-certificate-action="completed" data-id="${escapeHtml(request.id)}">Complete</button>`
            : ""}
          <button class="row-action danger" type="button" data-certificate-delete="${escapeHtml(request.id)}">Delete</button>
        </td>
      </tr>`).join("")
    : setEmptyRow(6, "No certificate requests found.");
}

function renderQueues() {
  $("#queuesGrid").innerHTML = state.queues.length
    ? state.queues.map((queue) => {
      const ahead = Math.max(queue.lastIssued - queue.nowServing, 0);
      return `
        <article class="panel queue-card">
          <div class="panel-heading"><div><p class="eyebrow">DEPARTMENT QUEUE</p><h2>${escapeHtml(queue.department)}</h2></div>${badge(queue.isLive ? "active" : "paused")}</div>
          ${renderQueueBody(queue)}
          <button class="primary-button call-next" type="button" data-queue-next="${escapeHtml(queue.id)}" ${queue.nowServing >= queue.lastIssued ? "disabled" : ""}>Call Next Patient <span aria-hidden="true">→</span></button>
        </article>`;
    }).join("")
    : '<article class="panel"><p class="empty-state">No queues are configured.</p></article>';
}

function renderAnnouncements() {
  $("#announcementsList").innerHTML = announcementMarkup(state.announcements, true);
}

function renderReports() {
  const counts = state.appointments.reduce((summary, item) => {
    summary[item.status] = (summary[item.status] || 0) + 1;
    return summary;
  }, {});
  $("#reportTotal").textContent = state.appointments.length.toLocaleString();
  $("#reportCompleted").textContent = (counts.completed || 0).toLocaleString();
  $("#reportConfirmed").textContent = (counts.confirmed || 0).toLocaleString();
  $("#reportCancelled").textContent = (counts.cancelled || 0).toLocaleString();
  const items = [...state.appointments].sort((a, b) => String(b.date).localeCompare(String(a.date))).slice(0, 20);
  $("#reportsTable").innerHTML = items.length
    ? items.map((item) => `
      <tr><td><strong>${escapeHtml(item.patientName)}</strong><small>${escapeHtml(item.patientCode)}</small></td>
      <td>${escapeHtml(item.department)}</td><td>${escapeHtml(formatDate(item.date))}</td><td>${badge(item.status)}</td></tr>`).join("")
    : setEmptyRow(4, "No appointment data available.");
}

function renderPage(page) {
  state.activePage = page;
  showPageError("");
  document.querySelectorAll(".page-view").forEach((view) => {
    view.hidden = view.id !== `page-${page}`;
  });
  document.querySelectorAll(".nav-item[data-nav]").forEach((button) => {
    button.classList.toggle("active", button.dataset.nav === page);
  });
  closeSidebar();
}

function closeSidebar() {
  $("#sidebar").classList.remove("is-open");
  $("#sidebarScrim").hidden = true;
}

async function refreshAll() {
  showPageError("");
  const [dashboard, queues, appointments, patients, doctors, certificates, announcements] = await Promise.all([
    api("/api/admin/dashboard"),
    api("/api/admin/queues"),
    api("/api/admin/appointments"),
    api("/api/admin/patients"),
    api("/api/admin/doctors"),
    api("/api/admin/certificate-requests"),
    api("/api/announcements", {}, false),
  ]);
  state.dashboard = dashboard;
  state.queues = queues;
  state.appointments = appointments;
  state.patients = patients;
  state.doctors = doctors;
  state.certificates = certificates;
  state.announcements = announcements;
  renderDashboard();
  renderAppointments();
  renderPatients();
  renderDoctors();
  renderCertificates();
  renderQueues();
  renderAnnouncements();
  renderReports();
}

async function enterAdmin(admin, token) {
  setSession(admin, token);
  renderPage("dashboard");
  try {
    await refreshAll();
  } catch (error) {
    showPageError(error.message || "Unable to load the staff dashboard.");
  }
}

async function updateQueue(queueId) {
  const button = $("#dashboardCallNext");
  button.disabled = true;
  try {
    const updated = await api(`/api/admin/queues/${encodeURIComponent(queueId)}/next`, {
      method: "POST",
    });
    state.queues = state.queues.map((queue) => queue.id === updated.id ? updated : queue);
    renderDashboard();
    renderQueues();
    toast(`${updated.department}: now serving #${updated.nowServing}.`);
  } catch (error) {
    showPageError(error.message || "Unable to call the next patient.");
  } finally {
    button.disabled = false;
    const queue = selectedQueue();
    button.disabled = !queue || queue.nowServing >= queue.lastIssued;
  }
}

async function updateAppointment(appointmentId, newStatus) {
  if (newStatus === "cancelled" && !window.confirm("Cancel this appointment?")) return;
  if (newStatus === "confirmed" && !window.confirm(
    "Confirm this booking? The patient will be able to attend on the booked date."
  )) return;
  try {
    await api(`/api/admin/appointments/${encodeURIComponent(appointmentId)}`, {
      method: "PATCH",
      body: JSON.stringify({ status: newStatus }),
    });
    const message = {
      confirmed: "Booking confirmed. The patient may attend on the booked date.",
      completed: "Appointment marked complete.",
      cancelled: "Appointment cancelled.",
    };
    toast(message[newStatus] || "Appointment updated.");
    await refreshAll();
  } catch (error) {
    if (
      newStatus === "completed"
      && error.message === "An appointment can only be completed after its booked date and time"
    ) {
      toast("Hindi pa puwedeng i-complete. Hindi pa lumilipas ang schedule ng appointment.");
      return;
    }
    showPageError(error.message || "Unable to update appointment.");
  }
}

async function messageAppointment(appointmentId) {
  const appointment = state.appointments.find((item) => item.id === appointmentId);
  if (!appointment) return;
  const message = window.prompt(
    `Message for ${appointment.patientName} (up to 1,000 characters):`,
    appointment.adminMessage || "",
  );
  if (message === null) return;
  if (!message.trim()) {
    toast("Please enter a message for the patient.");
    return;
  }
  try {
    await api(`/api/admin/appointments/${encodeURIComponent(appointmentId)}/message`, {
      method: "PATCH",
      body: JSON.stringify({ message }),
    });
    toast("Message sent to the patient.");
    await refreshAll();
  } catch (error) {
    showPageError(error.message || "Unable to send the patient message.");
  }
}

async function deleteAppointment(appointmentId) {
  const appointment = state.appointments.find((item) => item.id === appointmentId);
  if (!appointment || !window.confirm(
    `Permanently delete this appointment for ${appointment.patientName}?`
  )) return;
  try {
    await api(`/api/admin/appointments/${encodeURIComponent(appointmentId)}`, {
      method: "DELETE",
    });
    await refreshAll();
    toast("Appointment deleted.");
  } catch (error) {
    showPageError(error.message || "Unable to delete appointment.");
  }
}

async function removeDoctor(doctorId) {
  const doctor = state.doctors.find((item) => item.id === doctorId);
  if (!doctor || !window.confirm(
    `Remove ${doctor.name} from the booking list? Existing appointment records will remain.`
  )) return;
  try {
    await api(`/api/admin/doctors/${encodeURIComponent(doctorId)}`, {
      method: "DELETE",
    });
    await refreshAll();
    toast("Doctor removed from the booking list.");
  } catch (error) {
    showPageError(error.message || "Unable to remove doctor.");
  }
}

async function updatePatient(patientId, isActive) {
  const action = isActive ? "reactivate" : "deactivate";
  if (!window.confirm(`Are you sure you want to ${action} this patient account?`)) return;
  try {
    await api(`/api/admin/patients/${encodeURIComponent(patientId)}`, {
      method: "PATCH",
      body: JSON.stringify({ isActive }),
    });
    toast(`Patient account ${isActive ? "reactivated" : "deactivated"}.`);
    await refreshAll();
  } catch (error) {
    showPageError(error.message || "Unable to update patient account.");
  }
}

async function resetPatientPassword(patientId) {
  const patient = state.patients.find((item) => item.id === patientId);
  if (!patient) return;

  const newPassword = window.prompt(
    `Set a temporary password for ${patient.name}. Use at least 12 characters with uppercase, lowercase, a number, and a symbol.`
  );
  if (newPassword === null) return;
  const confirmation = window.prompt("Re-enter the temporary password to confirm.");
  if (newPassword !== confirmation) {
    toast("The passwords did not match. No changes were made.");
    return;
  }

  try {
    await api(`/api/admin/patients/${encodeURIComponent(patientId)}/password`, {
      method: "POST",
      body: JSON.stringify({ newPassword }),
    });
    toast("Password reset. Share the temporary password with the patient privately.");
  } catch (error) {
    showPageError(error.message || "Unable to reset patient password.");
  }
}

async function deletePatient(patientId) {
  const patient = state.patients.find((item) => item.id === patientId);
  if (!patient || !window.confirm(
    `Permanently delete ${patient.name}'s account, appointments, and certificate requests? This cannot be undone.`
  )) return;
  try {
    await api(`/api/admin/patients/${encodeURIComponent(patientId)}`, {
      method: "DELETE",
    });
    await refreshAll();
    toast("Patient account and related records deleted.");
  } catch (error) {
    showPageError(error.message || "Unable to delete patient account.");
  }
}

async function updateCertificate(requestId, newStatus) {
  if (newStatus === "rejected" && !window.confirm("Reject this certificate request?")) return;
  const request = state.certificates.find((item) => item.id === requestId);
  if (newStatus === "completed" && (!request || !window.confirm(
    `Mark ${request.certificateType} for ${request.patientName} as claimed?`
  ))) return;
  const claimDate = $(`[data-certificate-claim-date="${CSS.escape(requestId)}"]`)?.value;
  if (newStatus === "approved" && !claimDate) {
    showPageError("Choose a claim date before approving this request.");
    return;
  }
  try {
    await api(`/api/admin/certificate-requests/${encodeURIComponent(requestId)}`, {
      method: "PATCH",
      body: JSON.stringify({
        status: newStatus,
        ...(newStatus === "approved" ? { claimDate } : {}),
      }),
    });
    toast(newStatus === "completed" ? "Certificate marked as claimed." : `Certificate request ${newStatus}.`);
    await refreshAll();
  } catch (error) {
    showPageError(error.message || "Unable to update certificate request.");
  }
}

async function deleteCertificateRequest(requestId) {
  const request = state.certificates.find((item) => item.id === requestId);
  if (!request || !window.confirm(
    `Permanently delete the ${request.certificateType} request from ${request.patientName}?`
  )) return;
  try {
    await api(`/api/admin/certificate-requests/${encodeURIComponent(requestId)}`, {
      method: "DELETE",
    });
    await refreshAll();
    toast("Certificate request deleted.");
  } catch (error) {
    showPageError(error.message || "Unable to delete certificate request.");
  }
}

async function deleteAnnouncement(announcementId) {
  const announcement = state.announcements.find((item) => item.id === announcementId);
  if (!announcement || !window.confirm(
    `Permanently delete the announcement "${announcement.title}"?`
  )) return;
  try {
    await api(`/api/admin/announcements/${encodeURIComponent(announcementId)}`, {
      method: "DELETE",
    });
    await refreshAll();
    toast("Announcement deleted.");
  } catch (error) {
    showPageError(error.message || "Unable to delete announcement.");
  }
}

function downloadAppointmentsCsv() {
  const columns = ["patient", "patientCode", "doctor", "department", "date", "time", "queueNumber", "status"];
  const rows = state.appointments.map((item) => [
    item.patientName,
    item.patientCode,
    item.doctorName,
    item.department,
    item.date,
    item.time,
    item.queueNumber ?? "",
    item.status,
  ]);
  const csv = [columns, ...rows]
    .map((row) => row.map((value) => `"${String(value ?? "").replace(/"/g, '""')}"`).join(","))
    .join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `miascs-appointments-${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

$("#adminLoginForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = $("#loginButton");
  const errorElement = $("#loginError");
  errorElement.hidden = true;
  button.disabled = true;
  button.textContent = "Signing in…";
  try {
    const result = await api("/api/admin/auth/login", {
      method: "POST",
      body: JSON.stringify({
        identifier: $("#adminIdentifier").value.trim(),
        password: $("#adminPassword").value,
      }),
    }, false);
    await enterAdmin(result.admin, result.token);
  } catch (error) {
    errorElement.textContent = error instanceof TypeError
      ? "Unable to reach the server. Check that the backend is running."
      : error.message || "Unable to sign in.";
    errorElement.hidden = false;
  } finally {
    button.disabled = false;
    button.textContent = "Sign in";
  }
});

$("#togglePassword").addEventListener("click", () => {
  const password = $("#adminPassword");
  const visible = password.type === "password";
  password.type = visible ? "text" : "password";
  $("#togglePassword").textContent = visible ? "Hide" : "Show";
  $("#togglePassword").setAttribute("aria-label", visible ? "Hide password" : "Show password");
});

document.querySelectorAll("[data-nav]").forEach((button) => {
  button.addEventListener("click", () => renderPage(button.dataset.nav));
});

document.querySelectorAll("[data-refresh]").forEach((button) => {
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await refreshAll();
      toast("Dashboard data refreshed.");
    } catch (error) {
      showPageError(error.message || "Unable to refresh dashboard data.");
    } finally {
      button.disabled = false;
    }
  });
});

$("#dashboardQueueSelect").addEventListener("change", (event) => {
  state.selectedQueue = event.target.value;
  renderDashboard();
});
$("#dashboardCallNext").addEventListener("click", () => {
  const queue = selectedQueue();
  if (queue) updateQueue(queue.id);
});
$("#queuesGrid").addEventListener("click", (event) => {
  const button = event.target.closest("[data-queue-next]");
  if (button) updateQueue(button.dataset.queueNext);
});
$("#appointmentsTable").addEventListener("click", (event) => {
  const messageButton = event.target.closest("[data-appointment-message]");
  if (messageButton) {
    messageAppointment(messageButton.dataset.appointmentMessage);
    return;
  }
  const deleteButton = event.target.closest("[data-appointment-delete]");
  if (deleteButton) {
    deleteAppointment(deleteButton.dataset.appointmentDelete);
    return;
  }
  const button = event.target.closest("[data-appointment-action]");
  if (button) updateAppointment(button.dataset.id, button.dataset.appointmentAction);
});
$("#patientsTable").addEventListener("click", (event) => {
  const resetButton = event.target.closest("[data-patient-reset]");
  if (resetButton) {
    resetPatientPassword(resetButton.dataset.patientReset);
    return;
  }
  const deleteButton = event.target.closest("[data-patient-delete]");
  if (deleteButton) {
    deletePatient(deleteButton.dataset.patientDelete);
    return;
  }
  const button = event.target.closest("[data-patient-toggle]");
  if (button) updatePatient(button.dataset.patientToggle, button.dataset.active !== "true");
});
$("#doctorsTable").addEventListener("click", (event) => {
  const button = event.target.closest("[data-doctor-delete]");
  if (button) removeDoctor(button.dataset.doctorDelete);
});
$("#certificatesTable").addEventListener("click", (event) => {
  const deleteButton = event.target.closest("[data-certificate-delete]");
  if (deleteButton) {
    deleteCertificateRequest(deleteButton.dataset.certificateDelete);
    return;
  }
  const button = event.target.closest("[data-certificate-action]");
  if (button) updateCertificate(button.dataset.id, button.dataset.certificateAction);
});
$("#announcementsList").addEventListener("click", (event) => {
  const button = event.target.closest("[data-announcement-delete]");
  if (button) deleteAnnouncement(button.dataset.announcementDelete);
});
$("#appointmentSearch").addEventListener("input", renderAppointments);
$("#patientSearch").addEventListener("input", renderPatients);

$("#doctorForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    const formData = new FormData(form);
    await api("/api/admin/doctors", {
      method: "POST",
      body: JSON.stringify({
        name: formData.get("name"),
        department: formData.get("department"),
      }),
    });
    form.reset();
    await refreshAll();
    toast("Doctor added and available for bookings.");
  } catch (error) {
    showPageError(error.message || "Unable to add doctor.");
  } finally {
    button.disabled = false;
  }
});

$("#announcementForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    const formData = new FormData(form);
    await api("/api/admin/announcements", {
      method: "POST",
      body: JSON.stringify({
        category: formData.get("category"),
        title: formData.get("title"),
        body: formData.get("body"),
        pinned: formData.get("pinned") === "on",
      }),
    });
    form.reset();
    await refreshAll();
    toast("Announcement published.");
  } catch (error) {
    showPageError(error.message || "Unable to publish announcement.");
  } finally {
    button.disabled = false;
  }
});

$("#exportAppointments").addEventListener("click", downloadAppointmentsCsv);
$("#logoutButton").addEventListener("click", endSession);
$("#settingsLogout").addEventListener("click", endSession);
$("#menuButton").addEventListener("click", () => {
  $("#sidebar").classList.add("is-open");
  $("#sidebarScrim").hidden = false;
});
$("#sidebarScrim").addEventListener("click", closeSidebar);

updateClock();
setInterval(updateClock, 30_000);
if (state.token) {
  $("#loginScreen").hidden = true;
  $("#adminApp").hidden = false;
  renderAdminProfile();
  refreshAll().catch((error) => showPageError(error.message || "Unable to load the staff dashboard."));
}
