import math, os, re, secrets
from functools import wraps
from flask import Flask, abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
import database

app = Flask(__name__)
keyfile = os.path.join(database.BASE, ".secret")
if not os.path.exists(keyfile):
    with open(keyfile, "w") as f: f.write(secrets.token_hex(32))
with open(keyfile) as f: app.secret_key = f.read()
app.config.update(MAX_CONTENT_LENGTH=2*1024*1024, SESSION_COOKIE_SAMESITE="Lax")
database.init()
STATUSES = ["Placed", "Shipped", "Delivered", "Cancelled"]

def run(sql, *a): return g.db.execute(sql, a)
def rows(sql, *a): return run(sql, *a).fetchall()
def one(sql, *a): return run(sql, *a).fetchone()

@app.before_request
def setup():
    g.db = database.connect()
    g.user = one("SELECT * FROM users WHERE id=?", session.get("uid"))
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST":
        token = request.headers.get("X-CSRF") or request.form.get("csrf")
        if token != session["csrf"]: abort(400)

@app.teardown_request
def close(_):
    if "db" in g: g.db.close()

def login_required(fn):
    @wraps(fn)
    def inner(*a, **k):
        if not g.user:
            flash("Please log in to continue.")
            return redirect(url_for("login"))
        return fn(*a, **k)
    return inner

def admin_required(fn):
    @wraps(fn)
    @login_required
    def inner(*a, **k):
        if not g.user["is_admin"]: abort(403)
        return fn(*a, **k)
    return inner

def person(form, password_required=True):
    name, email = form.get("name", "").strip(), form.get("email", "").strip().lower()
    pw = form.get("password", "")
    if not 2 <= len(name) <= 80: raise ValueError("Enter a name of 2 to 80 characters.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email): raise ValueError("Enter a valid email address.")
    if (password_required or pw) and len(pw) < 8: raise ValueError("Password needs at least 8 characters.")
    return name, email, pw

@app.route("/")
def index():
    q = "SELECT * FROM products "
    sections = [("New arrivals", rows(q+"ORDER BY id DESC LIMIT 4")),
                ("Trending collections", rows(q+"WHERE trending=1 LIMIT 4")),
                ("Featured products", rows(q+"WHERE featured=1 LIMIT 4"))]
    for n in ("Men", "Women"):
        sections.append((f"{n}’s clothing", rows(q+"WHERE category_id=(SELECT id FROM categories WHERE name=?) LIMIT 4", n)))
    return render_template("index.html", sections=sections, cats=rows("SELECT * FROM categories"))

@app.route("/products")
def products():
    where, a = ["name LIKE ?"], [f"%{request.args.get('q','').strip()}%"]
    for key, clause, kind in [("cat","category_id=?",int), ("min","price>=?",float), ("max","price<=?",float)]:
        v = request.args.get(key, type=kind)
        if v is not None:
            where.append(clause); a.append(v)
    w = " AND ".join(where)
    pages = max(1, math.ceil(one(f"SELECT COUNT(*) FROM products WHERE {w}", *a)[0] / 8))
    page = min(max(request.args.get("page", 1, type=int), 1), pages)
    items = rows(f"SELECT * FROM products WHERE {w} ORDER BY id DESC LIMIT 8 OFFSET ?", *a, (page-1)*8)
    args = {k: v for k, v in request.args.items() if k in ("q","cat","min","max")}
    return render_template("products.html", items=items, cats=rows("SELECT * FROM categories"), page=page, pages=pages, args=args, title="Shop")

@app.route("/product/<int:pid>")
def details(pid):
    p = one("SELECT * FROM products WHERE id=?", pid) or abort(404)
    return render_template("product_details.html", p=p)

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        try:
            name, email, pw = person(request.form)
            if pw != request.form.get("confirm"): raise ValueError("Passwords do not match.")
            with g.db: run("INSERT INTO users(name,email,password) VALUES(?,?,?)", name, email, generate_password_hash(pw))
            flash("Account created. Log in now.")
            return redirect(url_for("login"))
        except ValueError as e: flash(str(e))
        except database.sqlite3.IntegrityError: flash("That email is already registered.")
    return render_template("register.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        u = one("SELECT * FROM users WHERE email=?", request.form.get("email","").strip().lower())
        if u and check_password_hash(u["password"], request.form.get("password","")):
            session.clear(); session["uid"] = u["id"]
            return redirect(url_for("dashboard" if u["is_admin"] else "index"))
        flash("Wrong email or password.")
    return render_template("login.html")

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

@app.post("/cart/add/<int:pid>")
@login_required
def add_cart(pid):
    p = one("SELECT * FROM products WHERE id=?", pid) or abort(404)
    size, colour = request.form.get("size"), request.form.get("colour")
    qty = request.form.get("quantity", 1, type=int)
    have = one("SELECT COALESCE(SUM(quantity),0) FROM cart WHERE user_id=? AND product_id=?", g.user["id"], pid)[0]
    if size not in p["sizes"].split(",") or colour not in p["colours"].split(",") or qty < 1 or have+qty > p["stock"]:
        flash("Choose a valid size, colour and quantity within stock.")
        return redirect(url_for("details", pid=pid))
    with g.db:
        run("INSERT INTO cart(user_id,product_id,size,colour,quantity) VALUES(?,?,?,?,?) ON CONFLICT(user_id,product_id,size,colour) DO UPDATE SET quantity=quantity+excluded.quantity",
            g.user["id"], pid, size, colour, qty)
    flash("Added to cart.")
    return redirect(url_for("cart"))

def cart_items():
    return rows("SELECT c.*,p.name,p.price,p.stock,p.image FROM cart c JOIN products p ON p.id=c.product_id WHERE user_id=?", g.user["id"])

@app.route("/cart")
@login_required
def cart():
    items = cart_items()
    return render_template("cart.html", items=items, total=sum(i["price"]*i["quantity"] for i in items))

@app.post("/cart/<int:cid>")
@login_required
def update_cart(cid):
    qty = request.form.get("quantity", 0, type=int)
    with g.db:
        if "remove" in request.form:
            run("DELETE FROM cart WHERE id=? AND user_id=?", cid, g.user["id"])
        elif 0 < qty <= 100:
            run("UPDATE cart SET quantity=? WHERE id=? AND user_id=?", qty, cid, g.user["id"])
        else: flash("Quantity must be from 1 to 100.")
    return redirect(url_for("cart"))

@app.route("/checkout", methods=["GET","POST"])
@login_required
def checkout():
    items = cart_items()
    if not items: return redirect(url_for("cart"))
    total = sum(i["price"]*i["quantity"] for i in items)
    if request.method == "POST":
        address, phone = request.form.get("address","").strip(), request.form.get("phone","").strip()
        if not 10 <= len(address) <= 300 or not re.fullmatch(r"\+?\d{10,13}", phone):
            flash("Enter a full address and a 10 to 13 digit phone number.")
        else:
            try:
                with g.db:
                    oid = run("INSERT INTO orders(user_id,address,phone,total) VALUES(?,?,?,?)", g.user["id"], address, phone, total).lastrowid
                    for i in items:
                        if not run("UPDATE products SET stock=stock-? WHERE id=? AND stock>=?", i["quantity"], i["product_id"], i["quantity"]).rowcount:
                            raise ValueError(f"Not enough stock for {i['name']}. Update your cart.")
                        run("INSERT INTO order_items(order_id,product_id,name,size,colour,price,quantity) VALUES(?,?,?,?,?,?,?)",
                            oid, i["product_id"], i["name"], i["size"], i["colour"], i["price"], i["quantity"])
                    run("DELETE FROM cart WHERE user_id=?", g.user["id"])
                flash(f"Order #{oid} placed. Payment is cash on delivery.")
                return redirect(url_for("orders"))
            except ValueError as e:
                flash(str(e)); return redirect(url_for("cart"))
    return render_template("checkout.html", total=total)

@app.route("/orders")
@login_required
def orders():
    sql = "SELECT o.*,u.name FROM orders o JOIN users u ON u.id=o.user_id"
    data = rows(sql+" ORDER BY o.id DESC") if g.user["is_admin"] else rows(sql+" WHERE user_id=? ORDER BY o.id DESC", g.user["id"])
    lines = {o["id"]: rows("SELECT * FROM order_items WHERE order_id=?", o["id"]) for o in data}
    return render_template("orders.html", orders=data, lines=lines, statuses=STATUSES)

@app.post("/orders/<int:oid>")
@admin_required
def order_status(oid):
    new = request.form.get("status")
    o = one("SELECT * FROM orders WHERE id=?", oid) or abort(404)
    if new in STATUSES and o["status"] != "Cancelled":
        with g.db:
            if new == "Cancelled":
                for i in rows("SELECT * FROM order_items WHERE order_id=?", oid):
                    run("UPDATE products SET stock=stock+? WHERE id=?", i["quantity"], i["product_id"])
            run("UPDATE orders SET status=? WHERE id=?", new, oid)
    return redirect(url_for("orders"))

@app.route("/wishlist")
@login_required
def wishlist():
    items = rows("SELECT p.* FROM products p JOIN wishlist w ON w.product_id=p.id WHERE w.user_id=?", g.user["id"])
    return render_template("products.html", items=items, cats=None, pages=1, title="Wishlist")

@app.post("/wishlist/<int:pid>")
@login_required
def toggle_wish(pid):
    one("SELECT 1 FROM products WHERE id=?", pid) or abort(404)
    with g.db:
        if not run("DELETE FROM wishlist WHERE user_id=? AND product_id=?", g.user["id"], pid).rowcount:
            run("INSERT INTO wishlist VALUES(?,?)", g.user["id"], pid)
    return redirect(url_for("wishlist"))

def save_image(file):
    head = file.stream.read(12); file.stream.seek(0)
    ext = "png" if head.startswith(b"\x89PNG") else "jpg" if head.startswith(b"\xff\xd8\xff") else "webp" if head[8:12] == b"WEBP" else None
    if not ext: raise ValueError("Upload a PNG, JPG or WEBP image.")
    name = f"uploads/{secrets.token_hex(8)}.{ext}"
    file.save(os.path.join(app.static_folder, name))
    return name

@app.route("/manage", methods=["GET","POST"])
@app.route("/manage/<int:pid>", methods=["GET","POST"])
@admin_required
def manage(pid=None):
    p = (one("SELECT * FROM products WHERE id=?", pid) or abort(404)) if pid else None
    if request.method == "POST":
        f = request.form
        try:
            text = [f.get(k,"").strip() for k in ("name","description","sizes","colours")]
            text[2:] = [",".join(x.strip() for x in t.split(",") if x.strip()) for t in text[2:]]
            price, stock, cat = float(f["price"]), int(f["stock"]), int(f["category_id"])
            if not all(text) or not 0 < price <= 1000000 or not 0 <= stock <= 100000: raise ValueError("Check all fields, price and stock.")
            upload = request.files.get("image")
            image = save_image(upload) if upload and upload.filename else (p["image"] if p else None)
            if not image: raise ValueError("Add a product image.")
            vals = (*text, price, stock, cat, image, int("featured" in f), int("trending" in f))
            cols = "name,description,sizes,colours,price,stock,category_id,image,featured,trending"
            with g.db:
                if pid: run(f"UPDATE products SET {','.join(c+'=?' for c in cols.split(','))} WHERE id=?", *vals, pid)
                else: run(f"INSERT INTO products({cols}) VALUES(?,?,?,?,?,?,?,?,?,?)", *vals)
            flash("Product saved.")
            return redirect(url_for("manage"))
        except (ValueError, KeyError, database.sqlite3.IntegrityError) as e:
            flash(f"Could not save: {e}")
    return render_template("manage_products.html", p=p, items=rows("SELECT * FROM products ORDER BY id DESC"), cats=rows("SELECT * FROM categories"))

@app.post("/manage/delete/<int:pid>")
@admin_required
def delete_product(pid):
    with g.db: run("DELETE FROM products WHERE id=?", pid)
    flash("Product deleted.")
    return redirect(url_for("manage"))

@app.route("/customers", methods=["GET","POST"])
@app.route("/customers/<int:uid>", methods=["GET","POST"])
@admin_required
def customers(uid=None):
    u = (one("SELECT * FROM users WHERE id=? AND is_admin=0", uid) or abort(404)) if uid else None
    if request.method == "POST":
        try:
            name, email, pw = person(request.form, password_required=not uid)
            hashed = generate_password_hash(pw) if pw else u["password"]
            with g.db:
                if uid: run("UPDATE users SET name=?,email=?,password=? WHERE id=?", name, email, hashed, uid)
                else: run("INSERT INTO users(name,email,password) VALUES(?,?,?)", name, email, hashed)
            flash("Customer saved.")
            return redirect(url_for("customers"))
        except ValueError as e: flash(str(e))
        except database.sqlite3.IntegrityError: flash("That email is already registered.")
    return render_template("customers.html", u=u, people=rows("SELECT * FROM users WHERE is_admin=0 ORDER BY id DESC"))

@app.post("/customers/delete/<int:uid>")
@admin_required
def delete_customer(uid):
    try:
        with g.db: run("DELETE FROM users WHERE id=? AND is_admin=0", uid)
        flash("Customer deleted.")
    except database.sqlite3.IntegrityError: flash("Customers with order history cannot be deleted.")
    return redirect(url_for("customers"))

@app.route("/dashboard")
@admin_required
def dashboard():
    stats = [("Products", one("SELECT COUNT(*) FROM products")[0]),
             ("Customers", one("SELECT COUNT(*) FROM users WHERE is_admin=0")[0]),
             ("Orders", one("SELECT COUNT(*) FROM orders")[0]),
             ("Revenue", "₹{:,.0f}".format(one("SELECT COALESCE(SUM(total),0) FROM orders WHERE status!='Cancelled'")[0]))]
    sales = rows("SELECT i.name, SUM(i.quantity) units, SUM(i.price*i.quantity) amount FROM order_items i JOIN orders o ON o.id=i.order_id WHERE o.status!='Cancelled' GROUP BY i.name ORDER BY units DESC LIMIT 8")
    return render_template("dashboard.html", stats=stats, sales=sales, low=rows("SELECT * FROM products WHERE stock<=5"))

@app.route("/about")
def about(): return render_template("about.html")

@app.post("/chat")
def chat():
    m = str((request.get_json(silent=True) or {}).get("message","")).lower()
    faq = [(("ship","deliver"), "Track your order status on the Orders page."),
           (("return","exchange","refund"), "Email care@wearworld.com with your order number about returns."),
           (("pay",), "We currently accept cash on delivery."),
           (("size",), "Available sizes are listed on each product page."),
           (("order","track"), "Log in and open Orders to see your history and status."),
           (("contact","email"), "Write to care@wearworld.com.")]
    return jsonify(reply=next((r for keys, r in faq if any(k in m for k in keys)), "Ask me about delivery, returns, payment, sizes, orders or contact."))

if __name__ == "__main__":
    app.run()