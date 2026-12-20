from decimal import Decimal, InvalidOperation
from functools import wraps

import os
import secrets
import sqlite3

from flask import (
    Flask,
    abort,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

UPLOAD_DIR = os.path.join(app.root_path, "static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


@app.after_request
def add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

DB_FILE = "store.db"


def get_connection():
    connection = sqlite3.connect(DB_FILE)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db():
    connection = get_connection()

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        )
        """
    )

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            price_cents INTEGER NOT NULL,
            stock INTEGER NOT NULL,
            category_id INTEGER REFERENCES categories (id),
            image TEXT
        )
        """
    )

    product_columns = [
        row["name"] for row in connection.execute("PRAGMA table_info(products)")
    ]
    if "category_id" not in product_columns:
        connection.execute(
            "ALTER TABLE products ADD COLUMN category_id INTEGER REFERENCES categories (id)"
        )

    if "image" not in product_columns:
        connection.execute("ALTER TABLE products ADD COLUMN image TEXT")

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            is_admin INTEGER NOT NULL DEFAULT 0
        )
        """
    )

    user_columns = [
        row["name"] for row in connection.execute("PRAGMA table_info(users)")
    ]
    if "is_admin" not in user_columns:
        connection.execute(
            "ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0"
        )

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            total_cents INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            product_name TEXT NOT NULL,
            unit_price_cents INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            FOREIGN KEY (order_id) REFERENCES orders (id),
            FOREIGN KEY (product_id) REFERENCES products (id)
        )
        """
    )

    count = connection.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if count == 0:
        sample_products = [
            ("Notebook", "A5 notebook with 120 ruled pages", 499, 50),
            ("Ballpoint Pens (10 pack)", "Blue ink, smooth writing", 350, 100),
            ("Backpack", "Water-resistant backpack with laptop pocket", 3999, 15),
            ("USB Flash Drive 32GB", "Compact USB 3.0 flash drive", 899, 0),
        ]
        connection.executemany(
            "INSERT INTO products (name, description, price_cents, stock) "
            "VALUES (?, ?, ?, ?)",
            sample_products,
        )

    category_count = connection.execute("SELECT COUNT(*) FROM categories").fetchone()[0]
    if category_count == 0:
        connection.executemany(
            "INSERT INTO categories (name) VALUES (?)",
            [("Stationery",), ("Bags",), ("Electronics",)],
        )
        assignments = [
            ("Stationery", "Notebook"),
            ("Stationery", "Ballpoint Pens (10 pack)"),
            ("Bags", "Backpack"),
            ("Electronics", "USB Flash Drive 32GB"),
            ("Electronics", "Desk Lamp"),
        ]
        for category_name, product_name in assignments:
            connection.execute(
                "UPDATE products SET category_id = "
                "(SELECT id FROM categories WHERE name = ?) "
                "WHERE name = ? AND category_id IS NULL",
                (category_name, product_name),
            )

    connection.commit()
    connection.close()


init_db()


@app.template_filter("money")
def money(cents):
    return "${:,.2f}".format(cents / 100)


def get_cart():
    return session.get("cart", {})


@app.context_processor
def inject_cart_count():
    return {"cart_count": sum(get_cart().values())}


def get_current_user():
    user_id = session.get("user_id")
    if user_id is None:
        return None
    connection = get_connection()
    user = connection.execute(
        "SELECT id, email, is_admin FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    connection.close()
    return user


@app.context_processor
def inject_current_user():
    return {"current_user": get_current_user()}

def parse_price_to_cents(text):
    try:
        price = Decimal(text.strip())
        if price < 0 or price > Decimal("1000000"):
            return None
        if price != price.quantize(Decimal("0.01")):
            return None
        return int(price * 100)
    except InvalidOperation:
        return None


def parse_stock(text):
    text = text.strip()
    if text.isascii() and text.isdigit() and len(text) <= 6:
        return int(text)
    return None


def parse_category(connection, text):
    text = text.strip()
    if text == "":
        return True, None
    if text.isascii() and text.isdigit() and len(text) <= 6:
        row = connection.execute(
            "SELECT id FROM categories WHERE id = ?", (int(text),)
        ).fetchone()
        if row is not None:
            return True, row["id"]
    return False, None


def detect_image_type(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def read_image(file_storage):
    if file_storage is None or file_storage.filename == "":
        return True, None, None
    data = file_storage.read()
    extension = detect_image_type(data)
    if extension is None:
        return False, None, None
    return True, data, extension


def store_image(data, extension):
    if data is None:
        return None
    filename = secrets.token_hex(16) + "." + extension
    with open(os.path.join(UPLOAD_DIR, filename), "wb") as output:
        output.write(data)
    return filename


def delete_image(filename):
    if not filename:
        return
    try:
        os.remove(os.path.join(UPLOAD_DIR, os.path.basename(filename)))
    except FileNotFoundError:
        pass


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if user is None:
            return redirect(url_for("login"))
        if not user["is_admin"]:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


@app.route("/")
def home():
    query = request.args.get("q", "").strip()
    category_text = request.args.get("category", "")
    category_id = None
    if category_text.isascii() and category_text.isdigit() and len(category_text) <= 6:
        category_id = int(category_text)

    sql = (
        "SELECT p.id, p.name, p.description, p.price_cents, p.stock, p.image, "
        "c.name AS category_name "
        "FROM products p LEFT JOIN categories c ON c.id = p.category_id "
        "WHERE 1 = 1"
    )
    params = []
    if query:
        sql += " AND p.name LIKE ?"
        params.append("%" + query + "%")
    if category_id is not None:
        sql += " AND p.category_id = ?"
        params.append(category_id)
    sql += " ORDER BY p.id"

    connection = get_connection()
    products = connection.execute(sql, params).fetchall()
    categories = connection.execute(
        "SELECT id, name FROM categories ORDER BY name"
    ).fetchall()
    connection.close()
    return render_template(
        "index.html",
        products=products,
        categories=categories,
        query=query,
        selected_category=category_id,
    )


@app.route("/product/<int:product_id>")
def product_detail(product_id):
    connection = get_connection()
    product = connection.execute(
        "SELECT p.id, p.name, p.description, p.price_cents, p.stock, p.image, "
        "c.name AS category_name "
        "FROM products p LEFT JOIN categories c ON c.id = p.category_id "
        "WHERE p.id = ?",
        (product_id,),
    ).fetchone()
    connection.close()
    if product is None:
        abort(404)
    return render_template("product.html", product=product)


@app.route("/cart")
def view_cart():
    cart = get_cart()
    items = []
    total = 0
    error = session.pop("cart_error", None)

    if cart:
        connection = get_connection()
        for key, quantity in cart.items():
            product = connection.execute(
                "SELECT id, name, price_cents FROM products WHERE id = ?",
                (int(key),),
            ).fetchone()
            if product is not None:
                line_total = product["price_cents"] * quantity
                items.append(
                    {
                        "id": product["id"],
                        "name": product["name"],
                        "price_cents": product["price_cents"],
                        "quantity": quantity,
                        "line_total": line_total,
                    }
                )
                total += line_total
        connection.close()

    return render_template("cart.html", items=items, total=total, error=error)


@app.route("/cart/add/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):
    connection = get_connection()
    product = connection.execute(
        "SELECT id, stock FROM products WHERE id = ?", (product_id,)
    ).fetchone()
    connection.close()
    if product is None:
        abort(404)

    cart = get_cart()
    key = str(product_id)
    current = cart.get(key, 0)
    if current < product["stock"]:
        cart[key] = current + 1
        session["cart"] = cart
    return redirect(url_for("view_cart"))


@app.route("/cart/remove/<int:product_id>", methods=["POST"])
def remove_from_cart(product_id):
    cart = get_cart()
    cart.pop(str(product_id), None)
    session["cart"] = cart
    return redirect(url_for("view_cart"))


@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        confirm = request.form["confirm"]

        if "@" not in email or len(email) < 3:
            error = "Please enter a valid email address."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif password != confirm:
            error = "Passwords do not match."
        else:
            connection = get_connection()
            try:
                cursor = connection.execute(
                    "INSERT INTO users (email, password_hash) VALUES (?, ?)",
                    (email, generate_password_hash(password)),
                )
                connection.commit()
                session["user_id"] = cursor.lastrowid
                return redirect(url_for("home"))
            except sqlite3.IntegrityError:
                error = "An account with that email already exists."
            finally:
                connection.close()

    return render_template("register.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        connection = get_connection()
        user = connection.execute(
            "SELECT id, password_hash FROM users WHERE email = ?", (email,)
        ).fetchone()
        connection.close()

        if user is not None and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            return redirect(url_for("home"))
        error = "Invalid email or password."

    return render_template("login.html", error=error)


@app.route("/logout", methods=["POST"])
def logout():
    session.pop("user_id", None)
    return redirect(url_for("home"))


@app.route("/checkout", methods=["POST"])
def checkout():
    user = get_current_user()
    if user is None:
        return redirect(url_for("login"))

    cart = get_cart()
    if not cart:
        return redirect(url_for("view_cart"))

    connection = get_connection()
    try:
        with connection:
            lines = []
            total = 0
            for key, quantity in cart.items():
                product = connection.execute(
                    "SELECT id, name, price_cents FROM products WHERE id = ?",
                    (int(key),),
                ).fetchone()
                if product is None:
                    raise ValueError("A product in your cart is no longer available.")

                updated = connection.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                    (quantity, product["id"], quantity),
                )
                if updated.rowcount == 0:
                    raise ValueError("Not enough stock for " + product["name"] + ".")

                lines.append(
                    (product["id"], product["name"], product["price_cents"], quantity)
                )
                total += product["price_cents"] * quantity

            cursor = connection.execute(
                "INSERT INTO orders (user_id, total_cents) VALUES (?, ?)",
                (user["id"], total),
            )
            order_id = cursor.lastrowid
            connection.executemany(
                "INSERT INTO order_items "
                "(order_id, product_id, product_name, unit_price_cents, quantity) "
                "VALUES (?, ?, ?, ?, ?)",
                [(order_id, *line) for line in lines],
            )
    except ValueError as error:
        session["cart_error"] = str(error)
        return redirect(url_for("view_cart"))
    finally:
        connection.close()

    session.pop("cart", None)
    return redirect(url_for("order_detail", order_id=order_id))


@app.route("/orders")
def order_history():
    user = get_current_user()
    if user is None:
        return redirect(url_for("login"))

    connection = get_connection()
    orders = connection.execute(
        "SELECT o.id, o.total_cents, o.created_at, "
        "COALESCE(SUM(oi.quantity), 0) AS item_count "
        "FROM orders o "
        "LEFT JOIN order_items oi ON oi.order_id = o.id "
        "WHERE o.user_id = ? "
        "GROUP BY o.id "
        "ORDER BY o.id DESC",
        (user["id"],),
    ).fetchall()
    connection.close()
    return render_template("orders.html", orders=orders)


@app.route("/orders/<int:order_id>")
def order_detail(order_id):
    user = get_current_user()
    if user is None:
        return redirect(url_for("login"))

    connection = get_connection()
    order = connection.execute(
        "SELECT id, total_cents, created_at FROM orders WHERE id = ? AND user_id = ?",
        (order_id, user["id"]),
    ).fetchone()
    if order is None:
        connection.close()
        abort(404)

    items = connection.execute(
        "SELECT product_name, unit_price_cents, quantity FROM order_items "
        "WHERE order_id = ? ORDER BY id",
        (order_id,),
    ).fetchall()
    connection.close()
    return render_template("order.html", order=order, items=items)


@app.route("/admin", methods=["GET", "POST"])
@admin_required
def admin_products():
    connection = get_connection()
    error = None
    form = {}

    if request.method == "POST":
        form = request.form
        name = request.form["name"].strip()
        description = request.form["description"].strip()
        price_cents = parse_price_to_cents(request.form["price"])
        stock = parse_stock(request.form["stock"])
        category_ok, category_id = parse_category(
            connection, request.form.get("category", "")
        )
        image_ok, image_data, image_extension = read_image(request.files.get("image"))

        if not name or not description:
            error = "Name and description are required."
        elif price_cents is None:
            error = "Enter a valid price such as 4.99."
        elif stock is None:
            error = "Stock must be a whole number."
        elif not category_ok:
            error = "Choose a valid category."
        elif not image_ok:
            error = "The image must be a JPEG, PNG, or WebP file."
        else:
            image_name = store_image(image_data, image_extension)
            connection.execute(
                "INSERT INTO products "
                "(name, description, price_cents, stock, category_id, image) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (name, description, price_cents, stock, category_id, image_name),
            )
            connection.commit()
            connection.close()
            return redirect(url_for("admin_products"))

    products = connection.execute(
        "SELECT p.id, p.name, p.price_cents, p.stock, c.name AS category_name "
        "FROM products p LEFT JOIN categories c ON c.id = p.category_id "
        "ORDER BY p.id"
    ).fetchall()
    categories = connection.execute(
        "SELECT id, name FROM categories ORDER BY name"
    ).fetchall()
    connection.close()
    return render_template(
        "admin_products.html",
        products=products,
        categories=categories,
        error=error,
        form=form,
    )

@app.route("/admin/product/<int:product_id>", methods=["GET", "POST"])
@admin_required
def admin_edit_product(product_id):
    connection = get_connection()
    product = connection.execute(
        "SELECT id, name, description, price_cents, stock, category_id, image "
        "FROM products WHERE id = ?",
        (product_id,),
    ).fetchone()
    if product is None:
        connection.close()
        abort(404)

    error = None
    values = {
        "name": product["name"],
        "description": product["description"],
        "price": "{:.2f}".format(product["price_cents"] / 100),
        "stock": str(product["stock"]),
        "category": "" if product["category_id"] is None else str(product["category_id"]),
    }

    if request.method == "POST":
        values = {
            "name": request.form["name"].strip(),
            "description": request.form["description"].strip(),
            "price": request.form["price"].strip(),
            "stock": request.form["stock"].strip(),
            "category": request.form.get("category", "").strip(),
        }
        price_cents = parse_price_to_cents(values["price"])
        stock = parse_stock(values["stock"])
        category_ok, category_id = parse_category(connection, values["category"])
        image_ok, image_data, image_extension = read_image(request.files.get("image"))

        if not values["name"] or not values["description"]:
            error = "Name and description are required."
        elif price_cents is None:
            error = "Enter a valid price such as 4.99."
        elif stock is None:
            error = "Stock must be a whole number."
        elif not category_ok:
            error = "Choose a valid category."
        elif not image_ok:
            error = "The image must be a JPEG, PNG, or WebP file."
        else:
            new_image = store_image(image_data, image_extension)
            connection.execute(
                "UPDATE products SET name = ?, description = ?, price_cents = ?, "
                "stock = ?, category_id = ?, image = ? WHERE id = ?",
                (
                    values["name"],
                    values["description"],
                    price_cents,
                    stock,
                    category_id,
                    new_image or product["image"],
                    product_id,
                ),
            )
            connection.commit()
            connection.close()
            if new_image:
                delete_image(product["image"])
            return redirect(url_for("admin_products"))

    categories = connection.execute(
        "SELECT id, name FROM categories ORDER BY name"
    ).fetchall()
    connection.close()
    return render_template(
        "admin_edit.html",
        product=product,
        values=values,
        categories=categories,
        error=error,
    )


if __name__ == "__main__":
    app.run(debug=True, port=5001)