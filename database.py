import os, secrets, sqlite3
from werkzeug.security import generate_password_hash
BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "db.sqlite")
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
 password TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
 price REAL NOT NULL CHECK(price>0), stock INTEGER NOT NULL CHECK(stock>=0), sizes TEXT, colours TEXT, image TEXT,
 category_id INTEGER NOT NULL REFERENCES categories(id), featured INTEGER DEFAULT 0, trending INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS cart(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE, size TEXT, colour TEXT,
 quantity INTEGER NOT NULL CHECK(quantity>0), UNIQUE(user_id,product_id,size,colour));
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 address TEXT, phone TEXT, total REAL, status TEXT DEFAULT 'Placed', created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS order_items(id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
 product_id INTEGER REFERENCES products(id) ON DELETE SET NULL, name TEXT, size TEXT, colour TEXT, price REAL, quantity INTEGER);
CREATE TABLE IF NOT EXISTS wishlist(user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
 product_id INTEGER REFERENCES products(id) ON DELETE CASCADE, PRIMARY KEY(user_id,product_id));
"""
SHIRT = "M130 90L180 70Q200 100 220 70L270 90L330 170L285 200L270 180V420H130V180L115 200L70 170Z"
DRESS = "M165 70Q200 105 235 70L245 180L320 430H80L155 180Z"

def connect():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def init():
    for folder in ("images", "uploads"):
        os.makedirs(os.path.join(BASE, "static", folder), exist_ok=True)
    c = connect()
    c.executescript(SCHEMA)
    with c:
        if not c.execute("SELECT 1 FROM users WHERE is_admin=1").fetchone():
            pw = os.environ.get("ADMIN_PASSWORD") or secrets.token_urlsafe(9)
            c.execute("INSERT INTO users(name,email,password,is_admin) VALUES('Admin','admin@wearworld.com',?,1)",
                      (generate_password_hash(pw),))
            print(f"\nADMIN LOGIN: admin@wearworld.com  PASSWORD: {pw}  (shown once)\n")
        if not c.execute("SELECT 1 FROM categories").fetchone():
            c.executemany("INSERT INTO categories(name) VALUES(?)", [("Men",), ("Women",), ("Accessories",)])
            seed = [("Oxford Shirt",1499,1), ("Black Overshirt",2299,1), ("Essential Tee",699,1), ("Tailored Polo",1199,1),
                    ("Column Dress",2799,2), ("Wrap Dress",2499,2), ("Silk Blouse",1899,2), ("Evening Gown",4999,2),
                    ("Canvas Tote",899,3), ("Leather Belt",999,3)]
            for i, (name, price, cat) in enumerate(seed, 1):
                if cat == 3:
                    shape = "M90 200H310V400H90Z M140 200Q140 90 200 90T260 200H235Q235 120 200 120T165 200Z" if "Tote" in name else "M40 220H360V280H40Z M240 205H320V295H240Z"
                else:
                    shape = DRESS if "Dress" in name or "Gown" in name else SHIRT
                with open(os.path.join(BASE, "static", "images", f"{i}.svg"), "w") as f:
                    f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 500"><rect width="400" height="500" fill="#eee"/><path d="{shape}" fill="#{"111" if i%2 else "666"}"/></svg>')
                c.execute("INSERT INTO products(name,description,price,stock,sizes,colours,image,category_id,featured,trending) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (name, f"{name}, a clean everyday piece with a considered fit.", price, 3 if i%4==0 else 20,
                     "One size" if cat==3 else "S,M,L,XL", "Black,White", f"images/{i}.svg", cat, i%3==0, i%2==0))
    c.close()

if __name__ == "__main__":
    init()