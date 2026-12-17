// ZestBasket Shared Frontend Utilities

window.ZB = {
  formatINR(amount) {
    const num = Number(amount || 0);
    return "₹" + num.toLocaleString("en-IN", { minimumFractionDigits: num % 1 === 0 ? 0 : 2, maximumFractionDigits: 2 });
  },

  formatDate(iso) {
    if (!iso) return "";
    return new Date(iso).toLocaleString("en-IN", {
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  },

  async api(path, options = {}, tokenKey = null) {
    const headers = { ...(options.headers || {}) };
    if (!(options.body instanceof FormData) && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    if (tokenKey) {
      const token = localStorage.getItem(tokenKey);
      if (token) headers["Authorization"] = `Bearer ${token}`;
    }
    const res = await fetch(path, { ...options, headers });
    let data = {};
    try {
      data = await res.json();
    } catch (_) {}
    if (!res.ok) {
      const msg = data.detail || data.message || `Request failed (${res.status})`;
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return data;
  },

  subscribeEvents(onEvent) {
    const es = new EventSource("/api/events/stream");
    es.onmessage = (e) => {
      try {
        const parsed = JSON.parse(e.data);
        if (parsed && parsed.type && parsed.type !== "connected") {
          onEvent(parsed);
        }
      } catch (_) {}
    };
    return () => es.close();
  },
};
