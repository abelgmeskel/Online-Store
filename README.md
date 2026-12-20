# Online Store

A working e-commerce website built with Python, Flask, and SQLite. Customers can browse products by category, search, fill a shopping cart, create an account, place orders, and review their order history. The shop owner has an admin page for managing products, categories, prices, stock, and product images.

This is a learning project. Checkout is simulated and no real payments are taken.

## Features

**Customers**

- Browse products as cards with pictures, with a responsive layout that works on phones
- Search by name and filter by category
- Product detail pages
- Shopping cart that is kept in the session, with quantity limits based on stock
- Registration and login with hashed passwords
- Checkout that saves an order, reduces stock, and empties the cart
- Order history and order detail pages

**Admin**

- Add products with a category and a picture
- Edit a product's name, description, price, stock, category, and picture
- Access limited to users with the admin role

## Versions

- **v2 (current):** stylesheet and card layout, product categories with a filter, and product image uploads. Databases from v1 are upgraded automatically when the app starts.
- **v1.0:** the first complete version with products, cart, accounts, orders, and the admin page. It is kept as the `v1.0` tag in this repository.

## Technologies

- Python 3
- Flask (routes, sessions, templates)
- SQLite (built into Python through the `sqlite3` module)
- Jinja2 templates with template inheritance
- HTML and CSS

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

On the first run the app creates the database file `store.db` with three categories and four sample products. It also creates the folder `static/uploads` for product pictures.

### Creating an admin account

There is no admin sign-up page on purpose. Register a normal account on the website, then promote it from the terminal:

```
sqlite3 store.db "UPDATE users SET is_admin = 1 WHERE email = 'you@example.com';"
```

Replace the email with the one you registered. An **Admin** link then appears in the page header.

### Adding a category

Categories are managed in the database. To add one:

```
sqlite3 store.db "INSERT INTO categories (name) VALUES ('Home');"
```

It then appears in the category filter and in the admin forms.

## Database Design

| Table         | Purpose                     | Main columns                                                                   |
| ------------- | --------------------------- | ------------------------------------------------------------------------------ |
| `categories`  | Product categories          | `id`, `name` (unique)                                                          |
| `products`    | Items for sale              | `id`, `name`, `description`, `price_cents`, `stock`, `category_id`, `image`    |
| `users`       | Customer and admin accounts | `id`, `email` (unique), `password_hash`, `is_admin`                            |
| `orders`      | One row per order           | `id`, `user_id`, `total_cents`, `created_at`                                   |
| `order_items` | The items inside each order | `id`, `order_id`, `product_id`, `product_name`, `unit_price_cents`, `quantity` |

Design choices:

- Prices are stored as whole cents, so there are no decimal rounding errors.
- Order items keep a copy of the product name and price at the time of purchase, so old orders stay correct after a price change.
- Foreign keys link products to categories, orders to users, and items to orders.
- The `image` column holds only a random file name. The picture itself is a file in `static/uploads/`.
- New columns are added to existing databases with small migrations that run at startup.

## Security Features

- Passwords are stored as salted scrypt hashes, never as plain text.
- All SQL uses parameterized queries, which protects against SQL injection. Queries that combine a search term and a category are built from fixed text, and visitor input is only passed as parameters.
- Jinja2 escapes user input in templates, which protects against cross-site scripting (XSS).
- The login form gives one generic error message, so it does not reveal which emails have accounts.
- Orders can only be viewed by the customer who placed them.
- Admin routes check the user's role on the server for every request.
- Checkout runs as a database transaction, and stock is reduced with a guarded update, so an order cannot be half saved or oversell an item.
- Data-changing actions use `POST`, and the session cookie uses `SameSite=Lax`.
- The cart stores only product IDs and quantities, and prices are always read from the database.
- Price, stock, and category input from the admin page is validated on the server, including values that were not offered in the form.
- Image uploads are limited to 2 MB, and the file type is checked from the file's first bytes (JPEG, PNG, or WebP), not from its name.
- Uploaded files are saved under random names with an extension chosen by the server, so the original file name is never used.
- Replaced pictures are deleted from disk.
- Every response carries `X-Content-Type-Options: nosniff`.
- Uploaded files and the database are excluded from Git.

## Limitations

- Payments are simulated. A real store would use a payment provider such as Stripe.
- There are no CSRF tokens. `SameSite=Lax` blocks the simplest attacks, but a production site should add tokens.
- There is no rate limiting on login, so repeated password guessing is not slowed down.
- There is no email verification or password reset.
- The session cookie does not set the `Secure` flag, because the app runs over plain HTTP locally. A real deployment needs HTTPS.
- Flask's built-in server is for development only.
- Uploaded images are checked by their first bytes only. A production site should also re-encode images with a library such as Pillow, and store them outside the application folder or on a storage service.
- Uploaded pictures are stored on the local disk and are not backed up.
- Categories cannot be created or renamed from the admin page.
- Products cannot be deleted, to keep order history intact. Set the stock to 0 instead.
- Stock is only reduced at checkout, not reserved when an item is added to the cart.
- The cart belongs to the browser session, not to the user account.
- There is no pagination.

## Project Structure

```
Online-Store/
├── app.py                  # Flask routes, database code, and helpers
├── static/
│   ├── style.css           # Stylesheet
│   └── uploads/            # Product pictures (created at runtime, not in Git)
├── templates/
│   ├── base.html           # Shared page layout and navigation
│   ├── index.html          # Product list, search, and category filter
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
- Styling a site with CSS, including a responsive grid layout
- Using sessions for a shopping cart
- Storing passwords safely with salted hashes
- Designing related database tables and writing `JOIN` and `GROUP BY` queries
- Changing an existing database with migrations
- Using transactions to keep orders and stock consistent
- Protecting pages with roles and checking ownership of data
- Validating input on the server, including values a browser should never send
- Accepting file uploads safely
- Using Git tags and branches to keep a working version while building a new one
- Thinking about security and documenting limitations honestly

## Author

Abel Gebremeskel
