from decimal import Decimal, InvalidOperation
from functools import wraps

import os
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
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            is_admin INTEGER NOT NULL DEFAULT 0
        )
        """
    )

    user_columns = [row["name"] for row in connection.execute("PRAGMA table_info(users)")]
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
    connection = get_connection()
    if query:
        products = connection.execute(
            "SELECT id, name, description, price_cents, stock FROM products "
            "WHERE name LIKE ? ORDER BY id",
            ("%" + query + "%",),
        ).fetchall()
    else:
        products = connection.execute(
            "SELECT id, name, description, price_cents, stock FROM products ORDER BY id"
        ).fetchall()
    connection.close()
    return render_template("index.html", products=products, query=query)


@app.route("/product/<int:product_id>")
def product_detail(product_id):
    connection = get_connection()
    product = connection.execute(
        "SELECT id, name, description, price_cents, stock FROM products WHERE id = ?",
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
    error = None
    form = {}

    if request.method == "POST":
        form = request.form
        name = request.form["name"].strip()
        description = request.form["description"].strip()
        price_cents = parse_price_to_cents(request.form["price"])
        stock = parse_stock(request.form["stock"])

        if not name or not description:
            error = "Name and description are required."
        elif price_cents is None:
            error = "Enter a valid price such as 4.99."
        elif stock is None:
            error = "Stock must be a whole number."
        else:
            connection = get_connection()
            connection.execute(
                "INSERT INTO products (name, description, price_cents, stock) "
                "VALUES (?, ?, ?, ?)",
                (name, description, price_cents, stock),
            )
            connection.commit()
            connection.close()
            return redirect(url_for("admin_products"))

    connection = get_connection()
    products = connection.execute(
        "SELECT id, name, price_cents, stock FROM products ORDER BY id"
    ).fetchall()
    connection.close()
    return render_template(
        "admin_products.html", products=products, error=error, form=form
    )


@app.route("/admin/product/<int:product_id>", methods=["GET", "POST"])
@admin_required
def admin_edit_product(product_id):
    connection = get_connection()
    product = connection.execute(
        "SELECT id, name, description, price_cents, stock FROM products WHERE id = ?",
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
    }

    if request.method == "POST":
        values = {
            "name": request.form["name"].strip(),
            "description": request.form["description"].strip(),
            "price": request.form["price"].strip(),
            "stock": request.form["stock"].strip(),
        }
        price_cents = parse_price_to_cents(values["price"])
        stock = parse_stock(values["stock"])

        if not values["name"] or not values["description"]:
            error = "Name and description are required."
        elif price_cents is None:
            error = "Enter a valid price such as 4.99."
        elif stock is None:
            error = "Stock must be a whole number."
        else:
            connection.execute(
                "UPDATE products SET name = ?, description = ?, price_cents = ?, "
                "stock = ? WHERE id = ?",
                (values["name"], values["description"], price_cents, stock, product_id),
            )
            connection.commit()
            connection.close()
            return redirect(url_for("admin_products"))

    connection.close()
    return render_template(
        "admin_edit.html", product=product, values=values, error=error
    )


if __name__ == "__main__":
    app.run(debug=True, port=5001)