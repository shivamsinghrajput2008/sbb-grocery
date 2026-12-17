const { useState, useEffect, useMemo, useCallback } = React;
const { formatINR, formatDate, api, subscribeEvents } = window.ZB;

const TOKEN_KEY = "zb_customer_token";
const PIN_KEY = "zb_pincode";
const GUEST_CART_KEY = "zb_guest_cart";

const ORDER_STEPS = [
  "Order Placed",
  "Seller Confirmed",
  "Preparing Order",
  "Packed",
  "Out for Delivery",
  "Delivered",
];

function App() {
  const [authConfig, setAuthConfig] = useState(null);
  const [customer, setCustomer] = useState(null);
  const [pincode, setPincode] = useState(localStorage.getItem(PIN_KEY) || "560001");
  const [pinInfo, setPinInfo] = useState(null);
  const [homeData, setHomeData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState(null);
  const [searchResults, setSearchResults] = useState(null);

  // Views: home | product | account | checkout
  const [view, setView] = useState("home");
  const [selectedProduct, setSelectedProduct] = useState(null);
  const [relatedProducts, setRelatedProducts] = useState([]);
  const [activeImageIdx, setActiveImageIdx] = useState(0);

  // Cart & Modals
  const [cart, setCart] = useState({ items: [], item_count: 0, subtotal: 0, product_savings: 0, delivery_fee: 0, free_delivery_threshold: 299, total_amount: 0 });
  const [cartOpen, setCartOpen] = useState(false);
  const [loginOpen, setLoginOpen] = useState(false);
  const [pinModalOpen, setPinModalOpen] = useState(false);
  const [toast, setToast] = useState(null);

  const showToast = useCallback((message, type = "success") => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 3500);
  }, []);

  const fetchPincodeInfo = useCallback(async (pin) => {
    try {
      const info = await api(`/api/catalog/check-pincode/${pin}`);
      setPinInfo(info);
    } catch (_) {
      setPinInfo(null);
    }
  }, []);

  const fetchHome = useCallback(async (pin) => {
    setLoading(true);
    try {
      const data = await api(`/api/catalog/home${pin ? `?pincode=${pin}` : ""}`);
      setHomeData(data);
    } catch (e) {
      showToast(e.message, "error");
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  const fetchCart = useCallback(async () => {
    const token = localStorage.getItem(TOKEN_KEY);
    if (token) {
      try {
        const data = await api("/api/customer/cart", {}, TOKEN_KEY);
        setCart(data);
        return;
      } catch (e) {
        if (e.status === 401) {
          localStorage.removeItem(TOKEN_KEY);
          setCustomer(null);
        }
      }
    }
    // Guest cart fallback
    try {
      const guest = JSON.parse(localStorage.getItem(GUEST_CART_KEY) || "[]");
      const subtotal = guest.reduce((s, i) => s + i.selling_price * i.quantity, 0);
      const mrpTotal = guest.reduce((s, i) => s + i.original_price * i.quantity, 0);
      const delivery_fee = subtotal === 0 || subtotal >= 299 ? 0 : 29;
      setCart({
        items: guest,
        item_count: guest.reduce((s, i) => s + i.quantity, 0),
        subtotal,
        product_savings: Math.max(0, mrpTotal - subtotal),
        delivery_fee,
        free_delivery_threshold: 299,
        total_amount: subtotal + delivery_fee,
      });
    } catch (_) {}
  }, []);

  const fetchProfile = useCallback(async () => {
    if (!localStorage.getItem(TOKEN_KEY)) return;
    try {
      const prof = await api("/api/customer/profile", {}, TOKEN_KEY);
      setCustomer(prof);
    } catch (_) {
      localStorage.removeItem(TOKEN_KEY);
      setCustomer(null);
    }
  }, []);

  useEffect(() => {
    api("/api/auth/config").then(setAuthConfig).catch(() => {});
    fetchProfile();
    fetchCart();
  }, [fetchProfile, fetchCart]);

  useEffect(() => {
    fetchPincodeInfo(pincode);
    fetchHome(pincode);
  }, [pincode, fetchPincodeInfo, fetchHome]);

  // Real-time synchronization via SSE
  useEffect(() => {
    const unsub = subscribeEvents((evt) => {
      if (["product_updated", "inventory_updated", "banner_updated", "category_updated", "settings_updated"].includes(evt.type)) {
        fetchHome(pincode);
        fetchCart();
        if (selectedProduct && evt.payload?.product_id === selectedProduct.id) {
          openProductDetail(selectedProduct.id);
        }
      }
      if (evt.type === "order_updated") {
        showToast(`Order ${evt.payload?.order_number || ""} updated to: ${evt.payload?.status}`, "info");
      }
    });
    return unsub;
  }, [pincode, selectedProduct, fetchHome, fetchCart, showToast]);

  // Search / category filter
  useEffect(() => {
    if (!searchQuery.trim() && !selectedCategory) {
      setSearchResults(null);
      return;
    }
    const timer = setTimeout(async () => {
      try {
        const params = new URLSearchParams();
        if (searchQuery.trim()) params.set("q", searchQuery.trim());
        if (selectedCategory) params.set("category_slug", selectedCategory);
        if (pincode) params.set("pincode", pincode);
        const res = await api(`/api/catalog/products?${params.toString()}`);
        setSearchResults(res.products);
      } catch (_) {}
    }, 200);
    return () => clearTimeout(timer);
  }, [searchQuery, selectedCategory, pincode]);

  const openProductDetail = async (productId) => {
    try {
      const res = await api(`/api/catalog/products/${productId}?pincode=${pincode}`);
      setSelectedProduct(res.product);
      setRelatedProducts(res.related_products || []);
      setActiveImageIdx(0);
      setView("product");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) {
      showToast(e.message, "error");
    }
  };

  const getCartQty = (productId) => {
    const item = cart.items.find((i) => i.product_id === productId);
    return item ? item.quantity : 0;
  };

  const handleAddOrUpdateCart = async (product, nextQty) => {
    if (product.deliverable === false) {
      showToast(`Not deliverable to PIN ${pincode}. Please switch PIN code.`, "error");
      return;
    }
    const token = localStorage.getItem(TOKEN_KEY);
    if (token) {
      try {
        let updated;
        if (nextQty <= 0) {
          updated = await api(`/api/customer/cart/items/${product.id || product.product_id}`, { method: "DELETE" }, TOKEN_KEY);
        } else if (getCartQty(product.id || product.product_id) === 0) {
          updated = await api("/api/customer/cart/items", {
            method: "POST",
            body: JSON.stringify({ product_id: product.id || product.product_id, quantity: nextQty }),
          }, TOKEN_KEY);
        } else {
          updated = await api(`/api/customer/cart/items/${product.id || product.product_id}`, {
            method: "PATCH",
            body: JSON.stringify({ quantity: nextQty }),
          }, TOKEN_KEY);
        }
        setCart(updated);
      } catch (e) {
        showToast(e.message, "error");
      }
      return;
    }

    // Guest cart
    const pid = product.id || product.product_id;
    let guest = JSON.parse(localStorage.getItem(GUEST_CART_KEY) || "[]");
    const idx = guest.findIndex((i) => i.product_id === pid);
    if (nextQty <= 0) {
      guest = guest.filter((i) => i.product_id !== pid);
    } else if (idx >= 0) {
      guest[idx].quantity = nextQty;
    } else {
      guest.push({
        product_id: pid,
        name: product.name,
        unit_label: product.unit_label,
        selling_price: product.selling_price,
        original_price: product.original_price,
        discount_percent: product.discount_percent,
        quantity: nextQty,
        stock_quantity: product.stock_quantity,
        is_available: product.is_available,
        image_url: product.primary_image || product.image_url,
      });
    }
    localStorage.setItem(GUEST_CART_KEY, JSON.stringify(guest));
    fetchCart();
  };

  const handleLoginSuccess = async (data) => {
    localStorage.setItem(TOKEN_KEY, data.access_token);
    setCustomer(data.customer);
    setLoginOpen(false);
    showToast(data.is_new_customer ? "Welcome to ZestBasket! Account created." : "Logged in successfully!");

    // Sync guest cart items to backend
    const guest = JSON.parse(localStorage.getItem(GUEST_CART_KEY) || "[]");
    if (guest.length > 0) {
      try {
        const synced = await api("/api/customer/cart/sync", {
          method: "POST",
          body: JSON.stringify({ items: guest.map((g) => ({ product_id: g.product_id, quantity: g.quantity })) }),
        }, TOKEN_KEY);
        localStorage.removeItem(GUEST_CART_KEY);
        setCart(synced);
      } catch (_) {
        fetchCart();
      }
    } else {
      fetchCart();
    }
  };

  const handleLogout = () => {
    localStorage.removeItem(TOKEN_KEY);
    setCustomer(null);
    setView("home");
    fetchCart();
    showToast("Logged out securely.");
  };

  const handleProceedToCheckout = () => {
    setCartOpen(false);
    if (!customer) {
      setLoginOpen(true);
      showToast("Please login with your mobile number to checkout.", "info");
      return;
    }
    setView("checkout");
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  return (
    <div className="min-h-screen flex flex-col">
      {/* Toast */}
      {toast && (
        <div className={`fixed top-20 right-4 z-50 px-4 py-3 rounded-xl shadow-lg text-sm font-semibold text-white animate-fade-up ${
          toast.type === "error" ? "bg-rose-600" : toast.type === "info" ? "bg-slate-800" : "bg-emerald-600"
        }`}>
          {toast.message}
        </div>
      )}

      {/* Top Navbar */}
      <header className="sticky top-0 z-40 bg-white/95 backdrop-blur border-b border-slate-200">
        <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          {/* Logo + Location */}
          <div className="flex items-center gap-4">
            <button onClick={() => { setView("home"); setSelectedCategory(null); setSearchQuery(""); }} className="flex items-center gap-2 text-left">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-600 to-teal-500 flex items-center justify-center text-white font-extrabold text-xl shadow-sm">
                Z
              </div>
              <div>
                <div className="font-extrabold text-lg leading-none tracking-tight text-slate-900">
                  Zest<span className="text-emerald-600">Basket</span>
                </div>
                <div className="text-[11px] font-medium text-slate-500">Freshness Delivered</div>
              </div>
            </button>

            <button
              onClick={() => setPinModalOpen(true)}
              className="hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-emerald-50 border border-slate-200 transition text-left"
            >
              <span className="text-emerald-600">📍</span>
              <div>
                <div className="text-[11px] font-bold text-slate-800 leading-tight">
                  {pinInfo?.serviceable ? `${pinInfo.locality}, ${pinInfo.city}` : `PIN ${pincode}`}
                </div>
                <div className="text-[10px] text-slate-500">
                  {pinInfo?.serviceable ? `${pinInfo.seller_count} local store(s)` : "Check delivery"}
                </div>
              </div>
              <span className="text-xs text-slate-400">▾</span>
            </button>
          </div>

          {/* Search */}
          <div className="flex-1 min-w-[220px] max-w-xl order-3 md:order-2">
            <div className="relative">
              <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400">🔍</span>
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => { setSearchQuery(e.target.value); if (view !== "home") setView("home"); }}
                placeholder='Search "atta", "milk", "apples", "detergent"...'
                className="w-full pl-10 pr-10 py-2.5 rounded-xl bg-slate-100 focus:bg-white border border-transparent focus:border-emerald-500 outline-none text-sm transition"
              />
              {searchQuery && (
                <button onClick={() => setSearchQuery("")} className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 text-xs font-bold">
                  ✕
                </button>
              )}
            </div>
          </div>

          {/* Actions */}
          <div className="flex items-center gap-2.5 order-2 md:order-3">
            <button onClick={() => setPinModalOpen(true)} className="sm:hidden px-2.5 py-2 rounded-xl bg-slate-100 text-xs font-bold">
              📍 {pincode}
            </button>

            {customer ? (
              <button
                onClick={() => setView("account")}
                className="px-3.5 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-sm font-semibold flex items-center gap-2 transition"
              >
                <span className="w-6 h-6 rounded-full bg-emerald-600 text-white text-xs flex items-center justify-center font-bold">
                  {(customer.name || "U")[0].toUpperCase()}
                </span>
                <span className="hidden sm:inline">{customer.name || customer.phone}</span>
              </button>
            ) : (
              <button
                onClick={() => setLoginOpen(true)}
                className="px-4 py-2 rounded-xl border border-slate-300 hover:border-emerald-600 hover:text-emerald-700 text-sm font-semibold transition"
              >
                Login / Sign Up
              </button>
            )}

            <button
              onClick={() => setCartOpen(true)}
              className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-bold flex items-center gap-2 shadow-sm transition"
            >
              <span>🛒</span>
              <span>{cart.item_count > 0 ? `${cart.item_count} • ${formatINR(cart.total_amount)}` : "Cart"}</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 py-6">
        {view === "home" && (
          <HomeView
            loading={loading}
            homeData={homeData}
            pincode={pincode}
            pinInfo={pinInfo}
            selectedCategory={selectedCategory}
            setSelectedCategory={setSelectedCategory}
            searchQuery={searchQuery}
            searchResults={searchResults}
            getCartQty={getCartQty}
            onUpdateCart={handleAddOrUpdateCart}
            onOpenProduct={openProductDetail}
          />
        )}

        {view === "product" && selectedProduct && (
          <ProductDetailView
            product={selectedProduct}
            relatedProducts={relatedProducts}
            activeImageIdx={activeImageIdx}
            setActiveImageIdx={setActiveImageIdx}
            qty={getCartQty(selectedProduct.id)}
            getCartQty={getCartQty}
            onUpdateCart={handleAddOrUpdateCart}
            onOpenProduct={openProductDetail}
            onBack={() => setView("home")}
          />
        )}

        {view === "account" && customer && (
          <AccountView
            customer={customer}
            onProfileUpdated={setCustomer}
            onLogout={handleLogout}
            showToast={showToast}
            onBack={() => setView("home")}
          />
        )}

        {view === "checkout" && customer && (
          <CheckoutView
            cart={cart}
            authConfig={authConfig}
            onOrderPlaced={() => {
              fetchCart();
              setView("account");
            }}
            showToast={showToast}
            onBack={() => setView("home")}
          />
        )}
      </main>

      {/* Sticky Mobile Cart Bar */}
      {cart.item_count > 0 && view === "home" && (
        <div className="md:hidden fixed bottom-3 left-3 right-3 z-30">
          <button
            onClick={() => setCartOpen(true)}
            className="w-full py-3.5 px-5 rounded-2xl bg-emerald-600 text-white font-bold flex items-center justify-between shadow-xl"
          >
            <span>{cart.item_count} item(s) • {formatINR(cart.total_amount)}</span>
            <span>View Cart →</span>
          </button>
        </div>
      )}

      {/* Footer */}
      <footer className="bg-slate-900 text-slate-300 mt-12">
        <div className="max-w-7xl mx-auto px-4 py-10 grid grid-cols-1 md:grid-cols-4 gap-8 text-sm">
          <div>
            <div className="font-extrabold text-xl text-white mb-2">Zest<span className="text-emerald-400">Basket</span></div>
            <p className="text-slate-400 text-xs leading-relaxed">
              Multi-seller Indian online grocery & daily essentials platform built for speed, transparency, and local freshness.
            </p>
          </div>
          <div>
            <div className="font-bold text-white mb-3">Quick Links</div>
            <ul className="space-y-2 text-xs">
              <li><button onClick={() => setView("home")} className="hover:text-emerald-400">Browse Categories</button></li>
              <li><button onClick={() => customer ? setView("account") : setLoginOpen(true)} className="hover:text-emerald-400">Track Orders</button></li>
              <li><button onClick={() => setPinModalOpen(true)} className="hover:text-emerald-400">Check Delivery PIN</button></li>
            </ul>
          </div>
          <div>
            <div className="font-bold text-white mb-3">Partner Portals</div>
            <ul className="space-y-2 text-xs">
              <li><a href="/seller" className="hover:text-emerald-400">Seller Management Dashboard →</a></li>
              <li><a href="/admin" className="hover:text-emerald-400">Super Admin Control Panel →</a></li>
            </ul>
          </div>
          <div>
            <div className="font-bold text-white mb-3">Customer Care</div>
            <p className="text-xs text-slate-400">Toll Free: +91 1800-120-9378</p>
            <p className="text-xs text-slate-400 mt-1">Email: care@zestbasket.in</p>
          </div>
        </div>
      </footer>

      {/* Cart Drawer */}
      {cartOpen && (
        <CartDrawer
          cart={cart}
          onClose={() => setCartOpen(false)}
          onUpdateCart={handleAddOrUpdateCart}
          onCheckout={handleProceedToCheckout}
        />
      )}

      {/* OTP Login Modal */}
      {loginOpen && (
        <OtpLoginModal
          authConfig={authConfig}
          onClose={() => setLoginOpen(false)}
          onSuccess={handleLoginSuccess}
        />
      )}

      {/* Delivery PIN Modal */}
      {pinModalOpen && (
        <PincodeModal
          currentPin={pincode}
          onSelect={(newPin) => {
            setPincode(newPin);
            localStorage.setItem(PIN_KEY, newPin);
            setPinModalOpen(false);
          }}
          onClose={() => setPinModalOpen(false)}
        />
      )}
    </div>
  );
}

function ProductCard({ product, qty, onUpdateCart, onOpenProduct }) {
  const unavailable = !product.is_available || product.deliverable === false;
  return (
    <div className="bg-white rounded-2xl border border-slate-200/80 hover:border-emerald-300 hover:shadow-md transition p-3 flex flex-col justify-between group">
      <div>
        <div onClick={() => onOpenProduct(product.id)} className="relative cursor-pointer rounded-xl overflow-hidden bg-slate-50 aspect-square mb-3">
          {product.primary_image ? (
            <img src={product.primary_image} alt={product.name} className="w-full h-full object-cover group-hover:scale-105 transition duration-300" />
          ) : (
            <div className="w-full h-full flex items-center justify-center text-4xl">🛒</div>
          )}
          {product.discount_percent > 0 && (
            <span className="absolute top-2 left-2 bg-emerald-600 text-white text-[10px] font-extrabold px-2 py-0.5 rounded-md shadow-sm">
              {product.discount_percent}% OFF
            </span>
          )}
          {unavailable && (
            <div className="absolute inset-0 bg-slate-900/50 flex items-center justify-center">
              <span className="bg-white text-slate-900 text-xs font-bold px-2.5 py-1 rounded-lg">
                {product.deliverable === false ? "Not Deliverable" : "Out of Stock"}
              </span>
            </div>
          )}
        </div>
        <div className="text-[11px] font-semibold text-emerald-700 mb-0.5 truncate">{product.category_name}</div>
        <h3 onClick={() => onOpenProduct(product.id)} className="font-bold text-sm text-slate-900 line-clamp-2 cursor-pointer hover:text-emerald-700 min-h-[40px]">
          {product.name}
        </h3>
        <div className="text-xs text-slate-500 mt-1">{product.unit_label}</div>
      </div>

      <div className="mt-3 pt-2 border-t border-slate-100 flex items-center justify-between gap-2">
        <div>
          <div className="font-extrabold text-sm text-slate-900">{formatINR(product.selling_price)}</div>
          {product.original_price > product.selling_price && (
            <div className="text-[11px] text-slate-400 line-through">{formatINR(product.original_price)}</div>
          )}
        </div>

        {unavailable ? (
          <button disabled className="px-3 py-1.5 rounded-xl bg-slate-100 text-slate-400 text-xs font-bold cursor-not-allowed">
            Unavailable
          </button>
        ) : qty === 0 ? (
          <button
            onClick={() => onUpdateCart(product, 1)}
            className="px-3.5 py-1.5 rounded-xl border-2 border-emerald-600 text-emerald-700 hover:bg-emerald-600 hover:text-white text-xs font-extrabold transition"
          >
            ADD
          </button>
        ) : (
          <div className="flex items-center bg-emerald-600 text-white rounded-xl overflow-hidden shadow-sm">
            <button onClick={() => onUpdateCart(product, qty - 1)} className="px-2.5 py-1.5 font-extrabold hover:bg-emerald-700 text-xs">−</button>
            <span className="px-2 text-xs font-extrabold">{qty}</span>
            <button onClick={() => onUpdateCart(product, qty + 1)} className="px-2.5 py-1.5 font-extrabold hover:bg-emerald-700 text-xs">+</button>
          </div>
        )}
      </div>
    </div>
  );
}

function HomeView({ loading, homeData, pincode, pinInfo, selectedCategory, setSelectedCategory, searchQuery, searchResults, getCartQty, onUpdateCart, onOpenProduct }) {
  if (loading && !homeData) {
    return (
      <div className="space-y-6">
        <div className="h-44 rounded-3xl bg-slate-200 animate-pulse"></div>
        <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-4">
          {Array.from({ length: 12 }).map((_, i) => (
            <div key={i} className="h-56 rounded-2xl bg-slate-200 animate-pulse"></div>
          ))}
        </div>
      </div>
    );
  }

  const categories = homeData?.categories || [];
  const banners = homeData?.banners || [];

  return (
    <div className="space-y-8 animate-fade-up">
      {/* PIN code notice if unserviceable */}
      {pinInfo && !pinInfo.serviceable && (
        <div className="p-4 rounded-2xl bg-amber-50 border border-amber-200 text-amber-900 text-sm font-medium flex items-center justify-between">
          <span>⚠️ {pinInfo.message} Try sample serviceable PINs: <b>560001, 560038, 400050, 110001, 411001</b>.</span>
        </div>
      )}

      {/* Category Pill Strip */}
      <div className="flex items-center gap-2.5 overflow-x-auto no-scrollbar pb-1">
        <button
          onClick={() => setSelectedCategory(null)}
          className={`shrink-0 px-4 py-2 rounded-full text-xs font-bold border transition ${
            !selectedCategory ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-700 border-slate-200 hover:border-emerald-500"
          }`}
        >
          All Categories
        </button>
        {categories.map((c) => (
          <button
            key={c.id}
            onClick={() => setSelectedCategory(selectedCategory === c.slug ? null : c.slug)}
            className={`shrink-0 px-3.5 py-2 rounded-full text-xs font-bold border flex items-center gap-1.5 transition ${
              selectedCategory === c.slug ? "bg-emerald-600 text-white border-emerald-600" : "bg-white text-slate-700 border-slate-200 hover:border-emerald-500"
            }`}
          >
            <span>{c.icon_emoji}</span>
            <span>{c.name}</span>
          </button>
        ))}
      </div>

      {/* Filtered Search / Category View */}
      {searchResults !== null ? (
        <section>
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-xl font-extrabold text-slate-900">
              {searchQuery ? `Results for "${searchQuery}"` : categories.find((c) => c.slug === selectedCategory)?.name || "Products"} ({searchResults.length})
            </h2>
            <button onClick={() => setSelectedCategory(null)} className="text-xs font-bold text-emerald-700 hover:underline">
              Clear Filters
            </button>
          </div>
          {searchResults.length === 0 ? (
            <div className="bg-white rounded-3xl border border-slate-200 p-12 text-center">
              <div className="text-4xl mb-2">🔍</div>
              <div className="font-bold text-slate-800">No matching products found</div>
              <p className="text-xs text-slate-500 mt-1">Try another search term or clear your category filter.</p>
            </div>
          ) : (
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-4">
              {searchResults.map((p) => (
                <ProductCard key={p.id} product={p} qty={getCartQty(p.id)} onUpdateCart={onUpdateCart} onOpenProduct={onOpenProduct} />
              ))}
            </div>
          )}
        </section>
      ) : (
        <>
          {/* Promotional Banners */}
          {banners.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {banners.map((b) => (
                <div
                  key={b.id}
                  className={`rounded-3xl p-6 text-white bg-gradient-to-br ${b.bg_gradient} shadow-md flex flex-col justify-between min-h-[180px]`}
                >
                  <div>
                    {b.badge_text && (
                      <span className="inline-block px-2.5 py-1 rounded-full bg-white/20 text-[10px] font-extrabold tracking-wide uppercase mb-3">
                        {b.badge_text}
                      </span>
                    )}
                    <h2 className="text-lg font-extrabold leading-snug">{b.title}</h2>
                    <p className="text-xs text-white/85 mt-1.5">{b.subtitle}</p>
                  </div>
                  <button
                    onClick={() => b.target_category_slug && setSelectedCategory(b.target_category_slug)}
                    className="mt-4 self-start px-4 py-2 rounded-xl bg-white text-slate-900 text-xs font-extrabold hover:bg-slate-100 transition"
                  >
                    {b.cta_text} →
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* Shop by Category Grid */}
          <section>
            <h2 className="text-xl font-extrabold text-slate-900 mb-4">Shop by Category</h2>
            <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-3">
              {categories.map((c) => (
                <button
                  key={c.id}
                  onClick={() => setSelectedCategory(c.slug)}
                  className="bg-white rounded-2xl border border-slate-200 hover:border-emerald-500 hover:shadow-sm p-3.5 text-center transition group"
                >
                  <div className="w-12 h-12 mx-auto rounded-2xl bg-emerald-50 group-hover:bg-emerald-100 flex items-center justify-center text-2xl mb-2 transition">
                    {c.icon_emoji}
                  </div>
                  <div className="text-xs font-bold text-slate-800 line-clamp-2">{c.name}</div>
                </button>
              ))}
            </div>
          </section>

          <ProductSection title="⚡ Featured Products" products={homeData?.featured_products || []} getCartQty={getCartQty} onUpdateCart={onUpdateCart} onOpenProduct={onOpenProduct} />
          <ProductSection title="🔥 Daily Offers" products={homeData?.daily_offers || []} getCartQty={getCartQty} onUpdateCart={onUpdateCart} onOpenProduct={onOpenProduct} />
          <ProductSection title="⭐ Popular Products" products={homeData?.popular_products || []} getCartQty={getCartQty} onUpdateCart={onUpdateCart} onOpenProduct={onOpenProduct} />
          <ProductSection title="💚 Recommended for You" products={homeData?.recommended_products || []} getCartQty={getCartQty} onUpdateCart={onUpdateCart} onOpenProduct={onOpenProduct} />
        </>
      )}
    </div>
  );
}

function ProductSection({ title, products, getCartQty, onUpdateCart, onOpenProduct }) {
  if (!products.length) return null;
  return (
    <section>
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-xl font-extrabold text-slate-900">{title}</h2>
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-4">
        {products.map((p) => (
          <ProductCard key={p.id} product={p} qty={getCartQty(p.id)} onUpdateCart={onUpdateCart} onOpenProduct={onOpenProduct} />
        ))}
      </div>
    </section>
  );
}

function ProductDetailView({ product, relatedProducts, activeImageIdx, setActiveImageIdx, qty, getCartQty, onUpdateCart, onOpenProduct, onBack }) {
  const [localQty, setLocalQty] = useState(qty || 1);
  const images = product.images?.length ? product.images : [product.primary_image].filter(Boolean);
  const unavailable = !product.is_available || product.deliverable === false;

  return (
    <div className="space-y-8 animate-fade-up">
      <button onClick={onBack} className="text-sm font-bold text-emerald-700 hover:underline">← Back to Store</button>
      <div className="bg-white rounded-3xl border border-slate-200 p-6 grid grid-cols-1 md:grid-cols-2 gap-8">
        <div>
          <div className="rounded-2xl bg-slate-50 aspect-square overflow-hidden border border-slate-100">
            {images[activeImageIdx] ? (
              <img src={images[activeImageIdx]} alt={product.name} className="w-full h-full object-cover" />
            ) : (
              <div className="w-full h-full flex items-center justify-center text-6xl">🛒</div>
            )}
          </div>
          {images.length > 1 && (
            <div className="flex gap-2.5 mt-3">
              {images.map((img, i) => (
                <button
                  key={i}
                  onClick={() => setActiveImageIdx(i)}
                  className={`w-16 h-16 rounded-xl overflow-hidden border-2 ${activeImageIdx === i ? "border-emerald-600" : "border-slate-200"}`}
                >
                  <img src={img} alt="" className="w-full h-full object-cover" />
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="flex flex-col justify-between space-y-6">
          <div>
            <div className="text-xs font-bold text-emerald-700 uppercase tracking-wider">{product.category_name}</div>
            <h1 className="text-2xl md:text-3xl font-extrabold text-slate-900 mt-1">{product.name}</h1>
            <div className="text-sm text-slate-500 mt-1">Pack Size: <b>{product.unit_label}</b> • Sold by <b>{product.seller_name}</b></div>

            <div className="flex items-baseline gap-3 mt-4">
              <span className="text-3xl font-extrabold text-slate-900">{formatINR(product.selling_price)}</span>
              {product.original_price > product.selling_price && (
                <>
                  <span className="text-lg text-slate-400 line-through">{formatINR(product.original_price)}</span>
                  <span className="px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-xs font-extrabold">{product.discount_percent}% OFF</span>
                </>
              )}
            </div>

            <div className="mt-3">
              {unavailable ? (
                <span className="inline-block px-3 py-1 rounded-full bg-rose-100 text-rose-700 text-xs font-bold">
                  {product.deliverable === false ? "Not deliverable to selected PIN code" : "Currently Out of Stock"}
                </span>
              ) : (
                <span className="inline-block px-3 py-1 rounded-full bg-emerald-50 text-emerald-700 text-xs font-bold">
                  In Stock ({product.stock_quantity} units available)
                </span>
              )}
            </div>

            <p className="text-sm text-slate-600 leading-relaxed mt-5">{product.description}</p>

            {product.specifications && Object.keys(product.specifications).length > 0 && (
              <div className="mt-5 border-t border-slate-100 pt-4">
                <h3 className="text-xs font-extrabold uppercase text-slate-500 mb-2">Specifications</h3>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  {Object.entries(product.specifications).map(([k, v]) => (
                    <div key={k} className="bg-slate-50 px-3 py-2 rounded-lg">
                      <span className="text-slate-500">{k}: </span>
                      <span className="font-bold text-slate-800">{String(v)}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="flex items-center gap-4 pt-4 border-t border-slate-100">
            <div className="flex items-center border border-slate-300 rounded-xl">
              <button onClick={() => setLocalQty(Math.max(1, localQty - 1))} className="px-3.5 py-2.5 font-bold">−</button>
              <span className="px-4 font-bold text-sm">{localQty}</span>
              <button onClick={() => setLocalQty(Math.min(product.stock_quantity || 1, localQty + 1))} className="px-3.5 py-2.5 font-bold">+</button>
            </div>
            <button
              disabled={unavailable}
              onClick={() => onUpdateCart(product, localQty)}
              className="flex-1 py-3 px-6 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:bg-slate-200 disabled:text-slate-400 text-white font-extrabold text-sm transition"
            >
              {qty > 0 ? `Update Cart (${qty} in cart)` : "Add to Cart"}
            </button>
          </div>
        </div>
      </div>

      {relatedProducts.length > 0 && (
        <ProductSection title="Related Products" products={relatedProducts} getCartQty={getCartQty} onUpdateCart={onUpdateCart} onOpenProduct={onOpenProduct} />
      )}
    </div>
  );
}

function CartDrawer({ cart, onClose, onUpdateCart, onCheckout }) {
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-xs">
      <div className="w-full max-w-md bg-white h-full flex flex-col shadow-2xl animate-fade-up">
        <div className="p-4 border-b border-slate-200 flex items-center justify-between">
          <h2 className="font-extrabold text-lg">Your Cart ({cart.item_count})</h2>
          <button onClick={onClose} className="w-8 h-8 rounded-full bg-slate-100 hover:bg-slate-200 font-bold">✕</button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {cart.items.length === 0 ? (
            <div className="text-center py-16">
              <div className="text-5xl mb-3">🛒</div>
              <div className="font-bold text-slate-800">Your cart is empty</div>
              <p className="text-xs text-slate-500 mt-1">Add fresh groceries and daily essentials to get started.</p>
            </div>
          ) : (
            cart.items.map((item) => (
              <div key={item.product_id} className="flex items-center gap-3 p-3 rounded-2xl border border-slate-200 bg-slate-50/50">
                <img src={item.image_url || ""} alt="" className="w-16 h-16 rounded-xl object-cover bg-white border border-slate-100" />
                <div className="flex-1 min-w-0">
                  <div className="font-bold text-sm text-slate-900 truncate">{item.name}</div>
                  <div className="text-xs text-slate-500">{item.unit_label}</div>
                  <div className="font-extrabold text-sm text-slate-900 mt-1">{formatINR(item.selling_price * item.quantity)}</div>
                </div>
                <div className="flex items-center bg-emerald-600 text-white rounded-xl overflow-hidden">
                  <button onClick={() => onUpdateCart(item, item.quantity - 1)} className="px-2.5 py-1.5 font-bold text-xs">−</button>
                  <span className="px-2 text-xs font-bold">{item.quantity}</span>
                  <button onClick={() => onUpdateCart(item, item.quantity + 1)} className="px-2.5 py-1.5 font-bold text-xs">+</button>
                </div>
              </div>
            ))
          )}
        </div>

        {cart.items.length > 0 && (
          <div className="p-4 border-t border-slate-200 bg-slate-50 space-y-3">
            <div className="space-y-1.5 text-xs">
              <div className="flex justify-between text-slate-600"><span>Item Subtotal</span><span>{formatINR(cart.subtotal)}</span></div>
              {cart.product_savings > 0 && (
                <div className="flex justify-between text-emerald-700 font-semibold"><span>Total Savings</span><span>−{formatINR(cart.product_savings)}</span></div>
              )}
              <div className="flex justify-between text-slate-600">
                <span>Delivery Fee {cart.delivery_fee === 0 && "(Free!)"}</span>
                <span>{cart.delivery_fee === 0 ? "FREE" : formatINR(cart.delivery_fee)}</span>
              </div>
              <div className="flex justify-between text-base font-extrabold text-slate-900 pt-2 border-t border-slate-200">
                <span>To Pay</span><span>{formatINR(cart.total_amount)}</span>
              </div>
            </div>
            <button onClick={onCheckout} className="w-full py-3.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-extrabold text-sm shadow-md transition">
              Proceed to Checkout →
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function OtpLoginModal({ authConfig, onClose, onSuccess }) {
  const [phone, setPhone] = useState("");
  const [step, setStep] = useState("phone"); // phone | otp
  const [otp, setOtp] = useState("");
  const [devOtpHint, setDevOtpHint] = useState(null);
  const [fbConfirm, setFbConfirm] = useState(null);
  const [cooldown, setCooldown] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setInterval(() => setCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => clearInterval(t);
  }, [cooldown]);

  const sendOtp = async (e) => {
    if (e) e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (authConfig?.firebase_enabled && window.firebase) {
        if (!window.firebase.apps.length) {
          window.firebase.initializeApp({
            apiKey: authConfig.firebase_api_key,
            authDomain: `${authConfig.firebase_project_id}.firebaseapp.com`,
            projectId: authConfig.firebase_project_id,
          });
        }
        if (window._zbRecaptcha) {
          try { window._zbRecaptcha.clear(); } catch (_) {}
          window._zbRecaptcha = null;
        }
        const container = document.getElementById("zb-recaptcha-container");
        if (container) container.innerHTML = "";
        window._zbRecaptcha = new window.firebase.auth.RecaptchaVerifier("zb-recaptcha-container", { size: "invisible" });
        const cleaned = phone.replace(/[\s\-()]/g, "").replace(/^\+91/, "");
        const confirmation = await window.firebase.auth().signInWithPhoneNumber(`+91${cleaned}`, window._zbRecaptcha);
        setFbConfirm(confirmation);
        setStep("otp");
        setCooldown(30);
        return;
      }

      const res = await api("/api/auth/customer/send-otp", {
        method: "POST",
        body: JSON.stringify({ phone }),
      });
      setStep("otp");
      setCooldown(res.cooldown_seconds || 30);
      if (res.dev_otp) {
        setDevOtpHint(res.dev_otp);
      }
    } catch (err) {
      setError(err.message || "Failed to send OTP.");
    } finally {
      setBusy(false);
    }
  };

  const verifyOtp = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (fbConfirm) {
        const cred = await fbConfirm.confirm(otp);
        const idToken = await cred.user.getIdToken();
        const res = await api("/api/auth/customer/firebase-verify", {
          method: "POST",
          body: JSON.stringify({ id_token: idToken }),
        });
        onSuccess(res);
        return;
      }

      const res = await api("/api/auth/customer/verify-otp", {
        method: "POST",
        body: JSON.stringify({ phone, otp }),
      });
      onSuccess(res);
    } catch (err) {
      setError(err.message || "OTP verification failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="bg-white rounded-3xl max-w-md w-full p-6 shadow-2xl animate-fade-up">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-xl font-extrabold">Login / Sign Up</h2>
          <button onClick={onClose} className="w-8 h-8 rounded-full bg-slate-100 font-bold">✕</button>
        </div>

        {authConfig?.dev_otp_mode && (
          <div className="mb-4 p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs">
            <b>Development-Only OTP Mode:</b> Firebase SMS credentials are not configured, so OTP is generated locally for testing.
          </div>
        )}

        {error && <div className="mb-4 p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-semibold">{error}</div>}

        {step === "phone" ? (
          <form onSubmit={sendOtp} className="space-y-4">
            <div>
              <label className="block text-xs font-bold text-slate-600 mb-1.5">Indian Mobile Number</label>
              <div className="flex items-center border border-slate-300 rounded-xl overflow-hidden focus-within:border-emerald-600">
                <span className="px-3.5 py-2.5 bg-slate-100 text-sm font-bold text-slate-700 border-r border-slate-300">+91</span>
                <input
                  type="tel"
                  required
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="9876543210"
                  className="flex-1 px-3.5 py-2.5 text-sm outline-none"
                />
              </div>
            </div>
            <button disabled={busy} type="submit" className="w-full py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-extrabold text-sm">
              {busy ? "Sending OTP..." : "Send 6-Digit OTP"}
            </button>
          </form>
        ) : (
          <form onSubmit={verifyOtp} className="space-y-4">
            <div className="text-xs text-slate-600">
              Enter the 6-digit OTP sent to <b>+91 {phone.replace(/^\+91/, "")}</b>
            </div>
            {devOtpHint && (
              <div className="p-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-bold">
                [DEV TEST OTP]: {devOtpHint}
              </div>
            )}
            <input
              type="text"
              maxLength={6}
              required
              value={otp}
              onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))}
              placeholder="Enter 6-digit OTP"
              className="w-full px-4 py-3 rounded-xl border border-slate-300 focus:border-emerald-600 outline-none text-center tracking-[0.4em] font-extrabold text-lg"
            />
            <button disabled={busy} type="submit" className="w-full py-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-extrabold text-sm">
              {busy ? "Verifying..." : "Verify & Continue"}
            </button>
            <div className="flex items-center justify-between text-xs">
              <button type="button" onClick={() => setStep("phone")} className="text-slate-500 hover:underline">Change number</button>
              <button
                type="button"
                disabled={cooldown > 0 || busy}
                onClick={() => sendOtp()}
                className="font-bold text-emerald-700 disabled:text-slate-400"
              >
                {cooldown > 0 ? `Resend in ${cooldown}s` : "Resend OTP"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}

function PincodeModal({ currentPin, onSelect, onClose }) {
  const [pin, setPin] = useState(currentPin);
  const [result, setResult] = useState(null);
  const [err, setErr] = useState("");

  const checkPin = async (p) => {
    setErr("");
    try {
      const res = await api(`/api/catalog/check-pincode/${p}`);
      setResult(res);
    } catch (e) {
      setErr(e.message);
      setResult(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="bg-white rounded-3xl max-w-md w-full p-6 shadow-2xl animate-fade-up space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-extrabold">Select Delivery Location</h2>
          <button onClick={onClose} className="w-8 h-8 rounded-full bg-slate-100 font-bold">✕</button>
        </div>
        <div className="flex gap-2">
          <input
            type="text"
            maxLength={6}
            value={pin}
            onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))}
            placeholder="Enter 6-digit Indian PIN code"
            className="flex-1 px-3.5 py-2.5 rounded-xl border border-slate-300 text-sm font-semibold outline-none focus:border-emerald-600"
          />
          <button onClick={() => checkPin(pin)} className="px-4 py-2.5 rounded-xl bg-slate-900 text-white text-xs font-bold">
            Check
          </button>
        </div>
        {err && <div className="text-xs text-rose-600 font-semibold">{err}</div>}
        {result && (
          <div className={`p-3 rounded-xl text-xs font-semibold ${result.serviceable ? "bg-emerald-50 text-emerald-800" : "bg-amber-50 text-amber-800"}`}>
            {result.message}
          </div>
        )}
        <div>
          <div className="text-[11px] font-bold text-slate-500 uppercase mb-2">Popular Serviceable PINs</div>
          <div className="flex flex-wrap gap-2">
            {["560001", "560038", "400050", "110001", "411001"].map((p) => (
              <button key={p} onClick={() => onSelect(p)} className="px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-emerald-100 text-xs font-bold">
                {p}
              </button>
            ))}
          </div>
        </div>
        <button onClick={() => onSelect(pin)} className="w-full py-3 rounded-xl bg-emerald-600 text-white font-extrabold text-sm">
          Apply PIN {pin}
        </button>
      </div>
    </div>
  );
}

function AccountView({ customer, onProfileUpdated, onLogout, showToast, onBack }) {
  const [tab, setTab] = useState("orders");
  const [orders, setOrders] = useState([]);
  const [addresses, setAddresses] = useState([]);
  const [name, setName] = useState(customer.name || "");
  const [email, setEmail] = useState(customer.email || "");
  const [addrForm, setAddrForm] = useState({ label: "Home", full_name: customer.name || "", phone: customer.phone.replace("+91", ""), address_line1: "", locality: "", city: "", state: "", pincode: "" });

  const loadData = useCallback(async () => {
    try {
      const [oRes, aRes] = await Promise.all([
        api("/api/customer/orders", {}, TOKEN_KEY),
        api("/api/customer/addresses", {}, TOKEN_KEY),
      ]);
      setOrders(oRes.orders || []);
      setAddresses(aRes.addresses || []);
    } catch (_) {}
  }, []);

  useEffect(() => {
    loadData();
    return subscribeEvents((evt) => {
      if (evt.type === "order_updated") loadData();
    });
  }, [loadData]);

  const saveProfile = async (e) => {
    e.preventDefault();
    try {
      const updated = await api("/api/customer/profile", { method: "PUT", body: JSON.stringify({ name, email }) }, TOKEN_KEY);
      onProfileUpdated(updated);
      showToast("Profile updated!");
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  const addAddress = async (e) => {
    e.preventDefault();
    try {
      await api("/api/customer/addresses", { method: "POST", body: JSON.stringify(addrForm) }, TOKEN_KEY);
      setAddrForm({ label: "Home", full_name: customer.name || "", phone: customer.phone.replace("+91", ""), address_line1: "", locality: "", city: "", state: "", pincode: "" });
      loadData();
      showToast("Address saved!");
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  const cancelOrder = async (orderId) => {
    try {
      await api(`/api/customer/orders/${orderId}/cancel`, { method: "POST", body: JSON.stringify({ reason: "Cancelled by customer" }) }, TOKEN_KEY);
      loadData();
      showToast("Order cancelled.");
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  return (
    <div className="space-y-6 animate-fade-up">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <button onClick={onBack} className="text-sm font-bold text-emerald-700 hover:underline">← Back to Shopping</button>
        <button onClick={onLogout} className="px-4 py-2 rounded-xl bg-rose-50 text-rose-700 font-bold text-xs hover:bg-rose-100">Logout</button>
      </div>

      <div className="flex gap-2 border-b border-slate-200 pb-3">
        {["orders", "addresses", "profile"].map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-4 py-2 rounded-xl text-xs font-extrabold capitalize ${tab === t ? "bg-emerald-600 text-white" : "bg-white border border-slate-200 text-slate-700"}`}
          >
            {t === "orders" ? `My Orders (${orders.length})` : t === "addresses" ? `Addresses (${addresses.length})` : "Profile & Support"}
          </button>
        ))}
      </div>

      {tab === "orders" && (
        <div className="space-y-4">
          {orders.length === 0 ? (
            <div className="bg-white rounded-3xl border border-slate-200 p-12 text-center">
              <div className="text-4xl mb-2">📦</div>
              <div className="font-bold text-slate-800">No orders yet</div>
              <p className="text-xs text-slate-500 mt-1">Your active and past orders will appear here.</p>
            </div>
          ) : (
            orders.map((o) => {
              const stepIdx = ORDER_STEPS.indexOf(o.status);
              return (
                <div key={o.id} className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="font-extrabold text-sm">{o.order_number}</div>
                      <div className="text-xs text-slate-500">{formatDate(o.created_at)} • {o.payment?.method} ({o.payment?.status})</div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className={`px-3 py-1 rounded-full text-xs font-extrabold ${
                        o.status === "Cancelled" ? "bg-rose-100 text-rose-700" : o.status === "Delivered" ? "bg-emerald-100 text-emerald-700" : "bg-amber-100 text-amber-800"
                      }`}>
                        {o.status}
                      </span>
                      <span className="font-extrabold text-base">{formatINR(o.total_amount)}</span>
                    </div>
                  </div>

                  {o.status !== "Cancelled" && (
                    <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 pt-2">
                      {ORDER_STEPS.map((st, idx) => (
                        <div key={st} className={`p-2 rounded-lg text-[10px] font-bold text-center border ${
                          idx <= stepIdx ? "bg-emerald-50 border-emerald-300 text-emerald-800" : "bg-slate-50 border-slate-200 text-slate-400"
                        }`}>
                          {st}
                        </div>
                      ))}
                    </div>
                  )}

                  <div className="space-y-1.5 text-xs border-t border-slate-100 pt-3">
                    {o.items.map((it) => (
                      <div key={it.id} className="flex justify-between">
                        <span>{it.product_name} ({it.unit_label}) × {it.quantity}</span>
                        <span className="font-bold">{formatINR(it.subtotal)}</span>
                      </div>
                    ))}
                  </div>

                  {["Order Placed", "Seller Confirmed"].includes(o.status) && (
                    <button onClick={() => cancelOrder(o.id)} className="px-3.5 py-1.5 rounded-lg border border-rose-300 text-rose-700 text-xs font-bold hover:bg-rose-50">
                      Cancel Order
                    </button>
                  )}
                </div>
              );
            })
          )}
        </div>
      )}

      {tab === "addresses" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="space-y-3">
            {addresses.map((a) => (
              <div key={a.id} className="bg-white rounded-2xl border border-slate-200 p-4 flex justify-between items-start">
                <div className="text-xs space-y-1">
                  <div className="font-extrabold text-sm">{a.label} {a.is_default && <span className="ml-1 px-2 py-0.5 rounded bg-emerald-100 text-emerald-700 text-[10px]">Default</span>}</div>
                  <div className="font-semibold">{a.full_name} • {a.phone}</div>
                  <div className="text-slate-600">{a.address_line1}, {a.locality}, {a.city}, {a.state} - {a.pincode}</div>
                </div>
                <div className="flex gap-2">
                  {!a.is_default && (
                    <button onClick={async () => { await api(`/api/customer/addresses/${a.id}/default`, { method: "POST" }, TOKEN_KEY); loadData(); }} className="text-xs font-bold text-emerald-700">Set Default</button>
                  )}
                  <button onClick={async () => { await api(`/api/customer/addresses/${a.id}`, { method: "DELETE" }, TOKEN_KEY); loadData(); }} className="text-xs font-bold text-rose-600">Delete</button>
                </div>
              </div>
            ))}
          </div>
          <form onSubmit={addAddress} className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
            <h3 className="font-extrabold text-sm">Add New Delivery Address</h3>
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              <input required placeholder="Label (Home/Work)" value={addrForm.label} onChange={(e) => setAddrForm({ ...addrForm, label: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
              <input required placeholder="Full Name" value={addrForm.full_name} onChange={(e) => setAddrForm({ ...addrForm, full_name: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
              <input required placeholder="10-digit Mobile" value={addrForm.phone} onChange={(e) => setAddrForm({ ...addrForm, phone: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
              <input required placeholder="6-digit PIN Code" maxLength={6} value={addrForm.pincode} onChange={(e) => setAddrForm({ ...addrForm, pincode: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
              <input required placeholder="House / Flat / Street" value={addrForm.address_line1} onChange={(e) => setAddrForm({ ...addrForm, address_line1: e.target.value })} className="col-span-2 p-2.5 rounded-xl border border-slate-300" />
              <input required placeholder="Locality" value={addrForm.locality} onChange={(e) => setAddrForm({ ...addrForm, locality: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
              <input required placeholder="City" value={addrForm.city} onChange={(e) => setAddrForm({ ...addrForm, city: e.target.value })} className="p-2.5 rounded-xl border border-slate-300" />
              <input required placeholder="State" value={addrForm.state} onChange={(e) => setAddrForm({ ...addrForm, state: e.target.value })} className="col-span-2 p-2.5 rounded-xl border border-slate-300" />
            </div>
            <button type="submit" className="w-full py-2.5 rounded-xl bg-emerald-600 text-white font-bold text-xs">Save Address</button>
          </form>
        </div>
      )}

      {tab === "profile" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <form onSubmit={saveProfile} className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
            <h3 className="font-extrabold text-sm">Account Details</h3>
            <div className="text-xs text-slate-500">Registered Mobile: <b>{customer.phone}</b></div>
            <input placeholder="Your Full Name" value={name} onChange={(e) => setName(e.target.value)} className="w-full p-2.5 rounded-xl border border-slate-300 text-sm" />
            <input type="email" placeholder="Email Address" value={email} onChange={(e) => setEmail(e.target.value)} className="w-full p-2.5 rounded-xl border border-slate-300 text-sm" />
            <button type="submit" className="px-5 py-2.5 rounded-xl bg-emerald-600 text-white font-bold text-xs">Save Profile</button>
          </form>
          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-2 text-xs">
            <h3 className="font-extrabold text-sm">Customer Support</h3>
            <p className="text-slate-600">Need help with an order, refund, or delivery?</p>
            <div className="font-bold text-slate-800 pt-2">📞 +91 1800-120-9378</div>
            <div className="font-bold text-slate-800">✉️ care@zestbasket.in</div>
          </div>
        </div>
      )}
    </div>
  );
}

function CheckoutView({ cart, authConfig, onOrderPlaced, showToast, onBack }) {
  const [addresses, setAddresses] = useState([]);
  const [selectedAddressId, setSelectedAddressId] = useState(null);
  const [paymentMethod, setPaymentMethod] = useState("UPI");
  const [couponCode, setCouponCode] = useState("");
  const [couponDiscount, setCouponDiscount] = useState(0);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api("/api/customer/addresses", {}, TOKEN_KEY).then((res) => {
      const list = res.addresses || [];
      setAddresses(list);
      const def = list.find((a) => a.is_default) || list[0];
      if (def) setSelectedAddressId(def.id);
    });
  }, []);

  const applyCoupon = async () => {
    try {
      const res = await api("/api/customer/coupons/validate", {
        method: "POST",
        body: JSON.stringify({ code: couponCode, subtotal: cart.subtotal }),
      }, TOKEN_KEY);
      setCouponDiscount(res.discount_amount);
      showToast(`Coupon ${res.code} applied! Saved ${formatINR(res.discount_amount)}`);
    } catch (err) {
      setCouponDiscount(0);
      showToast(err.message, "error");
    }
  };

  const placeOrder = async () => {
    if (!selectedAddressId) {
      showToast("Please add/select a delivery address first.", "error");
      return;
    }
    setBusy(true);
    try {
      const res = await api("/api/customer/checkout/create-order", {
        method: "POST",
        body: JSON.stringify({
          address_id: selectedAddressId,
          payment_method: paymentMethod,
          coupon_code: couponDiscount > 0 ? couponCode : null,
          delivery_note: note,
        }),
      }, TOKEN_KEY);

      if (!res.requires_online_payment) {
        showToast(`Order ${res.order_number} placed!`);
        onOrderPlaced();
        return;
      }

      if (res.gateway === "dev_razorpay_test" && res.dev_test_payment) {
        // Server-side signature verification using dev test signature
        await api("/api/customer/checkout/verify-payment", {
          method: "POST",
          body: JSON.stringify({
            order_id: res.order_id,
            razorpay_order_id: res.dev_test_payment.razorpay_order_id,
            razorpay_payment_id: res.dev_test_payment.razorpay_payment_id,
            razorpay_signature: res.dev_test_payment.razorpay_signature,
          }),
        }, TOKEN_KEY);
        showToast(`[DEV TEST PAYMENT] Order ${res.order_number} verified & placed!`);
        onOrderPlaced();
      } else {
        showToast("Razorpay order created. Complete payment in Razorpay modal.", "info");
      }
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setBusy(false);
    }
  };

  const finalTotal = Math.max(1, cart.total_amount - couponDiscount);

  return (
    <div className="space-y-6 animate-fade-up">
      <button onClick={onBack} className="text-sm font-bold text-emerald-700 hover:underline">← Back to Store</button>
      <h1 className="text-2xl font-extrabold">Checkout</h1>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-5">
          {/* Address */}
          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
            <h2 className="font-extrabold text-base">1. Delivery Address</h2>
            {addresses.length === 0 ? (
              <div className="text-xs text-rose-600 font-semibold">
                No saved addresses. Please add an address in My Account → Addresses first.
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {addresses.map((a) => (
                  <label key={a.id} className={`p-3.5 rounded-xl border-2 cursor-pointer text-xs space-y-1 ${selectedAddressId === a.id ? "border-emerald-600 bg-emerald-50/40" : "border-slate-200"}`}>
                    <div className="flex items-center gap-2 font-extrabold">
                      <input type="radio" checked={selectedAddressId === a.id} onChange={() => setSelectedAddressId(a.id)} />
                      <span>{a.label} — {a.full_name}</span>
                    </div>
                    <div className="text-slate-600">{a.address_line1}, {a.locality}, {a.city} - {a.pincode}</div>
                  </label>
                ))}
              </div>
            )}
          </div>

          {/* Payment Method */}
          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
            <h2 className="font-extrabold text-base">2. Payment Method</h2>
            {authConfig?.dev_payment_mode && (
              <div className="p-2.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs">
                <b>Development Payment Mode:</b> Razorpay keys not set; online payments use server-verified test signatures.
              </div>
            )}
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs">
              {["UPI", "Debit Card", "Credit Card", "Net Banking", "Cash on Delivery"].map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setPaymentMethod(m)}
                  className={`p-3 rounded-xl border-2 font-bold text-left transition ${paymentMethod === m ? "border-emerald-600 bg-emerald-50 text-emerald-900" : "border-slate-200 text-slate-700"}`}
                >
                  {m}
                </button>
              ))}
            </div>
            <input placeholder="Delivery instructions (optional)" value={note} onChange={(e) => setNote(e.target.value)} className="w-full p-2.5 rounded-xl border border-slate-300 text-xs" />
          </div>
        </div>

        {/* Summary */}
        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4 h-fit">
          <h2 className="font-extrabold text-base">Order Summary</h2>
          <div className="flex gap-2">
            <input placeholder="Coupon (e.g. WELCOME50)" value={couponCode} onChange={(e) => setCouponCode(e.target.value.toUpperCase())} className="flex-1 px-3 py-2 rounded-xl border border-slate-300 text-xs font-bold" />
            <button onClick={applyCoupon} className="px-3.5 py-2 rounded-xl bg-slate-900 text-white text-xs font-bold">Apply</button>
          </div>
          <div className="space-y-2 text-xs border-t border-slate-100 pt-3">
            <div className="flex justify-between"><span>Items ({cart.item_count})</span><span>{formatINR(cart.subtotal)}</span></div>
            <div className="flex justify-between"><span>Delivery Fee</span><span>{cart.delivery_fee === 0 ? "FREE" : formatINR(cart.delivery_fee)}</span></div>
            {couponDiscount > 0 && <div className="flex justify-between text-emerald-700 font-bold"><span>Coupon Discount</span><span>−{formatINR(couponDiscount)}</span></div>}
            <div className="flex justify-between text-base font-extrabold pt-2 border-t border-slate-200">
              <span>Total Payable</span><span>{formatINR(finalTotal)}</span>
            </div>
          </div>
          <button disabled={busy || !selectedAddressId} onClick={placeOrder} className="w-full py-3.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:bg-slate-300 text-white font-extrabold text-sm">
            {busy ? "Processing..." : `Confirm & Pay ${formatINR(finalTotal)}`}
          </button>
        </div>
      </div>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
