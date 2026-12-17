const { useState, useEffect, useCallback } = React;
const { formatINR, formatDate, api, subscribeEvents } = window.ZB;

const TOKEN_KEY = "zb_seller_token";
const STATUS_FLOW = ["Order Placed", "Seller Confirmed", "Preparing Order", "Packed", "Out for Delivery", "Delivered"];

function SellerApp() {
  const [seller, setSeller] = useState(null);
  const [stats, setStats] = useState(null);
  const [lowStock, setLowStock] = useState([]);
  const [products, setProducts] = useState([]);
  const [orders, setOrders] = useState([]);
  const [categories, setCategories] = useState([]);
  const [serviceAreas, setServiceAreas] = useState([]);
  const [tab, setTab] = useState("overview");
  const [toast, setToast] = useState(null);

  const showToast = useCallback((message, type = "success") => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 3500);
  }, []);

  const loadAll = useCallback(async () => {
    if (!localStorage.getItem(TOKEN_KEY)) return;
    try {
      const [dash, prods, ords, cats, areas] = await Promise.all([
        api("/api/seller/dashboard", {}, TOKEN_KEY),
        api("/api/seller/products", {}, TOKEN_KEY),
        api("/api/seller/orders", {}, TOKEN_KEY),
        api("/api/catalog/categories"),
        api("/api/seller/service-areas", {}, TOKEN_KEY),
      ]);
      setSeller(dash.seller);
      setStats(dash.stats);
      setLowStock(dash.low_stock_products || []);
      setProducts(prods.products || []);
      setOrders(ords.orders || []);
      setCategories(cats.categories || []);
      setServiceAreas(areas.service_areas || []);
    } catch (e) {
      if (e.status === 401) {
        localStorage.removeItem(TOKEN_KEY);
        setSeller(null);
      }
    }
  }, []);

  useEffect(() => {
    loadAll();
    return subscribeEvents((evt) => {
      if (["order_created", "order_updated", "seller_updated", "product_updated"].includes(evt.type)) {
        loadAll();
        if (evt.type === "order_created") showToast("New customer order received!", "info");
      }
    });
  }, [loadAll, showToast]);

  const logout = () => {
    localStorage.removeItem(TOKEN_KEY);
    setSeller(null);
  };

  if (!seller) {
    return <SellerAuth onSuccess={() => loadAll()} showToast={showToast} toast={toast} />;
  }

  return (
    <div className="min-h-screen flex flex-col">
      {toast && (
        <div className={`fixed top-5 right-5 z-50 px-4 py-3 rounded-xl shadow-lg text-xs font-bold text-white ${
          toast.type === "error" ? "bg-rose-600" : toast.type === "info" ? "bg-slate-800" : "bg-emerald-600"
        }`}>
          {toast.message}
        </div>
      )}

      {/* Header */}
      <header className="bg-slate-900 text-white px-6 py-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-emerald-500 flex items-center justify-center font-extrabold text-lg">Z</div>
          <div>
            <div className="font-extrabold text-base leading-none">{seller.business_name}</div>
            <div className="text-[11px] text-slate-400 mt-0.5">ZestBasket Seller Hub • {seller.city} ({seller.pincode})</div>
          </div>
          <span className={`ml-2 px-2.5 py-0.5 rounded-full text-[10px] font-extrabold uppercase ${
            seller.approval_status === "approved" ? "bg-emerald-500/20 text-emerald-300" : "bg-amber-500/20 text-amber-300"
          }`}>
            {seller.approval_status}
          </span>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <a href="/" className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700">View Customer Store ↗</a>
          <button onClick={logout} className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 font-bold">Logout</button>
        </div>
      </header>

      <div className="max-w-7xl w-full mx-auto px-4 py-6 space-y-6 flex-1">
        {seller.approval_status !== "approved" && (
          <div className="p-4 rounded-2xl bg-amber-50 border border-amber-300 text-amber-900 text-sm font-semibold">
            ⚠️ Your seller account is currently <b>{seller.approval_status}</b>. An administrator must approve your account before you can publish products.
            {seller.rejection_reason && <div className="text-xs mt-1">Reason: {seller.rejection_reason}</div>}
          </div>
        )}

        {/* Nav Tabs */}
        <div className="flex flex-wrap gap-2">
          {[
            ["overview", "📊 Dashboard"],
            ["products", `📦 Products (${products.length})`],
            ["orders", `🧾 Orders (${orders.length})`],
            ["areas", `📍 Service PINs (${serviceAreas.length})`],
          ].map(([key, label]) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              className={`px-4 py-2 rounded-xl text-xs font-extrabold transition ${
                tab === key ? "bg-emerald-600 text-white shadow-sm" : "bg-white text-slate-700 border border-slate-200 hover:border-emerald-500"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {tab === "overview" && stats && (
          <div className="space-y-6">
            <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
              {[
                ["Total Products", stats.total_products, "bg-white"],
                ["Total Orders", stats.total_orders, "bg-white"],
                ["Pending Orders", stats.pending_orders, "bg-amber-50 border-amber-200"],
                ["Completed Orders", stats.completed_orders, "bg-emerald-50 border-emerald-200"],
                ["Total Sales", formatINR(stats.total_sales), "bg-white"],
                ["Low Stock", stats.low_stock_count, "bg-rose-50 border-rose-200"],
              ].map(([label, val, cls]) => (
                <div key={label} className={`rounded-2xl border border-slate-200 p-4 ${cls}`}>
                  <div className="text-[11px] font-bold text-slate-500 uppercase">{label}</div>
                  <div className="text-2xl font-extrabold mt-1">{val}</div>
                </div>
              ))}
            </div>

            {lowStock.length > 0 && (
              <div className="bg-white rounded-2xl border border-slate-200 p-5">
                <h2 className="font-extrabold text-sm mb-3 text-rose-700">⚠️ Low Stock Alerts</h2>
                <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                  {lowStock.map((p) => (
                    <div key={p.id} className="p-3 rounded-xl bg-rose-50/50 border border-rose-200 flex justify-between items-center text-xs">
                      <div>
                        <div className="font-bold">{p.name}</div>
                        <div className="text-slate-500">{p.unit_label}</div>
                      </div>
                      <span className="font-extrabold text-rose-700">{p.stock_quantity} left</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {tab === "products" && (
          <SellerProductsTab
            products={products}
            categories={categories}
            approved={seller.approval_status === "approved"}
            onRefresh={loadAll}
            showToast={showToast}
          />
        )}

        {tab === "orders" && (
          <SellerOrdersTab orders={orders} onRefresh={loadAll} showToast={showToast} />
        )}

        {tab === "areas" && (
          <SellerAreasTab areas={serviceAreas} onRefresh={loadAll} showToast={showToast} />
        )}
      </div>
    </div>
  );
}

function SellerAuth({ onSuccess, showToast, toast }) {
  const [mode, setMode] = useState("login"); // login | register
  const [email, setEmail] = useState("seller1@zestbasket.in");
  const [password, setPassword] = useState("Seller@1234");
  const [reg, setReg] = useState({
    business_name: "", owner_name: "", email: "", phone: "", password: "",
    gst_number: "", fssai_license: "", store_address: "", city: "", state: "", pincode: "",
  });
  const [err, setErr] = useState("");

  const handleLogin = async (e) => {
    e.preventDefault();
    setErr("");
    try {
      const res = await api("/api/auth/seller/login", { method: "POST", body: JSON.stringify({ email, password }) });
      localStorage.setItem(TOKEN_KEY, res.access_token);
      onSuccess();
    } catch (e) {
      setErr(e.message);
    }
  };

  const handleRegister = async (e) => {
    e.preventDefault();
    setErr("");
    try {
      await api("/api/auth/seller/register", { method: "POST", body: JSON.stringify(reg) });
      showToast("Registration submitted! Await Admin approval, then login.");
      setMode("login");
      setEmail(reg.email);
      setPassword(reg.password);
    } catch (e) {
      setErr(e.message);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-slate-900">
      {toast && <div className="fixed top-5 right-5 px-4 py-3 rounded-xl bg-emerald-600 text-white text-xs font-bold">{toast.message}</div>}
      <div className="bg-white rounded-3xl max-w-lg w-full p-8 shadow-2xl space-y-5">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-extrabold text-slate-900">ZestBasket Seller Hub</h1>
            <p className="text-xs text-slate-500">Manage your grocery inventory, pricing, and orders</p>
          </div>
          <a href="/" className="text-xs font-bold text-emerald-700 hover:underline">Storefront ↗</a>
        </div>

        <div className="flex gap-2 bg-slate-100 p-1 rounded-xl text-xs font-bold">
          <button onClick={() => setMode("login")} className={`flex-1 py-2 rounded-lg ${mode === "login" ? "bg-white shadow-xs" : ""}`}>Seller Login</button>
          <button onClick={() => setMode("register")} className={`flex-1 py-2 rounded-lg ${mode === "register" ? "bg-white shadow-xs" : ""}`}>Register as Seller</button>
        </div>

        {err && <div className="p-3 rounded-xl bg-rose-50 text-rose-700 text-xs font-semibold">{err}</div>}

        {mode === "login" ? (
          <form onSubmit={handleLogin} className="space-y-3 text-sm">
            <div className="p-3 rounded-xl bg-emerald-50 text-emerald-900 text-xs">
              <b>Sample Dev Seller:</b> seller1@zestbasket.in / Seller@1234
            </div>
            <input type="email" required placeholder="Seller Email" value={email} onChange={(e) => setEmail(e.target.value)} className="w-full p-3 rounded-xl border border-slate-300" />
            <input type="password" required placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} className="w-full p-3 rounded-xl border border-slate-300" />
            <button type="submit" className="w-full py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-extrabold">Login to Dashboard</button>
          </form>
        ) : (
          <form onSubmit={handleRegister} className="grid grid-cols-2 gap-2.5 text-xs">
            <input required placeholder="Business / Store Name" value={reg.business_name} onChange={(e) => setReg({ ...reg, business_name: e.target.value })} className="col-span-2 p-2.5 rounded-xl border border-slate-300" />
            <input required placeholder="Owner Full Name" value={reg.owner_name} onChange={(e) => setReg({ ...reg, owner_name: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
            <input required placeholder="10-digit Mobile" value={reg.phone} onChange={(e) => setReg({ ...reg, phone: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
            <input required type="email" placeholder="Email" value={reg.email} onChange={(e) => setReg({ ...reg, email: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
            <input required type="password" placeholder="Password (min 6)" value={reg.password} onChange={(e) => setReg({ ...reg, password: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
            <input placeholder="GSTIN (Optional)" value={reg.gst_number} onChange={(e) => setReg({ ...reg, gst_number: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
            <input placeholder="FSSAI License (Optional)" value={reg.fssai_license} onChange={(e) => setReg({ ...reg, fssai_license: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
            <input required placeholder="Store Address" value={reg.store_address} onChange={(e) => setReg({ ...reg, store_address: e.target.value })} className="col-span-2 p-2.5 rounded-xl border border-slate-300" />
            <input required placeholder="City" value={reg.city} onChange={(e) => setReg({ ...reg, city: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
            <input required placeholder="State" value={reg.state} onChange={(e) => setReg({ ...reg, state: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
            <input required maxLength={6} placeholder="6-digit PIN Code" value={reg.pincode} onChange={(e) => setReg({ ...reg, pincode: e.target.value })} className="col-span-2 p-2.5 rounded-xl border border-slate-300" />
            <button type="submit" className="col-span-2 py-3 rounded-xl bg-emerald-600 text-white font-extrabold">Submit Seller Application</button>
          </form>
        )}
      </div>
    </div>
  );
}

function SellerProductsTab({ products, categories, approved, onRefresh, showToast }) {
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState({
    category_id: categories[0]?.id || 1, name: "", description: "", unit_label: "500 g",
    selling_price: "", original_price: "", stock_quantity: 25, is_featured: false, is_popular: true, is_daily_offer: false, image_urls: [],
  });

  useEffect(() => {
    if (categories.length && !form.category_id) setForm((f) => ({ ...f, category_id: categories[0].id }));
  }, [categories]);

  const handleUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await api("/api/seller/products/upload-image", { method: "POST", body: fd }, TOKEN_KEY);
      setForm((f) => ({ ...f, image_urls: [...f.image_urls, res.image_url] }));
      showToast("Image uploaded!");
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  const saveProduct = async (e) => {
    e.preventDefault();
    try {
      const body = {
        ...form,
        category_id: Number(form.category_id),
        selling_price: Number(form.selling_price),
        original_price: Number(form.original_price),
        stock_quantity: Number(form.stock_quantity),
      };
      if (editing) {
        await api(`/api/seller/products/${editing}`, { method: "PUT", body: JSON.stringify(body) }, TOKEN_KEY);
        showToast("Product updated & synced!");
      } else {
        await api("/api/seller/products", { method: "POST", body: JSON.stringify(body) }, TOKEN_KEY);
        showToast("Product published to Customer Store!");
      }
      setEditing(null);
      setForm({ category_id: categories[0]?.id || 1, name: "", description: "", unit_label: "500 g", selling_price: "", original_price: "", stock_quantity: 25, is_featured: false, is_popular: true, is_daily_offer: false, image_urls: [] });
      onRefresh();
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  const quickUpdateStock = async (p, delta) => {
    try {
      await api(`/api/seller/products/${p.id}/inventory`, {
        method: "PATCH",
        body: JSON.stringify({ stock_quantity: Math.max(0, p.stock_quantity + delta) }),
      }, TOKEN_KEY);
      onRefresh();
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <form onSubmit={saveProduct} className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3 h-fit text-xs">
        <h2 className="font-extrabold text-base">{editing ? "Edit Product" : "Add New Product"}</h2>
        <select value={form.category_id} onChange={(e) => setForm({ ...form, category_id: e.target.value })} className="w-full p-2.5 rounded-xl border border-slate-300">
          {categories.map((c) => <option key={c.id} value={c.id}>{c.icon_emoji} {c.name}</option>)}
        </select>
        <input required placeholder="Product Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full p-2.5 rounded-xl border border-slate-300" />
        <textarea required rows={2} placeholder="Product Description" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className="w-full p-2.5 rounded-xl border border-slate-300" />
        <div className="grid grid-cols-2 gap-2">
          <input required placeholder="Weight/Qty (e.g. 1 kg)" value={form.unit_label} onChange={(e) => setForm({ ...form, unit_label: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
          <input required type="number" min="0" placeholder="Stock Qty" value={form.stock_quantity} onChange={(e) => setForm({ ...form, stock_quantity: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
          <input required type="number" step="0.01" placeholder="Selling Price (₹)" value={form.selling_price} onChange={(e) => setForm({ ...form, selling_price: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
          <input required type="number" step="0.01" placeholder="Original MRP (₹)" value={form.original_price} onChange={(e) => setForm({ ...form, original_price: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
        </div>
        <div className="flex flex-wrap gap-3 pt-1">
          {[["is_featured", "Featured"], ["is_popular", "Popular"], ["is_daily_offer", "Daily Offer"]].map(([k, l]) => (
            <label key={k} className="flex items-center gap-1.5 font-semibold">
              <input type="checkbox" checked={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.checked })} /> {l}
            </label>
          ))}
        </div>
        <div>
          <label className="block font-bold mb-1">Upload Product Image</label>
          <input type="file" accept="image/*" onChange={handleUpload} className="w-full text-xs" />
          {form.image_urls.length > 0 && (
            <div className="flex gap-2 mt-2">
              {form.image_urls.map((u, i) => <img key={i} src={u} className="w-12 h-12 rounded-lg object-cover border" />)}
            </div>
          )}
        </div>
        <div className="flex gap-2">
          <button disabled={!approved} type="submit" className="flex-1 py-2.5 rounded-xl bg-emerald-600 disabled:bg-slate-300 text-white font-extrabold">
            {editing ? "Save Changes" : "Publish Product"}
          </button>
          {editing && (
            <button type="button" onClick={() => setEditing(null)} className="px-3 py-2.5 rounded-xl bg-slate-100 font-bold">Cancel</button>
          )}
        </div>
      </form>

      <div className="lg:col-span-2 space-y-3">
        {products.map((p) => (
          <div key={p.id} className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <img src={p.primary_image || ""} className="w-14 h-14 rounded-xl object-cover bg-slate-100" />
              <div>
                <div className="font-extrabold text-sm">{p.name} <span className="text-xs font-normal text-slate-500">({p.unit_label})</span></div>
                <div className="text-xs text-slate-500">{p.category_name} • <b>{formatINR(p.selling_price)}</b> <span className="line-through">{formatINR(p.original_price)}</span></div>
                <div className="text-[11px] mt-0.5">
                  Status: <span className={p.is_active && p.admin_approved ? "text-emerald-700 font-bold" : "text-rose-600 font-bold"}>{p.is_active && p.admin_approved ? "Live" : "Hidden"}</span>
                </div>
              </div>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <div className="flex items-center border border-slate-200 rounded-lg">
                <button onClick={() => quickUpdateStock(p, -5)} className="px-2 py-1 font-bold">−5</button>
                <span className="px-2 font-extrabold">{p.stock_quantity}</span>
                <button onClick={() => quickUpdateStock(p, 5)} className="px-2 py-1 font-bold">+5</button>
              </div>
              <button
                onClick={() => {
                  setEditing(p.id);
                  setForm({
                    category_id: p.category_id, name: p.name, description: p.description, unit_label: p.unit_label,
                    selling_price: p.selling_price, original_price: p.original_price, stock_quantity: p.stock_quantity,
                    is_featured: p.is_featured, is_popular: p.is_popular, is_daily_offer: p.is_daily_offer, image_urls: p.images || [],
                  });
                }}
                className="px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 font-bold"
              >
                Edit
              </button>
              <button
                onClick={async () => { await api(`/api/seller/products/${p.id}`, { method: "DELETE" }, TOKEN_KEY); onRefresh(); showToast("Product removed/deactivated."); }}
                className="px-3 py-1.5 rounded-lg bg-rose-50 text-rose-700 font-bold"
              >
                Delete
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function SellerOrdersTab({ orders, onRefresh, showToast }) {
  const updateStatus = async (orderId, status) => {
    try {
      await api(`/api/seller/orders/${orderId}/status`, { method: "PATCH", body: JSON.stringify({ status }) }, TOKEN_KEY);
      showToast(`Order updated to ${status}`);
      onRefresh();
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  if (orders.length === 0) {
    return <div className="bg-white rounded-2xl border border-slate-200 p-12 text-center text-sm text-slate-500">No orders received yet.</div>;
  }

  return (
    <div className="space-y-4">
      {orders.map((o) => (
        <div key={o.order_id} className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="font-extrabold text-sm">{o.order_number} • {o.customer_name}</div>
              <div className="text-xs text-slate-500">{formatDate(o.created_at)} • {o.payment?.method} ({o.payment?.status})</div>
              {o.delivery_address && (
                <div className="text-xs text-slate-600 mt-1">📍 {o.delivery_address.address_line1}, {o.delivery_address.locality}, {o.delivery_address.city} - {o.delivery_address.pincode}</div>
              )}
            </div>
            <div className="text-right">
              <div className="font-extrabold text-base">{formatINR(o.seller_subtotal)}</div>
              <span className="inline-block px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-800 text-xs font-extrabold">{o.status}</span>
            </div>
          </div>

          <div className="border-t border-slate-100 pt-2 space-y-1 text-xs">
            {o.items.map((it) => (
              <div key={it.id} className="flex justify-between">
                <span>{it.product_name} ({it.unit_label}) × {it.quantity}</span>
                <span className="font-bold">{formatINR(it.subtotal)}</span>
              </div>
            ))}
          </div>

          {!["Delivered", "Cancelled"].includes(o.status) && (
            <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-100">
              {STATUS_FLOW.slice(STATUS_FLOW.indexOf(o.status) + 1).map((nextSt) => (
                <button key={nextSt} onClick={() => updateStatus(o.order_id, nextSt)} className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold">
                  Mark {nextSt}
                </button>
              ))}
              {["Order Placed", "Seller Confirmed"].includes(o.status) && (
                <button onClick={() => updateStatus(o.order_id, "Cancelled")} className="px-3 py-1.5 rounded-lg bg-rose-50 text-rose-700 text-xs font-bold">
                  Reject Order
                </button>
              )}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function SellerAreasTab({ areas, onRefresh, showToast }) {
  const [form, setForm] = useState({ pincode: "", city: "", locality: "" });
  const addArea = async (e) => {
    e.preventDefault();
    try {
      await api("/api/seller/service-areas", { method: "POST", body: JSON.stringify(form) }, TOKEN_KEY);
      setForm({ pincode: "", city: "", locality: "" });
      onRefresh();
      showToast("Service PIN code added!");
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
      <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-2">
        <h2 className="font-extrabold text-sm mb-3">Active Delivery PIN Codes</h2>
        {areas.map((a) => (
          <div key={a.id} className="flex justify-between items-center p-2.5 rounded-xl bg-slate-50 text-xs">
            <span><b>{a.pincode}</b> — {a.locality}, {a.city}</span>
            <button onClick={async () => { await api(`/api/seller/service-areas/${a.id}`, { method: "DELETE" }, TOKEN_KEY); onRefresh(); }} className="text-rose-600 font-bold">Remove</button>
          </div>
        ))}
      </div>
      <form onSubmit={addArea} className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3 h-fit text-xs">
        <h2 className="font-extrabold text-sm">Add Serviceable PIN Code</h2>
        <input required maxLength={6} placeholder="6-digit PIN Code" value={form.pincode} onChange={(e) => setForm({ ...form, pincode: e.target.value })} className="w-full p-2.5 rounded-xl border border-slate-300" />
        <input required placeholder="Locality" value={form.locality} onChange={(e) => setForm({ ...form, locality: e.target.value })} className="w-full p-2.5 rounded-xl border border-slate-300" />
        <input required placeholder="City" value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} className="w-full p-2.5 rounded-xl border border-slate-300" />
        <button type="submit" className="w-full py-2.5 rounded-xl bg-emerald-600 text-white font-extrabold">Add Service Area</button>
      </form>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<SellerApp />);
