const { useState, useEffect, useCallback } = React;
const { formatINR, formatDate, api, subscribeEvents } = window.ZB;

const TOKEN_KEY = "zb_admin_token";

function AdminApp() {
  const [admin, setAdmin] = useState(null);
  const [dash, setDash] = useState(null);
  const [sellers, setSellers] = useState([]);
  const [customers, setCustomers] = useState([]);
  const [categories, setCategories] = useState([]);
  const [products, setProducts] = useState([]);
  const [orders, setOrders] = useState([]);
  const [banners, setBanners] = useState([]);
  const [coupons, setCoupons] = useState([]);
  const [settingsMap, setSettingsMap] = useState({});
  const [tab, setTab] = useState("overview");
  const [toast, setToast] = useState(null);

  const showToast = useCallback((message, type = "success") => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 3500);
  }, []);

  const loadAll = useCallback(async () => {
    if (!localStorage.getItem(TOKEN_KEY)) return;
    try {
      const [d, s, c, cat, p, o, b, cp, st] = await Promise.all([
        api("/api/admin/dashboard", {}, TOKEN_KEY),
        api("/api/admin/sellers", {}, TOKEN_KEY),
        api("/api/admin/customers", {}, TOKEN_KEY),
        api("/api/admin/categories", {}, TOKEN_KEY),
        api("/api/admin/products", {}, TOKEN_KEY),
        api("/api/admin/orders", {}, TOKEN_KEY),
        api("/api/admin/banners", {}, TOKEN_KEY),
        api("/api/admin/coupons", {}, TOKEN_KEY),
        api("/api/admin/settings", {}, TOKEN_KEY),
      ]);
      setAdmin(d.admin);
      setDash(d);
      setSellers(s.sellers || []);
      setCustomers(c.customers || []);
      setCategories(cat.categories || []);
      setProducts(p.products || []);
      setOrders(o.orders || []);
      setBanners(b.banners || []);
      setCoupons(cp.coupons || []);
      setSettingsMap(st.settings || {});
    } catch (e) {
      if (e.status === 401 || e.status === 403) {
        localStorage.removeItem(TOKEN_KEY);
        setAdmin(null);
      }
    }
  }, []);

  useEffect(() => {
    loadAll();
    return subscribeEvents(() => loadAll());
  }, [loadAll]);

  if (!admin) {
    return <AdminLogin onSuccess={loadAll} />;
  }

  return (
    <div className="min-h-screen flex flex-col">
      {toast && (
        <div className={`fixed top-5 right-5 z-50 px-4 py-3 rounded-xl shadow-lg text-xs font-bold text-white ${
          toast.type === "error" ? "bg-rose-600" : "bg-emerald-600"
        }`}>
          {toast.message}
        </div>
      )}

      <header className="bg-slate-950 text-white px-6 py-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-amber-500 text-slate-950 flex items-center justify-center font-extrabold text-lg">A</div>
          <div>
            <div className="font-extrabold text-base leading-none">ZestBasket Super Admin</div>
            <div className="text-[11px] text-slate-400 mt-0.5">{admin.email}</div>
          </div>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <a href="/" className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700">Customer Site ↗</a>
          <a href="/seller" className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700">Seller Portal ↗</a>
          <button onClick={() => { localStorage.removeItem(TOKEN_KEY); setAdmin(null); }} className="px-3 py-1.5 rounded-lg bg-rose-600 font-bold">Logout</button>
        </div>
      </header>

      <div className="max-w-7xl w-full mx-auto px-4 py-6 space-y-6 flex-1">
        <div className="flex flex-wrap gap-2">
          {[
            ["overview", "📊 Analytics"],
            ["sellers", `🏪 Sellers (${sellers.length})`],
            ["products", `📦 Products (${products.length})`],
            ["orders", `🧾 Orders (${orders.length})`],
            ["customers", `👥 Customers (${customers.length})`],
            ["categories", `🗂️ Categories (${categories.length})`],
            ["promos", "🎟️ Banners & Coupons"],
            ["settings", "⚙️ Settings"],
          ].map(([k, l]) => (
            <button
              key={k}
              onClick={() => setTab(k)}
              className={`px-3.5 py-2 rounded-xl text-xs font-extrabold transition ${
                tab === k ? "bg-slate-900 text-white" : "bg-white border border-slate-200 text-slate-700 hover:border-slate-400"
              }`}
            >
              {l}
            </button>
          ))}
        </div>

        {tab === "overview" && dash && (
          <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              {[
                ["Gross Merchandise Value", formatINR(dash.stats.gross_merchandise_value)],
                ["Delivered Revenue", formatINR(dash.stats.delivered_revenue)],
                ["Total Orders", dash.stats.total_orders],
                ["Pending Seller Approvals", dash.stats.pending_sellers],
                ["Approved Sellers", dash.stats.approved_sellers],
                ["Total Customers", dash.stats.total_customers],
                ["Total Products", dash.stats.total_products],
              ].map(([label, val]) => (
                <div key={label} className="bg-white rounded-2xl border border-slate-200 p-4">
                  <div className="text-[11px] font-bold text-slate-500 uppercase">{label}</div>
                  <div className="text-2xl font-extrabold mt-1">{val}</div>
                </div>
              ))}
            </div>
            <div className="bg-white rounded-2xl border border-slate-200 p-5">
              <h2 className="font-extrabold text-sm mb-3">Order Status Breakdown</h2>
              <div className="flex flex-wrap gap-3 text-xs">
                {Object.entries(dash.order_status_breakdown || {}).map(([st, cnt]) => (
                  <div key={st} className="px-4 py-2 rounded-xl bg-slate-100 font-bold">{st}: {cnt}</div>
                ))}
              </div>
            </div>
          </div>
        )}

        {tab === "sellers" && (
          <div className="space-y-3">
            {sellers.map((s) => (
              <div key={s.id} className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-4">
                <div className="text-xs space-y-1">
                  <div className="font-extrabold text-sm">{s.business_name} <span className={`ml-2 px-2 py-0.5 rounded-full text-[10px] uppercase ${s.approval_status === "approved" ? "bg-emerald-100 text-emerald-700" : "bg-amber-100 text-amber-800"}`}>{s.approval_status}</span></div>
                  <div className="text-slate-600">{s.owner_name} • {s.email} • {s.phone}</div>
                  <div className="text-slate-500">{s.city}, {s.state} ({s.pincode}) • {s.product_count} products • Service PINs: {s.service_pincodes.join(", ")}</div>
                </div>
                <div className="flex gap-2 text-xs">
                  {["approved", "rejected", "suspended"].map((st) => (
                    <button
                      key={st}
                      onClick={async () => {
                        await api(`/api/admin/sellers/${s.id}/approval`, { method: "PATCH", body: JSON.stringify({ approval_status: st }) }, TOKEN_KEY);
                        showToast(`Seller ${st}!`);
                        loadAll();
                      }}
                      className={`px-3 py-1.5 rounded-lg font-bold capitalize ${
                        st === "approved" ? "bg-emerald-600 text-white" : st === "rejected" ? "bg-rose-50 text-rose-700" : "bg-amber-50 text-amber-800"
                      }`}
                    >
                      {st === "approved" ? "Approve" : st === "rejected" ? "Reject" : "Suspend"}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}

        {tab === "products" && (
          <div className="space-y-2.5">
            {products.map((p) => (
              <div key={p.id} className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
                <div className="flex items-center gap-3">
                  <img src={p.primary_image || ""} className="w-12 h-12 rounded-xl object-cover bg-slate-100" />
                  <div>
                    <div className="font-extrabold text-sm">{p.name} ({p.unit_label})</div>
                    <div className="text-slate-500">{p.seller_name} • {p.category_name} • {formatINR(p.selling_price)} • Stock: {p.stock_quantity}</div>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={async () => {
                      await api(`/api/admin/products/${p.id}/status`, { method: "PATCH", body: JSON.stringify({ is_active: !p.is_active }) }, TOKEN_KEY);
                      showToast("Product visibility updated!");
                      loadAll();
                    }}
                    className={`px-3 py-1.5 rounded-lg font-bold ${p.is_active ? "bg-rose-50 text-rose-700" : "bg-emerald-600 text-white"}`}
                  >
                    {p.is_active ? "Disable Product" : "Enable Product"}
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {tab === "orders" && (
          <div className="bg-white rounded-2xl border border-slate-200 overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-500 uppercase">
                <tr>
                  <th className="p-3">Order #</th><th className="p-3">Customer</th><th className="p-3">PIN / City</th><th className="p-3">Payment</th><th className="p-3">Total</th><th className="p-3">Status</th><th className="p-3">Date</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {orders.map((o) => (
                  <tr key={o.id}>
                    <td className="p-3 font-bold">{o.order_number}</td>
                    <td className="p-3">{o.customer_name} ({o.customer_phone})</td>
                    <td className="p-3">{o.pincode} • {o.city}</td>
                    <td className="p-3">{o.payment_method} ({o.payment_status})</td>
                    <td className="p-3 font-extrabold">{formatINR(o.total_amount)}</td>
                    <td className="p-3 font-bold">{o.status}</td>
                    <td className="p-3 text-slate-500">{formatDate(o.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === "customers" && (
          <div className="bg-white rounded-2xl border border-slate-200 overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-500 uppercase">
                <tr><th className="p-3">Name</th><th className="p-3">Mobile</th><th className="p-3">Orders</th><th className="p-3">Status</th><th className="p-3">Action</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {customers.map((c) => (
                  <tr key={c.id}>
                    <td className="p-3 font-bold">{c.name || "Customer"}</td>
                    <td className="p-3">{c.phone}</td>
                    <td className="p-3">{c.order_count}</td>
                    <td className="p-3">{c.is_active ? "Active" : "Suspended"}</td>
                    <td className="p-3">
                      <button onClick={async () => { await api(`/api/admin/customers/${c.id}/toggle-active`, { method: "PATCH" }, TOKEN_KEY); loadAll(); }} className="text-emerald-700 font-bold">
                        {c.is_active ? "Suspend" : "Activate"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === "categories" && <AdminCategoriesTab categories={categories} onRefresh={loadAll} showToast={showToast} />}
        {tab === "promos" && <AdminPromosTab banners={banners} coupons={coupons} onRefresh={loadAll} showToast={showToast} />}
        {tab === "settings" && <AdminSettingsTab settingsMap={settingsMap} onRefresh={loadAll} showToast={showToast} />}
      </div>
    </div>
  );
}

function AdminLogin({ onSuccess }) {
  const [email, setEmail] = useState("admin@zestbasket.in");
  const [password, setPassword] = useState("Admin@ZestBasket2026");
  const [err, setErr] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    setErr("");
    try {
      const res = await api("/api/auth/admin/login", { method: "POST", body: JSON.stringify({ email, password }) });
      localStorage.setItem(TOKEN_KEY, res.access_token);
      onSuccess();
    } catch (e) {
      setErr(e.message);
    }
  };
  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-950 p-4">
      <form onSubmit={submit} className="bg-white rounded-3xl max-w-md w-full p-8 space-y-4 shadow-2xl">
        <h1 className="text-2xl font-extrabold">Super Admin Login</h1>
        <div className="p-3 rounded-xl bg-amber-50 text-amber-900 text-xs">
          <b>Default Dev Admin:</b> admin@zestbasket.in / Admin@ZestBasket2026
        </div>
        {err && <div className="p-3 rounded-xl bg-rose-50 text-rose-700 text-xs font-bold">{err}</div>}
        <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} className="w-full p-3 rounded-xl border border-slate-300 text-sm" />
        <input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} className="w-full p-3 rounded-xl border border-slate-300 text-sm" />
        <button type="submit" className="w-full py-3 rounded-xl bg-slate-900 text-white font-extrabold text-sm">Sign In</button>
      </form>
    </div>
  );
}

function AdminCategoriesTab({ categories, onRefresh, showToast }) {
  const [form, setForm] = useState({ name: "", icon_emoji: "🛒", description: "", display_order: categories.length + 1 });
  const create = async (e) => {
    e.preventDefault();
    try {
      await api("/api/admin/categories", { method: "POST", body: JSON.stringify(form) }, TOKEN_KEY);
      setForm({ name: "", icon_emoji: "🛒", description: "", display_order: categories.length + 2 });
      onRefresh();
      showToast("Category added!");
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
      <div className="bg-white rounded-2xl border border-slate-200 p-4 space-y-2 text-xs">
        {categories.map((c) => (
          <div key={c.id} className="flex justify-between items-center p-2.5 rounded-xl bg-slate-50">
            <span className="font-bold">{c.icon_emoji} {c.name}</span>
            <span className="text-slate-500">Order: {c.display_order}</span>
          </div>
        ))}
      </div>
      <form onSubmit={create} className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3 h-fit text-xs">
        <h3 className="font-extrabold text-sm">Add New Category</h3>
        <input required placeholder="Category Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full p-2.5 rounded-xl border border-slate-300" />
        <input required placeholder="Emoji Icon" value={form.icon_emoji} onChange={(e) => setForm({ ...form, icon_emoji: e.target.value })} className="w-full p-2.5 rounded-xl border border-slate-300" />
        <input placeholder="Description" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className="w-full p-2.5 rounded-xl border border-slate-300" />
        <button type="submit" className="w-full py-2.5 rounded-xl bg-slate-900 text-white font-bold">Create Category</button>
      </form>
    </div>
  );
}

function AdminPromosTab({ banners, coupons, onRefresh, showToast }) {
  const [coupon, setCoupon] = useState({ code: "", description: "", discount_type: "flat", discount_value: 50, min_order_amount: 299 });
  const createCoupon = async (e) => {
    e.preventDefault();
    try {
      await api("/api/admin/coupons", { method: "POST", body: JSON.stringify({ ...coupon, discount_value: Number(coupon.discount_value), min_order_amount: Number(coupon.min_order_amount) }) }, TOKEN_KEY);
      setCoupon({ code: "", description: "", discount_type: "flat", discount_value: 50, min_order_amount: 299 });
      onRefresh();
      showToast("Coupon created!");
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-6 text-xs">
      <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
        <h3 className="font-extrabold text-sm">Active Promotional Banners ({banners.length})</h3>
        {banners.map((b) => (
          <div key={b.id} className="p-3 rounded-xl bg-slate-50 flex justify-between items-center">
            <div><div className="font-bold">{b.title}</div><div className="text-slate-500">{b.subtitle}</div></div>
            <button onClick={async () => { await api(`/api/admin/banners/${b.id}`, { method: "DELETE" }, TOKEN_KEY); onRefresh(); }} className="text-rose-600 font-bold">Delete</button>
          </div>
        ))}
      </div>
      <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
        <h3 className="font-extrabold text-sm">Coupons ({coupons.length})</h3>
        {coupons.map((c) => (
          <div key={c.id} className="p-3 rounded-xl bg-slate-50 flex justify-between items-center">
            <div><div className="font-extrabold">{c.code}</div><div className="text-slate-500">{c.description}</div></div>
            <button onClick={async () => { await api(`/api/admin/coupons/${c.id}`, { method: "DELETE" }, TOKEN_KEY); onRefresh(); }} className="text-rose-600 font-bold">Delete</button>
          </div>
        ))}
        <form onSubmit={createCoupon} className="pt-3 border-t border-slate-200 space-y-2">
          <div className="font-bold">Create Coupon</div>
          <input required placeholder="CODE (e.g. SAVE75)" value={coupon.code} onChange={(e) => setCoupon({ ...coupon, code: e.target.value.toUpperCase() })} className="w-full p-2 rounded-xl border border-slate-300" />
          <input required placeholder="Description" value={coupon.description} onChange={(e) => setCoupon({ ...coupon, description: e.target.value })} className="w-full p-2 rounded-xl border border-slate-300" />
          <div className="grid grid-cols-3 gap-2">
            <select value={coupon.discount_type} onChange={(e) => setCoupon({ ...coupon, discount_type: e.target.value })} className="p-2 rounded-xl border border-slate-300">
              <option value="flat">Flat ₹</option>
              <option value="percent">Percent %</option>
            </select>
            <input type="number" placeholder="Value" value={coupon.discount_value} onChange={(e) => setCoupon({ ...coupon, discount_value: e.target.value })} className="p-2 rounded-xl border border-slate-300" />
            <input type="number" placeholder="Min Order" value={coupon.min_order_amount} onChange={(e) => setCoupon({ ...coupon, min_order_amount: e.target.value })} className="p-2 rounded-xl border border-slate-300" />
          </div>
          <button type="submit" className="w-full py-2 rounded-xl bg-slate-900 text-white font-bold">Add Coupon</button>
        </form>
      </div>
    </div>
  );
}

function AdminSettingsTab({ settingsMap, onRefresh, showToast }) {
  const [form, setForm] = useState(settingsMap);
  useEffect(() => { setForm(settingsMap); }, [settingsMap]);
  const save = async (e) => {
    e.preventDefault();
    await api("/api/admin/settings", { method: "PUT", body: JSON.stringify({ settings: form }) }, TOKEN_KEY);
    onRefresh();
    showToast("Platform settings saved & synced!");
  };
  return (
    <form onSubmit={save} className="bg-white rounded-2xl border border-slate-200 p-5 max-w-lg space-y-3 text-xs">
      <h3 className="font-extrabold text-sm">Platform & Delivery Configuration</h3>
      {Object.entries(form).map(([k, v]) => (
        <div key={k}>
          <label className="block font-bold text-slate-600 mb-1">{k}</label>
          <input value={v} onChange={(e) => setForm({ ...form, [k]: e.target.value })} className="w-full p-2.5 rounded-xl border border-slate-300" />
        </div>
      ))}
      <button type="submit" className="px-5 py-2.5 rounded-xl bg-emerald-600 text-white font-bold">Save Settings</button>
    </form>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<AdminApp />);
