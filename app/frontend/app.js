const cfg = window.INNOVATECH_CONFIG;

const msalConfig = {
  auth: {
    clientId: cfg.clientId,
    authority: `https://login.microsoftonline.com/${cfg.tenantId}`,
    redirectUri: window.location.origin
  },
  cache: {
    cacheLocation: "sessionStorage",
    storeAuthStateInCookie: false
  }
};

const apiScopes = [`api://${cfg.clientId}/access_as_user`];
const msalInstance = new msal.PublicClientApplication(msalConfig);

async function initAuth() {
  await msalInstance.handleRedirectPromise();
  const accounts = msalInstance.getAllAccounts();
  if (accounts.length > 0) {
    msalInstance.setActiveAccount(accounts[0]);
    renderSignedInState(accounts[0]);
  }
}

async function signIn() {
  const loginResp = await msalInstance.loginPopup({ scopes: ["openid", "profile", "email", ...apiScopes] });
  msalInstance.setActiveAccount(loginResp.account);
  renderSignedInState(loginResp.account);
}

async function signOut() {
  await msalInstance.logoutPopup();
}

async function getAccessToken() {
  const account = msalInstance.getActiveAccount();
  if (!account) throw new Error("No active Entra ID session");
  try {
    const resp = await msalInstance.acquireTokenSilent({ scopes: apiScopes, account });
    return resp.accessToken;
  } catch {
    const resp = await msalInstance.acquireTokenPopup({ scopes: apiScopes, account });
    return resp.accessToken;
  }
}

async function apiFetch(path, options = {}) {
  const token = await getAccessToken();
  const res = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${token}`,
      ...(options.headers || {})
    }
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}: ${data.detail || JSON.stringify(data)}`);
  }
  return data;
}

function renderSignedInState(account) {
  const roles = (account.idTokenClaims && account.idTokenClaims.roles) || [];
  document.getElementById("auth-status").textContent = "Authenticated via Entra ID OIDC";
  document.getElementById("btn-login").classList.add("hidden");
  document.getElementById("btn-logout").classList.remove("hidden");
  document.getElementById("session-panel").classList.remove("hidden");
  document.getElementById("user-upn").textContent = account.username;
  document.getElementById("user-roles").innerHTML = roles.map(r => `<span class="badge">${r}</span>`).join(" ") || "None";

  if (roles.includes("HR.Admin")) {
    document.getElementById("hr-admin-panel").classList.remove("hidden");
    loadAllEmployees();
  }
}

async function loadMyProfile() {
  const out = document.getElementById("api-output");
  try {
    const data = await apiFetch("/api/employees/me");
    out.textContent = JSON.stringify(data, null, 2);
  } catch (err) {
    out.textContent = err.message;
  }
}

async function loadWorkspace(dept) {
  const out = document.getElementById("api-output");
  try {
    const data = await apiFetch(`/api/workspaces/${dept}`);
    out.textContent = JSON.stringify(data, null, 2);
  } catch (err) {
    out.textContent = err.message;
  }
}

async function loadAllEmployees() {
  const tbody = document.getElementById("employee-rows");
  try {
    const list = await apiFetch("/api/employees");
    tbody.innerHTML = list.map(emp => `
      <tr>
        <td>${emp.id}</td>
        <td>${emp.full_name}</td>
        <td>${emp.upn}</td>
        <td>${emp.department}</td>
        <td>${emp.role_claim}</td>
        <td>${emp.workstation_vm || "-"}</td>
        <td>${emp.is_active ? "Active" : "Offboarded"}</td>
        <td>${emp.is_active ? `<button class="danger" onclick="offboardEmployee(${emp.id})">Offboard</button>` : "-"}</td>
      </tr>
    `).join("");
  } catch (err) {
    document.getElementById("api-output").textContent = err.message;
  }
}

async function onboardEmployee(event) {
  event.preventDefault();
  const payload = {
    upn: document.getElementById("f-upn").value.trim(),
    full_name: document.getElementById("f-name").value.trim(),
    department: document.getElementById("f-dept").value,
    role_claim: document.getElementById("f-role").value,
    workstation_vm: document.getElementById("f-vm").value.trim() || null,
    linux_username: document.getElementById("f-linux").value.trim() || null,
    ssh_public_key: document.getElementById("f-ssh").value.trim() || null
  };
  try {
    const created = await apiFetch("/api/employees", { method: "POST", body: JSON.stringify(payload) });
    document.getElementById("api-output").textContent = JSON.stringify(created, null, 2);
    event.target.reset();
    await loadAllEmployees();
  } catch (err) {
    document.getElementById("api-output").textContent = err.message;
  }
}

async function offboardEmployee(id) {
  try {
    const res = await apiFetch(`/api/employees/${id}`, { method: "DELETE" });
    document.getElementById("api-output").textContent = JSON.stringify(res, null, 2);
    await loadAllEmployees();
  } catch (err) {
    document.getElementById("api-output").textContent = err.message;
  }
}

initAuth();
        