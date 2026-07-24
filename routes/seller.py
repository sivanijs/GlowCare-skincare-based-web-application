from flask import redirect, render_template, request, session, url_for

from database import get_db_connection
from utils import find_account_conflict, hash_password, save_uploaded_image


def register_seller_routes(app):
    @app.route("/seller", methods=["GET", "POST"])
    def seller_dashboard():
        message = ""
        message_type = ""
        seller_id = session.get("seller_id")

        if not seller_id:
            return redirect(url_for("seller_login"))

        connection = get_db_connection()
        seller = connection.execute(
            "SELECT id, name, email, is_verified FROM sellers WHERE id = ?",
            (seller_id,),
        ).fetchone()
        connection.close()

        if seller is None:
            session.pop("seller_id", None)
            return redirect(url_for("seller_login"))

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            price = request.form.get("price", "").strip()
            category = request.form.get("category", "").strip()
            skin_type = request.form.get("skin_type", "").strip()
            stock = request.form.get("stock", "").strip()
            description = request.form.get("description", "").strip()
            image = save_uploaded_image(request.files.get("image"), "products")

            if not name or not price or not category or not skin_type or not stock or not description:
                message = "Please fill in all product fields."
                message_type = "error"
            else:
                try:
                    product_price = float(price)
                    product_stock = max(0, int(stock))
                except ValueError:
                    message = "Price and stock must be valid numbers."
                    message_type = "error"
                else:
                    if not image:
                        image = "https://via.placeholder.com/400x280?text=GlowCare+Product"

                    if not seller["is_verified"]:
                        message = "Seller verification is pending. Admin must verify this seller before products can be posted."
                        message_type = "error"
                    else:
                        connection = get_db_connection()
                        connection.execute(
                            """
                            INSERT INTO products (seller_id, name, price, category, skin_type, stock, description, image)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                seller["id"],
                                name,
                                product_price,
                                category,
                                skin_type,
                                product_stock,
                                description,
                                image,
                            ),
                        )
                        connection.commit()
                        connection.close()
                        message = "Product added successfully."
                        message_type = "success"

        connection = get_db_connection()
        seller_products = connection.execute(
            """
            SELECT products.id, products.name, products.price, products.category, products.skin_type,
                   products.stock,
                   sellers.name AS seller_name, sellers.is_verified
            FROM products
            LEFT JOIN sellers ON products.seller_id = sellers.id
            WHERE products.seller_id = ?
            ORDER BY products.id DESC
            """,
            (seller["id"],),
        ).fetchall()
        order_requests = connection.execute(
            """
            SELECT DISTINCT orders.id, orders.total, orders.status, orders.created_at,
                   orders.customer_name, orders.phone, orders.address, orders.payment_method,
                   users.name AS user_name, users.email AS user_email
            FROM orders
            JOIN order_items ON orders.id = order_items.order_id
            JOIN products ON order_items.product_id = products.id
            JOIN users ON orders.user_id = users.id
            WHERE products.seller_id = ?
            ORDER BY
                CASE orders.status
                    WHEN 'pending' THEN 1
                    WHEN 'accepted' THEN 2
                    WHEN 'rejected' THEN 3
                    ELSE 4
                END,
                orders.id DESC
            """,
            (seller["id"],),
        ).fetchall()
        seller_order_items = connection.execute(
            """
            SELECT order_items.order_id, order_items.quantity, order_items.price,
                   products.name AS product_name
            FROM order_items
            JOIN products ON order_items.product_id = products.id
            WHERE products.seller_id = ?
            ORDER BY order_items.order_id DESC, order_items.id
            """,
            (seller["id"],),
        ).fetchall()
        connection.close()

        order_items_by_order = {}
        order_subtotals = {}
        for item in seller_order_items:
            order_id = item["order_id"]
            order_items_by_order.setdefault(order_id, []).append(item)
            order_subtotals[order_id] = order_subtotals.get(order_id, 0) + (
                item["price"] * item["quantity"]
            )

        return render_template(
            "seller_dashboard.html",
            message=message,
            message_type=message_type,
            products=seller_products,
            order_requests=order_requests,
            order_items_by_order=order_items_by_order,
            order_subtotals=order_subtotals,
            seller=seller,
        )

    @app.route("/seller/orders/<int:order_id>/<action>", methods=["POST"])
    def seller_update_order(order_id, action):
        seller_id = session.get("seller_id")

        if not seller_id:
            return redirect(url_for("seller_login"))

        if action not in {"accept", "reject"}:
            return redirect(url_for("seller_dashboard"))

        next_status = "accepted" if action == "accept" else "rejected"
        connection = get_db_connection()
        order = connection.execute(
            """
            SELECT orders.id, orders.status
            FROM orders
            WHERE orders.id = ?
              AND orders.status = 'pending'
              AND EXISTS (
                  SELECT 1
                  FROM order_items
                  JOIN products ON order_items.product_id = products.id
                  WHERE order_items.order_id = orders.id
                    AND products.seller_id = ?
              )
            """,
            (order_id, seller_id),
        ).fetchone()

        if order is None:
            connection.close()
            return redirect(url_for("seller_dashboard"))

        if next_status == "rejected":
            order_items = connection.execute(
                """
                SELECT product_id, quantity
                FROM order_items
                WHERE order_id = ?
                """,
                (order_id,),
            ).fetchall()
            connection.executemany(
                """
                UPDATE products
                SET stock = stock + ?
                WHERE id = ?
                """,
                [(item["quantity"], item["product_id"]) for item in order_items],
            )

        connection.execute(
            """
            UPDATE orders
            SET status = ?
            WHERE id = ? AND status = 'pending'
            """,
            (next_status, order_id),
        )
        connection.commit()
        connection.close()
        return redirect(url_for("seller_dashboard"))

    @app.route("/seller/register", methods=["GET", "POST"])
    def seller_register():
        message = ""
        message_type = ""

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "").strip()

            if not name or not email or not password:
                message = "Please fill in all seller registration fields."
                message_type = "error"
            else:
                connection = get_db_connection()
                conflict_message = find_account_conflict(connection, name, email, password)

                if conflict_message:
                    message = conflict_message
                    message_type = "error"
                else:
                    connection.execute(
                        """
                        INSERT INTO sellers (name, email, password)
                        VALUES (?, ?, ?)
                        """,
                        (name, email, hash_password(password)),
                    )
                    connection.commit()
                    connection.close()
                    return redirect(url_for("seller_login"))

                connection.close()

        return render_template(
            "seller_register.html",
            message=message,
            message_type=message_type,
        )

    @app.route("/seller/login")
    def seller_login():
        # Redirect old seller login to unified login
        return redirect(url_for("login"))

    @app.route("/seller/logout")
    def seller_logout():
        session.pop("seller_id", None)
        return redirect(url_for("home"))
