import sqlite3

from werkzeug.security import generate_password_hash

from config import DATABASE


def get_db_connection():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def create_unique_index(cursor, sql):
    try:
        cursor.execute(sql)
    except sqlite3.IntegrityError:
        pass


def is_hashed_password(password):
    return bool(password) and password.startswith(("scrypt:", "pbkdf2:"))


def normalize_account_value(table, column, row_id, value):
    if column == "email":
        if value and "@" in value:
            local, domain = value.rsplit("@", 1)
            return f"{local}+{table}{row_id}@{domain}"
        return f"{table}{row_id}@glowcare.local"
    return f"{value} {table[:-1]} {row_id}"


def cleanup_account_duplicates(cursor):
    account_tables = ("users", "sellers", "doctors")

    for table in account_tables:
        if table == "doctors":
            cursor.execute(
                """
                UPDATE doctors
                SET email = COALESCE(email, 'doctor' || id || '@glowcare.local'),
                    password = COALESCE(password, 'doctor123')
                WHERE email IS NULL OR password IS NULL
                """
            )

        rows = cursor.execute(
            f"SELECT id, email FROM {table} WHERE email != LOWER(email)"
        ).fetchall()
        for row in rows:
            cursor.execute(
                f"UPDATE {table} SET email = LOWER(email) WHERE id = ?",
                (row["id"],),
            )

    for column in ("name", "email"):
        seen = set()
        for table in account_tables:
            rows = cursor.execute(
                f"SELECT id, {column} FROM {table} ORDER BY id"
            ).fetchall()
            for row in rows:
                value = row[column]
                if not value:
                    continue

                key = value.casefold()
                if key in seen:
                    next_value = normalize_account_value(
                        table,
                        column,
                        row["id"],
                        value,
                    )
                    cursor.execute(
                        f"UPDATE {table} SET {column} = ? WHERE id = ?",
                        (next_value, row["id"]),
                    )
                    seen.add(next_value.casefold())
                else:
                    seen.add(key)

    for table in account_tables:
        rows = cursor.execute(f"SELECT id, password FROM {table}").fetchall()
        for row in rows:
            password = row["password"]
            if password and not is_hashed_password(password):
                cursor.execute(
                    f"UPDATE {table} SET password = ? WHERE id = ?",
                    (generate_password_hash(password), row["id"]),
                )


def create_account_uniqueness_triggers(cursor):
    account_tables = ("users", "sellers", "doctors")
    for table in account_tables:
        name_checks = " OR ".join(
            f"EXISTS (SELECT 1 FROM {account_table} WHERE LOWER(name) = LOWER(NEW.name))"
            for account_table in account_tables
        )
        email_checks = " OR ".join(
            f"EXISTS (SELECT 1 FROM {account_table} WHERE LOWER(email) = LOWER(NEW.email))"
            for account_table in account_tables
        )
        password_checks = " OR ".join(
            f"EXISTS (SELECT 1 FROM {account_table} WHERE password = NEW.password)"
            for account_table in account_tables
        )

        cursor.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS trg_{table}_unique_account_insert
            BEFORE INSERT ON {table}
            BEGIN
                SELECT CASE
                    WHEN NEW.name IS NOT NULL AND ({name_checks})
                    THEN RAISE(ABORT, 'This username is already in use. Please choose a different name.')
                END;
                SELECT CASE
                    WHEN NEW.email IS NOT NULL AND ({email_checks})
                    THEN RAISE(ABORT, 'This email is already registered.')
                END;
                SELECT CASE
                    WHEN NEW.password IS NOT NULL AND ({password_checks})
                    THEN RAISE(ABORT, 'This password is already in use. Please choose a different password.')
                END;
            END
            """
        )


def init_db():
    connection = get_db_connection()
    cursor = connection.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            skin_type TEXT
        )
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            seller_id INTEGER,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            category TEXT NOT NULL,
            skin_type TEXT NOT NULL,
            stock INTEGER NOT NULL DEFAULT 20,
            description TEXT,
            image TEXT,
            FOREIGN KEY (seller_id) REFERENCES sellers (id)
        )
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS sellers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT,
            is_verified INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    seller_columns = [
        row["name"]
        for row in cursor.execute("PRAGMA table_info(sellers)").fetchall()
    ]
    if "password" not in seller_columns:
        cursor.execute("ALTER TABLE sellers ADD COLUMN password TEXT")

    product_columns = [
        row["name"]
        for row in cursor.execute("PRAGMA table_info(products)").fetchall()
    ]
    if "seller_id" not in product_columns:
        cursor.execute("ALTER TABLE products ADD COLUMN seller_id INTEGER")
    if "stock" not in product_columns:
        cursor.execute("ALTER TABLE products ADD COLUMN stock INTEGER NOT NULL DEFAULT 20")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS cart (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (user_id) REFERENCES users (id),
            FOREIGN KEY (product_id) REFERENCES products (id)
        )
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS planner_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            task_name TEXT NOT NULL,
            routine_type TEXT NOT NULL,
            task_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        """
    )

    planner_columns = [
        row["name"]
        for row in cursor.execute("PRAGMA table_info(planner_tasks)").fetchall()
    ]
    if "image" not in planner_columns:
        cursor.execute("ALTER TABLE planner_tasks ADD COLUMN image TEXT")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS consultations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            doctor_id INTEGER,
            doctor_name TEXT,
            problem TEXT,
            appointment_date TEXT,
            appointment_time TEXT,
            age INTEGER,
            status TEXT DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (doctor_id) REFERENCES doctors(id)
        )
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS doctor_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            doctor_id INTEGER NOT NULL,
            rating INTEGER NOT NULL,
            comment TEXT NOT NULL,
            is_flagged INTEGER NOT NULL DEFAULT 0,
            admin_status TEXT NOT NULL DEFAULT 'none',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (doctor_id) REFERENCES doctors(id)
        )
        """
    )

    review_columns = [
        row["name"]
        for row in cursor.execute("PRAGMA table_info(doctor_reviews)").fetchall()
    ]
    review_migrations = {
        "is_flagged": "ALTER TABLE doctor_reviews ADD COLUMN is_flagged INTEGER NOT NULL DEFAULT 0",
        "admin_status": "ALTER TABLE doctor_reviews ADD COLUMN admin_status TEXT NOT NULL DEFAULT 'none'",
    }
    for column, sql in review_migrations.items():
        if column not in review_columns:
            cursor.execute(sql)

    cursor.execute(
        """
        UPDATE doctor_reviews
        SET is_flagged = 1,
            admin_status = CASE
                WHEN admin_status = 'none' THEN 'pending'
                ELSE admin_status
            END
        WHERE rating <= 2
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS doctors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT,
            password TEXT,
            specialty TEXT NOT NULL,
            experience TEXT,
            bio TEXT,
            image TEXT,
            is_approved INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    consultation_columns = [
        row["name"]
        for row in cursor.execute("PRAGMA table_info(consultations)").fetchall()
    ]
    consultation_migrations = {
        "doctor_id": "ALTER TABLE consultations ADD COLUMN doctor_id INTEGER",
        "doctor_message": "ALTER TABLE consultations ADD COLUMN doctor_message TEXT",
        "admin_alerted": "ALTER TABLE consultations ADD COLUMN admin_alerted INTEGER NOT NULL DEFAULT 0",
    }
    for column, sql in consultation_migrations.items():
        if column not in consultation_columns:
            cursor.execute(sql)

    doctor_columns = [
        row["name"]
        for row in cursor.execute("PRAGMA table_info(doctors)").fetchall()
    ]
    doctor_migrations = {
        "email": "ALTER TABLE doctors ADD COLUMN email TEXT",
        "password": "ALTER TABLE doctors ADD COLUMN password TEXT",
    }
    for column, sql in doctor_migrations.items():
        if column not in doctor_columns:
            cursor.execute(sql)

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            total REAL NOT NULL,
            customer_name TEXT,
            phone TEXT,
            address TEXT,
            payment_method TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            price REAL NOT NULL,
            FOREIGN KEY (order_id) REFERENCES orders (id),
            FOREIGN KEY (product_id) REFERENCES products (id)
        )
        """
    )

    order_columns = [
        row["name"]
        for row in cursor.execute("PRAGMA table_info(orders)").fetchall()
    ]
    order_migrations = {
        "customer_name": "ALTER TABLE orders ADD COLUMN customer_name TEXT",
        "phone": "ALTER TABLE orders ADD COLUMN phone TEXT",
        "address": "ALTER TABLE orders ADD COLUMN address TEXT",
        "payment_method": "ALTER TABLE orders ADD COLUMN payment_method TEXT",
    }
    for column, sql in order_migrations.items():
        if column not in order_columns:
            cursor.execute(sql)

    product_count = cursor.execute("SELECT COUNT(*) FROM products").fetchone()[0]

    if product_count == 0:
        sample_products = [
            (
                "Rose Gel Cleanser",
                299.0,
                "Cleanser",
                "Sensitive",
                "A gentle daily cleanser that removes dirt without drying the skin.",
                "/static/images/cleanser.jpg",
                20,
            ),
            (
                "Tea Balance Serum",
                549.0,
                "Serum",
                "Oily",
                "A lightweight serum that helps balance oil and refresh the skin.",
                "/static/images/serum.jpg",
                20,
            ),
            (
                "Daily Glow Sunscreen",
                399.0,
                "Sunscreen",
                "Combination",
                "A non-greasy sunscreen for everyday protection and a smooth finish.",
                "/static/images/sunscreen.webp",
                20,
            ),
        ]

        cursor.executemany(
            """
            INSERT INTO products (name, price, category, skin_type, description, image, stock)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            sample_products,
        )

    sample_images = {
        "Rose Gel Cleanser": "/static/images/cleanser.jpg",
        "Hydra Dew Cream": "/static/images/cleanser.jpg",
        "Tea Balance Serum": "/static/images/serum.jpg",
        "Daily Glow Sunscreen": "/static/images/sunscreen.webp",
    }
    cursor.executemany(
        "UPDATE products SET image = ? WHERE name = ?",
        [(image, name) for name, image in sample_images.items()],
    )

    doctor_count = cursor.execute("SELECT COUNT(*) FROM doctors").fetchone()[0]
    if doctor_count == 0:
        sample_doctors = [
            (
                "Dr. Ananya",
                "doctor@example.com",
                generate_password_hash("doctor123"),
                "Clinical Dermatologist",
                "8 years",
                "Focuses on acne, sensitive skin, pigmentation, and simple daily routines.",
                "/static/images/serum.jpg",
                1,
            ),
        ]
        cursor.executemany(
            """
            INSERT INTO doctors (name, email, password, specialty, experience, bio, image, is_approved)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            sample_doctors,
        )

    cursor.execute(
        """
        UPDATE doctors
        SET email = COALESCE(email, 'doctor' || id || '@glowcare.local'),
            password = COALESCE(password, 'doctor123')
        WHERE email IS NULL OR password IS NULL
        """
    )
    cursor.execute(
        """
        UPDATE doctors
        SET email = 'doctor@example.com',
            password = 'doctor123'
        WHERE name = 'Dr. Ananya' AND email LIKE '%@glowcare.local'
        """
    )

    cleanup_account_duplicates(cursor)
    unique_indexes = [
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_name_unique ON users (LOWER(name))",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_unique ON users (LOWER(email))",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_password_unique ON users (password)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_sellers_name_unique ON sellers (LOWER(name))",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_sellers_email_unique ON sellers (LOWER(email))",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_sellers_password_unique ON sellers (password)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_doctors_name_unique ON doctors (LOWER(name))",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_doctors_email_unique ON doctors (LOWER(email))",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_doctors_password_unique ON doctors (password)",
    ]
    for sql in unique_indexes:
        create_unique_index(cursor, sql)
    create_account_uniqueness_triggers(cursor)

    review_count = cursor.execute("SELECT COUNT(*) FROM doctor_reviews").fetchone()[0]
    if review_count == 0:
        first_doctor = cursor.execute(
            "SELECT id FROM doctors ORDER BY id LIMIT 1"
        ).fetchone()
        if first_doctor:
            sample_reviews = [
                (
                    None,
                    first_doctor["id"],
                    5,
                    "The consultation felt calm and practical. I finally understood which products to avoid.",
                ),
                (
                    None,
                    first_doctor["id"],
                    4,
                    "Helpful routine advice and clear next steps for acne care.",
                ),
            ]
            cursor.executemany(
                """
                INSERT INTO doctor_reviews (user_id, doctor_id, rating, comment, is_flagged, admin_status)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    review + (1 if review[2] <= 2 else 0, "pending" if review[2] <= 2 else "none")
                    for review in sample_reviews
                ],
            )

    connection.commit()
    connection.close()
