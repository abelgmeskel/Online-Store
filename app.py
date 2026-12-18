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

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")

DB_FILE = "store.db"


def get_connection():
    connection = sqlite3.connect(DB_FILE)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    connection = get_connection()
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            price_cents INTEGER NOT NULL,
            stock INTEGER NOT NULL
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

    return render_template("cart.html", items=items, total=total)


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


if __name__ == "__main__":
    app.run(debug=True, port=5001)