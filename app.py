import sqlite3

from flask import Flask, abort, render_template, request

app = Flask(__name__)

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


if __name__ == "__main__":
    app.run(debug=True, port=5001)