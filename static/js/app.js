let currentUser = null;
let contractorProfile = { business_name: 'Khizer Construct360', tagline: 'Civil Contractors, Builders & Infrastructure Works', phone: '', email: '', address: '', ntn: '' };
let companies = [];
let projectsList = [];
let allProjectsCache = [];
let activeCompanyId = 'ALL';
let divisions = [];
let bills = [];
let currentCategory = 'ALL';
let sortCol = 'ipc_date';
let sortAsc = false;
let chequeFilter = 'ALL';
let chequesData = [];
let boqSheets = [];
let activeBoqId = null;
let invData = null;
let dealsData = [];

const fmt = (n) => Number(n || 0).toLocaleString('en-PK', { maximumFractionDigits: 2 });

function esc(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function toast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 2800);
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && !url.includes('/api/auth/')) {
    showLoginScreen();
    throw new Error('Session expired. Please sign in again.');
  }
  if (!res.ok) {
    throw new Error(data.error || 'Request failed');
  }
  return data;
}

function openModal(id) {
  document.getElementById(id).classList.add('open');
}

function closeModal(id) {
  document.getElementById(id).classList.remove('open');
}

// ==================== NAVIGATION ====================
function toggleSidebar() {
  document.getElementById('sidebar').classList.toggle('collapsed');
}

function renderLetterheadHtml(docTitle) {
  const p = contractorProfile || {};
  return `
    <div class="letterhead">
      <div class="letterhead-brand">
        <h2>${esc(p.business_name || 'Khizer Construct360')}</h2>
        <p>${esc(p.tagline || 'Civil Contractors & Builders')}</p>
        <div style="margin-top:6px; font-size:0.86rem; font-weight:700; color:var(--primary);">${esc(docTitle)}</div>
      </div>
      <div class="letterhead-contact">
        ${p.phone ? `<div><strong>Phone:</strong> ${esc(p.phone)}</div>` : ''}
        ${p.email ? `<div><strong>Email:</strong> ${esc(p.email)}</div>` : ''}
        ${p.address ? `<div><strong>Address:</strong> ${esc(p.address)}</div>` : ''}
        ${p.ntn ? `<div><strong>NTN / Reg:</strong> ${esc(p.ntn)}</div>` : ''}
        <div><strong>Date:</strong> ${new Date().toISOString().slice(0, 10)}</div>
      </div>
    </div>
  `;
}

function renderSignatureHtml() {
  return `
    <div class="signature-row">
      <div class="signature-box">Prepared By / Contractor Signature &amp; Stamp</div>
      <div class="signature-box">Client / Consultant Verification Signature</div>
    </div>
  `;
}

function switchView(view) {
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.toggle('active', b.dataset.view === view));
  document.querySelectorAll('.view-section').forEach(s => s.classList.toggle('active', s.id === `view-${view}`));

  if (view === 'dashboard') loadDashboard();
  else if (view === 'ledger') loadBills();
  else if (view === 'companies') loadCompaniesAndProjects();
  else if (view === 'cheques') loadCheques();
  else if (view === 'statements') initStatements();
  else if (view === 'boq') loadBoqSheets();
  else if (view === 'investments') { loadInvestments(); loadDeals(); }
  else if (view === 'cashbook') loadCashbook();
  else if (view === 'employees') { loadEmployees(); loadSalaries(); }
  else if (view === 'vendors') loadVendors();
  else if (view === 'pnl') loadProjectPnl();
  else if (view === 'analytics') loadAnalytics();
}

async function loadDashboard() {
  const d = await api('/api/dashboard' + cq());
  document.getElementById('dashKpiGrid').innerHTML = `
    <div class="kpi-card" style="border-top-color:var(--primary);">
      <div class="kpi-label">Cash in Hand (Net Cashbook)</div>
      <div class="kpi-value ${d.cash_balance >= 0 ? 'text-primary' : 'text-danger'}">Rs. ${fmt(d.cash_balance)}</div>
      <div class="kpi-sub">In: Rs. ${fmt(d.cash_in)} | Out: Rs. ${fmt(d.cash_out)}</div>
    </div>
    <div class="kpi-card" style="border-top-color:var(--warning);">
      <div class="kpi-label">Client Receivable (Pending IPCs)</div>
      <div class="kpi-value text-pending">Rs. ${fmt(d.receivable)}</div>
      <div class="kpi-sub">Received: Rs. ${fmt(d.received)} (${d.bill_count} bills)</div>
    </div>
    <div class="kpi-card" style="border-top-color:var(--danger);">
      <div class="kpi-label">Vendor Payable (Udhaar)</div>
      <div class="kpi-value text-danger">Rs. ${fmt(d.vendor_payable)}</div>
      <div class="kpi-sub">Across ${d.vendor_count} registered suppliers</div>
    </div>
    <div class="kpi-card" style="border-top-color:var(--success);">
      <div class="kpi-label">Companies, Projects &amp; Staff</div>
      <div class="kpi-value text-received">${d.project_count} Projects</div>
      <div class="kpi-sub">${d.company_count} Companies • ${d.active_staff} Active Staff • ${d.uncleared_cheque_count} Uncleared Cheques</div>
    </div>
  `;

  document.getElementById('dashRecentCbBody').innerHTML = d.recent_cashbook.length
    ? d.recent_cashbook.map(r => `
      <tr>
        <td>${esc(r.tx_date || '-')}</td>
        <td><span class="badge ${r.tx_type === 'IN' ? 'badge-received' : 'badge-pending'}">${r.tx_type}</span></td>
        <td><strong>${esc(r.category)}</strong>${r.party_name ? ' — ' + esc(r.party_name) : ''}</td>
        <td class="num ${r.tx_type === 'IN' ? 'text-received' : 'text-danger'}">${r.tx_type === 'IN' ? '+' : '-'} Rs. ${fmt(r.amount)}</td>
      </tr>
    `).join('')
    : '<tr><td colspan="4" class="center" style="padding:18px; color:var(--text-muted);">No cashbook activity yet.</td></tr>';
}

function cq() {
  return activeCompanyId && activeCompanyId !== 'ALL' ? `?company_id=${activeCompanyId}` : '';
}

async function loadCompanies() {
  companies = await api('/api/companies');
  allProjectsCache = await api('/api/projects');
  const sel = document.getElementById('activeCompanySelect');
  sel.innerHTML = '<option value="ALL">All Companies (' + companies.length + ')</option>' +
    companies.map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join('');
  sel.value = activeCompanyId;

  ['fCompanyId', 'projCompanyId', 'importCompanyId', 'invCompanyId', 'dealCompanyId'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.innerHTML = companies.map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join('');
  });
  ['cbCompanyId', 'empCompanyId', 'vtxCompanyId'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.innerHTML = '<option value="">General / Office (All)</option>' + companies.map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join('');
  });
}

function syncProjectDatalist(companySelectId, datalistId, inputId = null, clearInput = false) {
  const compEl = document.getElementById(companySelectId);
  const dlEl = document.getElementById(datalistId);
  if (!compEl || !dlEl) return;
  if (clearInput && inputId) {
    const inp = document.getElementById(inputId);
    if (inp) inp.value = '';
  }
  const cid = compEl.value;
  const matched = cid
    ? allProjectsCache.filter(p => String(p.company_id) === String(cid))
    : allProjectsCache;
  const uniqueNames = [...new Set(matched.map(p => p.name).filter(Boolean))];
  dlEl.innerHTML = uniqueNames.map(n => `<option value="${esc(n)}">`).join('');
}

async function onCompanyChange() {
  activeCompanyId = document.getElementById('activeCompanySelect').value;
  const activeNav = document.querySelector('.nav-btn.active');
  const view = activeNav ? activeNav.dataset.view : 'ledger';
  switchView(view);
}

function selectCompanyInTab(cid) {
  activeCompanyId = String(activeCompanyId) === String(cid) ? 'ALL' : String(cid);
  document.getElementById('activeCompanySelect').value = activeCompanyId;
  loadCompaniesAndProjects();
}

function selectCompanyAndGo(cid, ev) {
  if (ev) ev.stopPropagation();
  activeCompanyId = String(cid);
  document.getElementById('activeCompanySelect').value = activeCompanyId;
  switchView('ledger');
}

async function loadCompaniesAndProjects() {
  await loadCompanies();
  projectsList = await api('/api/projects' + cq());

  document.getElementById('companiesGrid').innerHTML = companies.length
    ? companies.map(c => `
      <div class="breakdown-card ${String(c.id) === String(activeCompanyId) ? 'active' : ''}" onclick="selectCompanyInTab(${c.id})">
        <div>
          <div class="breakdown-title">${esc(c.name)} <span class="badge badge-cat">${esc(c.short_code)}</span></div>
          <div class="breakdown-meta">${c.project_count} Projects • ${c.bill_count} IPCs</div>
          <div style="margin-top:8px; display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
            <button class="btn-outline btn-sm" onclick="selectCompanyAndGo(${c.id}, event)">Open Ledger →</button>
            <button class="btn-outline btn-sm" onclick="openCompanyModal(${c.id}, event)" title="Edit Company">✎</button>
            <button class="btn-danger btn-sm" onclick="openDeleteCompanyModal(${c.id}, event)" title="Delete Company">✕</button>
          </div>
        </div>
        <div class="breakdown-nums">
          <div class="text-pending">Pending: Rs. ${fmt(c.pending_amount)}</div>
          <div class="text-received">Received: Rs. ${fmt(c.received_amount)}</div>
        </div>
      </div>
    `).join('')
    : '<p style="color:var(--text-muted); padding:8px 0;">No companies added yet. Click <strong>+ Add Company</strong> above to add your first client company.</p>';

  document.getElementById('projectsTableBody').innerHTML = projectsList.length
    ? projectsList.map(p => `
      <tr>
        <td><strong>${esc(p.company_name)}</strong></td>
        <td><strong style="cursor:pointer; color:var(--primary);" onclick="openProjectStatement('${esc(p.division || '')}','${esc(p.name)}')">${esc(p.name)}</strong></td>
        <td>${esc(p.division || '-')}</td>
        <td><span class="badge badge-cat">${esc(p.status)}</span></td>
        <td class="num">${p.contract_value ? fmt(p.contract_value) : '-'}</td>
        <td class="num">${fmt(p.billed_amount)}</td>
        <td class="num text-received">${fmt(p.received_amount)}</td>
        <td class="num text-pending">${fmt(p.pending_amount)}</td>
        <td class="center no-print" style="white-space:nowrap;">
          <button class="btn-outline btn-sm" onclick="openProjectExcelImport(${p.company_id}, '${esc(p.name)}')" title="Import Excel">📥 Excel</button>
          <button class="btn-outline btn-sm" onclick="openProjectModal(${p.id})" title="Edit Project">✎</button>
          <button class="btn-danger btn-sm" onclick="deleteProject(${p.id})" title="Delete Project">✕</button>
        </td>
      </tr>
    `).join('')
    : '<tr><td colspan="9" class="center" style="color:var(--text-muted);">No projects found. Click "+ Add Project" to create one.</td></tr>';
}

function openCompanyModal(cid = null, ev = null) {
  if (ev) ev.stopPropagation();
  const c = cid ? companies.find(x => x.id === cid) : null;
  document.getElementById('editCompanyId').value = c ? c.id : '';
  document.getElementById('compModalTitle').textContent = c ? 'Edit Client Company' : 'Add Client Company';
  document.getElementById('compName').value = c ? c.name : '';
  document.getElementById('compCode').value = c ? (c.short_code || '') : '';
  document.getElementById('compContact').value = c ? (c.contact_person || '') : '';
  document.getElementById('compPhone').value = c ? (c.phone || '') : '';
  document.getElementById('compNotes').value = c ? (c.notes || '') : '';
  openModal('companyModal');
}

async function saveCompany(e) {
  e.preventDefault();
  const id = document.getElementById('editCompanyId').value;
  const payload = {
    name: document.getElementById('compName').value.trim(),
    short_code: document.getElementById('compCode').value.trim(),
    contact_person: document.getElementById('compContact').value.trim(),
    phone: document.getElementById('compPhone').value.trim(),
    notes: document.getElementById('compNotes').value.trim()
  };
  try {
    if (id) {
      await api(`/api/companies/${id}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      toast('Company updated');
    } else {
      await api('/api/companies', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      toast('Company added');
    }
    closeModal('companyModal');
    await loadCompanies();
    await loadDivisions();
    await loadCompaniesAndProjects();
  } catch (err) {
    alert(err.message);
  }
}

function openProjectModal(pid = null) {
  if (companies.length === 0) {
    toast('Please add a Company first');
    openCompanyModal();
    return;
  }
  const p = pid ? (projectsList.find(x => x.id === pid) || allProjectsCache.find(x => x.id === pid)) : null;
  document.getElementById('editProjectId').value = p ? p.id : '';
  document.getElementById('projModalTitle').textContent = p ? 'Edit Project' : 'Add Project Under Company';
  document.getElementById('projCompanyId').value = p ? p.company_id : (activeCompanyId !== 'ALL' ? activeCompanyId : companies[0].id);
  document.getElementById('projName').value = p ? p.name : '';
  document.getElementById('projDivision').value = p ? (p.division || '') : '';
  document.getElementById('projValue').value = p ? (p.contract_value || 0) : 0;
  document.getElementById('projStatus').value = p ? (p.status || 'Active') : 'Active';
  openModal('projectModal');
}

async function saveProject(e) {
  e.preventDefault();
  const id = document.getElementById('editProjectId').value;
  const payload = {
    company_id: Number(document.getElementById('projCompanyId').value),
    name: document.getElementById('projName').value.trim(),
    division: document.getElementById('projDivision').value.trim(),
    contract_value: Number(document.getElementById('projValue').value || 0),
    status: document.getElementById('projStatus').value
  };
  try {
    if (id) {
      await api(`/api/projects/${id}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      toast('Project updated');
    } else {
      await api('/api/projects', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
      toast('Project added');
    }
    closeModal('projectModal');
    await loadCompaniesAndProjects();
  } catch (err) {
    alert(err.message);
  }
}

async function deleteProject(pid) {
  if (!confirm('Remove this project from the project list? (Existing bills remain intact)')) return;
  await api(`/api/projects/${pid}`, { method: 'DELETE' });
  await loadCompaniesAndProjects();
}

function openDeleteCompanyModal(cid, ev) {
  if (ev) ev.stopPropagation();
  const comp = companies.find(x => x.id === cid);
  if (!comp) return;
  const modal = document.getElementById('deleteCompanyModal');
  if (!modal) {
    if (confirm(`Delete "${comp.name}"? Warning: Is company ke sath link saara data (Projects, Bills, Cashbook, Vendors, Staff) bhi delete ho jayega!`)) {
      document.getElementById('delCompId') && (document.getElementById('delCompId').value = cid);
      api(`/api/companies/${cid}`, { method: 'DELETE' }).then(async () => {
        if (String(activeCompanyId) === String(cid)) activeCompanyId = 'ALL';
        toast('Company and all linked data deleted');
        await loadCompanies();
        await loadDivisions();
        await loadCompaniesAndProjects();
      });
    }
    return;
  }
  document.getElementById('delCompId').value = cid;
  document.getElementById('delCompTitle').textContent = `Company: "${comp.name}" (${comp.project_count} Projects, ${comp.bill_count} IPCs/Bills)`;
  openModal('deleteCompanyModal');
}

async function confirmDeleteCompany() {
  const cid = document.getElementById('delCompId').value;
  await api(`/api/companies/${cid}`, { method: 'DELETE' });
  closeModal('deleteCompanyModal');
  if (String(activeCompanyId) === String(cid)) {
    activeCompanyId = 'ALL';
  }
  toast('Company and all linked data deleted');
  await loadCompanies();
  await loadDivisions();
  await loadCompaniesAndProjects();
}

// ==================== AUTH & INIT ====================
function showLoginScreen() {
  currentUser = null;
  document.getElementById('loginScreen').style.display = 'flex';
  document.getElementById('appShell').style.display = 'none';
}

function showAppShell(user) {
  currentUser = user;
  document.getElementById('loginScreen').style.display = 'none';
  document.getElementById('appShell').style.display = 'block';
  const scopeLabel = user.division_scope && user.division_scope !== 'ALL' ? ` (${user.division_scope})` : '';
  document.getElementById('userBadge').textContent = `👤 ${user.full_name}${scopeLabel}`;
}

async function handleLogin(e) {
  e.preventDefault();
  const errEl = document.getElementById('loginError');
  errEl.style.display = 'none';
  try {
    const user = await api('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username: document.getElementById('loginUsername').value.trim(),
        password: document.getElementById('loginPassword').value
      })
    });
    document.getElementById('loginPassword').value = '';
    showAppShell(user);
    contractorProfile = await api('/api/profile');
    await loadCompanies();
    await loadDivisions();
    await loadBills();
    await loadDashboard();
    toast(`Welcome back, ${user.full_name}`);
  } catch (err) {
    errEl.textContent = err.message;
    errEl.style.display = 'block';
  }
}

async function handleLogout() {
  await api('/api/auth/logout', { method: 'POST' });
  showLoginScreen();
  toast('Logged out');
}

async function openAccountModal() {
  document.getElementById('oldPw').value = '';
  document.getElementById('newPw').value = '';
  document.getElementById('editUserForm').style.display = 'none';
  const adminSec = document.getElementById('adminUsersSection');
  if (currentUser && currentUser.role === 'admin') {
    adminSec.style.display = 'block';
    contractorProfile = await api('/api/profile');
    document.getElementById('profName').value = contractorProfile.business_name || '';
    document.getElementById('profTagline').value = contractorProfile.tagline || '';
    document.getElementById('profPhone').value = contractorProfile.phone || '';
    document.getElementById('profEmail').value = contractorProfile.email || '';
    document.getElementById('profAddress').value = contractorProfile.address || '';
    document.getElementById('profNtn').value = contractorProfile.ntn || '';
    const scopeOpts = '<option value="ALL">All Divisions</option>' +
      divisions.map(d => `<option value="${esc(d.name)}">${esc(d.name)}</option>`).join('');
    document.getElementById('uScope').innerHTML = scopeOpts;
    document.getElementById('euScope').innerHTML = scopeOpts;
    await loadUsersList();
  } else {
    adminSec.style.display = 'none';
  }
  openModal('accountModal');
}

async function saveProfileSettings(e) {
  e.preventDefault();
  await api('/api/profile', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      business_name: document.getElementById('profName').value.trim(),
      tagline: document.getElementById('profTagline').value.trim(),
      phone: document.getElementById('profPhone').value.trim(),
      email: document.getElementById('profEmail').value.trim(),
      address: document.getElementById('profAddress').value.trim(),
      ntn: document.getElementById('profNtn').value.trim()
    })
  });
  contractorProfile = await api('/api/profile');
  toast('Print Letterhead saved');
}

async function loadUsersList() {
  const users = await api('/api/users');
  document.getElementById('usersTableBody').innerHTML = users.map(u => `
    <tr>
      <td><strong>${esc(u.username)}</strong></td>
      <td>${esc(u.full_name)}</td>
      <td><span class="badge badge-cat">${esc(u.role)}</span></td>
      <td>${esc(u.division_scope)}</td>
      <td class="center" style="white-space:nowrap;">
        <button class="btn-outline btn-sm" onclick='openEditUser(${JSON.stringify(u)})' title="Edit User">✎</button>
        ${u.id !== currentUser.id ? `<button class="btn-danger btn-sm" onclick="deleteUser(${u.id})" title="Delete User">✕</button>` : '<span style="font-size:0.75rem;color:var(--text-muted); margin-left:4px;">Active</span>'}
      </td>
    </tr>
  `).join('');
}

function openEditUser(u) {
  document.getElementById('euId').value = u.id;
  document.getElementById('euFullName').value = u.full_name;
  document.getElementById('euRole').value = u.role;
  document.getElementById('euScope').value = u.division_scope || 'ALL';
  document.getElementById('euPassword').value = '';
  document.getElementById('editUserForm').style.display = 'grid';
}

async function saveUserEdit(e) {
  e.preventDefault();
  const uid = document.getElementById('euId').value;
  try {
    await api(`/api/users/${uid}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        full_name: document.getElementById('euFullName').value.trim(),
        role: document.getElementById('euRole').value,
        division_scope: document.getElementById('euScope').value,
        password: document.getElementById('euPassword').value
      })
    });
    document.getElementById('editUserForm').style.display = 'none';
    toast('User updated');
    await loadUsersList();
  } catch (err) {
    alert(err.message);
  }
}

async function changePassword(e) {
  e.preventDefault();
  try {
    await api('/api/auth/change-password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        old_password: document.getElementById('oldPw').value,
        new_password: document.getElementById('newPw').value
      })
    });
    document.getElementById('oldPw').value = '';
    document.getElementById('newPw').value = '';
    toast('Password updated successfully');
  } catch (err) {
    alert(err.message);
  }
}

async function createUser(e) {
  e.preventDefault();
  try {
    await api('/api/users', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username: document.getElementById('uName').value.trim(),
        full_name: document.getElementById('uFullName').value.trim(),
        password: document.getElementById('uPassword').value,
        role: document.getElementById('uRole').value,
        division_scope: document.getElementById('uScope').value
      })
    });
    document.getElementById('uName').value = '';
    document.getElementById('uFullName').value = '';
    document.getElementById('uPassword').value = '';
    toast('Contractor login created');
    await loadUsersList();
  } catch (err) {
    alert(err.message);
  }
}

async function deleteUser(uid) {
  if (!confirm('Delete this user account?')) return;
  try {
    await api(`/api/users/${uid}`, { method: 'DELETE' });
    toast('User deleted');
    await loadUsersList();
  } catch (err) {
    alert(err.message);
  }
}

async function init() {
  try {
    const res = await fetch('/api/auth/me');
    if (res.ok) {
      const user = await res.json();
      showAppShell(user);
      contractorProfile = await api('/api/profile');
      await loadCompanies();
      await loadDivisions();
      await loadBills();
      await loadDashboard();
    } else {
      showLoginScreen();
    }
  } catch {
    showLoginScreen();
  }
}

async function loadDivisions() {
  divisions = await api('/api/divisions');
  renderDivisionTabs();
  const selects = ['fCategory', 'bDivision', 'stmtDivision'];
  selects.forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    el.innerHTML = divisions.map(d => `<option value="${esc(d.name)}">${esc(d.name)}</option>`).join('');
  });
}

function renderDivisionTabs() {
  const container = document.getElementById('categoryTabs');
  container.innerHTML = `<button class="tab ${currentCategory === 'ALL' ? 'active' : ''}" onclick="setCategory('ALL')">All Divisions</button>` +
    divisions.map(d => `<button class="tab ${currentCategory === d.name ? 'active' : ''}" onclick="setCategory('${esc(d.name)}')">${esc(d.name)}</button>`).join('');
}

function setCategory(cat) {
  currentCategory = cat;
  renderDivisionTabs();
  populateProjectFilter();
  renderLedger();
}

// ==================== 1. LEDGER ====================
async function loadBills() {
  bills = await api('/api/bills' + cq());
  populateProjectFilter();
  renderLedger();
}

function populateProjectFilter() {
  const select = document.getElementById('projectFilter');
  const cur = select.value;
  const sub = currentCategory === 'ALL' ? bills : bills.filter(r => r.category === currentCategory);
  const projects = [...new Set(sub.map(r => r.project).filter(Boolean))].sort();
  select.innerHTML = `<option value="ALL">All Projects (${projects.length})</option>` +
    projects.map(p => `<option value="${esc(p)}">${esc(p)}</option>`).join('');
  if (projects.includes(cur)) select.value = cur;
}

function clearLedgerFilters() {
  document.getElementById('searchInput').value = '';
  document.getElementById('statusFilter').value = 'ALL';
  document.getElementById('projectFilter').value = 'ALL';
  document.getElementById('dateFrom').value = '';
  document.getElementById('dateTo').value = '';
  renderLedger();
}

function sortBy(col) {
  if (sortCol === col) sortAsc = !sortAsc;
  else { sortCol = col; sortAsc = true; }
  renderLedger();
}

function getFilteredBills() {
  const search = document.getElementById('searchInput').value.toLowerCase().trim();
  const statusF = document.getElementById('statusFilter').value;
  const projectF = document.getElementById('projectFilter').value;
  const dFrom = document.getElementById('dateFrom').value;
  const dTo = document.getElementById('dateTo').value;

  const filtered = bills.filter(r => {
    if (currentCategory !== 'ALL' && r.category !== currentCategory) return false;
    if (statusF !== 'ALL' && r.status !== statusF) return false;
    if (projectF !== 'ALL' && r.project !== projectF) return false;
    if (dFrom && (r.ipc_date || '') < dFrom) return false;
    if (dTo && (r.ipc_date || '') > dTo) return false;
    if (search) {
      const hay = `${r.sr} ${r.category} ${r.project} ${r.ipc} ${r.status} ${r.cheq_no} ${r.notes}`.toLowerCase();
      if (!hay.includes(search)) return false;
    }
    return true;
  });

  filtered.sort((a, b) => {
    let va = a[sortCol], vb = b[sortCol];
    if (['pending_amount', 'received_amount', 'sr'].includes(sortCol)) {
      va = Number(va) || 0;
      vb = Number(vb) || 0;
    } else {
      va = String(va || '').toLowerCase();
      vb = String(vb || '').toLowerCase();
    }
    if (va < vb) return sortAsc ? -1 : 1;
    if (va > vb) return sortAsc ? 1 : -1;
    return 0;
  });
  return filtered;
}

function renderLedger() {
  let totalPending = 0, totalReceived = 0, totalCheque = 0, pendingCount = 0;
  bills.forEach(r => {
    totalPending += Number(r.pending_amount || 0);
    totalReceived += Number(r.received_amount || 0);
    if (r.status === 'Cheque Issued') totalCheque += Number(r.received_amount || 0);
    if (Number(r.pending_amount || 0) > 0 || r.status === 'Pending') pendingCount++;
  });

  document.getElementById('kpiGrid').innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Total Pending Receivable</div>
      <div class="kpi-value text-pending">Rs. ${fmt(totalPending)}</div>
      <div class="kpi-sub">${pendingCount} unpaid / partial bills</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Total Received / Cleared</div>
      <div class="kpi-value text-received">Rs. ${fmt(totalReceived)}</div>
      <div class="kpi-sub">${bills.filter(r => r.received_amount > 0).length} settled/partial entries</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Cheques Issued (Uncleared)</div>
      <div class="kpi-value text-primary">Rs. ${fmt(totalCheque)}</div>
      <div class="kpi-sub">${bills.filter(r => r.status === 'Cheque Issued').length} cheque entries</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Total Billed Volume</div>
      <div class="kpi-value">Rs. ${fmt(totalPending + totalReceived)}</div>
      <div class="kpi-sub">${bills.length} total IPC records</div>
    </div>
  `;

  document.getElementById('breakdownGrid').innerHTML = divisions.map(div => {
    const sub = bills.filter(r => r.category === div.name);
    const p = sub.reduce((s, r) => s + Number(r.pending_amount || 0), 0);
    const rcv = sub.reduce((s, r) => s + Number(r.received_amount || 0), 0);
    return `
      <div class="breakdown-card" onclick="setCategory('${esc(div.name)}')">
        <div>
          <div class="breakdown-title">${esc(div.name)}</div>
          <div class="breakdown-meta">${sub.length} IPC records</div>
        </div>
        <div class="breakdown-nums">
          <div class="text-pending">Pending: Rs. ${fmt(p)}</div>
          <div class="text-received">Received: Rs. ${fmt(rcv)}</div>
        </div>
      </div>
    `;
  }).join('');

  const filtered = getFilteredBills();
  let fPending = 0, fReceived = 0;

  document.getElementById('tableBody').innerHTML = filtered.length ? filtered.map(r => {
    fPending += Number(r.pending_amount || 0);
    fReceived += Number(r.received_amount || 0);

    let badgeClass = 'badge-pending';
    if (r.status === 'Received') badgeClass = 'badge-received';
    else if (r.status === 'Cheque Issued') badgeClass = 'badge-cheque';
    else if (r.status === 'Partial') badgeClass = 'badge-partial';

    return `
      <tr>
        <td>${esc(r.sr || '-')}</td>
        <td><span class="badge badge-cat">${esc(r.category.split(' ')[0])}</span></td>
        <td><strong style="cursor:pointer; color:var(--primary);" onclick="openProjectStatement('${esc(r.category)}','${esc(r.project)}')">${esc(r.project)}</strong></td>
        <td>${esc(r.ipc || '-')}</td>
        <td>${esc(r.ipc_date || '-')}</td>
        <td><span class="badge ${badgeClass}">${esc(r.status)}</span></td>
        <td>${esc(r.cheq_no || '-')}</td>
        <td>${esc(r.cheq_date || '-')}</td>
        <td class="num ${r.pending_amount > 0 ? 'text-pending' : ''}">${r.pending_amount > 0 ? fmt(r.pending_amount) : '-'}</td>
        <td class="num ${r.received_amount > 0 ? 'text-received' : ''}">${r.received_amount > 0 ? fmt(r.received_amount) : '-'}</td>
        <td class="center no-print" style="white-space:nowrap;">
          <button class="btn-outline btn-sm" onclick="openPaymentModal('${esc(r.id)}')" title="Record Payment / History">Pay (${r.payment_count || 0})</button>
          <button class="btn-outline btn-sm" onclick="openBillModal('${esc(r.id)}')" title="Edit Bill">✎</button>
          <button class="btn-danger btn-sm" onclick="deleteBill('${esc(r.id)}')" title="Delete Bill">✕</button>
        </td>
      </tr>
    `;
  }).join('') : `<tr><td colspan="11" class="center" style="padding:28px; color:var(--text-muted);">No IPC / Bill records yet. Add a Company in <strong>Companies &amp; Projects</strong> and click <strong>+ New IPC / Bill</strong> to start.</td></tr>`;

  document.getElementById('tableFoot').innerHTML = `
    <tr>
      <td colspan="8">Showing ${filtered.length} of ${bills.length} records</td>
      <td class="num text-pending">Rs. ${fmt(fPending)}</td>
      <td class="num text-received">Rs. ${fmt(fReceived)}</td>
      <td class="no-print"></td>
    </tr>
  `;
}

function openBillModal(id = null) {
  if (!id && companies.length === 0) {
    toast('Please add your first Company first');
    switchView('companies');
    openCompanyModal();
    return;
  }
  document.getElementById('billForm').reset();
  if (id) {
    const r = bills.find(x => x.id === id);
    document.getElementById('billModalTitle').textContent = 'Edit IPC / Bill Record';
    document.getElementById('editBillId').value = r.id;
    document.getElementById('fCompanyId').value = r.company_id || 1;
    document.getElementById('fCategory').value = r.category;
    document.getElementById('fSr').value = r.sr || '';
    document.getElementById('fProject').value = r.project || '';
    document.getElementById('fIpc').value = r.ipc || '';
    document.getElementById('fIpcDate').value = r.ipc_date || '';
    document.getElementById('fStatus').value = r.status || 'Pending';
    document.getElementById('fPending').value = r.pending_amount || 0;
    document.getElementById('fReceived').value = r.received_amount || 0;
    document.getElementById('fCheqNo').value = r.cheq_no || '';
    document.getElementById('fCheqDate').value = r.cheq_date || '';
    document.getElementById('fNotes').value = r.notes || '';
  } else {
    document.getElementById('billModalTitle').textContent = 'Add New IPC / Bill';
    document.getElementById('editBillId').value = '';
    if (activeCompanyId !== 'ALL') document.getElementById('fCompanyId').value = activeCompanyId;
    if (currentCategory !== 'ALL') document.getElementById('fCategory').value = currentCategory;
    document.getElementById('fIpcDate').value = new Date().toISOString().slice(0, 10);
  }
  syncProjectDatalist('fCompanyId', 'fProjectList');
  openModal('billModal');
}

function handleBillStatusChange() {
  const st = document.getElementById('fStatus').value;
  const p = Number(document.getElementById('fPending').value || 0);
  const r = Number(document.getElementById('fReceived').value || 0);
  if (st === 'Received' && p > 0 && r === 0) {
    document.getElementById('fReceived').value = p;
    document.getElementById('fPending').value = 0;
  }
}

async function saveBill(e) {
  e.preventDefault();
  const id = document.getElementById('editBillId').value;
  const payload = {
    company_id: Number(document.getElementById('fCompanyId').value || 1),
    category: document.getElementById('fCategory').value,
    sr: document.getElementById('fSr').value.trim(),
    project: document.getElementById('fProject').value.trim(),
    ipc: document.getElementById('fIpc').value.trim(),
    ipc_date: document.getElementById('fIpcDate').value,
    status: document.getElementById('fStatus').value,
    pending_amount: Number(document.getElementById('fPending').value || 0),
    received_amount: Number(document.getElementById('fReceived').value || 0),
    cheq_no: document.getElementById('fCheqNo').value.trim(),
    cheq_date: document.getElementById('fCheqDate').value,
    notes: document.getElementById('fNotes').value.trim()
  };

  if (id) {
    await api(`/api/bills/${encodeURIComponent(id)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    toast('Bill updated successfully');
  } else {
    await api('/api/bills', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    toast('New IPC / Bill created');
  }
  closeModal('billModal');
  await loadBills();
}

async function deleteBill(id) {
  if (!confirm('Delete this IPC record permanently?')) return;
  await api(`/api/bills/${encodeURIComponent(id)}`, { method: 'DELETE' });
  toast('Record deleted');
  await loadBills();
}

function exportFilteredCSV() {
  const rows = getFilteredBills();
  const headers = ['Sr#', 'Division', 'Project', 'IPC #', 'IPC Date', 'Status', 'Cheque/Ref', 'Pay Date', 'Pending Amount', 'Received Amount', 'Notes'];
  const csvRows = rows.map(r => [
    r.sr, r.category, r.project, r.ipc, r.ipc_date, r.status, r.cheq_no, r.cheq_date, r.pending_amount, r.received_amount, r.notes
  ].map(v => `"${String(v ?? '').replace(/"/g, '""')}"`).join(','));
  const blob = new Blob([[headers.join(','), ...csvRows].join('\n')], { type: 'text/csv;charset=utf-8;' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'Lahab_Filtered_Ledger.csv';
  a.click();
}

// ==================== PARTIAL PAYMENTS MODAL ====================
async function openPaymentModal(billId) {
  const bill = bills.find(b => b.id === billId);
  if (!bill) return;
  document.getElementById('payBillId').value = billId;
  document.getElementById('payModalTitle').textContent = `Payments — ${bill.project} (IPC ${bill.ipc || '-'})`;
  document.getElementById('pAmount').value = bill.pending_amount > 0 ? bill.pending_amount : '';
  document.getElementById('pDate').value = new Date().toISOString().slice(0, 10);
  document.getElementById('pCheqNo').value = '';
  document.getElementById('pNotes').value = '';

  renderPaySummary(bill);
  const payments = await api(`/api/bills/${encodeURIComponent(billId)}/payments`);
  renderPayHistory(payments, billId);
  openModal('paymentModal');
}

function renderPaySummary(bill) {
  document.getElementById('payBillSummary').innerHTML = `
    <div><strong>Division:</strong> ${esc(bill.category)}</div>
    <div><strong>Project:</strong> ${esc(bill.project)}</div>
    <div><strong>Billed:</strong> Rs. ${fmt(bill.billed_amount || (bill.pending_amount + bill.received_amount))}</div>
    <div class="text-received"><strong>Received:</strong> Rs. ${fmt(bill.received_amount)}</div>
    <div class="text-pending"><strong>Pending:</strong> Rs. ${fmt(bill.pending_amount)}</div>
  `;
}

function renderPayHistory(payments, billId) {
  const tbody = document.getElementById('payHistoryBody');
  if (!payments.length) {
    tbody.innerHTML = '<tr><td colspan="7" class="center" style="color:var(--text-muted);">No payments recorded yet.</td></tr>';
    return;
  }
  tbody.innerHTML = payments.map(p => `
    <tr>
      <td>${esc(p.payment_date || '-')}</td>
      <td>${esc(p.payment_mode)}</td>
      <td>${esc(p.cheq_no || '-')}</td>
      <td><span class="badge ${p.cleared ? 'badge-received' : 'badge-cheque'}">${p.cleared ? 'Cleared' : 'Pending Clear'}</span></td>
      <td class="num text-received">Rs. ${fmt(p.amount)}</td>
      <td>${esc(p.notes || '-')}</td>
      <td class="center">
        ${p.payment_mode.toLowerCase() === 'cheque' ? `<button class="btn-outline btn-sm" onclick="toggleChequeInModal(${p.id}, '${esc(billId)}')">${p.cleared ? 'Unclear' : 'Clear'}</button>` : ''}
        <button class="btn-danger btn-sm" onclick="removePayment(${p.id}, '${esc(billId)}')">✕</button>
      </td>
    </tr>
  `).join('');
}

async function submitPayment(e) {
  e.preventDefault();
  const billId = document.getElementById('payBillId').value;
  const payload = {
    amount: Number(document.getElementById('pAmount').value || 0),
    payment_mode: document.getElementById('pMode').value,
    cheq_no: document.getElementById('pCheqNo').value.trim(),
    payment_date: document.getElementById('pDate').value,
    notes: document.getElementById('pNotes').value.trim()
  };
  const res = await api(`/api/bills/${encodeURIComponent(billId)}/payments`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  });
  toast('Payment recorded');
  await loadBills();
  renderPaySummary(res.bill);
  renderPayHistory(res.payments, billId);
  document.getElementById('pAmount').value = res.bill.pending_amount > 0 ? res.bill.pending_amount : '';
}

async function removePayment(payId, billId) {
  if (!confirm('Remove this payment entry?')) return;
  await api(`/api/payments/${payId}`, { method: 'DELETE' });
  toast('Payment removed');
  await loadBills();
  const bill = bills.find(b => b.id === billId);
  if (bill) renderPaySummary(bill);
  const payments = await api(`/api/bills/${encodeURIComponent(billId)}/payments`);
  renderPayHistory(payments, billId);
}

async function toggleChequeInModal(payId, billId) {
  await api(`/api/cheques/${payId}/clear`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
  await loadBills();
  const bill = bills.find(b => b.id === billId);
  if (bill) renderPaySummary(bill);
  const payments = await api(`/api/bills/${encodeURIComponent(billId)}/payments`);
  renderPayHistory(payments, billId);
}

// ==================== DIVISIONS MODAL ====================
function openDivisionModal() {
  renderDivisionList();
  openModal('divisionModal');
}

function renderDivisionList() {
  document.getElementById('divisionList').innerHTML = divisions.map(d => `
    <div style="display:flex; justify-content:space-between; align-items:center; padding:8px 10px; border:1px solid var(--border); border-radius:6px; margin-bottom:6px;">
      <div><strong>${esc(d.name)}</strong> <span class="badge badge-cat">${esc(d.short_code)}</span></div>
      <button class="btn-danger btn-sm" onclick="removeDivision(${d.id})">Delete</button>
    </div>
  `).join('');
}

async function addDivision(e) {
  e.preventDefault();
  try {
    await api('/api/divisions', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: document.getElementById('newDivName').value.trim(),
        short_code: document.getElementById('newDivCode').value.trim()
      })
    });
    document.getElementById('newDivName').value = '';
    document.getElementById('newDivCode').value = '';
    await loadDivisions();
    renderDivisionList();
    toast('Division added');
  } catch (err) {
    alert(err.message);
  }
}

async function removeDivision(id) {
  try {
    await api(`/api/divisions/${id}`, { method: 'DELETE' });
    await loadDivisions();
    renderDivisionList();
    toast('Division deleted');
  } catch (err) {
    alert(err.message);
  }
}

// ==================== 2. CHEQUE REGISTER ====================
async function loadCheques() {
  chequesData = await api('/api/cheques' + cq());
  renderCheques();
}

function setChequeFilter(val, btn) {
  chequeFilter = val;
  btn.parentElement.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  btn.classList.add('active');
  renderCheques();
}

function renderCheques() {
  const q = document.getElementById('chequeSearch').value.toLowerCase().trim();
  const pendingCheques = chequesData.filter(c => !c.cleared);
  const clearedCheques = chequesData.filter(c => c.cleared);
  const pendingAmt = pendingCheques.reduce((s, c) => s + Number(c.amount || 0), 0);
  const clearedAmt = clearedCheques.reduce((s, c) => s + Number(c.amount || 0), 0);

  document.getElementById('chequeKpiGrid').innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Pending Clearing Cheques</div>
      <div class="kpi-value text-pending">Rs. ${fmt(pendingAmt)}</div>
      <div class="kpi-sub">${pendingCheques.length} cheques awaiting clearance</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Cleared Cheques</div>
      <div class="kpi-value text-received">Rs. ${fmt(clearedAmt)}</div>
      <div class="kpi-sub">${clearedCheques.length} cleared cheques</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Total Cheque Volume</div>
      <div class="kpi-value">Rs. ${fmt(pendingAmt + clearedAmt)}</div>
      <div class="kpi-sub">${chequesData.length} total cheque records</div>
    </div>
  `;

  const rows = chequesData.filter(c => {
    if (chequeFilter !== 'ALL' && String(c.cleared) !== chequeFilter) return false;
    if (q) {
      const hay = `${c.cheq_no} ${c.project} ${c.category} ${c.ipc}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  document.getElementById('chequeTableBody').innerHTML = rows.map(c => `
    <tr>
      <td><strong>${esc(c.cheq_no || '-')}</strong></td>
      <td><span class="badge badge-cat">${esc(c.category.split(' ')[0])}</span></td>
      <td>${esc(c.project)}</td>
      <td>${esc(c.ipc || '-')}</td>
      <td>${esc(c.payment_date || '-')}</td>
      <td class="num">Rs. ${fmt(c.amount)}</td>
      <td><span class="badge ${c.cleared ? 'badge-received' : 'badge-cheque'}">${c.cleared ? 'Cleared' : 'Issued / Uncleared'}</span></td>
      <td>${esc(c.cleared_date || '-')}</td>
      <td class="center no-print">
        <button class="btn-${c.cleared ? 'outline' : 'success'} btn-sm" onclick="toggleCheque(${c.id})">
          ${c.cleared ? 'Mark Uncleared' : '✓ Mark Cleared'}
        </button>
      </td>
    </tr>
  `).join('');
}

async function toggleCheque(payId) {
  await api(`/api/cheques/${payId}/clear`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ cleared_date: new Date().toISOString().slice(0, 10) })
  });
  toast('Cheque status updated');
  await loadCheques();
}

// ==================== 3. PROJECT STATEMENTS ====================
function openProjectStatement(division, project) {
  switchView('statements');
  document.getElementById('stmtDivision').value = division;
  populateStmtProjects();
  document.getElementById('stmtProject').value = project;
  renderStatement();
}

function initStatements() {
  populateStmtProjects();
  renderStatement();
}

function populateStmtProjects() {
  const div = document.getElementById('stmtDivision').value;
  const projects = [...new Set(bills.filter(b => b.category === div).map(b => b.project))].sort();
  document.getElementById('stmtProject').innerHTML = projects.map(p => `<option value="${esc(p)}">${esc(p)}</option>`).join('');
  renderStatement();
}

function renderStatement() {
  const div = document.getElementById('stmtDivision').value;
  const proj = document.getElementById('stmtProject').value;
  const list = bills.filter(b => b.category === div && b.project === proj).sort((a, b) => (a.ipc_date || '').localeCompare(b.ipc_date || ''));
  const totalP = list.reduce((s, r) => s + Number(r.pending_amount || 0), 0);
  const totalR = list.reduce((s, r) => s + Number(r.received_amount || 0), 0);

  document.getElementById('statementContainer').innerHTML = `
    <div class="card">
      ${renderLetterheadHtml('CLIENT BILLING STATEMENT')}
      <div class="card-header">
        <div>
          <p style="color:var(--text-muted); font-size:0.88rem;">Division: <strong>${esc(div)}</strong> | Project / Plot: <strong>${esc(proj || '-')}</strong></p>
        </div>
        <div style="text-align:right;">
          <div>Total Billed: <strong>Rs. ${fmt(totalP + totalR)}</strong></div>
          <div class="text-received">Total Received: <strong>Rs. ${fmt(totalR)}</strong></div>
          <div class="text-pending">Balance Pending: <strong>Rs. ${fmt(totalP)}</strong></div>
        </div>
      </div>
      <div class="table-wrap" style="box-shadow:none;">
        <table>
          <thead>
            <tr>
              <th>Sr#</th>
              <th>IPC #</th>
              <th>IPC Date</th>
              <th>Status</th>
              <th>Cheque / Ref</th>
              <th>Pay Date</th>
              <th class="num">Billed (PKR)</th>
              <th class="num">Received (PKR)</th>
              <th class="num">Pending (PKR)</th>
            </tr>
          </thead>
          <tbody>
            ${list.map(r => `
              <tr>
                <td>${esc(r.sr || '-')}</td>
                <td>${esc(r.ipc || '-')}</td>
                <td>${esc(r.ipc_date || '-')}</td>
                <td>${esc(r.status)}</td>
                <td>${esc(r.cheq_no || '-')}</td>
                <td>${esc(r.cheq_date || '-')}</td>
                <td class="num">${fmt(Number(r.pending_amount) + Number(r.received_amount))}</td>
                <td class="num text-received">${fmt(r.received_amount)}</td>
                <td class="num text-pending">${fmt(r.pending_amount)}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
      ${renderSignatureHtml()}
    </div>
  `;
}

// ==================== 4. BOQ & EXTRA WORK ====================
async function loadBoqSheets() {
  boqSheets = await api('/api/boq' + cq());
  activeBoqId = boqSheets.length ? boqSheets[0].id : null;
  renderBoqList();
  if (activeBoqId) loadBoqDetail(activeBoqId);
  else document.getElementById('boqDetailPane').innerHTML = '<p style="color:var(--text-muted);">No BOQ sheets for this selection.</p>';
}

function renderBoqList() {
  const el = document.getElementById('boqSheetList');
  if (!boqSheets.length) {
    el.innerHTML = '<p style="color:var(--text-muted);">No BOQ sheets yet.</p>';
    return;
  }
  el.innerHTML = boqSheets.map(s => `
    <div class="list-item ${s.id === activeBoqId ? 'active' : ''}" onclick="loadBoqDetail(${s.id})">
      <div style="display:flex; justify-content:space-between;">
        <strong>${esc(s.title)}</strong>
        <span class="text-primary" style="font-weight:700;">Rs. ${fmt(s.total_amount)}</span>
      </div>
      <div style="font-size:0.78rem; color:var(--text-muted);">${esc(s.project || '-')} • ${s.item_count} items • ${esc(s.sheet_date)}</div>
    </div>
  `).join('');
}

async function loadBoqDetail(sheetId) {
  activeBoqId = sheetId;
  renderBoqList();
  const s = await api(`/api/boq/${sheetId}`);
  document.getElementById('boqDetailPane').innerHTML = `
    ${renderLetterheadHtml('BOQ / EXTRA WORK MEASUREMENT SHEET')}
    <div class="card-header">
      <div>
        <div class="card-title">${esc(s.title)}</div>
        <div style="font-size:0.8rem; color:var(--text-muted);">Division: ${esc(s.division)} | Project: ${esc(s.project)} | Date: ${esc(s.sheet_date)}</div>
      </div>
      <div class="filters no-print">
        <button class="btn-primary btn-sm" onclick="openBoqItemModal()">+ Add Item</button>
        <button class="btn-success btn-sm" onclick="postBoqToBill(${s.id})">Post to IPC Ledger</button>
        <button class="btn-danger btn-sm" onclick="deleteBoqSheet(${s.id})">Delete Sheet</button>
      </div>
    </div>
    <div class="table-wrap" style="box-shadow:none;">
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Description</th>
            <th class="num">L</th>
            <th class="num">W</th>
            <th class="num">H</th>
            <th class="num">Qty</th>
            <th>Unit</th>
            <th class="num">Rate</th>
            <th class="num">Amount (PKR)</th>
            <th class="center no-print">Actions</th>
          </tr>
        </thead>
        <tbody>
          ${s.items.map((it, idx) => `
            <tr>
              <td>${esc(it.item_no || idx + 1)}</td>
              <td><strong>${esc(it.description)}</strong></td>
              <td class="num">${it.length || '-'}</td>
              <td class="num">${it.width || '-'}</td>
              <td class="num">${it.height || '-'}</td>
              <td class="num">${it.qty || '-'}</td>
              <td>${esc(it.unit || '-')}</td>
              <td class="num">${it.rate ? fmt(it.rate) : '-'}</td>
              <td class="num">${fmt(it.amount)}</td>
              <td class="center no-print" style="white-space:nowrap;">
                <button class="btn-outline btn-sm" onclick='openBoqItemModal(${JSON.stringify(it)})' title="Edit Item">✎</button>
                <button class="btn-danger btn-sm" onclick="deleteBoqItem(${it.id})" title="Delete Item">✕</button>
              </td>
            </tr>
          `).join('')}
        </tbody>
        <tfoot style="background:var(--surface-alt); font-weight:700;">
          <tr>
            <td colspan="8">Total Extra Work / BOQ Amount</td>
            <td class="num text-primary">Rs. ${fmt(s.total_amount)}</td>
            <td class="no-print"></td>
          </tr>
        </tfoot>
      </table>
    </div>
  `;
}

function openBoqSheetModal() {
  document.getElementById('bTitle').value = '';
  document.getElementById('bProject').value = '';
  document.getElementById('bDate').value = new Date().toISOString().slice(0, 10);
  document.getElementById('bNotes').value = '';
  openModal('boqSheetModal');
}

async function saveBoqSheet(e) {
  e.preventDefault();
  const created = await api('/api/boq', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      company_id: activeCompanyId === 'ALL' ? 1 : Number(activeCompanyId),
      title: document.getElementById('bTitle').value.trim(),
      division: document.getElementById('bDivision').value,
      project: document.getElementById('bProject').value.trim(),
      sheet_date: document.getElementById('bDate').value,
      notes: document.getElementById('bNotes').value.trim()
    })
  });
  closeModal('boqSheetModal');
  activeBoqId = created.id;
  toast('BOQ Sheet created');
  await loadBoqSheets();
}

async function deleteBoqSheet(id) {
  if (!confirm('Delete this BOQ sheet and all its items?')) return;
  await api(`/api/boq/${id}`, { method: 'DELETE' });
  activeBoqId = null;
  toast('BOQ Sheet deleted');
  await loadBoqSheets();
}

function openBoqItemModal(item = null) {
  document.getElementById('biId').value = item ? item.id : '';
  document.getElementById('boqItemModalTitle').textContent = item ? 'Edit BOQ Item' : 'Add BOQ Item';
  document.getElementById('biDesc').value = item ? item.description : '';
  document.getElementById('biItemNo').value = item ? item.item_no : '';
  document.getElementById('biUnit').value = item ? item.unit : '';
  document.getElementById('biL').value = item ? item.length : 0;
  document.getElementById('biW').value = item ? item.width : 0;
  document.getElementById('biH').value = item ? item.height : 0;
  document.getElementById('biQty').value = item ? item.qty : 0;
  document.getElementById('biRate').value = item ? item.rate : 0;
  document.getElementById('biAmount').value = item ? item.amount : 0;
  openModal('boqItemModal');
}

function calcBoqItem() {
  const L = Number(document.getElementById('biL').value || 0);
  const W = Number(document.getElementById('biW').value || 0);
  const H = Number(document.getElementById('biH').value || 0);
  const dims = [L, W, H].filter(v => v > 0);
  if (dims.length > 0) {
    const qty = dims.reduce((a, b) => a * b, 1);
    document.getElementById('biQty').value = Number(qty.toFixed(2));
  }
  calcBoqAmount();
}

function calcBoqAmount() {
  const qty = Number(document.getElementById('biQty').value || 0);
  const rate = Number(document.getElementById('biRate').value || 0);
  if (qty > 0 && rate > 0) {
    document.getElementById('biAmount').value = Math.round(qty * rate);
  }
}

async function saveBoqItem(e) {
  e.preventDefault();
  const id = document.getElementById('biId').value;
  const payload = {
    description: document.getElementById('biDesc').value.trim(),
    item_no: document.getElementById('biItemNo').value.trim(),
    unit: document.getElementById('biUnit').value.trim(),
    length: Number(document.getElementById('biL').value || 0),
    width: Number(document.getElementById('biW').value || 0),
    height: Number(document.getElementById('biH').value || 0),
    qty: Number(document.getElementById('biQty').value || 0),
    rate: Number(document.getElementById('biRate').value || 0),
    amount: Number(document.getElementById('biAmount').value || 0)
  };
  if (id) {
    await api(`/api/boq/items/${id}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  } else {
    await api(`/api/boq/${activeBoqId}/items`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  }
  closeModal('boqItemModal');
  toast('BOQ item saved');
  await loadBoqSheets();
}

async function deleteBoqItem(id) {
  if (!confirm('Delete this BOQ item?')) return;
  await api(`/api/boq/items/${id}`, { method: 'DELETE' });
  await loadBoqSheets();
}

async function postBoqToBill(sheetId) {
  if (!confirm('Create a Pending IPC / Extra Work Bill in the main ledger for this BOQ sheet total?')) return;
  const res = await api(`/api/boq/${sheetId}/post-to-bill`, { method: 'POST' });
  toast(`Posted Rs. ${fmt(res.amount)} to IPC Ledger`);
}

// ==================== 5. INVESTMENTS & DEALS ====================
function switchInvSubtab(tab) {
  document.getElementById('subtab-inv').classList.toggle('active', tab === 'inv');
  document.getElementById('subtab-deals').classList.toggle('active', tab === 'deals');
  document.getElementById('invPanel').style.display = tab === 'inv' ? 'block' : 'none';
  document.getElementById('dealsPanel').style.display = tab === 'deals' ? 'block' : 'none';
}

async function loadInvestments() {
  invData = await api('/api/investments' + cq());
  const s = invData.summary;
  document.getElementById('invKpiGrid').innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Base Investment + Speed Money</div>
      <div class="kpi-value">Rs. ${fmt(s.base_total + s.speed_money)}</div>
      <div class="kpi-sub">Base: Rs. ${fmt(s.base_total)} | Speed Money: Rs. ${fmt(s.speed_money)}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Grand Total (incl. ${invData.settings.profit_percent}% Profit)</div>
      <div class="kpi-value text-primary">Rs. ${fmt(s.grand_total)}</div>
      <div class="kpi-sub">Profit: Rs. ${fmt(s.profit_amount)} | After Partner Return: Rs. ${fmt(s.after_younas)}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Total Received</div>
      <div class="kpi-value text-received">Rs. ${fmt(s.received_total)}</div>
      <div class="kpi-sub">${invData.items.filter(i => i.received_amount > 0).length} entries received</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Net Balance</div>
      <div class="kpi-value ${s.balance > 0 ? 'text-pending' : 'text-received'}">Rs. ${fmt(s.balance)}</div>
      <div class="kpi-sub">Partner Return: Rs. ${fmt(invData.settings.younas_amount)}</div>
    </div>
  `;

  document.getElementById('invTableBody').innerHTML = invData.items.map(it => {
    const bal = Number(it.amount) - Number(it.received_amount);
    const badge = it.status === 'Received' ? 'badge-received' : (it.status === 'Partial' ? 'badge-partial' : 'badge-pending');
    return `
      <tr>
        <td>${esc(it.sr)}</td>
        <td>${esc(it.contract_name)}</td>
        <td><strong>${esc(it.details)}</strong></td>
        <td>${esc(it.plot_no || '-')}</td>
        <td class="num">${fmt(it.amount)}</td>
        <td class="num text-received">${fmt(it.received_amount)}</td>
        <td class="num ${bal > 0 ? 'text-pending' : ''}">${fmt(bal)}</td>
        <td><span class="badge ${badge}">${esc(it.status)}</span></td>
        <td>${esc(it.notes || '-')}</td>
        <td class="center no-print" style="white-space:nowrap;">
          ${bal > 0 ? `<button class="btn-success btn-sm" onclick="markInvReceived(${it.id}, ${it.amount})">✓ Rcvd</button>` : ''}
          <button class="btn-outline btn-sm" onclick='openInvModal(${JSON.stringify(it)})' title="Edit">✎</button>
          <button class="btn-danger btn-sm" onclick="deleteInvItem(${it.id})" title="Delete">✕</button>
        </td>
      </tr>
    `;
  }).join('');
}

function openInvModal(it = null) {
  document.getElementById('invEditId').value = it ? it.id : '';
  document.getElementById('invModalTitle').textContent = it ? 'Edit Investment Item' : 'Add Investment Item';
  document.getElementById('invSr').value = it ? it.sr : '';
  document.getElementById('invContract').value = it ? it.contract_name : 'Safari Homes';
  document.getElementById('invDetails').value = it ? it.details : '';
  document.getElementById('invPlot').value = it ? it.plot_no : '';
  document.getElementById('invAmount').value = it ? it.amount : 0;
  document.getElementById('invReceived').value = it ? it.received_amount : 0;
  document.getElementById('invNotes').value = it ? it.notes : '';
  if (it && it.company_id) document.getElementById('invCompanyId').value = it.company_id;
  else if (activeCompanyId !== 'ALL') document.getElementById('invCompanyId').value = activeCompanyId;
  openModal('invModal');
}

async function saveInvItem(e) {
  e.preventDefault();
  const id = document.getElementById('invEditId').value;
  const payload = {
    company_id: Number(document.getElementById('invCompanyId').value || 1),
    sr: document.getElementById('invSr').value.trim(),
    contract_name: document.getElementById('invContract').value.trim(),
    details: document.getElementById('invDetails').value.trim(),
    plot_no: document.getElementById('invPlot').value.trim(),
    amount: Number(document.getElementById('invAmount').value || 0),
    received_amount: Number(document.getElementById('invReceived').value || 0),
    notes: document.getElementById('invNotes').value.trim()
  };
  if (id) {
    await api(`/api/investments/${id}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  } else {
    await api('/api/investments', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  }
  closeModal('invModal');
  toast('Investment saved');
  await loadInvestments();
}

async function markInvReceived(id, amt) {
  await api(`/api/investments/${id}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ received_amount: amt, status: 'Received' })
  });
  toast('Marked as Received');
  await loadInvestments();
}

async function deleteInvItem(id) {
  if (!confirm('Delete investment item?')) return;
  await api(`/api/investments/${id}`, { method: 'DELETE' });
  await loadInvestments();
}

function openInvSettingsModal() {
  document.getElementById('setSpeedMoney').value = invData.settings.speed_money;
  document.getElementById('setProfitPct').value = invData.settings.profit_percent;
  document.getElementById('setYounas').value = invData.settings.younas_amount;
  openModal('invSettingsModal');
}

async function saveInvSettings(e) {
  e.preventDefault();
  await api('/api/investments/settings', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      speed_money: document.getElementById('setSpeedMoney').value,
      profit_percent: document.getElementById('setProfitPct').value,
      younas_amount: document.getElementById('setYounas').value
    })
  });
  closeModal('invSettingsModal');
  toast('Settings updated');
  await loadInvestments();
}

// DEALS
async function loadDeals() {
  dealsData = await api('/api/deals' + cq());
  const container = document.getElementById('dealsContainer');
  if (!dealsData.length) {
    container.innerHTML = '<p style="color:var(--text-muted);">No deals created yet.</p>';
    return;
  }
  container.innerHTML = dealsData.map(d => `
    <div style="border:1px solid var(--border); border-radius:8px; padding:16px; margin-bottom:18px;">
      <div class="card-header">
        <div>
          <h3 style="font-size:1.08rem;">${esc(d.title)}</h3>
          <p style="font-size:0.8rem; color:var(--text-muted);">${esc(d.notes || '')}</p>
        </div>
        <div style="display:flex; gap:16px; align-items:center; flex-wrap:wrap;">
          <div>Deal: <strong>Rs. ${fmt(d.total_deal)}</strong></div>
          <div class="text-received">Received: <strong>Rs. ${fmt(d.total_received)}</strong></div>
          <div class="text-pending">Balance: <strong>Rs. ${fmt(d.balance)}</strong></div>
          <button class="btn-primary btn-sm no-print" onclick="openDealTxModal(${d.id})">+ Add Payment</button>
          <button class="btn-danger btn-sm no-print" onclick="deleteDeal(${d.id})">Delete Deal</button>
        </div>
      </div>
      <div class="table-wrap" style="box-shadow:none;">
        <table>
          <thead>
            <tr>
              <th>Sr#</th>
              <th>Cheque / Mode</th>
              <th>Date</th>
              <th>Type</th>
              <th class="num">Amount (PKR)</th>
              <th>Notes</th>
              <th class="center no-print">Action</th>
            </tr>
          </thead>
          <tbody>
            ${d.transactions.map(t => `
              <tr>
                <td>${esc(t.sr || '-')}</td>
                <td><strong>${esc(t.cheq_no || '-')}</strong></td>
                <td>${esc(t.tx_date || '-')}</td>
                <td><span class="badge badge-cat">${esc(t.tx_type)}</span></td>
                <td class="num text-received">${fmt(t.amount)}</td>
                <td>${esc(t.notes || '-')}</td>
                <td class="center no-print"><button class="btn-danger btn-sm" onclick="deleteDealTx(${t.id})">✕</button></td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    </div>
  `).join('');
}

function openDealModal() {
  document.getElementById('dealTitle').value = '';
  document.getElementById('dealTotal').value = '';
  document.getElementById('dealNotes').value = '';
  if (activeCompanyId !== 'ALL') document.getElementById('dealCompanyId').value = activeCompanyId;
  openModal('dealModal');
}

async function saveDeal(e) {
  e.preventDefault();
  await api('/api/deals', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      company_id: Number(document.getElementById('dealCompanyId').value || 1),
      title: document.getElementById('dealTitle').value.trim(),
      total_deal: Number(document.getElementById('dealTotal').value || 0),
      notes: document.getElementById('dealNotes').value.trim()
    })
  });
  closeModal('dealModal');
  toast('Deal created');
  await loadDeals();
}

async function deleteDeal(id) {
  if (!confirm('Delete this deal and all its transactions?')) return;
  await api(`/api/deals/${id}`, { method: 'DELETE' });
  await loadDeals();
}

function openDealTxModal(dealId) {
  document.getElementById('txDealId').value = dealId;
  document.getElementById('txSr').value = '';
  document.getElementById('txCheq').value = '';
  document.getElementById('txAmount').value = '';
  document.getElementById('txDate').value = new Date().toISOString().slice(0, 10);
  document.getElementById('txNotes').value = '';
  openModal('dealTxModal');
}

async function saveDealTx(e) {
  e.preventDefault();
  const dealId = document.getElementById('txDealId').value;
  await api(`/api/deals/${dealId}/transactions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      sr: document.getElementById('txSr').value.trim(),
      tx_type: document.getElementById('txType').value,
      cheq_no: document.getElementById('txCheq').value.trim(),
      amount: Number(document.getElementById('txAmount').value || 0),
      tx_date: document.getElementById('txDate').value,
      notes: document.getElementById('txNotes').value.trim()
    })
  });
  closeModal('dealTxModal');
  toast('Transaction added');
  await loadDeals();
}

async function deleteDealTx(txId) {
  if (!confirm('Delete this transaction?')) return;
  await api(`/api/deal-transactions/${txId}`, { method: 'DELETE' });
  await loadDeals();
}

// ==================== CASHBOOK (MONEY IN / OUT) ====================
let cashbookData = { entries: [], summary: { total_in: 0, total_out: 0, net_balance: 0 } };
let cbFilter = 'ALL';

async function loadCashbook() {
  cashbookData = await api('/api/cashbook' + cq());
  renderCashbook();
}

function setCbFilter(val, btn) {
  cbFilter = val;
  btn.parentElement.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  btn.classList.add('active');
  renderCashbook();
}

function renderCashbook() {
  const s = cashbookData.summary;
  document.getElementById('cashbookKpiGrid').innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Total Money In (Aya)</div>
      <div class="kpi-value text-received">Rs. ${fmt(s.total_in)}</div>
      <div class="kpi-sub">IPC payments, capital &amp; receipts</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Total Money Out (Gya)</div>
      <div class="kpi-value text-danger">Rs. ${fmt(s.total_out)}</div>
      <div class="kpi-sub">Materials, labor, site &amp; salaries</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Net Cash Balance</div>
      <div class="kpi-value ${s.net_balance >= 0 ? 'text-primary' : 'text-danger'}">Rs. ${fmt(s.net_balance)}</div>
      <div class="kpi-sub">${s.count} total cashbook entries</div>
    </div>
  `;

  const q = document.getElementById('cbSearch').value.toLowerCase().trim();
  const dFrom = document.getElementById('cbFrom').value;
  const dTo = document.getElementById('cbTo').value;

  const rows = cashbookData.entries.filter(r => {
    if (cbFilter !== 'ALL' && r.tx_type !== cbFilter) return false;
    if (dFrom && (r.tx_date || '') < dFrom) return false;
    if (dTo && (r.tx_date || '') > dTo) return false;
    if (q) {
      const hay = `${r.category} ${r.party_name} ${r.project} ${r.company_name} ${r.ref_no} ${r.notes}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  document.getElementById('cashbookTableBody').innerHTML = rows.length
    ? rows.map(r => `
      <tr>
        <td>${esc(r.tx_date || '-')}</td>
        <td><span class="badge ${r.tx_type === 'IN' ? 'badge-received' : 'badge-pending'}">${r.tx_type === 'IN' ? 'IN (+)' : 'OUT (-)'}</span></td>
        <td><strong>${esc(r.category)}</strong></td>
        <td>${esc(r.party_name || '-')}</td>
        <td>${esc(r.company_name)}${r.project ? ' / ' + esc(r.project) : ''}</td>
        <td>${esc(r.payment_mode)}${r.ref_no ? ' (' + esc(r.ref_no) + ')' : ''}</td>
        <td class="num text-received">${r.tx_type === 'IN' ? fmt(r.amount) : '-'}</td>
        <td class="num text-danger">${r.tx_type === 'OUT' ? fmt(r.amount) : '-'}</td>
        <td class="num" style="font-weight:700;">Rs. ${fmt(r.running_balance)}</td>
        <td>${esc(r.notes || '-')}</td>
        <td class="center no-print">
          ${r.source_ref ? '<span style="font-size:0.72rem;color:var(--text-muted);">Auto</span>' : `<button class="btn-danger btn-sm" onclick="deleteCashbookEntry(${r.id})">✕</button>`}
        </td>
      </tr>
    `).join('')
    : '<tr><td colspan="11" class="center" style="padding:24px; color:var(--text-muted);">No cashbook entries yet. Record Money In or Expenses above.</td></tr>';
}

function openCashbookModal(type = 'OUT') {
  document.getElementById('cbType').value = type;
  document.getElementById('cbModalTitle').textContent = type === 'IN' ? 'Record Money In (Aya)' : 'Record Expense / Money Out (Gya)';
  document.getElementById('cbDate').value = new Date().toISOString().slice(0, 10);
  document.getElementById('cbCategory').value = type === 'IN' ? 'Owner Capital / Investment' : '';
  document.getElementById('cbAmount').value = '';
  document.getElementById('cbParty').value = '';
  document.getElementById('cbProject').value = '';
  document.getElementById('cbRef').value = '';
  document.getElementById('cbNotes').value = '';
  if (activeCompanyId !== 'ALL') document.getElementById('cbCompanyId').value = activeCompanyId;
  syncProjectDatalist('cbCompanyId', 'cbProjectList');
  openModal('cashbookModal');
}

async function saveCashbookEntry(e) {
  e.preventDefault();
  await api('/api/cashbook', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      tx_type: document.getElementById('cbType').value,
      tx_date: document.getElementById('cbDate').value,
      category: document.getElementById('cbCategory').value.trim(),
      amount: Number(document.getElementById('cbAmount').value || 0),
      party_name: document.getElementById('cbParty').value.trim(),
      company_id: document.getElementById('cbCompanyId').value || null,
      project: document.getElementById('cbProject').value.trim(),
      payment_mode: document.getElementById('cbMode').value,
      ref_no: document.getElementById('cbRef').value.trim(),
      notes: document.getElementById('cbNotes').value.trim()
    })
  });
  closeModal('cashbookModal');
  toast('Cashbook entry saved');
  await loadCashbook();
}

async function deleteCashbookEntry(id) {
  if (!confirm('Delete this cashbook entry?')) return;
  await api(`/api/cashbook/${id}`, { method: 'DELETE' });
  await loadCashbook();
}

// ==================== EMPLOYEES & SALARIES ====================
let employeesData = [];
let salariesData = [];

async function loadEmployees() {
  employeesData = await api('/api/employees' + cq());
  renderEmployees();
}

async function loadSalaries() {
  const m = document.getElementById('salMonthFilter').value;
  let url = '/api/salaries' + cq();
  if (m) url += (url.includes('?') ? '&' : '?') + 'month=' + encodeURIComponent(m);
  salariesData = await api(url);
  renderSalaries();
  renderEmpKpis();
}

function renderEmpKpis() {
  const active = employeesData.filter(e => e.status === 'Active');
  const monthlyCommitment = active.reduce((s, e) => s + Number(e.monthly_salary || 0), 0);
  const totalSalPaid = salariesData.reduce((s, r) => s + Number(r.amount || 0), 0);

  document.getElementById('empKpiGrid').innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Active Staff / Employees</div>
      <div class="kpi-value text-primary">${active.length}</div>
      <div class="kpi-sub">${employeesData.length} total registered</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Monthly Salary Payroll</div>
      <div class="kpi-value">Rs. ${fmt(monthlyCommitment)}</div>
      <div class="kpi-sub">Active staff base commitment</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Salaries &amp; Advances Paid</div>
      <div class="kpi-value text-received">Rs. ${fmt(totalSalPaid)}</div>
      <div class="kpi-sub">${salariesData.length} payment entries shown</div>
    </div>
  `;
}

function renderEmployees() {
  renderEmpKpis();
  document.getElementById('empTableBody').innerHTML = employeesData.length
    ? employeesData.map(e => `
      <tr>
        <td><strong>${esc(e.name)}</strong></td>
        <td>${esc(e.designation || '-')}</td>
        <td>${esc(e.company_name)}${e.project ? ' / ' + esc(e.project) : ''}</td>
        <td>${esc(e.phone || '-')}</td>
        <td><span class="badge ${e.status === 'Active' ? 'badge-received' : 'badge-pending'}">${esc(e.status)}</span></td>
        <td class="num">Rs. ${fmt(e.monthly_salary)}</td>
        <td class="num text-primary">Rs. ${fmt(e.total_paid)}</td>
        <td class="center no-print" style="white-space:nowrap;">
          <button class="btn-success btn-sm" onclick='openSalaryModal(${JSON.stringify(e)})'>Pay Salary</button>
          <button class="btn-outline btn-sm" onclick='openEmployeeModal(${JSON.stringify(e)})' title="Edit Employee">✎</button>
          <button class="btn-danger btn-sm" onclick="deleteEmployee(${e.id})" title="Delete Employee">✕</button>
        </td>
      </tr>
    `).join('')
    : '<tr><td colspan="8" class="center" style="padding:20px; color:var(--text-muted);">No employees added yet. Click <strong>+ Add Employee</strong> above.</td></tr>';
}

function renderSalaries() {
  document.getElementById('salTableBody').innerHTML = salariesData.length
    ? salariesData.map(s => `
      <tr>
        <td>${esc(s.pay_date || '-')}</td>
        <td><strong>${esc(s.employee_name)}</strong></td>
        <td>${esc(s.designation || '-')}</td>
        <td>${esc(s.salary_month)}</td>
        <td><span class="badge badge-cat">${esc(s.payment_type)}</span></td>
        <td>${esc(s.payment_mode)}</td>
        <td class="num text-danger">Rs. ${fmt(s.amount)}</td>
        <td>${esc(s.notes || '-')}</td>
        <td class="center no-print"><button class="btn-danger btn-sm" onclick="deleteSalary(${s.id})">✕</button></td>
      </tr>
    `).join('')
    : '<tr><td colspan="9" class="center" style="padding:20px; color:var(--text-muted);">No salary payments recorded yet.</td></tr>';
}

function openEmployeeModal(emp = null) {
  document.getElementById('empEditId').value = emp ? emp.id : '';
  document.getElementById('empModalTitle').textContent = emp ? 'Edit Employee' : 'Add Employee';
  document.getElementById('empName').value = emp ? emp.name : '';
  document.getElementById('empDesig').value = emp ? emp.designation : '';
  document.getElementById('empSalary').value = emp ? emp.monthly_salary : 0;
  document.getElementById('empPhone').value = emp ? emp.phone : '';
  document.getElementById('empCnic').value = emp ? emp.cnic : '';
  document.getElementById('empProject').value = emp ? emp.project : '';
  document.getElementById('empStatus').value = emp ? emp.status : 'Active';
  document.getElementById('empCompanyId').value = emp && emp.company_id ? String(emp.company_id) : (activeCompanyId !== 'ALL' ? activeCompanyId : '');
  syncProjectDatalist('empCompanyId', 'empProjectList');
  openModal('employeeModal');
}

async function saveEmployee(e) {
  e.preventDefault();
  const id = document.getElementById('empEditId').value;
  const payload = {
    name: document.getElementById('empName').value.trim(),
    designation: document.getElementById('empDesig').value.trim(),
    monthly_salary: Number(document.getElementById('empSalary').value || 0),
    phone: document.getElementById('empPhone').value.trim(),
    cnic: document.getElementById('empCnic').value.trim(),
    company_id: document.getElementById('empCompanyId').value || null,
    project: document.getElementById('empProject').value.trim(),
    status: document.getElementById('empStatus').value
  };
  if (id) {
    await api(`/api/employees/${id}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  } else {
    await api('/api/employees', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  }
  closeModal('employeeModal');
  toast('Employee saved');
  await loadEmployees();
}

async function deleteEmployee(id) {
  if (!confirm('Delete this employee and all their salary history?')) return;
  await api(`/api/employees/${id}`, { method: 'DELETE' });
  await loadEmployees();
  await loadSalaries();
}

function openSalaryModal(emp) {
  document.getElementById('salEmpId').value = emp.id;
  document.getElementById('salModalTitle').textContent = `Pay Salary / Advance — ${emp.name}`;
  document.getElementById('salMonth').value = new Date().toISOString().slice(0, 7);
  document.getElementById('salType').value = 'Salary';
  document.getElementById('salAmount').value = emp.monthly_salary || '';
  document.getElementById('salMode').value = 'Cash';
  document.getElementById('salDate').value = new Date().toISOString().slice(0, 10);
  document.getElementById('salNotes').value = '';
  openModal('salaryModal');
}

async function saveSalaryPayment(e) {
  e.preventDefault();
  await api('/api/salaries', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      employee_id: Number(document.getElementById('salEmpId').value),
      salary_month: document.getElementById('salMonth').value,
      payment_type: document.getElementById('salType').value,
      amount: Number(document.getElementById('salAmount').value || 0),
      payment_mode: document.getElementById('salMode').value,
      pay_date: document.getElementById('salDate').value,
      notes: document.getElementById('salNotes').value.trim()
    })
  });
  closeModal('salaryModal');
  toast('Salary recorded & added to Cashbook');
  await loadEmployees();
  await loadSalaries();
}

async function deleteSalary(id) {
  if (!confirm('Delete this salary payment? (Also removes from Cashbook)')) return;
  await api(`/api/salaries/${id}`, { method: 'DELETE' });
  await loadEmployees();
  await loadSalaries();
}

// ==================== VENDORS & MATERIAL KHATA ====================
let vendorsData = [];
let activeVendorId = null;

async function loadVendors() {
  vendorsData = await api('/api/vendors');
  if (!activeVendorId && vendorsData.length) activeVendorId = vendorsData[0].id;

  const totalPurchased = vendorsData.reduce((s, v) => s + Number(v.total_purchased || 0), 0);
  const totalPaid = vendorsData.reduce((s, v) => s + Number(v.total_paid || 0), 0);
  const totalDue = vendorsData.reduce((s, v) => s + Number(v.balance_due || 0), 0);

  document.getElementById('vendorKpiGrid').innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Total Material Purchased</div>
      <div class="kpi-value">Rs. ${fmt(totalPurchased)}</div>
      <div class="kpi-sub">${vendorsData.length} registered suppliers</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Total Paid to Suppliers</div>
      <div class="kpi-value text-received">Rs. ${fmt(totalPaid)}</div>
      <div class="kpi-sub">Synced with Cashbook</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Total Udhaar / Payable Due</div>
      <div class="kpi-value text-danger">Rs. ${fmt(totalDue)}</div>
      <div class="kpi-sub">Remaining supplier balance</div>
    </div>
  `;

  renderVendorList();
  if (activeVendorId) await loadVendorDetail(activeVendorId);
  else document.getElementById('vendorDetailPane').innerHTML = '<p style="color:var(--text-muted);">No vendors added yet. Click <strong>+ Add Vendor</strong> to add your first material supplier.</p>';
}

function renderVendorList() {
  const q = (document.getElementById('vendorSearch').value || '').toLowerCase().trim();
  const list = vendorsData.filter(v => !q || `${v.name} ${v.category} ${v.phone}`.toLowerCase().includes(q));
  const el = document.getElementById('vendorList');
  if (!list.length) {
    el.innerHTML = '<p style="color:var(--text-muted);">No suppliers found.</p>';
    return;
  }
  el.innerHTML = list.map(v => `
    <div class="list-item ${v.id === activeVendorId ? 'active' : ''}" onclick="loadVendorDetail(${v.id})">
      <div style="display:flex; justify-content:space-between;">
        <strong>${esc(v.name)}</strong>
        <span class="${v.balance_due > 0 ? 'text-danger' : 'text-received'}" style="font-weight:700;">Rs. ${fmt(v.balance_due)}</span>
      </div>
      <div style="font-size:0.78rem; color:var(--text-muted);">${esc(v.category)} • ${v.tx_count} entries</div>
    </div>
  `).join('');
}

async function loadVendorDetail(vid) {
  activeVendorId = vid;
  renderVendorList();
  const v = await api(`/api/vendors/${vid}/transactions` + cq());
  document.getElementById('vendorDetailPane').innerHTML = `
    <div class="card-header">
      <div>
        <div class="card-title">${esc(v.name)} <span class="badge badge-cat">${esc(v.category)}</span></div>
        <div style="font-size:0.8rem; color:var(--text-muted);">Phone: ${esc(v.phone || '-')} | Opening: Rs. ${fmt(v.opening_balance)} | Payable Balance: <strong class="text-danger">Rs. ${fmt(v.balance_due)}</strong></div>
      </div>
      <div class="filters no-print">
        <button class="btn-primary btn-sm" onclick="openVendorTxModal('PURCHASE')">+ Material Purchase</button>
        <button class="btn-success btn-sm" onclick="openVendorTxModal('PAYMENT')">+ Pay Vendor</button>
        <button class="btn-outline btn-sm" onclick='openVendorModal(${JSON.stringify(v)})' title="Edit Vendor">✎</button>
        <button class="btn-danger btn-sm" onclick="deleteVendor(${v.id})" title="Delete Vendor">✕</button>
      </div>
    </div>
    <div class="table-wrap" style="box-shadow:none;">
      <table>
        <thead>
          <tr>
            <th>Date</th>
            <th>Type</th>
            <th>Material / Details</th>
            <th>Company / Site</th>
            <th class="num">Qty / Rate</th>
            <th class="num">Purchase (+)</th>
            <th class="num">Paid (-)</th>
            <th class="num">Balance</th>
            <th class="center no-print">Action</th>
          </tr>
        </thead>
        <tbody>
          ${v.transactions.length ? v.transactions.map(t => `
            <tr>
              <td>${esc(t.tx_date || '-')}</td>
              <td><span class="badge ${t.tx_type === 'PURCHASE' ? 'badge-pending' : 'badge-received'}">${t.tx_type}</span></td>
              <td><strong>${esc(t.material_name || (t.tx_type === 'PAYMENT' ? 'Vendor Payment' : '-'))}</strong>${t.bill_no ? ' <span style="font-size:0.75rem;color:var(--text-muted);">#' + esc(t.bill_no) + '</span>' : ''}</td>
              <td>${esc(t.company_name)}${t.project ? ' / ' + esc(t.project) : ''}</td>
              <td class="num">${t.qty ? `${t.qty} ${esc(t.unit)} @ ${fmt(t.rate)}` : '-'}</td>
              <td class="num text-pending">${t.tx_type === 'PURCHASE' ? fmt(t.amount) : '-'}</td>
              <td class="num text-received">${t.tx_type === 'PAYMENT' ? fmt(t.amount) : '-'}</td>
              <td class="num" style="font-weight:700;">Rs. ${fmt(t.running_balance)}</td>
              <td class="center no-print"><button class="btn-danger btn-sm" onclick="deleteVendorTx(${t.id})">✕</button></td>
            </tr>
          `).join('') : '<tr><td colspan="9" class="center" style="padding:20px; color:var(--text-muted);">No purchases or payments recorded for this vendor yet.</td></tr>'}
        </tbody>
      </table>
    </div>
  `;
}

function openVendorModal(v = null) {
  document.getElementById('vEditId').value = v ? v.id : '';
  document.getElementById('vendorModalTitle').textContent = v ? 'Edit Vendor' : 'Add Vendor / Supplier';
  document.getElementById('vName').value = v ? v.name : '';
  document.getElementById('vCategory').value = v ? v.category : 'General Supplier';
  document.getElementById('vPhone').value = v ? v.phone : '';
  document.getElementById('vOpening').value = v ? v.opening_balance : 0;
  document.getElementById('vAddress').value = v ? v.address : '';
  document.getElementById('vNotes').value = v ? v.notes : '';
  openModal('vendorModal');
}

async function saveVendor(e) {
  e.preventDefault();
  const id = document.getElementById('vEditId').value;
  const payload = {
    name: document.getElementById('vName').value.trim(),
    category: document.getElementById('vCategory').value.trim(),
    phone: document.getElementById('vPhone').value.trim(),
    opening_balance: Number(document.getElementById('vOpening').value || 0),
    address: document.getElementById('vAddress').value.trim(),
    notes: document.getElementById('vNotes').value.trim()
  };
  if (id) {
    await api(`/api/vendors/${id}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  } else {
    const created = await api('/api/vendors', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    activeVendorId = created.id;
  }
  closeModal('vendorModal');
  toast('Vendor saved');
  await loadVendors();
}

async function deleteVendor(vid) {
  if (!confirm('Delete this vendor and all their material khata records?')) return;
  await api(`/api/vendors/${vid}`, { method: 'DELETE' });
  activeVendorId = null;
  toast('Vendor deleted');
  await loadVendors();
}

function openVendorTxModal(type) {
  document.getElementById('vtxType').value = type;
  document.getElementById('vtxModalTitle').textContent = type === 'PURCHASE' ? 'Record Material Purchase (Udhaar / Bill)' : 'Pay Vendor / Supplier';
  document.getElementById('vtxDate').value = new Date().toISOString().slice(0, 10);
  document.getElementById('vtxBillNo').value = '';
  document.getElementById('vtxProject').value = '';
  document.getElementById('vtxMaterial').value = '';
  document.getElementById('vtxUnit').value = '';
  document.getElementById('vtxQty').value = 0;
  document.getElementById('vtxRate').value = 0;
  document.getElementById('vtxAmount').value = '';
  document.getElementById('vtxMode').value = type === 'PURCHASE' ? 'Credit / Udhaar' : 'Cash';
  document.getElementById('vtxNotes').value = '';
  if (activeCompanyId !== 'ALL') document.getElementById('vtxCompanyId').value = activeCompanyId;
  syncProjectDatalist('vtxCompanyId', 'vtxProjectList');
  document.querySelectorAll('.vtx-purchase-only').forEach(el => {
    el.style.display = type === 'PURCHASE' ? 'flex' : 'none';
  });
  openModal('vendorTxModal');
}

function calcVtxAmount() {
  const q = Number(document.getElementById('vtxQty').value || 0);
  const r = Number(document.getElementById('vtxRate').value || 0);
  if (q > 0 && r > 0) document.getElementById('vtxAmount').value = Math.round(q * r);
}

async function saveVendorTx(e) {
  e.preventDefault();
  const type = document.getElementById('vtxType').value;
  await api(`/api/vendors/${activeVendorId}/transactions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      tx_type: type,
      tx_date: document.getElementById('vtxDate').value,
      bill_no: document.getElementById('vtxBillNo').value.trim(),
      company_id: document.getElementById('vtxCompanyId').value || null,
      project: document.getElementById('vtxProject').value.trim(),
      material_name: document.getElementById('vtxMaterial').value.trim(),
      unit: document.getElementById('vtxUnit').value.trim(),
      qty: Number(document.getElementById('vtxQty').value || 0),
      rate: Number(document.getElementById('vtxRate').value || 0),
      amount: Number(document.getElementById('vtxAmount').value || 0),
      payment_mode: document.getElementById('vtxMode').value,
      notes: document.getElementById('vtxNotes').value.trim()
    })
  });
  closeModal('vendorTxModal');
  toast(type === 'PAYMENT' ? 'Payment recorded & synced to Cashbook' : 'Material purchase recorded');
  await loadVendors();
}

async function deleteVendorTx(txId) {
  if (!confirm('Delete this transaction?')) return;
  await api(`/api/vendor-transactions/${txId}`, { method: 'DELETE' });
  await loadVendors();
}

// ==================== PROJECT-WISE PROFIT & LOSS ====================
async function loadProjectPnl() {
  const data = await api('/api/project-pnl' + cq());
  const s = data.summary;
  document.getElementById('pnlKpiGrid').innerHTML = `
    <div class="kpi-card" style="border-top-color:var(--success);">
      <div class="kpi-label">Total Project Income</div>
      <div class="kpi-value text-received">Rs. ${fmt(s.total_income)}</div>
      <div class="kpi-sub">IPC received + direct cash in</div>
    </div>
    <div class="kpi-card" style="border-top-color:var(--warning);">
      <div class="kpi-label">Total Project Cost</div>
      <div class="kpi-value text-danger">Rs. ${fmt(s.total_cost)}</div>
      <div class="kpi-sub">Material + Salaries + Site Expenses</div>
    </div>
    <div class="kpi-card" style="border-top-color:${s.net_profit >= 0 ? 'var(--primary)' : 'var(--danger)'};">
      <div class="kpi-label">Net Profit / Loss</div>
      <div class="kpi-value ${s.net_profit >= 0 ? 'text-primary' : 'text-danger'}">Rs. ${fmt(s.net_profit)}</div>
      <div class="kpi-sub">Across ${data.projects.length} projects</div>
    </div>
    <div class="kpi-card" style="border-top-color:var(--info);">
      <div class="kpi-label">Overall Profit Margin</div>
      <div class="kpi-value">${s.margin_pct}%</div>
      <div class="kpi-sub">Net profit / total income</div>
    </div>
  `;

  document.getElementById('pnlTableBody').innerHTML = data.projects.length
    ? data.projects.map(p => `
      <tr>
        <td>${esc(p.company_name)}</td>
        <td><strong>${esc(p.project)}</strong></td>
        <td class="num text-received">${fmt(p.ipc_received)}</td>
        <td class="num">${fmt(p.other_in)}</td>
        <td class="num">${fmt(p.material_cost)}</td>
        <td class="num">${fmt(p.salary_cost)}</td>
        <td class="num">${fmt(p.site_expenses)}</td>
        <td class="num text-danger">${fmt(p.total_cost)}</td>
        <td class="num ${p.net_profit >= 0 ? 'text-received' : 'text-danger'}" style="font-weight:800;">Rs. ${fmt(p.net_profit)}</td>
        <td class="num"><span class="badge ${p.net_profit >= 0 ? 'badge-received' : 'badge-pending'}">${p.margin_pct}%</span></td>
      </tr>
    `).join('')
    : '<tr><td colspan="10" class="center" style="padding:24px; color:var(--text-muted);">No project financial data yet.</td></tr>';
}

// ==================== 6. ANALYTICS ====================
async function loadAnalytics() {
  const data = await api('/api/analytics' + cq());
  const cs = data.cheque_summary;
  const divs = Object.entries(data.by_division);
  const totalBilled = divs.reduce((s, [, v]) => s + v.billed, 0);
  const totalRec = divs.reduce((s, [, v]) => s + v.received, 0);
  const pct = totalBilled > 0 ? ((totalRec / totalBilled) * 100).toFixed(1) : '0.0';

  document.getElementById('analyticsKpiGrid').innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Collection Efficiency</div>
      <div class="kpi-value text-received">${pct}%</div>
      <div class="kpi-sub">Rs. ${fmt(totalRec)} of Rs. ${fmt(totalBilled)}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Pending Cheque Clearance</div>
      <div class="kpi-value text-pending">Rs. ${fmt(cs.pending_amt)}</div>
      <div class="kpi-sub">${cs.pending_cnt || 0} uncleared cheques</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Active Divisions</div>
      <div class="kpi-value text-primary">${divs.length}</div>
      <div class="kpi-sub">Tracked client accounts</div>
    </div>
  `;

  // Pure SVG Bar Chart (works 100% offline)
  const series = data.monthly;
  const maxVal = Math.max(1, ...series.map(m => Math.max(m.billed, m.received)));
  const barW = 28, gap = 26, groupW = barW * 2 + gap;
  const svgW = Math.max(640, series.length * groupW + 60);
  const svgH = 260, chartH = 190;

  const bars = series.map((m, i) => {
    const x = 40 + i * groupW;
    const hB = Math.round((m.billed / maxVal) * chartH);
    const hR = Math.round((m.received / maxVal) * chartH);
    return `
      <g>
        <rect x="${x}" y="${chartH - hB + 20}" width="${barW - 4}" height="${hB}" rx="4" fill="#3b82f6">
          <title>${m.month} Billed: Rs. ${fmt(m.billed)}</title>
        </rect>
        <rect x="${x + barW}" y="${chartH - hR + 20}" width="${barW - 4}" height="${hR}" rx="4" fill="#16a34a">
          <title>${m.month} Received: Rs. ${fmt(m.received)}</title>
        </rect>
        <text x="${x + barW - 2}" y="${chartH + 40}" text-anchor="middle" font-size="11" fill="#64748b">${m.month}</text>
      </g>
    `;
  }).join('');

  document.getElementById('monthlyChartWrap').innerHTML = `
    <div style="display:flex; gap:16px; margin-bottom:8px; font-size:0.8rem;">
      <span><span style="display:inline-block;width:12px;height:12px;background:#3b82f6;border-radius:2px;"></span> Billed</span>
      <span><span style="display:inline-block;width:12px;height:12px;background:#16a34a;border-radius:2px;"></span> Received</span>
    </div>
    <svg width="${svgW}" height="${svgH}" style="display:block;">
      <line x1="30" y1="${chartH + 20}" x2="${svgW - 10}" y2="${chartH + 20}" stroke="#cbd5e1" stroke-width="1"/>
      ${bars}
    </svg>
  `;

  document.getElementById('divisionProgressWrap').innerHTML = divs.map(([name, v]) => {
    const p = v.billed > 0 ? Math.round((v.received / v.billed) * 100) : 0;
    return `
      <div style="margin-bottom:14px;">
        <div style="display:flex; justify-content:space-between; font-size:0.86rem;">
          <strong>${esc(name)}</strong>
          <span>${p}% (Rs. ${fmt(v.received)} / Rs. ${fmt(v.billed)})</span>
        </div>
        <div class="progress-track"><div class="progress-fill" style="width:${p}%"></div></div>
      </div>
    `;
  }).join('');

  document.getElementById('topPendingBody').innerHTML = data.top_pending_projects.length
    ? data.top_pending_projects.map(p => `
        <tr>
          <td>${esc(p.division.split(' ')[0])}</td>
          <td><strong>${esc(p.project)}</strong></td>
          <td class="num text-pending">Rs. ${fmt(p.pending)}</td>
        </tr>
      `).join('')
    : '<tr><td colspan="3" class="center" style="color:var(--text-muted);">No pending balances!</td></tr>';
}

// ==================== BACKUP / IMPORT ====================
function openBackupModal(companyId = null, projectName = '') {
  const compSel = document.getElementById('importCompanyId');
  if (compSel) {
    if (companyId) compSel.value = String(companyId);
    else if (activeCompanyId !== 'ALL') compSel.value = String(activeCompanyId);
  }
  const projInp = document.getElementById('importProjectName');
  if (projInp) projInp.value = projectName || '';
  openModal('backupModal');
}

function openProjectExcelImport(companyId, projectName) {
  openBackupModal(companyId, projectName);
}

async function uploadXlsx() {
  const file = document.getElementById('xlsxFileInput').files[0];
  if (!file) return alert('Select an .xlsx file first');
  const fd = new FormData();
  fd.append('file', file);
  const compId = document.getElementById('importCompanyId').value;
  const projName = document.getElementById('importProjectName').value.trim();
  if (compId) fd.append('company_id', compId);
  if (projName) fd.append('project_name', projName);
  const res = await api('/api/import/xlsx', { method: 'POST', body: fd });
  toast(`Imported ${res.imported} records from Excel`);
  closeModal('backupModal');
  await loadCompanies();
  await loadDivisions();
  await loadBills();
  const activeNav = document.querySelector('.nav-btn.active');
  if (activeNav && activeNav.dataset.view === 'companies') {
    await loadCompaniesAndProjects();
  }
}

async function uploadJsonBackup() {
  const file = document.getElementById('jsonFileInput').files[0];
  if (!file) return alert('Select a .json backup file first');
  if (!confirm('This will replace your current database with the backup. Continue?')) return;
  const fd = new FormData();
  fd.append('file', file);
  const res = await api('/api/import/json', { method: 'POST', body: fd });
  toast(`Database restored (${res.bills} bills)`);
  closeModal('backupModal');
  await loadDivisions();
  await loadBills();
}

async function clearAllBusinessData() {
  if (!confirm('WARNING: This will delete ALL Companies, Projects, Bills, Cashbook, Vendors, and Staff records. User logins will be kept. Continue?')) return;
  await api('/api/clear-all-data', { method: 'POST' });
  toast('All business data cleared');
  closeModal('backupModal');
  activeCompanyId = 'ALL';
  await loadCompanies();
  await loadDivisions();
  await loadBills();
}

init();
