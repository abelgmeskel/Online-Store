# Online Store

A working e-commerce website built with Python, Flask, and SQLite. Customers can browse and search products, fill a shopping cart, create an account, place orders, and review their order history. The shop owner has an admin page for adding products and editing prices and stock.

This is a learning project. Checkout is simulated and no real payments are taken.

## Features

**Customers**

- Browse products and search by name
- Product detail pages
- Shopping cart that is kept in the session, with quantity limits based on stock
- Registration and login with hashed passwords
- Checkout that saves an order, reduces stock, and empties the cart
- Order history and order detail pages

**Admin**

- Add products
- Edit a product's name, description, price, and stock
- Access limited to users with the admin role

## Technologies

- Python 3
- Flask (routes, sessions, templates)
- SQLite (built into Python through the `sqlite3` module)
- Jinja2 templates with template inheritance
- HTML

## How to Run

1. Clone the repository:

   ```
   git clone https://github.com/abelgmeskel/Online-Store.git
   cd Online-Store
   ```

2. Create and activate a virtual environment:

   ```
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. Install the dependencies:

   ```
   pip install -r requirements.txt
   ```

4. Set a secret key for signing sessions (recommended):

   ```
   export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
   ```

   If `SECRET_KEY` is not set, the app falls back to a development-only key. Never use the fallback on a real website.

5. Start the app:

   ```
   python app.py
   ```

6. Open http://127.0.0.1:5001 in your browser.

The database file `store.db` is created on the first run, with four sample products.

### Creating an admin account

There is no admin sign-up page on purpose. Register a normal account on the website, then promote it from the terminal:

```
sqlite3 store.db "UPDATE users SET is_admin = 1 WHERE email = 'you@example.com';"
```

Replace the email with the one you registered. An **Admin** link then appears in the page header.

## Database Design

| Table         | Purpose                     | Main columns                                                                   |
| ------------- | --------------------------- | ------------------------------------------------------------------------------ |
| `products`    | Items for sale              | `id`, `name`, `description`, `price_cents`, `stock`                            |
| `users`       | Customer and admin accounts | `id`, `email` (unique), `password_hash`, `is_admin`                            |
| `orders`      | One row per order           | `id`, `user_id`, `total_cents`, `created_at`                                   |
| `order_items` | The items inside each order | `id`, `order_id`, `product_id`, `product_name`, `unit_price_cents`, `quantity` |

Design choices:

- Prices are stored as whole cents, so there are no decimal rounding errors.
- Order items keep a copy of the product name and price at the time of purchase, so old orders stay correct after a price change.
- Foreign keys link orders to users and items to orders.

## Security Features

- Passwords are stored as salted scrypt hashes, never as plain text.
- All SQL uses parameterized queries, which protects against SQL injection.
- Jinja2 escapes user input in templates, which protects against cross-site scripting (XSS).
- The login form gives one generic error message, so it does not reveal which emails have accounts.
- Orders can only be viewed by the customer who placed them.
- Admin routes check the user's role on the server for every request.
- Checkout runs as a database transaction, and stock is reduced with a guarded update, so an order cannot be half saved or oversell an item.
- Data-changing actions use `POST`, and the session cookie uses `SameSite=Lax`.
- The cart stores only product IDs and quantities, and prices are always read from the database.
- Price and stock input from the admin page is validated on the server.

## Limitations

- Payments are simulated. A real store would use a payment provider such as Stripe.
- There are no CSRF tokens. `SameSite=Lax` blocks the simplest attacks, but a production site should add tokens.
- There is no rate limiting on login, so repeated password guessing is not slowed down.
- There is no email verification or password reset.
- The session cookie does not set the `Secure` flag, because the app runs over plain HTTP locally. A real deployment needs HTTPS.
- Flask's built-in server is for development only.
- Products cannot be deleted, to keep order history intact. Set the stock to 0 instead.
- Stock is only reduced at checkout, not reserved when an item is added to the cart.
- The cart belongs to the browser session, not to the user account.
- There are no product images and no pagination.

## Project Structure

```
Online-Store/
├── app.py                  # Flask routes, database code, and helpers
├── templates/
│   ├── base.html           # Shared page layout and navigation
│   ├── index.html          # Product list and search
│   ├── product.html        # Product detail page
│   ├── cart.html           # Shopping cart
│   ├── register.html       # Account registration
│   ├── login.html          # Login
│   ├── orders.html         # Order history
│   ├── order.html          # Order detail
│   ├── admin_products.html # Admin product list and add form
│   └── admin_edit.html     # Admin product edit form
├── requirements.txt        # Python dependencies
├── README.md               # Project documentation
└── .gitignore              # Files Git should not track
```

## What I Learned

- Building a multi-page Flask application with template inheritance
- Using sessions for a shopping cart
- Storing passwords safely with salted hashes
- Designing related database tables and writing `JOIN` and `GROUP BY` queries
- Using transactions to keep orders and stock consistent
- Protecting pages with roles and checking ownership of data
- Validating input on the server
- Thinking about security and documenting limitations honestly

## Author

Abel Gebremeskel
