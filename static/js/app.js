let authToken = localStorage.getItem("orderai_token") || "";
let currentUser = null;
let currentPage = 1;
let totalPages = 1;
let currentDetailOrderId = null;
let searchDebounceTimer = null;

const charts = {
    timeline: null,
    priority: null,
    status: null,
    categories: null,
};

// ==================== INITIALIZATION ====================
window.addEventListener("DOMContentLoaded", () => {
    initTheme();
    initRippleEffect();
    initAuthSpotlight();
    bindAuthEvents();
    bindAppEvents();
    checkHealth();
    restoreSession();
});

const prefersReducedMotion = () =>
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function animateStagger(target, { y = 14, duration = 360, stepDelay = 45, scale = 1 } = {}) {
    if (prefersReducedMotion()) return;
    const elements = typeof target === "string" ? document.querySelectorAll(target) : target;
    if (!elements || !elements.length) return;
    Array.from(elements).forEach((el, idx) => {
        if (!el || typeof el.animate !== "function") return;
        el.animate(
            [
                { opacity: 0, transform: `translateY(${y}px) scale(${scale})` },
                { opacity: 1, transform: "translateY(0) scale(1)" },
            ],
            {
                duration,
                delay: Math.min(idx * stepDelay, 360),
                easing: "cubic-bezier(0.22, 1, 0.36, 1)",
                fill: "both",
            }
        );
    });
}

function animateCounter(el, target, formatter = (v) => Math.round(v).toLocaleString("vi-VN"), duration = 650) {
    if (!el) return;
    const endVal = Number(target) || 0;
    if (prefersReducedMotion()) {
        el.textContent = formatter(endVal);
        return;
    }
    if (el._animFrame) cancelAnimationFrame(el._animFrame);
    const startTime = performance.now();
    const step = (now) => {
        const progress = Math.min((now - startTime) / duration, 1);
        const eased = 1 - Math.pow(1 - progress, 3);
        el.textContent = formatter(endVal * eased);
        if (progress < 1) {
            el._animFrame = requestAnimationFrame(step);
        } else {
            el.textContent = formatter(endVal);
            el._animFrame = null;
        }
    };
    el._animFrame = requestAnimationFrame(step);
}

function initRippleEffect() {
    document.addEventListener("pointerdown", (e) => {
        if (prefersReducedMotion()) return;
        const target = e.target.closest(".btn, .nav-item, .auth-tab, .subtab, .btn-chip");
        if (!target || target.disabled) return;
        const rect = target.getBoundingClientRect();
        const size = Math.max(rect.width, rect.height);
        const wave = document.createElement("span");
        wave.className = "ripple-wave";
        wave.style.width = `${size}px`;
        wave.style.height = `${size}px`;
        wave.style.left = `${e.clientX - rect.left - size / 2}px`;
        wave.style.top = `${e.clientY - rect.top - size / 2}px`;
        target.appendChild(wave);
        wave.addEventListener("animationend", () => wave.remove(), { once: true });
    });
}

function initAuthSpotlight() {
    const panel = document.querySelector(".auth-brand-panel");
    if (!panel || prefersReducedMotion()) return;
    let rafId = null;
    panel.addEventListener("mousemove", (e) => {
        if (rafId) cancelAnimationFrame(rafId);
        rafId = requestAnimationFrame(() => {
            const rect = panel.getBoundingClientRect();
            const x = ((e.clientX - rect.left) / rect.width) * 100;
            const y = ((e.clientY - rect.top) / rect.height) * 100;
            panel.style.background = `radial-gradient(circle at ${x}% ${y}%, rgba(255, 255, 255, 0.18), transparent 45%), linear-gradient(145deg, #c2410c 0%, #f97316 42%, #0284c7 82%, #16a34a 100%)`;
        });
    });
    panel.addEventListener("mouseleave", () => {
        if (rafId) cancelAnimationFrame(rafId);
        panel.style.background = "";
    });
}

function openModalAnimated(id) {
    const modal = document.getElementById(id);
    if (!modal) return;
    modal.classList.add("active");
    if (prefersReducedMotion()) return;
    const box = modal.querySelector(".modal-box");
    if (box && typeof box.animate === "function") {
        box.animate(
            [
                { opacity: 0, transform: "translateY(12px) scale(0.96)" },
                { opacity: 1, transform: "translateY(0) scale(1)" },
            ],
            { duration: 240, easing: "cubic-bezier(0.22, 1, 0.36, 1)", fill: "both" }
        );
    }
}

function initTheme() {
    const saved = localStorage.getItem("orderai_theme") || "light";
    document.documentElement.setAttribute("data-theme", saved);
    updateThemeIcon(saved);
}

function updateThemeIcon(theme) {
    const btn = document.getElementById("btn-theme-toggle");
    if (btn) {
        btn.innerHTML = theme === "dark" ? '<i class="fa-solid fa-sun"></i>' : '<i class="fa-solid fa-moon"></i>';
    }
}

function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") || "light";
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("orderai_theme", next);
    updateThemeIcon(next);
    if (currentUser) loadAnalytics();
}

// ==================== API HELPER ====================
async function parseResponseData(res) {
    const text = await res.text();
    if (!text) return {};
    try {
        return JSON.parse(text);
    } catch {
        return { detail: text };
    }
}

function extractErrorMessage(data, fallback = "Có lỗi xảy ra") {
    if (!data) return fallback;
    if (typeof data.detail === "string" && data.detail.trim()) return data.detail;
    if (Array.isArray(data.detail) && data.detail.length) {
        return data.detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
    }
    if (typeof data.message === "string" && data.message.trim()) return data.message;
    return fallback;
}

async function apiFetch(url, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (authToken) {
        headers["Authorization"] = `Bearer ${authToken}`;
    }
    if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
        headers["Content-Type"] = "application/json";
    }

    const res = await fetch(url, { ...options, headers });
    if (res.status === 401) {
        handleUnauthorized();
        throw new Error("Phiên đăng nhập hết hạn");
    }
    if (!res.ok) {
        const err = await parseResponseData(res);
        throw new Error(extractErrorMessage(err, `Lỗi ${res.status}`));
    }
    return res;
}

function showToast(message, type = "info") {
    const container = document.getElementById("toast-container");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => {
        if (!prefersReducedMotion() && typeof el.animate === "function") {
            const anim = el.animate(
                [
                    { opacity: 1, transform: "translateX(0)" },
                    { opacity: 0, transform: "translateX(24px)" },
                ],
                { duration: 220, easing: "ease-in", fill: "forwards" }
            );
            anim.onfinish = () => el.remove();
        } else {
            el.remove();
        }
    }, 3800);
}

// ==================== AUTHENTICATION ====================
function bindAuthEvents() {
    document.querySelectorAll(".auth-tab").forEach((btn) => {
        btn.addEventListener("click", () => {
            switchAuthTab(btn.dataset.authTab);
        });
    });

    document.getElementById("login-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const form = e.currentTarget;
        const submitBtn = form.querySelector('button[type="submit"]');
        const identifier = document.getElementById("login-identifier").value.trim();
        const password = document.getElementById("login-password").value;
        if (submitBtn) submitBtn.disabled = true;
        try {
            const res = await fetch("/api/auth/login", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ identifier, password }),
            });
            const data = await parseResponseData(res);
            if (!res.ok) throw new Error(extractErrorMessage(data, "Đăng nhập thất bại"));
            onAuthSuccess(data);
            showToast(`Chào mừng ${data.user.full_name}!`, "success");
        } catch (err) {
            showToast(err.message, "error");
        } finally {
            if (submitBtn) submitBtn.disabled = false;
        }
    });

    document.getElementById("register-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const form = e.currentTarget;
        const submitBtn = form.querySelector('button[type="submit"]');
        const payload = {
            full_name: document.getElementById("reg-fullname").value.trim(),
            username: document.getElementById("reg-username").value.trim(),
            email: document.getElementById("reg-email").value.trim(),
            password: document.getElementById("reg-password").value,
        };
        if (submitBtn) submitBtn.disabled = true;
        try {
            const res = await fetch("/api/auth/register", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            const data = await parseResponseData(res);
            if (!res.ok) throw new Error(extractErrorMessage(data, "Đăng ký thất bại"));
            onAuthSuccess(data);
            showToast("Đăng ký tài khoản thành công!", "success");
        } catch (err) {
            showToast(err.message, "error");
        } finally {
            if (submitBtn) submitBtn.disabled = false;
        }
    });

    document.getElementById("forgot-step1").addEventListener("submit", async (e) => {
        e.preventDefault();
        const email = document.getElementById("forgot-email").value.trim();
        try {
            const res = await fetch("/api/auth/forgot-password", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ email }),
            });
            const data = await parseResponseData(res);
            if (!res.ok) throw new Error(extractErrorMessage(data, "Không thể gửi yêu cầu"));

            const banner = document.getElementById("demo-otp-banner");
            banner.style.display = "block";
            if (data.demo_otp) {
                banner.innerHTML = `<strong>Chế độ Demo (không cần SMTP):</strong> Mã OTP của bạn là <b style="font-size:15px;">${escapeHtml(data.demo_otp)}</b> (hiệu lực ${data.expires_in_minutes} phút).`;
                document.getElementById("reset-otp").value = data.demo_otp;
            } else {
                banner.textContent = data.message;
            }
            document.getElementById("forgot-step2").style.display = "block";
            showToast("Đã tạo mã OTP khôi phục mật khẩu", "success");
        } catch (err) {
            showToast(err.message, "error");
        }
    });

    document.getElementById("forgot-step2").addEventListener("submit", async (e) => {
        e.preventDefault();
        const payload = {
            email: document.getElementById("forgot-email").value.trim(),
            otp: document.getElementById("reset-otp").value.trim(),
            new_password: document.getElementById("reset-new-password").value,
        };
        try {
            const res = await fetch("/api/auth/reset-password", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            const data = await parseResponseData(res);
            if (!res.ok) throw new Error(extractErrorMessage(data, "Đặt lại mật khẩu thất bại"));

            showToast(data.message, "success");
            document.getElementById("forgot-step1").reset();
            document.getElementById("forgot-step2").reset();
            document.getElementById("forgot-step2").style.display = "none";
            document.getElementById("demo-otp-banner").style.display = "none";
            switchAuthTab("login");
            document.getElementById("login-identifier").value = payload.email;
        } catch (err) {
            showToast(err.message, "error");
        }
    });
}

function switchAuthTab(tabName) {
    document.querySelectorAll(".auth-tab").forEach((b) => {
        b.classList.toggle("active", b.dataset.authTab === tabName);
    });
    const loginForm = document.getElementById("login-form");
    const regForm = document.getElementById("register-form");
    const forgotWrap = document.getElementById("forgot-form-wrap");
    loginForm.classList.toggle("active", tabName === "login");
    regForm.classList.toggle("active", tabName === "register");
    forgotWrap.classList.toggle("active", tabName === "forgot");
    const activeEl = tabName === "login" ? loginForm : tabName === "register" ? regForm : forgotWrap;
    animateStagger([activeEl], { y: 10, duration: 240 });
}

function fillDemoLogin(username, password) {
    document.getElementById("login-identifier").value = username;
    document.getElementById("login-password").value = password;
}

async function restoreSession() {
    if (!authToken) {
        showAuthScreen();
        return;
    }
    try {
        const res = await apiFetch("/api/auth/me");
        const user = await res.json();
        enterApp(user);
    } catch {
        showAuthScreen();
    }
}

function onAuthSuccess(data) {
    authToken = data.access_token;
    localStorage.setItem("orderai_token", authToken);
    enterApp(data.user);
}

function handleUnauthorized() {
    authToken = "";
    currentUser = null;
    localStorage.removeItem("orderai_token");
    showAuthScreen();
}

function showAuthScreen() {
    document.getElementById("auth-screen").style.display = "flex";
    document.getElementById("app-shell").style.display = "none";
}

function enterApp(user) {
    currentUser = user;
    document.getElementById("auth-screen").style.display = "none";
    document.getElementById("app-shell").style.display = "flex";

    document.getElementById("user-fullname").textContent = user.full_name || user.username;
    document.getElementById("user-role-badge").textContent = user.role;
    document.getElementById("user-avatar").textContent = (user.full_name || user.username || "U").charAt(0).toUpperCase();

    loadAnalytics();
    loadOrders(1);
    loadModelEvaluation();
}

// ==================== APP EVENTS ====================
function bindAppEvents() {
    document.getElementById("btn-theme-toggle").addEventListener("click", toggleTheme);
    document.getElementById("btn-mobile-menu").addEventListener("click", () => {
        document.getElementById("sidebar").classList.toggle("open");
    });

    document.getElementById("btn-logout").addEventListener("click", async () => {
        try {
            await fetch("/api/auth/logout", { method: "POST" });
        } catch {}
        handleUnauthorized();
        showToast("Đã đăng xuất", "info");
    });

    // Main Tabs
    const tabTitles = {
        dashboard: "Thống kê & Biểu đồ",
        orders: "Quản lý Đơn hàng",
        "ai-lab": "AI Lab: Dự đoán, Đánh giá & Gợi ý",
        logs: "Nhật ký Email AI",
    };

    document.querySelectorAll(".nav-item").forEach((btn) => {
        btn.addEventListener("click", () => {
            const tab = btn.dataset.tab;
            document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b === btn));
            document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
            document.getElementById("page-title").textContent = tabTitles[tab] || "OrderAI";
            document.getElementById("sidebar").classList.remove("open");
            animateStagger([document.getElementById(`tab-${tab}`)], { y: 10, duration: 260 });

            if (tab === "dashboard") loadAnalytics();
            if (tab === "orders") loadOrders(currentPage);
            if (tab === "logs") loadAllLogs();
        });
    });

    // AI Subtabs
    document.querySelectorAll(".subtab").forEach((btn) => {
        btn.addEventListener("click", () => {
            const sub = btn.dataset.aiTab;
            document.querySelectorAll(".subtab").forEach((b) => b.classList.toggle("active", b === btn));
            document.querySelectorAll(".ai-pane").forEach((p) => p.classList.toggle("active", p.id === `ai-pane-${sub}`));
            animateStagger([document.getElementById(`ai-pane-${sub}`)], { y: 10, duration: 240 });
        });
    });

    // Analytics Filters
    document.getElementById("btn-ana-apply").addEventListener("click", loadAnalytics);
    document.getElementById("btn-ana-reset").addEventListener("click", () => {
        document.getElementById("ana-date-from").value = "";
        document.getElementById("ana-date-to").value = "";
        document.getElementById("ana-priority").value = "";
        document.getElementById("ana-group-by").value = "week";
        loadAnalytics();
    });

    // Orders Filters & Pagination
    ["filter-priority", "filter-status", "filter-date-from", "filter-date-to", "filter-sort"].forEach((id) => {
        document.getElementById(id).addEventListener("change", () => loadOrders(1));
    });
    document.getElementById("search-input").addEventListener("input", () => {
        clearTimeout(searchDebounceTimer);
        searchDebounceTimer = setTimeout(() => loadOrders(1), 250);
    });
    document.getElementById("btn-filter-reset").addEventListener("click", () => {
        document.getElementById("search-input").value = "";
        document.getElementById("filter-priority").value = "";
        document.getElementById("filter-status").value = "";
        document.getElementById("filter-date-from").value = "";
        document.getElementById("filter-date-to").value = "";
        document.getElementById("filter-sort").value = "order_id:desc";
        loadOrders(1);
    });
    document.getElementById("page-size-select").addEventListener("change", () => loadOrders(1));
    document.getElementById("btn-prev-page").addEventListener("click", () => {
        if (currentPage > 1) loadOrders(currentPage - 1);
    });
    document.getElementById("btn-next-page").addEventListener("click", () => {
        if (currentPage < totalPages) loadOrders(currentPage + 1);
    });
    document.getElementById("btn-export-csv").addEventListener("click", exportOrdersCsv);

    // Order Modals
    document.getElementById("btn-open-create").addEventListener("click", () => {
        document.getElementById("order-form").reset();
        document.getElementById("predict-result").style.display = "none";
        openModalAnimated("create-modal");
    });
    document.getElementById("btn-predict").addEventListener("click", predictInCreateModal);
    document.getElementById("order-form").addEventListener("submit", createOrder);
    document.getElementById("edit-form").addEventListener("submit", updateOrder);
    document.getElementById("btn-detail-resend").addEventListener("click", resendEmailFromDetail);

    // AI Lab Events
    document.getElementById("btn-ai-single-predict").addEventListener("click", runSinglePrediction);
    document.getElementById("btn-ai-batch-predict").addEventListener("click", runBatchPrediction);
    document.getElementById("btn-run-eval").addEventListener("click", loadModelEvaluation);
    document.getElementById("eval-source-select").addEventListener("change", loadModelEvaluation);
    document.getElementById("btn-retrain-model").addEventListener("click", retrainModel);
    document.getElementById("btn-run-recommend").addEventListener("click", runRecommendationExplorer);

    // Logs
    document.getElementById("btn-refresh-logs").addEventListener("click", loadAllLogs);
}

async function checkHealth() {
    const el = document.getElementById("api-status");
    try {
        const res = await fetch("/api/health");
        const data = await res.json();
        el.textContent = `Online • ML: ${data.ml_model} • LLM: ${data.llm}`;
        el.classList.add("online");
    } catch {
        el.textContent = "Mất kết nối server";
    }
}

// ==================== TAB 1: ANALYTICS & CHARTS ====================
async function loadAnalytics() {
    const params = new URLSearchParams();
    const df = document.getElementById("ana-date-from").value;
    const dt = document.getElementById("ana-date-to").value;
    const prio = document.getElementById("ana-priority").value;
    const groupBy = document.getElementById("ana-group-by").value;
    if (df) params.set("date_from", df);
    if (dt) params.set("date_to", dt);
    if (prio) params.set("priority", prio);
    params.set("group_by", groupBy);

    try {
        const res = await apiFetch(`/api/analytics/summary?${params.toString()}`);
        const data = await res.json();
        renderKpis(data.kpis);
        renderCharts(data);
    } catch (err) {
        showToast(err.message, "error");
    }
}

function renderKpis(kpis) {
    animateCounter(document.getElementById("kpi-total"), kpis.total_orders);
    document.getElementById("kpi-avg-res").textContent = `Thời gian xử lý TB: ${kpis.avg_resolution_hours} giờ`;
    animateCounter(document.getElementById("kpi-high"), kpis.high_count);
    document.getElementById("kpi-high-rate").textContent = `${kpis.high_rate}% tổng đơn`;
    animateCounter(document.getElementById("kpi-completion-rate"), kpis.completion_rate, (v) => `${v.toFixed(1).replace(/\.0$/, "")}%`);
    document.getElementById("kpi-completed").textContent = `${kpis.completed_count.toLocaleString("vi-VN")} đơn đã hoàn thành`;
    animateCounter(document.getElementById("kpi-active"), kpis.active_count);
    document.getElementById("kpi-cancelled").textContent = `${kpis.cancelled_count.toLocaleString("vi-VN")} đơn đã hủy`;
    animateCounter(document.getElementById("kpi-emails"), kpis.total_emails_sent);
    animateStagger("#tab-dashboard .kpi-card", { y: 12, stepDelay: 55, scale: 0.98 });
}

function renderCharts(data) {
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    const textColor = isDark ? "#cbd5e1" : "#475569";
    const gridColor = isDark ? "rgba(148, 163, 184, 0.12)" : "rgba(15, 23, 42, 0.07)";

    Object.keys(charts).forEach((k) => {
        if (charts[k]) {
            charts[k].destroy();
            charts[k] = null;
        }
    });

    // 1. Timeline Line Chart
    const tl = data.timeline || [];
    charts.timeline = new Chart(document.getElementById("chart-timeline"), {
        type: "line",
        data: {
            labels: tl.map((t) => t.period),
            datasets: [
                {
                    label: "High",
                    data: tl.map((t) => t.High),
                    borderColor: "#f97316",
                    backgroundColor: "rgba(249, 115, 22, 0.14)",
                    fill: true,
                    tension: 0.35,
                },
                {
                    label: "Medium",
                    data: tl.map((t) => t.Medium),
                    borderColor: "#0284c7",
                    backgroundColor: "rgba(2, 132, 199, 0.11)",
                    fill: true,
                    tension: 0.35,
                },
                {
                    label: "Low",
                    data: tl.map((t) => t.Low),
                    borderColor: "#16a34a",
                    backgroundColor: "rgba(22, 163, 74, 0.11)",
                    fill: true,
                    tension: 0.35,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { labels: { color: textColor } } },
            scales: {
                x: { ticks: { color: textColor }, grid: { color: gridColor } },
                y: { beginAtZero: true, ticks: { color: textColor }, grid: { color: gridColor } },
            },
        },
    });

    // 2. Priority Doughnut
    const pd = data.priority_distribution;
    charts.priority = new Chart(document.getElementById("chart-priority"), {
        type: "doughnut",
        data: {
            labels: ["High (Cao)", "Medium (Trung bình)", "Low (Thấp)"],
            datasets: [
                {
                    data: [pd.High, pd.Medium, pd.Low],
                    backgroundColor: ["#f97316", "#0284c7", "#16a34a"],
                    borderWidth: 0,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: "62%",
            plugins: { legend: { position: "bottom", labels: { color: textColor } } },
        },
    });

    // 3. Status Stacked Bar
    const sbp = data.status_by_priority;
    const statuses = ["Completed", "Processing", "Pending", "Cancelled"];
    charts.status = new Chart(document.getElementById("chart-status"), {
        type: "bar",
        data: {
            labels: statuses,
            datasets: [
                { label: "High", data: statuses.map((s) => sbp[s]?.High || 0), backgroundColor: "#f97316" },
                { label: "Medium", data: statuses.map((s) => sbp[s]?.Medium || 0), backgroundColor: "#0284c7" },
                { label: "Low", data: statuses.map((s) => sbp[s]?.Low || 0), backgroundColor: "#16a34a" },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { position: "bottom", labels: { color: textColor } } },
            scales: {
                x: { stacked: true, ticks: { color: textColor }, grid: { color: gridColor } },
                y: { stacked: true, beginAtZero: true, ticks: { color: textColor }, grid: { color: gridColor } },
            },
        },
    });

    // 4. Top Categories Horizontal Bar
    const cats = data.top_categories || [];
    charts.categories = new Chart(document.getElementById("chart-categories"), {
        type: "bar",
        data: {
            labels: cats.map((c) => c.label),
            datasets: [
                {
                    label: "Số lượng đơn",
                    data: cats.map((c) => c.count),
                    backgroundColor: "#f97316",
                    borderRadius: 6,
                },
            ],
        },
        options: {
            indexAxis: "y",
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: {
                x: { beginAtZero: true, ticks: { color: textColor }, grid: { color: gridColor } },
                y: { ticks: { color: textColor }, grid: { display: false } },
            },
        },
    });
    animateStagger("#tab-dashboard .chart-card", { y: 14, stepDelay: 70 });
}

// ==================== TAB 2: ORDERS MANAGEMENT ====================
function getOrderFilterParams() {
    const params = new URLSearchParams();
    const search = document.getElementById("search-input").value.trim();
    const prio = document.getElementById("filter-priority").value;
    const status = document.getElementById("filter-status").value;
    const df = document.getElementById("filter-date-from").value;
    const dt = document.getElementById("filter-date-to").value;
    const sortRaw = document.getElementById("filter-sort").value.split(":");

    if (search) params.set("search", search);
    if (prio) params.set("priority", prio);
    if (status) params.set("status", status);
    if (df) params.set("date_from", df);
    if (dt) params.set("date_to", dt);
    params.set("sort_by", sortRaw[0] || "order_id");
    params.set("sort_dir", sortRaw[1] || "desc");
    return params;
}

async function loadOrders(page = 1) {
    currentPage = page;
    const params = getOrderFilterParams();
    const pageSize = document.getElementById("page-size-select").value || "15";
    params.set("page", String(page));
    params.set("page_size", pageSize);

    try {
        const res = await apiFetch(`/api/orders/paginated?${params.toString()}`);
        const data = await res.json();
        totalPages = data.total_pages;
        currentPage = data.page;

        document.getElementById("order-count").textContent = data.total.toLocaleString("vi-VN");
        document.getElementById("page-indicator").textContent = `Trang ${data.page} / ${data.total_pages}`;
        document.getElementById("btn-prev-page").disabled = data.page <= 1;
        document.getElementById("btn-next-page").disabled = data.page >= data.total_pages;

        const startIdx = data.total === 0 ? 0 : (data.page - 1) * data.page_size + 1;
        const endIdx = Math.min(data.page * data.page_size, data.total);
        document.getElementById("pagination-info").textContent = `Hiển thị ${startIdx}–${endIdx} / ${data.total} đơn hàng`;

        const tbody = document.getElementById("orders-tbody");
        if (!data.items.length) {
            tbody.innerHTML = '<tr><td colspan="7" class="text-center">Không tìm thấy đơn hàng nào phù hợp điều kiện lọc.</td></tr>';
            return;
        }

        tbody.innerHTML = data.items
            .map(
                (o) => `
            <tr class="clickable-row" onclick="openOrderDetail(${o.order_id})">
                <td><b>#${o.order_id}</b></td>
                <td><b>${escapeHtml(o.customer_name)}</b></td>
                <td>${escapeHtml(o.product_description)}</td>
                <td><span class="badge badge-${o.priority.toLowerCase()}">${o.priority}</span></td>
                <td><span class="badge badge-${o.status.toLowerCase()}">${o.status}</span></td>
                <td>${new Date(o.created_at).toLocaleString("vi-VN")}</td>
                <td class="actions" onclick="event.stopPropagation()">
                    <button class="btn btn-outline btn-sm" onclick="openOrderDetail(${o.order_id})">Chi tiết & AI</button>
                    <button class="btn btn-secondary btn-sm" onclick="openEdit(${o.order_id})">Sửa</button>
                    <button class="btn btn-danger btn-sm" onclick="deleteOrder(${o.order_id})">Xóa</button>
                </td>
            </tr>
        `
            )
            .join("");
        animateStagger("#orders-tbody tr", { y: 8, duration: 220, stepDelay: 22 });
    } catch (err) {
        showToast(err.message, "error");
    }
}

async function exportOrdersCsv() {
    const params = getOrderFilterParams();
    try {
        const res = await apiFetch(`/api/orders/export?${params.toString()}`);
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "orders_export.csv";
        a.click();
        URL.revokeObjectURL(url);
        showToast("Đã xuất file CSV thành công!", "success");
    } catch (err) {
        showToast(err.message, "error");
    }
}

async function predictInCreateModal() {
    const desc = document.getElementById("product_description").value.trim();
    if (!desc) {
        showToast("Vui lòng nhập mô tả sản phẩm trước!", "warning");
        return;
    }
    try {
        const res = await apiFetch("/api/orders/predict", {
            method: "POST",
            body: JSON.stringify({ product_description: desc }),
        });
        const data = await res.json();
        const box = document.getElementById("predict-result");
        box.style.display = "block";
        const kws = (data.top_keywords || []).map((k) => k.term).join(", ");
        box.textContent = `AI dự đoán: ${data.priority} (độ tin cậy ${Math.round(data.confidence * 100)}%)${kws ? " • Từ khóa: " + kws : ""}`;
        document.getElementById("priority").value = data.priority;
    } catch (err) {
        showToast(err.message, "error");
    }
}

async function createOrder(e) {
    e.preventDefault();
    const payload = {
        customer_name: document.getElementById("customer_name").value.trim(),
        product_description: document.getElementById("product_description").value.trim(),
        priority: document.getElementById("priority").value || null,
        status: document.getElementById("status").value,
    };
    try {
        const res = await apiFetch("/api/orders", {
            method: "POST",
            body: JSON.stringify(payload),
        });
        const created = await res.json();
        closeModal("create-modal");
        await loadOrders(1);
        loadAnalytics();
        showToast(
            created.priority === "High"
                ? `Đã tạo đơn High #${created.order_id} và kích hoạt email AI!`
                : `Đã tạo đơn hàng #${created.order_id}`,
            "success"
        );
    } catch (err) {
        showToast(err.message, "error");
    }
}

async function openEdit(orderId) {
    try {
        const res = await apiFetch(`/api/orders/${orderId}`);
        const o = await res.json();
        document.getElementById("edit-id").value = o.order_id;
        document.getElementById("edit-id-label").textContent = o.order_id;
        document.getElementById("edit-name").value = o.customer_name;
        document.getElementById("edit-desc").value = o.product_description;
        document.getElementById("edit-priority").value = o.priority;
        document.getElementById("edit-status").value = o.status;
        openModalAnimated("edit-modal");
    } catch (err) {
        showToast(err.message, "error");
    }
}

async function updateOrder(e) {
    e.preventDefault();
    const orderId = document.getElementById("edit-id").value;
    const payload = {
        customer_name: document.getElementById("edit-name").value.trim(),
        product_description: document.getElementById("edit-desc").value.trim(),
        priority: document.getElementById("edit-priority").value,
        status: document.getElementById("edit-status").value,
    };
    try {
        await apiFetch(`/api/orders/${orderId}`, {
            method: "PUT",
            body: JSON.stringify(payload),
        });
        closeModal("edit-modal");
        await loadOrders(currentPage);
        loadAnalytics();
        showToast(`Đã cập nhật đơn #${orderId}`, "success");
    } catch (err) {
        showToast(err.message, "error");
    }
}

async function deleteOrder(orderId) {
    if (!confirm(`Bạn chắc chắn muốn xóa đơn hàng #${orderId}?`)) return;
    try {
        await apiFetch(`/api/orders/${orderId}`, { method: "DELETE" });
        await loadOrders(currentPage);
        loadAnalytics();
        showToast(`Đã xóa đơn #${orderId}`, "info");
    } catch (err) {
        showToast(err.message, "error");
    }
}

async function openOrderDetail(orderId) {
    currentDetailOrderId = orderId;
    document.getElementById("detail-modal-title").textContent = `Chi tiết đơn hàng #${orderId} & Phân tích AI`;
    const body = document.getElementById("detail-modal-body");
    body.innerHTML = "<p class='muted'>Đang phân tích dữ liệu đơn hàng...</p>";
    openModalAnimated("detail-modal");

    try {
        const [orderRes, recRes, logsRes] = await Promise.all([
            apiFetch(`/api/orders/${orderId}`),
            apiFetch(`/api/orders/${orderId}/recommend?top_k=3`),
            apiFetch(`/api/orders/${orderId}/logs`),
        ]);
        const order = await orderRes.json();
        const rec = await recRes.json();
        const logs = await logsRes.json();

        body.innerHTML = `
            <div class="ai-result-box" style="margin-top:0; margin-bottom:14px;">
                <div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px; margin-bottom:8px;">
                    <div><strong>Khách hàng:</strong> ${escapeHtml(order.customer_name)}</div>
                    <div>
                        <span class="badge badge-${order.priority.toLowerCase()}">${order.priority}</span>
                        <span class="badge badge-${order.status.toLowerCase()}">${order.status}</span>
                    </div>
                </div>
                <p style="margin-bottom:8px;"><strong>Mô tả:</strong> ${escapeHtml(order.product_description)}</p>
                <div class="muted" style="margin-bottom:0;">Tạo lúc: ${new Date(order.created_at).toLocaleString("vi-VN")}</div>
            </div>

            <div class="grid-2" style="margin-bottom:14px;">
                <div>
                    <h4 style="margin-bottom:8px;">Dự đoán AI & Xác suất</h4>
                    ${renderProbabilityBars(rec.prediction)}
                </div>
                <div>
                    <h4 style="margin-bottom:8px;">Gợi ý xử lý (${escapeHtml(rec.recommended_sla)})</h4>
                    ${rec.actions.map((a) => `<div class="rec-action-item"><strong>${escapeHtml(a.title)}</strong><span>${escapeHtml(a.detail)}</span></div>`).join("")}
                </div>
            </div>

            <h4 style="margin-bottom:8px;">Đơn hàng tương tự trong lịch sử</h4>
            ${
                rec.similar_orders.length
                    ? rec.similar_orders
                          .map(
                              (s) => `
                    <div class="rec-action-item">
                        <strong>#${s.order_id} • ${escapeHtml(s.customer_name)} (Tương đồng ${Math.round(s.similarity * 100)}%) — <span class="badge badge-${s.priority.toLowerCase()}">${s.priority}</span></strong>
                        <span>${escapeHtml(s.product_description)}</span>
                    </div>`
                          )
                          .join("")
                    : "<p class='muted'>Chưa tìm thấy đơn tương tự.</p>"
            }

            <h4 style="margin:14px 0 8px;">Nhật ký Email AI (${logs.length})</h4>
            ${
                logs.length
                    ? logs
                          .map(
                              (l) => `
                    <div class="log-card" style="margin-bottom:8px;">
                        <div><b>${escapeHtml(l.email_subject || "Email tự động")}</b> • <span class="muted">${new Date(l.created_at).toLocaleString("vi-VN")}</span></div>
                        <div class="log-content">${escapeHtml(l.email_content)}</div>
                    </div>`
                          )
                          .join("")
                    : "<p class='muted'>Chưa có email nào được tạo cho đơn này.</p>"
            }
        `;
    } catch (err) {
        body.innerHTML = `<p class="muted">Lỗi: ${escapeHtml(err.message)}</p>`;
    }
}

async function resendEmailFromDetail() {
    if (!currentDetailOrderId) return;
    try {
        await apiFetch(`/api/orders/${currentDetailOrderId}/trigger-email`, { method: "POST" });
        showToast("Đã gửi yêu cầu soạn lại email AI!", "success");
        setTimeout(() => openOrderDetail(currentDetailOrderId), 1000);
    } catch (err) {
        showToast(err.message, "error");
    }
}

// ==================== TAB 3: AI LAB ====================
function renderProbabilityBars(pred) {
    const probs = pred.probabilities || {};
    const kws = pred.top_keywords || [];
    return `
        <div style="margin-bottom:8px;">
            Kết luận: <span class="badge badge-${pred.priority.toLowerCase()}">${pred.priority}</span>
            <strong style="margin-left:6px;">${Math.round(pred.confidence * 100)}% độ tin cậy</strong>
        </div>
        ${["High", "Medium", "Low"]
            .map((lbl) => {
                const pct = Math.round((probs[lbl] || 0) * 100);
                return `
                <div class="prob-row">
                    <div class="prob-label"><span>${lbl}</span><span>${pct}%</span></div>
                    <div class="prob-track"><div class="prob-fill ${lbl.toLowerCase()}" style="width:${pct}%"></div></div>
                </div>`;
            })
            .join("")}
        ${
            kws.length
                ? `<div style="margin-top:10px; font-size:12px; font-weight:600;">Từ khóa ảnh hưởng mạnh:</div>
                   <div class="kw-chips">${kws.map((k) => `<span class="kw-chip">${escapeHtml(k.term)} (+${k.weight})</span>`).join("")}</div>`
                : ""
        }
    `;
}

async function runSinglePrediction() {
    const desc = document.getElementById("ai-single-desc").value.trim();
    if (!desc) return showToast("Vui lòng nhập mô tả đơn hàng!", "warning");
    try {
        const res = await apiFetch("/api/orders/predict", {
            method: "POST",
            body: JSON.stringify({ product_description: desc }),
        });
        const data = await res.json();
        const box = document.getElementById("ai-single-result");
        box.style.display = "block";
        box.innerHTML = renderProbabilityBars(data);
    } catch (err) {
        showToast(err.message, "error");
    }
}

async function runBatchPrediction() {
    const raw = document.getElementById("ai-batch-input").value;
    const lines = raw
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean);
    if (!lines.length) return showToast("Vui lòng nhập ít nhất 1 dòng mô tả!", "warning");

    try {
        const res = await apiFetch("/api/orders/predict-batch", {
            method: "POST",
            body: JSON.stringify({ descriptions: lines }),
        });
        const data = await res.json();
        const box = document.getElementById("ai-batch-result");
        box.style.display = "block";
        box.innerHTML = `
            <div style="margin-bottom:10px; display:flex; gap:10px; flex-wrap:wrap;">
                <span>Tổng: <b>${data.total}</b></span>
                <span class="badge badge-high">High: ${data.summary.High}</span>
                <span class="badge badge-medium">Medium: ${data.summary.Medium}</span>
                <span class="badge badge-low">Low: ${data.summary.Low}</span>
            </div>
            <div class="table-responsive">
                <table>
                    <thead><tr><th>#</th><th>Mô tả</th><th>Dự đoán</th><th>Độ tin cậy</th></tr></thead>
                    <tbody>
                        ${data.items
                            .map(
                                (it) => `
                            <tr>
                                <td>${it.index}</td>
                                <td>${escapeHtml(it.product_description)}</td>
                                <td><span class="badge badge-${it.priority.toLowerCase()}">${it.priority}</span></td>
                                <td>${Math.round(it.confidence * 100)}%</td>
                            </tr>`
                            )
                            .join("")}
                    </tbody>
                </table>
            </div>
        `;
    } catch (err) {
        showToast(err.message, "error");
    }
}

async function loadModelEvaluation() {
    const source = document.getElementById("eval-source-select").value;
    try {
        const res = await apiFetch(`/api/ml/evaluate?source=${encodeURIComponent(source)}`);
        const data = await res.json();
        if (data.error) throw new Error(data.error);

        document.getElementById("eval-meta-info").textContent =
            `${data.source_label} • Model: ${data.model_type} • Từ vựng TF-IDF: ${data.vocab_size.toLocaleString("vi-VN")} n-grams`;

        const m = data.metrics;
        document.getElementById("eval-kpi-grid").innerHTML = `
            <div class="kpi-card accent-green"><div class="kpi-label">Accuracy</div><div class="kpi-value">${(m.accuracy * 100).toFixed(1)}%</div></div>
            <div class="kpi-card"><div class="kpi-label">Macro F1-Score</div><div class="kpi-value">${(m.macro_f1 * 100).toFixed(1)}%</div></div>
            <div class="kpi-card accent-blue"><div class="kpi-label">Weighted F1</div><div class="kpi-value">${(m.weighted_f1 * 100).toFixed(1)}%</div></div>
            <div class="kpi-card accent-amber"><div class="kpi-label">Macro Precision</div><div class="kpi-value">${(m.macro_precision * 100).toFixed(1)}%</div></div>
            <div class="kpi-card"><div class="kpi-label">Macro Recall</div><div class="kpi-value">${(m.macro_recall * 100).toFixed(1)}%</div></div>
        `;

        // Confusion Matrix
        const labels = data.labels;
        const cm = data.confusion_matrix;
        document.getElementById("confusion-matrix-box").innerHTML = `
            <table class="cm-table">
                <thead>
                    <tr><th>Thực tế \\ Dự đoán</th>${labels.map((l) => `<th>${l}</th>`).join("")}</tr>
                </thead>
                <tbody>
                    ${cm
                        .map(
                            (row, i) => `
                        <tr>
                            <th>${labels[i]}</th>
                            ${row.map((val, j) => `<td class="${i === j ? "cm-cell-diag" : val > 0 ? "cm-cell-err" : ""}">${val}</td>`).join("")}
                        </tr>`
                        )
                        .join("")}
                </tbody>
            </table>
        `;

        // Per-class report
        document.getElementById("per-class-table-box").innerHTML = `
            <table style="margin-top:10px;">
                <thead><tr><th>Lớp</th><th>Precision</th><th>Recall</th><th>F1-Score</th><th>Support</th></tr></thead>
                <tbody>
                    ${labels
                        .map((lbl) => {
                            const r = data.per_class[lbl];
                            return `<tr>
                                <td><span class="badge badge-${lbl.toLowerCase()}">${lbl}</span></td>
                                <td>${(r.precision * 100).toFixed(1)}%</td>
                                <td>${(r.recall * 100).toFixed(1)}%</td>
                                <td><b>${(r.f1_score * 100).toFixed(1)}%</b></td>
                                <td>${r.support}</td>
                            </tr>`;
                        })
                        .join("")}
                </tbody>
            </table>
        `;

        // Top features
        const tf = data.top_features || {};
        document.getElementById("top-features-box").innerHTML = labels
            .map(
                (lbl) => `
            <div class="feature-col">
                <div style="margin-bottom:8px;"><span class="badge badge-${lbl.toLowerCase()}">${lbl}</span></div>
                <div class="kw-chips">
                    ${(tf[lbl] || []).map((f) => `<span class="kw-chip">${escapeHtml(f.term)} (${f.weight})</span>`).join("")}
                </div>
            </div>`
            )
            .join("");
    } catch (err) {
        showToast(err.message, "error");
    }
}

async function retrainModel() {
    const btn = document.getElementById("btn-retrain-model");
    btn.disabled = true;
    btn.innerHTML = '<i class="fa-solid fa-arrows-rotate fa-spin"></i> Đang huấn luyện...';
    try {
        const res = await apiFetch("/api/ml/retrain", { method: "POST" });
        const data = await res.json();
        showToast(`Huấn luyện lại thành công! Accuracy: ${(data.metrics.accuracy * 100).toFixed(1)}%`, "success");
        await loadModelEvaluation();
    } catch (err) {
        showToast(err.message, "error");
    } finally {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-arrows-rotate"></i> Huấn luyện lại Model';
    }
}

async function runRecommendationExplorer() {
    const desc = document.getElementById("rec-desc").value.trim();
    const customer = document.getElementById("rec-customer").value.trim();
    if (!desc) return showToast("Vui lòng nhập mô tả sản phẩm!", "warning");

    try {
        const res = await apiFetch("/api/orders/recommend", {
            method: "POST",
            body: JSON.stringify({ product_description: desc, customer_name: customer, top_k: 5 }),
        });
        const data = await res.json();
        const box = document.getElementById("recommend-result-box");
        box.style.display = "block";

        const ins = data.historical_insights || {};
        box.innerHTML = `
            <div class="grid-2">
                <div class="ai-result-box" style="margin-top:0;">
                    <h4 style="margin-bottom:8px;">Phân tích & SLA Đề xuất</h4>
                    ${renderProbabilityBars(data.prediction)}
                    <div style="margin-top:12px;"><strong>SLA Khuyến nghị:</strong> ${escapeHtml(data.recommended_sla)}</div>
                    <div class="muted" style="margin-top:4px; margin-bottom:0;">
                        Dựa trên ${ins.similar_count || 0} đơn tương tự:
                        Tỷ lệ hoàn thành ${ins.similar_completion_rate != null ? Math.round(ins.similar_completion_rate * 100) + "%" : "N/A"} •
                        Thời gian xử lý TB: ${ins.avg_resolution_hours != null ? ins.avg_resolution_hours + "h" : "N/A"}
                    </div>
                </div>
                <div>
                    <h4 style="margin-bottom:8px;">Hành động Vận hành Đề xuất</h4>
                    ${data.actions.map((a) => `<div class="rec-action-item"><strong>${escapeHtml(a.title)}</strong><span>${escapeHtml(a.detail)}</span></div>`).join("")}
                </div>
            </div>

            <div class="grid-2" style="margin-top:16px;">
                <div>
                    <h4 style="margin-bottom:8px;">Top ${data.similar_orders.length} đơn hàng tương tự trong lịch sử</h4>
                    ${data.similar_orders
                        .map(
                            (s) => `
                        <div class="rec-action-item">
                            <strong>#${s.order_id} • ${escapeHtml(s.customer_name)} (Tương đồng ${Math.round(s.similarity * 100)}%) — <span class="badge badge-${s.priority.toLowerCase()}">${s.priority}</span> <span class="badge badge-${s.status.toLowerCase()}">${s.status}</span></strong>
                            <span>${escapeHtml(s.product_description)}</span>
                        </div>`
                        )
                        .join("")}
                </div>
                <div>
                    <h4 style="margin-bottom:8px;">Gợi ý Email phản hồi khách hàng</h4>
                    <div class="log-content" style="margin-top:0;">${escapeHtml(data.suggested_email)}</div>
                </div>
            </div>
        `;
    } catch (err) {
        showToast(err.message, "error");
    }
}

// ==================== TAB 4: EMAIL LOGS ====================
async function loadAllLogs() {
    try {
        const res = await apiFetch("/api/logs?limit=100");
        const logs = await res.json();
        document.getElementById("logs-count").textContent = logs.length;
        const container = document.getElementById("all-logs-list");
        if (!logs.length) {
            container.innerHTML = "<div class='card'><p class='muted'>Chưa có nhật ký email AI nào.</p></div>";
            return;
        }
        container.innerHTML = logs
            .map(
                (l) => `
            <div class="log-card">
                <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
                    <strong>Đơn #${l.order_id} • ${escapeHtml(l.recipient || "")}</strong>
                    <span class="badge badge-completed">${escapeHtml(l.status)}</span>
                </div>
                <div style="font-size:13px; font-weight:600; margin-top:4px;">${escapeHtml(l.email_subject || "")}</div>
                <div class="muted" style="font-size:11.5px; margin-bottom:0;">${new Date(l.created_at).toLocaleString("vi-VN")}</div>
                <div class="log-content">${escapeHtml(l.email_content)}</div>
            </div>`
            )
            .join("");
        animateStagger("#all-logs-list .log-card", { y: 12, duration: 280, stepDelay: 35 });
    } catch (err) {
        showToast(err.message, "error");
    }
}

function closeModal(id) {
    document.getElementById(id).classList.remove("active");
}

function escapeHtml(text) {
    if (!text) return "";
    return String(text)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
}
