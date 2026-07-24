from flask import redirect, render_template, request, session, url_for

from database import get_db_connection
from utils import get_store_context


def register_shop_routes(app):
    @app.route("/")
    def home():
        return render_template(
            "home.html",
            page_title="GlowCare",
            show_full_landing=True,
            **get_store_context(),
        )

    @app.route("/products")
    def products():
        return render_template(
            "home.html",
            page_title="Products",
            show_full_landing=False,
            **get_store_context(),
        )

    @app.route("/products/<int:product_id>")
    def product_details(product_id):
        connection = get_db_connection()
        product = connection.execute(
            """
            SELECT id, name, price, category, skin_type, description, image, stock
            FROM products
            WHERE id = ?
            """,
            (product_id,),
        ).fetchone()
        connection.close()

        if product is None:
            return render_template("product_not_found.html"), 404

        return render_template(
            "product_details.html",
            product=product,
        )

    @app.route("/cart/add", methods=["POST"])
    def add_to_cart():
        user_id = session.get("user_id")
        product_id = request.form.get("product_id", "").strip()
        quantity = request.form.get("quantity", "1").strip()

        if not user_id or not product_id:
            return redirect(url_for("login"))

        connection = get_db_connection()
        user = connection.execute(
            "SELECT id FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        product = connection.execute(
            "SELECT id, stock FROM products WHERE id = ?",
            (product_id,),
        ).fetchone()

        if user is None or product is None:
            connection.close()
            return redirect(url_for("products"))
        if product["stock"] <= 0:
            connection.close()
            return redirect(request.referrer or url_for("products"))

        existing_item = connection.execute(
            """
            SELECT id, quantity
            FROM cart
            WHERE user_id = ? AND product_id = ?
            """,
            (user_id, product_id),
        ).fetchone()

        try:
            quantity_value = max(1, int(quantity))
        except ValueError:
            quantity_value = 1

        if existing_item:
            next_quantity = min(
                existing_item["quantity"] + quantity_value,
                product["stock"],
            )
            connection.execute(
                """
                UPDATE cart
                SET quantity = ?
                WHERE id = ?
                """,
                (next_quantity, existing_item["id"]),
            )
        else:
            connection.execute(
                """
                INSERT INTO cart (user_id, product_id, quantity)
                VALUES (?, ?, ?)
                """,
                (user_id, product_id, min(quantity_value, product["stock"])),
            )

        connection.commit()
        connection.close()
        next_url = request.referrer or url_for("products")
        return redirect(next_url)

    @app.route("/cart")
    def view_cart():
        user_id = session.get("user_id")

        if not user_id:
            return render_template(
                "cart.html",
                cart_items=[],
                total=0,
                user=None,
            )
        connection = get_db_connection()
        user = connection.execute(
            "SELECT id, name, email FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        cart_items = connection.execute(
            """
            SELECT cart.id, cart.quantity, products.name, products.price, products.image, products.stock
            FROM cart
            JOIN products ON cart.product_id = products.id
            WHERE cart.user_id = ?
            ORDER BY cart.id DESC
            """,
            (user_id,),
        ).fetchall()
        connection.close()

        total = sum(item["price"] * item["quantity"] for item in cart_items)

        return render_template(
            "cart.html",
            cart_items=cart_items,
            total=total,
            user=user,
        )

    @app.route("/cart/<int:cart_id>/update", methods=["POST"])
    def update_cart_quantity(cart_id):
        user_id = session.get("user_id")
        quantity = request.form.get("quantity", "1").strip()

        try:
            quantity_value = max(1, int(quantity))
        except ValueError:
            quantity_value = 1

        connection = get_db_connection()
        product = connection.execute(
            """
            SELECT products.stock
            FROM cart
            JOIN products ON cart.product_id = products.id
            WHERE cart.id = ? AND cart.user_id = ?
            """,
            (cart_id, user_id),
        ).fetchone()

        if product is None:
            connection.close()
            return redirect(url_for("view_cart"))

        connection.execute(
            """
            UPDATE cart
            SET quantity = ?
            WHERE id = ? AND user_id = ?
            """,
            (max(1, min(quantity_value, product["stock"])), cart_id, user_id),
        )
        connection.commit()
        connection.close()
        return redirect(url_for("view_cart"))

    @app.route("/cart/remove/<int:cart_id>", methods=["POST"])
    def remove_from_cart(cart_id):
        user_id = session.get("user_id")

        connection = get_db_connection()
        connection.execute(
            "DELETE FROM cart WHERE id = ? AND user_id = ?",
            (cart_id, user_id),
        )
        connection.commit()
        connection.close()
        return redirect(url_for("view_cart"))

    @app.route("/checkout", methods=["GET", "POST"])
    def checkout():
        user_id = session.get("user_id")

        if not user_id:
            return redirect(url_for("login"))

        connection = get_db_connection()
        cart_items = connection.execute(
            """
            SELECT cart.product_id, cart.quantity, products.price, products.name,
                   products.image, products.stock
            FROM cart
            JOIN products ON cart.product_id = products.id
            WHERE cart.user_id = ?
            """,
            (user_id,),
        ).fetchall()

        user = connection.execute(
            "SELECT id, name, email FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        total = sum(item["price"] * item["quantity"] for item in cart_items)

        if not cart_items:
            connection.close()
            return redirect(url_for("view_cart"))

        if request.method == "GET":
            connection.close()
            return render_template(
                "checkout.html",
                cart_items=cart_items,
                total=total,
                user=user,
            )

        customer_name = request.form.get("customer_name", "").strip()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        payment_method = request.form.get("payment_method", "").strip()

        if not customer_name or not phone or not address or not payment_method:
            connection.close()
            return render_template(
                "checkout.html",
                cart_items=cart_items,
                total=total,
                user=user,
                message="Please fill in all checkout details.",
                message_type="error",
            )

        unavailable_items = [
            item for item in cart_items if item["stock"] < item["quantity"]
        ]
        if unavailable_items:
            connection.close()
            return render_template(
                "checkout.html",
                cart_items=cart_items,
                total=total,
                user=user,
                message="Some products do not have enough stock. Please update your cart.",
                message_type="error",
            )

        cursor = connection.execute(
            """
            INSERT INTO orders (user_id, total, customer_name, phone, address, payment_method, status)
            VALUES (?, ?, ?, ?, ?, ?, 'pending')
            """,
            (user_id, total, customer_name, phone, address, payment_method),
        )
        order_id = cursor.lastrowid

        connection.executemany(
            """
            INSERT INTO order_items (order_id, product_id, quantity, price)
            VALUES (?, ?, ?, ?)
            """,
            [
                (order_id, item["product_id"], item["quantity"], item["price"])
                for item in cart_items
            ],
        )
        connection.executemany(
            """
            UPDATE products
            SET stock = stock - ?
            WHERE id = ?
            """,
            [(item["quantity"], item["product_id"]) for item in cart_items],
        )
        connection.execute("DELETE FROM cart WHERE user_id = ?", (user_id,))
        connection.commit()
        connection.close()

        return redirect(url_for("order_success", order_id=order_id))

    @app.route("/orders/<int:order_id>/success")
    def order_success(order_id):
        user_id = session.get("user_id")

        if not user_id:
            return redirect(url_for("login"))

        connection = get_db_connection()
        order = connection.execute(
            """
            SELECT id, total, status, created_at, customer_name, phone, address, payment_method
            FROM orders
            WHERE id = ? AND user_id = ?
            """,
            (order_id, user_id),
        ).fetchone()
        order_items = connection.execute(
            """
            SELECT order_items.quantity, order_items.price, products.name, products.image
            FROM order_items
            JOIN products ON order_items.product_id = products.id
            WHERE order_items.order_id = ?
            """,
            (order_id,),
        ).fetchall()
        connection.close()

        if order is None:
            return redirect(url_for("home"))

        return render_template(
            "order_success.html",
            order=order,
            order_items=order_items,
        )
