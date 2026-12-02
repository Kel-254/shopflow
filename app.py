from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask import Flask, render_template, request, redirect, url_for, flash, abort, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import os
import math
from werkzeug.utils import secure_filename
from sqlalchemy import func
from dotenv import load_dotenv
from flask_wtf.csrf import CSRFProtect
import secrets


load_dotenv()

app = Flask(__name__)

# -------------------------
# Application Configuration
# -------------------------

app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY")

if not app.config["SECRET_KEY"]:
    raise RuntimeError(
        "SECRET_KEY is missing. Configure it in your environment."
    )

# Detect production using an explicit environment setting.
IS_PRODUCTION = (
    os.environ.get("FLASK_ENVIRONMENT", "development").lower()
    == "production"
)

# Session cookie security
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = IS_PRODUCTION

# Keep CSRF protection enabled
app.config["WTF_CSRF_ENABLED"] = True
app.config["WTF_CSRF_TIME_LIMIT"] = 3600

# Protect Flask-WTF forms
csrf = CSRFProtect(app)
@app.errorhandler(400)
def handle_bad_request(error):
    app.logger.error(
        "CSRF DEBUG | Path: %s | Content-Type: %s | Form fields: %s | Token present: %s",
        request.path,
        request.content_type,
        list(request.form.keys()),
        bool(request.form.get("csrf_token"))
    )

    app.logger.error("HTTP 400 ERROR: %s", error.description)

    return error.description, 400

# Protect against repeated login attempts
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[]
)

# Create database folder
os.makedirs("instance", exist_ok=True)

# Database configuration

database_url = os.environ.get("DATABASE_URL", "").strip()

if database_url:
    # Render provides PostgreSQL; use the psycopg 3 driver.
    if database_url.startswith("postgres://"):
        database_url = database_url.replace(
            "postgres://", "postgresql+psycopg://", 1
        )
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace(
            "postgresql://", "postgresql+psycopg://", 1
        )

    app.config["SQLALCHEMY_DATABASE_URI"] = database_url
else:
    # Keep using the existing local SQLite database.
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///shop.db"

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Invoice upload configuration
UPLOAD_FOLDER = os.path.join(
    "static",
    "uploads",
    "invoices"
)

os.makedirs(
    UPLOAD_FOLDER,
    exist_ok=True
)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

ALLOWED_INVOICE_EXTENSIONS = {
    "pdf",
    "jpg",
    "jpeg",
    "png"
}


# Initialize database
db = SQLAlchemy(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

# -------------------------
# East Africa Time (EAT)
# -------------------------

def format_eat(datetime_value):
    if datetime_value is None:
        return ""

    # Treat existing SQLite timestamps as UTC
    utc_value = datetime_value.replace(
        tzinfo=timezone.utc
    )

    eat_value = utc_value.astimezone(
        timezone(timedelta(hours=3))
    )

    return eat_value.strftime(
        "%d %b %Y, %I:%M %p"
    )

app.jinja_env.globals["format_eat"] = format_eat

def format_eat_24(datetime_value):
    if datetime_value is None:
        return ""

    utc_value = datetime_value.replace(tzinfo=timezone.utc)
    eat_value = utc_value.astimezone(EAT)

    return eat_value.strftime("%d %b %Y, %H:%M")

app.jinja_env.globals["format_eat_24"] = format_eat_24

EAT = timezone(timedelta(hours=3))

# -------------------------
# Shop Model
# -------------------------

class Shop(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    phone = db.Column(db.String(30))
    email = db.Column(db.String(120))
    address = db.Column(db.String(200))


    # Payment settings
    bank_name = db.Column(db.String(100))
    bank_account_name = db.Column(db.String(150))
    bank_account_number = db.Column(db.String(100))
    bank_branch = db.Column(db.String(100))
    bank_payment_instructions = db.Column(db.Text)

    accept_bank_transfer = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    accept_mpesa = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    default_low_stock_level = db.Column(
        db.Integer,
        nullable=False,
        default=5
    )

    users = db.relationship("User", backref="shop", lazy=True)

    products = db.relationship(
        "Product",
        backref="shop",
        lazy=True
    )

    def __repr__(self):
        return f"<Shop {self.name}>"

# -------------------------
# User Model
# -------------------------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    owner_name = db.Column(db.String(150), nullable=False)
    username = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True)
    password = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(30), default="owner")
    shop_id = db.Column(db.Integer, db.ForeignKey("shop.id"), nullable=False)

    active_session_token = db.Column(
        db.String(100),
        nullable=True,
        unique=True
    )

    def __repr__(self):
        return f"<User {self.username}>"


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(100))

    # Product measurement configuration
    product_type = db.Column(db.String(30), nullable=False, default="general")
    stock_unit = db.Column(db.String(20), nullable=False, default="piece")
    selling_unit = db.Column(db.String(20), nullable=False, default="piece")

    # Optional packaging sizes
    bag_size = db.Column(db.Float, nullable=True)
    can_size = db.Column(db.Float, nullable=True)

    # Prices
    buying_price = db.Column(db.Float, nullable=False)
    selling_price = db.Column(db.Float, nullable=False)

    # Stock quantities
    quantity = db.Column(db.Float, nullable=False, default=0.0)
    storage_quantity = db.Column(db.Float, nullable=False, default=0.0)
    shop_quantity = db.Column(db.Float, nullable=False, default=0.0)

    low_stock_level = db.Column(db.Float, nullable=False, default=5.0)

    supplier = db.Column(db.String(150))

    shop_id = db.Column(
        db.Integer,
        db.ForeignKey("shop.id"),
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=db.func.now()
    )

    def __repr__(self):
        return f"<Product {self.name}>"


class ProductSellingOption(db.Model):
    __tablename__ = "product_selling_option"

    id = db.Column(db.Integer, primary_key=True)

    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id"),
        nullable=False
    )

    # Display name, e.g. 1 kg, 500 g, 250 g, 1 litre, 1 piece
    unit_label = db.Column(db.String(50), nullable=False)

    # Quantity deducted from stock's standard unit
    # Examples: 1 kg = 1.0, 500 g = 0.5, 250 g = 0.25
    stock_quantity = db.Column(db.Float, nullable=False)

    # Independent selling price for this measurement
    selling_price = db.Column(db.Float, nullable=False)

    is_active = db.Column(db.Boolean, nullable=False, default=True)

    created_at = db.Column(db.DateTime, default=db.func.now())

    product = db.relationship(
        "Product",
        backref=db.backref("selling_options", lazy=True)
    )

    def __repr__(self):
        return f"<ProductSellingOption {self.unit_label}>"

class ProductContainerStock(db.Model):
    __tablename__ = "product_container_stock"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id"),
        nullable=False
    )

    # Identifies the exact configured packaging option.
    # Nullable to preserve older records whose identity is unknown.
    packaging_id = db.Column(
        db.Integer,
        db.ForeignKey("product_packaging.id"),
        nullable=True
    )

    container_name = db.Column(
        db.String(100),
        nullable=False
    )

    container_size = db.Column(
        db.Float,
        nullable=False
    )

    location = db.Column(
        db.String(20),
        nullable=False,
        default="storage"
    )

    quantity = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    product = db.relationship(
        "Product",
        backref=db.backref(
            "container_stocks",
            lazy=True
        )
    )

    packaging = db.relationship(
        "ProductPackaging",
        backref=db.backref(
            "container_stocks",
            lazy=True
        )
    )

    __table_args__ = (
        db.UniqueConstraint(
            "product_id",
            "packaging_id",
            "location",
            name="unique_product_packaging_location"
        ),
    )

    def __repr__(self):
        return (
            f"<ProductContainerStock "
            f"{self.container_name}: {self.quantity}>"
        )

class ProductPhysicalCount(db.Model):
    __tablename__ = "product_physical_count"

    id = db.Column(db.Integer, primary_key=True)

    # Groups package counts recorded in the same session
    count_session_id = db.Column(
        db.String(36),
        nullable=True,
        index=True
    )

    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id"),
        nullable=False
    )

    packaging_id = db.Column(
        db.Integer,
        db.ForeignKey("product_packaging.id"),
        nullable=True
    )

    shop_id = db.Column(
        db.Integer,
        db.ForeignKey("shop.id"),
        nullable=False
    )

    counted_by = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    location = db.Column(
        db.String(20),
        nullable=False
    )

    # Package details recorded at the time of counting
    package_name = db.Column(db.String(50), nullable=False)
    package_size = db.Column(db.Float, nullable=False)

    # Number of bags, jerricans or pieces physically counted
    physical_count = db.Column(db.Integer, nullable=False)

    # Quantity represented by the physical count
    physical_quantity = db.Column(db.Float, nullable=False)

    # System quantity when the physical count was recorded
    system_quantity = db.Column(db.Float, nullable=False)

    # Positive = surplus; negative = shortage
    difference = db.Column(db.Float, nullable=False)

    counted_at = db.Column(
        db.DateTime,
        nullable=False,
        default=db.func.now()
    )

    product = db.relationship("Product")
    packaging = db.relationship("ProductPackaging")


class ProductPackaging(db.Model):
    __tablename__ = "product_packaging"

    id = db.Column(db.Integer, primary_key=True)

    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id"),
        nullable=False
    )

    # Examples: 50 kg bag, 90 kg bag, 20 litre jerrican
    package_name = db.Column(
        db.String(100),
        nullable=False
    )

    # Number of standard stock units in one package
    # Example: 50 kg = 50.0, 20 litres = 20.0
    package_size = db.Column(
        db.Float,
        nullable=False
    )

    # Number of packages in each location
    storage_packages = db.Column(
        db.Float,
        nullable=False,
        default=0.0
    )

    shop_packages = db.Column(
        db.Float,
        nullable=False,
        default=0.0
    )

    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    created_at = db.Column(
        db.DateTime,
        default=db.func.now()
    )

    product = db.relationship(
        "Product",
        backref=db.backref("packaging_options", lazy=True)
    )

    @property
    def storage_quantity(self):
        return self.storage_packages * self.package_size

    @property
    def shop_quantity(self):
        return self.shop_packages * self.package_size

    @property
    def total_packages(self):
        return self.storage_packages + self.shop_packages

    @property
    def total_quantity(self):
        return self.total_packages * self.package_size

    def __repr__(self):
        return f"<ProductPackaging {self.package_name}>"


class Sale(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    total_amount = db.Column(db.Float, nullable=False)


    payment_method = db.Column(
        db.String(20),
        nullable=False,
        default="Cash"
    )


    payment_status = db.Column(
        db.String(20),
        nullable=False,
        default="Paid"
    )

    amount_paid = db.Column(
        db.Float,
        nullable=False,
        default=0.0
    )

    payment_reference = db.Column(
        db.String(100),
        nullable=True
    )


    shop_id = db.Column(
        db.Integer,
        db.ForeignKey("shop.id"),
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=db.func.now()
    )

    items = db.relationship(
        "SaleItem",
        backref="sale",
        lazy=True,
        cascade="all, delete-orphan"
    )


class SaleItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    # Number of selected selling units sold
    quantity = db.Column(db.Float, nullable=False)

    # Price per selected selling unit
    selling_price = db.Column(db.Float, nullable=False)

    total_price = db.Column(db.Float, nullable=False)

    # Actual quantity deducted from base stock
    stock_quantity = db.Column(db.Float, nullable=False, default=0.0)

    # Selected selling size, e.g. 50 kg bag or 500 g
    unit_label = db.Column(db.String(50), nullable=False, default="")

    selling_option_id = db.Column(
        db.Integer,
        db.ForeignKey("product_selling_option.id"),
        nullable=True
    )

    sale_id = db.Column(
        db.Integer,
        db.ForeignKey("sale.id"),
        nullable=False
    )

    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id"),
        nullable=False
    )

    shop_id = db.Column(
        db.Integer,
        db.ForeignKey("shop.id"),
        nullable=False
    )

    product = db.relationship(
        "Product",
        backref="sale_items"
    )

    selling_option = db.relationship(
        "ProductSellingOption"
    )

# =========================================
# SUPPLIER
# =========================================

class Supplier(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    name = db.Column(
        db.String(150),
        nullable=False
    )

    status = db.Column(
        db.String(20),
        default="Active",
        nullable=False
    )

    phone = db.Column(
        db.String(30)
    )

    email = db.Column(
        db.String(120)
    )

    address = db.Column(
        db.String(200)
    )

    kra_pin = db.Column(
        db.String(30)
    )

    notes = db.Column(
        db.Text
    )

    shop_id = db.Column(
        db.Integer,
        db.ForeignKey("shop.id"),
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=db.func.now()
    )

    purchase_orders = db.relationship(
        "PurchaseOrder",
        backref="supplier",
        lazy=True
    )

    def __repr__(self):
        return f"<Supplier {self.name}>"


# =========================================
# PURCHASE ORDER
# =========================================

class PurchaseOrder(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    order_number = db.Column(
        db.String(50),
        nullable=False
    )

    order_date = db.Column(
        db.DateTime,
        default=db.func.now()
    )

    status = db.Column(
        db.String(30),
        default="Pending"
    )

    expected_total = db.Column(
        db.Float,
        default=0
    )

    supplier_id = db.Column(
        db.Integer,
        db.ForeignKey("supplier.id"),
        nullable=False
    )

    shop_id = db.Column(
        db.Integer,
        db.ForeignKey("shop.id"),
        nullable=False
    )

    notes = db.Column(
        db.Text
    )

    items = db.relationship(
        "PurchaseOrderItem",
        backref="purchase_order",
        lazy=True,
        cascade="all, delete-orphan"
    )

    created_at = db.Column(
        db.DateTime,
        default=db.func.now()
    )

    def __repr__(self):
        return f"<PurchaseOrder {self.order_number}>"

# =========================================
# PURCHASE ORDER ITEM
# =========================================
class PurchaseOrderItem(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    # Quantity in the product's standard stock unit
    # Example: 150 kg
    quantity_ordered = db.Column(
        db.Float,
        nullable=False
    )

    quantity_received = db.Column(
        db.Float,
        default=0.0
    )

    buying_price = db.Column(
        db.Float,
        nullable=False
    )

    total_price = db.Column(
        db.Float,
        nullable=False
    )

    # Packaging information
    packaging_id = db.Column(
        db.Integer,
        db.ForeignKey("product_packaging.id"),
        nullable=True
    )

    package_name = db.Column(
        db.String(100),
        nullable=True
    )

    packages_ordered = db.Column(
        db.Float,
        nullable=True
    )

    packages_received = db.Column(
        db.Float,
        nullable=True,
        default=0.0
    )

    # Snapshot of package size when the order was created
    package_size = db.Column(
        db.Float,
        nullable=True
    )

    package_buying_price = db.Column(
        db.Float,
        nullable=True
    )

    purchase_order_id = db.Column(
        db.Integer,
        db.ForeignKey("purchase_order.id"),
        nullable=False
    )

    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id"),
        nullable=False
    )

    shop_id = db.Column(
        db.Integer,
        db.ForeignKey("shop.id"),
        nullable=False
    )

    product = db.relationship(
        "Product",
        backref="purchase_order_items"
    )

    packaging = db.relationship(
        "ProductPackaging",
        backref="purchase_order_items"
    )

    def __repr__(self):
        return f"<PurchaseOrderItem {self.id}>"


# =========================================
# DELIVERY / STOCK RECEIVING
# =========================================

class StockDelivery(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    delivery_number = db.Column(
        db.String(50),
        nullable=False
    )

    delivery_date = db.Column(
        db.DateTime,
        default=db.func.now()
    )

    invoice_number = db.Column(
        db.String(100)
    )

    invoice_date = db.Column(
        db.DateTime
    )

    invoice_file = db.Column(
        db.String(255)
    )

    total_amount = db.Column(
        db.Float,
        default=0
    )

    notes = db.Column(
        db.Text
    )

    supplier_id = db.Column(
        db.Integer,
        db.ForeignKey("supplier.id"),
        nullable=False
    )

    purchase_order_id = db.Column(
        db.Integer,
        db.ForeignKey("purchase_order.id")
    )

    shop_id = db.Column(
        db.Integer,
        db.ForeignKey("shop.id"),
        nullable=False
    )

    supplier = db.relationship("Supplier")

    purchase_order = db.relationship("PurchaseOrder")

    items = db.relationship(
        "StockDeliveryItem",
        backref="delivery",
        lazy=True,
        cascade="all, delete-orphan"
    )

    # Supplier payments linked to this delivery
    supplier_payments = db.relationship(
        "SupplierPayment",
        back_populates="delivery",
        cascade="all, delete-orphan"
    )


    created_at = db.Column(
        db.DateTime,
        default=db.func.now()
    )

    def __repr__(self):
        return f"<StockDelivery {self.delivery_number}>"


# =========================================
# DELIVERY ITEM
# =========================================

class StockDeliveryItem(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    quantity_received = db.Column(
        db.Float,
        nullable=False
    )

    buying_price = db.Column(
        db.Float,
        nullable=False
    )

    total_price = db.Column(
        db.Float,
        nullable=False
    )

    delivery_id = db.Column(
        db.Integer,
        db.ForeignKey("stock_delivery.id"),
        nullable=False
    )

    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id"),
        nullable=False
    )

    shop_id = db.Column(
        db.Integer,
        db.ForeignKey("shop.id"),
        nullable=False
    )

    product = db.relationship(
        "Product",
        backref="delivery_items"
    )

    def __repr__(self):
        return f"<StockDeliveryItem {self.id}>"



# =========================================
# SUPPLIER PAYMENTS
# =========================================

class SupplierPayment(db.Model):

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    amount = db.Column(
        db.Float,
        nullable=False
    )

    payment_date = db.Column(
        db.DateTime,
        default=db.func.now(),
        nullable=False
    )

    payment_method = db.Column(
        db.String(50),
        default="Cash"
    )

    reference_number = db.Column(
        db.String(100)
    )

    payment_status = db.Column(
        db.String(20),
        nullable=False,
        default="Paid"
    )

    confirmed_by = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=True
    )

    confirmed_at = db.Column(
        db.DateTime,
        nullable=True
    )

    confirmed_user = db.relationship(
        "User",
        foreign_keys=[confirmed_by]
    )

    notes = db.Column(
        db.Text
    )

    supplier_id = db.Column(
        db.Integer,
        db.ForeignKey("supplier.id"),
        nullable=False
    )

    delivery_id = db.Column(
        db.Integer,
        db.ForeignKey("stock_delivery.id"),
        nullable=False
    )

    shop_id = db.Column(
        db.Integer,
        db.ForeignKey("shop.id"),
        nullable=False
    )

    supplier = db.relationship("Supplier")

    delivery = db.relationship(
         "StockDelivery",
         back_populates="supplier_payments")

    def __repr__(self):
        return f"<SupplierPayment {self.amount}>"

# =========================================
# STOCK MOVEMENT
# =========================================

class StockMovement(db.Model):
    __tablename__ = "stock_movement"

    id = db.Column(db.Integer, primary_key=True)

    movement_type = db.Column(
        db.String(50),
        nullable=False
    )

    # Quantity moved in the product's standard unit
    quantity = db.Column(
        db.Float,
        nullable=False
    )

    previous_quantity = db.Column(
        db.Float,
        nullable=False,
        default=0.0
    )

    new_quantity = db.Column(
        db.Float,
        nullable=False,
        default=0.0
    )

    # Packaging information
    packaging_id = db.Column(
        db.Integer,
        db.ForeignKey("product_packaging.id"),
        nullable=True
    )

    packages_moved = db.Column(
        db.Float,
        nullable=True
    )

    package_size = db.Column(
        db.Float,
        nullable=True
    )

    # Stock locations
    source_location = db.Column(
        db.String(30),
        nullable=True
    )

    destination_location = db.Column(
        db.String(30),
        nullable=True
    )

    reference_type = db.Column(db.String(50))
    reference_id = db.Column(db.Integer)

    notes = db.Column(db.Text)

    product_id = db.Column(
        db.Integer,
        db.ForeignKey("product.id"),
        nullable=False
    )

    shop_id = db.Column(
        db.Integer,
        db.ForeignKey("shop.id"),
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=db.func.now()
    )

    product = db.relationship(
        "Product",
        backref="stock_movements"
    )

    packaging = db.relationship(
        "ProductPackaging",
        backref="stock_movements"
    )

    def __repr__(self):
        return f"<StockMovement {self.movement_type}>"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

@app.before_request
def verify_active_session():
    if not current_user.is_authenticated:
        return

    # Skip session validation for static files.
    if request.endpoint == "static":
        return

    token = session.get("active_session_token")

    if (
        not token
        or not current_user.active_session_token
        or token != current_user.active_session_token
    ):
        logout_user()
        session.clear()
        flash(
            "Your account was signed in on another device. Please log in again.",
            "warning"
        )
        return redirect(url_for("login"))

# -------------------------
# Home Page
# -------------------------
@app.route("/")
def home():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    return render_template("welcome.html")


# Registration #
@app.route("/register-shop", methods=["GET", "POST"])
def register_shop():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        # Read and clean form values
        shop_name = request.form.get("shop_name", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip().lower()
        address = request.form.get("address", "").strip()

        owner_name = request.form.get("owner_name", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        # Validate required fields
        if not all([shop_name, email, owner_name, username, password]):
            flash("Please fill in all required fields.", "error")
            return render_template("register_shop.html")

        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
            return render_template("register_shop.html")

        # Check for an existing owner email before creating a shop
        existing_user = User.query.filter(
            db.func.lower(User.email) == email
        ).first()

        if existing_user:
            flash(
                "This email is already registered. Please use another email.",
                "error"
            )
            return render_template("register_shop.html")

        # Check whether the username is already taken (case-insensitive).
        existing_username = User.query.filter(
            db.func.lower(User.username) == username.lower()
        ).first()

        if existing_username:
            flash(
                "This username is already taken. Please choose another username.",
                "error"
            )
            return render_template("register_shop.html")

        try:
            # Create the shop and owner in one transaction
            new_shop = Shop(
                name=shop_name,
                phone=phone or None,
                email=email,
                address=address or None
            )

            db.session.add(new_shop)
            db.session.flush()

            new_user = User(
                owner_name=owner_name,
                username=username,
                email=email,
                password=generate_password_hash(password),
                role="owner",
                shop_id=new_shop.id
            )

            db.session.add(new_user)
            db.session.commit()

        except Exception as error:
            db.session.rollback()

            # Handle a duplicate email, including a concurrent registration
            from sqlalchemy.exc import IntegrityError

            if isinstance(error, IntegrityError):
                app.logger.warning(
                    "Shop registration rejected by a database constraint."
                )
                flash(
                    "That email is already registered, or some registration "
                    "details conflict with the database. Please check and try again.",
                    "error"
                )
                return render_template("register_shop.html")

            app.logger.exception("Shop registration failed.")
            flash(
                "Registration could not be completed. Please try again.",
                "error"
            )
            return render_template("register_shop.html")

        flash("Your shop has been registered successfully. Please log in.", "success")
        return redirect(url_for("login"))

    return render_template("register_shop.html")



@app.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]

        user = User.query.filter_by(username=username).first()

        if not user or not check_password_hash(user.password, password):
            return "Invalid username or password.", 401

        # Generate a fresh token for this login.
        token = secrets.token_urlsafe(32)

        try:
            # Replace any previously active session token.
            updated = User.query.filter_by(
                id=user.id
            ).update(
                {User.active_session_token: token},
                synchronize_session=False
            )

            if updated != 1:
                db.session.rollback()
                return "Unable to sign in. Please try again.", 500

            db.session.commit()

        except Exception:
            db.session.rollback()
            app.logger.exception("Failed to update active login session.")
            return "Unable to sign in right now. Please try again.", 500

        # Start a fresh browser session using the new token.
        db.session.refresh(user)
        session.clear()
        login_user(user)
        session["active_session_token"] = token

        return redirect(url_for("dashboard"))

    return render_template("login.html")


@app.route("/dashboard")
@login_required
def dashboard():

    # Products belonging to the current shop
    products = Product.query.filter_by(
        shop_id=current_user.shop_id
    ).order_by(Product.name.asc()).all()

    # Total products
    total_products = len(products)

    # Total inventory across Storage and Shop
    total_stock = sum(
        product.quantity for product in products
    )

    # Shop stock alerts only
    low_stock_products = [
        product for product in products
        if 0 < product.shop_quantity <= product.low_stock_level
    ]

    out_of_stock_products = [
        product for product in products
        if product.shop_quantity <= 0
    ]

    low_stock = len(low_stock_products)
    out_of_stock = len(out_of_stock_products)

    # Today's sales using Kenya local time
    kenya_tz = ZoneInfo("Africa/Nairobi")

    now_kenya = datetime.now(kenya_tz)

    start_of_day = now_kenya.replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    start_of_next_day = start_of_day + timedelta(days=1)

    # Convert Kenya day boundaries to UTC for database comparison
    start_utc = start_of_day.astimezone(timezone.utc).replace(tzinfo=None)
    next_day_utc = start_of_next_day.astimezone(timezone.utc).replace(tzinfo=None)

    todays_sales = Sale.query.filter(
        Sale.shop_id == current_user.shop_id,
        Sale.created_at >= start_utc,
        Sale.created_at < next_day_utc
    ).all()

    todays_revenue = sum(
        sale.total_amount for sale in todays_sales
    )

    sales_today = len(todays_sales)

    # Recent sales
    recent_sales = Sale.query.filter_by(
        shop_id=current_user.shop_id
    ).order_by(
        Sale.created_at.desc()
    ).limit(5).all()

    return render_template(
        "dashboard.html",
        total_products=total_products,
        total_stock=total_stock,
        low_stock=low_stock,
        out_of_stock=out_of_stock,
        low_stock_products=low_stock_products,
        out_of_stock_products=out_of_stock_products,
        todays_revenue=todays_revenue,
        sales_today=sales_today,
        recent_sales=recent_sales,
        products=products
    )


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    shop = Shop.query.filter_by(
        id=current_user.shop_id
    ).first_or_404()

    if request.method == "POST":
        form_type = request.form.get("form_type", "")

        # Save Shop Profile
        if form_type == "shop_profile":
            name = request.form.get("name", "").strip()
            phone = request.form.get("phone", "").strip()
            email = request.form.get("email", "").strip()
            address = request.form.get("address", "").strip()

            low_stock_level = request.form.get(
                "default_low_stock_level", "5"
            ).strip()

            if not name:
                flash("Shop name is required.", "error")
                return render_template(
                    "settings.html", shop=shop
                )

            try:
                low_stock_level = int(low_stock_level)

                if low_stock_level < 0:
                    raise ValueError

            except ValueError:
                flash(
                    "Default low-stock level must be zero or greater.",
                    "error"
                )
                return render_template(
                    "settings.html", shop=shop
                )

            shop.name = name
            shop.phone = phone or None
            shop.email = email or None
            shop.address = address or None
            shop.default_low_stock_level = low_stock_level

            db.session.commit()

            flash(
                "Shop profile updated successfully!",
                "success"
            )

        # Save Payment Settings
        elif form_type == "payment_settings":
            accept_bank_transfer = (
                request.form.get("accept_bank_transfer") == "on"
            )

            accept_mpesa = (
                request.form.get("accept_mpesa") == "on"
            )

            bank_name = request.form.get(
                "bank_name", ""
            ).strip()

            bank_account_name = request.form.get(
                "bank_account_name", ""
            ).strip()

            bank_account_number = request.form.get(
                "bank_account_number", ""
            ).strip()

            bank_branch = request.form.get(
                "bank_branch", ""
            ).strip()

            bank_payment_instructions = request.form.get(
                "bank_payment_instructions", ""
            ).strip()

            # Require bank details when bank transfers are enabled
            if accept_bank_transfer and not all([
                bank_name,
                bank_account_name,
                bank_account_number
            ]):
                flash(
                    "Enter the bank name, account name, and "
                    "account number to enable bank transfers.",
                    "error"
                )
                return render_template(
                    "settings.html", shop=shop
                )

            shop.accept_bank_transfer = accept_bank_transfer
            shop.accept_mpesa = accept_mpesa

            shop.bank_name = bank_name or None
            shop.bank_account_name = bank_account_name or None
            shop.bank_account_number = bank_account_number or None
            shop.bank_branch = bank_branch or None
            shop.bank_payment_instructions = (
                bank_payment_instructions or None
            )

            db.session.commit()

            flash(
                "Payment settings updated successfully!",
                "success"
            )

        else:
            flash(
                "Invalid settings form. Please try again.",
                "error"
            )

        return redirect(url_for("settings"))

    return render_template("settings.html", shop=shop)


@app.route("/settings/change-password", methods=["POST"])
@login_required
def change_password():
    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_password = request.form.get("confirm_password", "")

    user = User.query.get_or_404(current_user.id)

    if not check_password_hash(user.password, current_password):
        flash("Your current password is incorrect.", "error")
        return redirect(url_for("settings"))

    if len(new_password) < 8:
        flash("Your new password must contain at least 8 characters.", "error")
        return redirect(url_for("settings"))

    if new_password != confirm_password:
        flash("The new passwords do not match.", "error")
        return redirect(url_for("settings"))

    user.password = generate_password_hash(new_password)
    db.session.commit()

    flash("Your password has been changed successfully.", "success")
    return redirect(url_for("settings"))


@app.route("/reports")
@login_required
def reports():
    today = datetime.now().date()

    start_date_str = request.args.get(
        "start_date",
        today.replace(day=1).isoformat()
    )

    end_date_str = request.args.get(
        "end_date",
        today.isoformat()
    )

    try:
        start_date = datetime.strptime(
            start_date_str, "%Y-%m-%d"
        ).date()

        end_date = datetime.strptime(
            end_date_str, "%Y-%m-%d"
        ).date()

        if start_date > end_date:
            flash("Start date cannot be after end date.", "error")
            return redirect(url_for("reports"))

    except ValueError:
        flash("Please select valid report dates.", "error")
        return redirect(url_for("reports"))

    start_datetime = datetime.combine(
        start_date, datetime.min.time()
    )

    end_datetime = datetime.combine(
        end_date + timedelta(days=1),
        datetime.min.time()
    )

    sales_query = Sale.query.filter(
        Sale.shop_id == current_user.shop_id,
        Sale.created_at >= start_datetime,
        Sale.created_at < end_datetime
    )

    total_sales = sales_query.with_entities(
        func.coalesce(func.sum(Sale.total_amount), 0)
    ).scalar()

    total_transactions = sales_query.count()

    total_items_sold = db.session.query(
        func.coalesce(func.sum(SaleItem.quantity), 0)
    ).join(
        Sale, SaleItem.sale_id == Sale.id
    ).filter(
        SaleItem.shop_id == current_user.shop_id,
        Sale.created_at >= start_datetime,
        Sale.created_at < end_datetime
    ).scalar()

    average_sale = (
        total_sales / total_transactions
        if total_transactions else 0
    )

    recent_sales = sales_query.order_by(
        Sale.created_at.desc()
    ).all()

    # Daily sales revenue for the selected period
    daily_sales = db.session.query(
        func.date(Sale.created_at).label("sale_date"),
        func.sum(Sale.total_amount).label("daily_revenue")
    ).filter(
        Sale.shop_id == current_user.shop_id,
        Sale.created_at >= start_datetime,
        Sale.created_at < end_datetime
    ).group_by(
        func.date(Sale.created_at)
    ).order_by(
        func.date(Sale.created_at)
    ).all()

    # Top products
    top_products = db.session.query(
        Product.name.label("product_name"),
        func.sum(SaleItem.quantity).label("quantity_sold"),
        func.sum(SaleItem.total_price).label("revenue")
    ).join(
        SaleItem, SaleItem.product_id == Product.id
    ).join(
        Sale, SaleItem.sale_id == Sale.id
    ).filter(
        Sale.shop_id == current_user.shop_id,
        SaleItem.shop_id == current_user.shop_id,
        Sale.created_at >= start_datetime,
        Sale.created_at < end_datetime
    ).group_by(
        Product.id,
        Product.name
    ).order_by(
        func.sum(SaleItem.quantity).desc()
    ).limit(5).all()

    return render_template(
        "reports.html",
        start_date=start_date_str,
        end_date=end_date_str,
        total_sales=total_sales,
        total_transactions=total_transactions,
        total_items_sold=total_items_sold,
        average_sale=average_sale,
        recent_sales=recent_sales,
        top_products=top_products,
        daily_sales=daily_sales
    )

@app.route("/products/<int:product_id>/transfer-to-shop", methods=["POST"])
@login_required
def transfer_stock_to_shop(product_id):

    product = Product.query.filter_by(
        id=product_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    try:
        product_type = (product.product_type or "general").lower()

        # -----------------------------------------
        # 1. GET THE SELECTED PACKAGE INFORMATION
        # -----------------------------------------
        if product_type in ["feed", "liquid"]:

            packaging_id = request.form.get("packaging_id", type=int)
            packages = request.form.get("packages", type=int)

            if not packaging_id or not packages or packages <= 0:
                flash(
                    "Select a package size and enter a valid quantity.",
                    "danger"
                )
                return redirect(url_for("stock_operations"))

            packaging = ProductPackaging.query.filter_by(
                id=packaging_id,
                product_id=product.id,
                is_active=True
            ).first()

            if not packaging:
                flash("Invalid or inactive package size.", "danger")
                return redirect(url_for("stock_operations"))

            package_size = float(packaging.package_size)
            container_name = packaging.package_name

            # ProductPackaging is the authority for packaged products.
            available_packages = float(
                packaging.storage_packages or 0
            )

            if available_packages < packages:
                flash(
                    f"Only {available_packages:g} {container_name} "
                    "available in Storage.",
                    "danger"
                )
                return redirect(url_for("stock_operations"))

        else:
            # General products are tracked as individual pieces.
            packages = request.form.get("packages", type=int)

            if not packages or packages <= 0:
                flash(
                    "Enter a valid number of pieces.",
                    "danger"
                )
                return redirect(url_for("stock_operations"))

            packaging = None
            package_size = 1.0
            container_name = "Pieces"

        # -----------------------------------------
        # 2. CALCULATE TRANSFER QUANTITY
        # -----------------------------------------
        quantity_to_transfer = packages * package_size

        if float(product.storage_quantity or 0) < quantity_to_transfer:
            flash(
                "Insufficient Storage quantity for this transfer.",
                "danger"
            )
            return redirect(url_for("stock_operations"))

        # -----------------------------------------
        # 3. GET OR CREATE CONTAINER STOCK RECORDS
        # -----------------------------------------
        storage_stock = ProductContainerStock.query.filter_by(
            product_id=product.id,
            container_size=package_size,
            location="storage"
        ).first()

        shop_stock = ProductContainerStock.query.filter_by(
            product_id=product.id,
            container_size=package_size,
            location="shop"
        ).first()

        if not storage_stock:
            storage_stock = ProductContainerStock(
                product_id=product.id,
                container_name=container_name,
                container_size=package_size,
                location="storage",
                quantity=0
            )
            db.session.add(storage_stock)

        if not shop_stock:
            shop_stock = ProductContainerStock(
                product_id=product.id,
                container_name=container_name,
                container_size=package_size,
                location="shop",
                quantity=0
            )
            db.session.add(shop_stock)

        previous_quantity = float(product.storage_quantity or 0)

        # -----------------------------------------
        # 4. UPDATE PACKAGE COUNTS
        # -----------------------------------------
        if packaging:
            # Deduct from the selected package option.
            packaging.storage_packages = (
                available_packages - packages
            )

            packaging.shop_packages = (
                float(packaging.shop_packages or 0) + packages
            )

            # Synchronize container records with packaging.
            # Package counts are whole unopened packages.
            storage_stock.quantity = int(round(
                packaging.storage_packages
            ))

            shop_stock.quantity = int(round(
                packaging.shop_packages
            ))

        else:
            # General products use container stock directly.
            if storage_stock.quantity < packages:
                flash(
                    "Not enough individual pieces available in Storage.",
                    "danger"
                )
                return redirect(url_for("stock_operations"))

            storage_stock.quantity -= packages
            shop_stock.quantity += packages

        # -----------------------------------------
        # 5. UPDATE PRODUCT STOCK BALANCES
        # -----------------------------------------
        product.storage_quantity = (
            float(product.storage_quantity or 0)
            - quantity_to_transfer
        )

        product.shop_quantity = (
            float(product.shop_quantity or 0)
            + quantity_to_transfer
        )

        product.quantity = (
            product.storage_quantity + product.shop_quantity
        )

        # -----------------------------------------
        # 6. RECORD STOCK MOVEMENT
        # -----------------------------------------
        movement = StockMovement(
            movement_type="Transfer",
            quantity=quantity_to_transfer,
            previous_quantity=previous_quantity,
            new_quantity=float(product.storage_quantity or 0),
            packaging_id=packaging.id if packaging else None,
            packages_moved=packages,
            package_size=package_size,
            source_location="storage",
            destination_location="shop",
            reference_type="stock_transfer",
            notes=f"Transferred {packages} {container_name}",
            product_id=product.id,
            shop_id=current_user.shop_id
        )

        db.session.add(movement)

        # Commit all stock changes together.
        db.session.commit()

        flash(
            f"Successfully transferred {packages} {container_name} "
            f"of {product.name} to Shop.",
            "success"
        )

    except Exception:
        db.session.rollback()
        app.logger.exception("Stock transfer failed for product %s", product_id)
        flash(
            "Transfer failed. Please check the application logs.",
            "danger"
        )

    return redirect(url_for("stock_operations"))


@app.route("/products")
@login_required
def products():

    products = Product.query.filter_by(
        shop_id=current_user.shop_id
    ).order_by(Product.name.asc()).all()

    total_products = len(products)

    # Total stock across storage and shop
    total_items = sum(
        product.quantity for product in products
    )

    # Stock currently available for selling
    shop_items = sum(
        product.shop_quantity for product in products
    )

    # Stock still held in storage
    storage_items = sum(
        product.storage_quantity for product in products
    )

    # Products with stock currently available for sale
    selling_products = sum(
        1 for product in products
        if product.shop_quantity > 0
    )

    # Products with stock in storage but none in the shop
    storage_only = sum(
        1 for product in products
        if product.storage_quantity > 0
        and product.shop_quantity <= 0
    )

    # Products with no stock available in the shop
    out_of_stock_in_shop = sum(
        1 for product in products
        if product.shop_quantity <= 0
    )

    # Products whose shop stock has reached the alert level
    low_stock = sum(
        1 for product in products
        if product.shop_quantity > 0
        and product.shop_quantity <= product.low_stock_level
    )

    stock_value = sum(
        product.buying_price * product.quantity
        for product in products
    )

    # Retrieve physical-count history for this shop.
    physical_counts = ProductPhysicalCount.query.filter_by(
        shop_id=current_user.shop_id
    ).order_by(
        ProductPhysicalCount.counted_at.desc(),
        ProductPhysicalCount.id.desc()
    ).all()

    return render_template(
        "products.html",
        products=products,
        total_products=total_products,
        total_items=total_items,
        shop_items=shop_items,
        storage_items=storage_items,
        selling_products=selling_products,
        storage_only=storage_only,
        out_of_stock_in_shop=out_of_stock_in_shop,
        low_stock=low_stock,
        stock_value=stock_value,
        physical_counts=physical_counts
    )

@app.route(
    "/products/<int:product_id>/physical-count",
    methods=["POST"]
)
@login_required
def record_physical_count(product_id):

    product = Product.query.filter_by(
        id=product_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    location = request.form.get("location", "").strip().lower()
    raw_count = request.form.get("physical_count", "").strip()
    raw_packaging_id = request.form.get("packaging_id", "").strip()

    if location not in ["storage", "shop"]:
        flash("Invalid stock location.", "danger")
        return redirect(url_for("stock_operations"))

    try:
        physical_count = int(raw_count)

        if physical_count < 0:
            raise ValueError

    except (ValueError, TypeError):
        flash("Enter a valid whole-number physical count.", "danger")
        return redirect(url_for("stock_operations"))

    product_type = (product.product_type or "general").lower()

    packaging = None

    if product_type == "general":
        package_name = "Pieces"
        package_size = 1.0

        system_container = ProductContainerStock.query.filter_by(
            product_id=product.id,
            packaging_id=None,
            location=location
        ).first()

    else:
        try:
            packaging_id = int(raw_packaging_id)
        except (ValueError, TypeError):
            flash("Select a valid package size.", "danger")
            return redirect(url_for("stock_operations"))

        packaging = ProductPackaging.query.filter_by(
            id=packaging_id,
            product_id=product.id,
            is_active=True
        ).first()

        if not packaging:
            flash("The selected package option was not found.", "danger")
            return redirect(url_for("stock_operations"))

        package_size = float(packaging.package_size)

        if not math.isfinite(package_size) or package_size <= 0:
            flash("The selected package has an invalid size.", "danger")
            return redirect(url_for("stock_operations"))

        package_name = packaging.package_name

        system_container = ProductContainerStock.query.filter_by(
            product_id=product.id,
            packaging_id=packaging.id,
            location=location
        ).first()

    system_packages = (
        system_container.quantity if system_container else 0
    )

    physical_quantity = physical_count * package_size
    system_quantity = system_packages * package_size
    difference = physical_quantity - system_quantity

    count_record = ProductPhysicalCount(
        product_id=product.id,
        packaging_id=packaging.id if packaging else None,
        shop_id=current_user.shop_id,
        counted_by=current_user.id,
        location=location,
        package_name=package_name,
        package_size=package_size,
        physical_count=physical_count,
        physical_quantity=physical_quantity,
        system_quantity=system_quantity,
        difference=difference
    )

    try:
        db.session.add(count_record)
        db.session.commit()

    except Exception:
        db.session.rollback()
        app.logger.exception(
            "Physical count recording failed for product %s",
            product.id
        )
        flash("Unable to record the physical count.", "danger")
        return redirect(url_for("stock_operations"))

    if difference > 0:
        result = "surplus"
    elif difference < 0:
        result = "shortage"
    else:
        result = "matches"

    flash(
        f"{product.name}: physical count recorded. "
        f"Result: {result}. Difference: {difference:g} "
        f"{product.stock_unit}. Inventory was not changed.",
        "success"
    )

    return redirect(url_for("stock_operations"))


@app.route("/stock-operations")
@login_required
def stock_operations():

    products = Product.query.filter_by(
        shop_id=current_user.shop_id
    ).order_by(Product.name.asc()).all()

    physical_counts = ProductPhysicalCount.query.filter_by(
        shop_id=current_user.shop_id
    ).order_by(
        ProductPhysicalCount.counted_at.desc(),
        ProductPhysicalCount.id.desc()
    ).limit(20).all()

    recent_transfers = StockMovement.query.filter(
        StockMovement.shop_id == current_user.shop_id,
        db.func.lower(StockMovement.movement_type) == "transfer"
    ).order_by(
        StockMovement.created_at.desc()
    ).limit(10).all()

    return render_template(
        "stock_operations.html",
        products=products,
        physical_counts=physical_counts,
        recent_transfers=recent_transfers
    )

@app.route("/products/add", methods=["GET", "POST"])
@login_required
def add_product():

    if request.method == "POST":
        try:
            # ---------------------------------
            # 1. BASIC PRODUCT DETAILS
            # ---------------------------------

            name = request.form.get("name", "").strip()
            category = request.form.get("category", "").strip()
            supplier = request.form.get("supplier", "").strip()
            product_type = request.form.get("product_type", "general")

            if not name or not category:
                raise ValueError("Product name and category are required.")

            buying_price = float(request.form.get("buying_price", ""))
            selling_price = float(request.form.get("selling_price", ""))

            low_stock_level = float(
                request.form.get(
                    "low_stock_level",
                    str(current_user.shop.default_low_stock_level)
                )
            )

            if product_type == "feed":
                stock_unit = "kg"
                selling_unit = "kg"
                bag_size = float(request.form.get("bag_size", ""))
                can_size = None

                if not math.isfinite(bag_size) or bag_size <= 0:
                    raise ValueError("Reference bag weight must be greater than zero.")

            elif product_type == "liquid":
                stock_unit = "litre"
                selling_unit = "litre"
                can_size = float(request.form.get("can_size", ""))
                bag_size = None

                if not math.isfinite(can_size) or can_size <= 0:
                    raise ValueError("Reference can capacity must be greater than zero.")

            elif product_type == "general":
                stock_unit = "piece"
                selling_unit = "piece"
                bag_size = None
                can_size = None

            else:
                raise ValueError("Please select a valid product type.")

            numeric_values = [
                buying_price,
                selling_price,
                low_stock_level
            ]

            if not all(math.isfinite(value) for value in numeric_values):
                raise ValueError("Please enter valid numerical values.")

            if any(value < 0 for value in numeric_values):
                raise ValueError("Prices and stock alert levels cannot be negative.")

            # ---------------------------------
            # 2. ADDITIONAL SELLING OPTIONS
            # ---------------------------------

            option_labels = request.form.getlist("option_label[]")
            option_quantities = request.form.getlist("option_quantity[]")
            option_prices = request.form.getlist("option_price[]")

            if not (
                len(option_labels)
                == len(option_quantities)
                == len(option_prices)
            ):
                raise ValueError("Invalid selling option information.")

            selling_options = []
            used_selling_labels = set()

            for label, quantity, price in zip(
                option_labels,
                option_quantities,
                option_prices
            ):
                label = label.strip()
                quantity = quantity.strip()
                price = price.strip()

                if not label and not quantity and not price:
                    continue

                if not label or not quantity or not price:
                    raise ValueError(
                        "Complete all fields for each selling option."
                    )

                quantity = float(quantity)
                price = float(price)

                if (
                    not math.isfinite(quantity)
                    or not math.isfinite(price)
                    or quantity <= 0
                    or price < 0
                ):
                    raise ValueError("Enter valid selling option quantities and prices.")

                # Convert numeric labels into readable unit labels.
                try:
                    numeric_label = float(label)
                    if math.isfinite(numeric_label):
                        label = f"{label} {selling_unit}"
                except ValueError:
                    pass

                label_key = label.lower()

                if label_key in used_selling_labels:
                    raise ValueError("Selling option names must be unique.")

                used_selling_labels.add(label_key)

                selling_options.append({
                    "label": label,
                    "quantity": quantity,
                    "price": price
                })

            # ---------------------------------
            # 3. PURCHASE PACKAGING OPTIONS
            # ---------------------------------

            package_names = request.form.getlist("purchase_package_name[]")
            package_sizes = request.form.getlist("purchase_package_size[]")
            storage_counts = request.form.getlist(
                "purchase_storage_packages[]"
            )
            shop_counts = request.form.getlist(
                "purchase_shop_packages[]"
            )

            if not (
                len(package_names)
                == len(package_sizes)
                == len(storage_counts)
                == len(shop_counts)
            ):
                raise ValueError("Invalid purchase packaging information.")

            purchase_packaging = []
            used_package_names = set()

            for package_name, size, storage_count, shop_count in zip(
                package_names,
                package_sizes,
                storage_counts,
                shop_counts
            ):
                package_name = package_name.strip()
                size = size.strip()
                storage_count = storage_count.strip()
                shop_count = shop_count.strip()

                # Ignore a completely empty optional row.
                if not package_name and not size and not storage_count and not shop_count:
                    continue

                if not package_name or not size:
                    raise ValueError(
                        "Each purchase packaging option needs a name and size."
                    )

                package_size = float(size)
                storage_packages_float = float(storage_count or 0)
                shop_packages_float = float(shop_count or 0)

                if (
                    not math.isfinite(package_size)
                    or package_size <= 0
                    or not math.isfinite(storage_packages_float)
                    or not math.isfinite(shop_packages_float)
                    or storage_packages_float < 0
                    or shop_packages_float < 0
                ):
                    raise ValueError("Enter valid package sizes and package counts.")

                if (
                    not storage_packages_float.is_integer()
                    or not shop_packages_float.is_integer()
                ):
                    raise ValueError(
                        "Opening package counts must be whole numbers."
                    )

                storage_packages = int(storage_packages_float)
                shop_packages = int(shop_packages_float)

                package_name_key = package_name.lower()

                if package_name_key in used_package_names:
                    raise ValueError(
                        "Purchase packaging names must be unique for this product."
                    )

                used_package_names.add(package_name_key)

                purchase_packaging.append({
                    "package_name": package_name,
                    "package_size": package_size,
                    "storage_packages": storage_packages,
                    "shop_packages": shop_packages
                })

            # ---------------------------------
            # 4. CALCULATE OPENING STOCK
            # ---------------------------------

            storage_quantity = math.fsum(
                item["package_size"] * item["storage_packages"]
                for item in purchase_packaging
            )

            shop_quantity = math.fsum(
                item["package_size"] * item["shop_packages"]
                for item in purchase_packaging
            )

            total_quantity = storage_quantity + shop_quantity

            # ---------------------------------
            # 5. CREATE PRODUCT
            # ---------------------------------

            product = Product(
                name=name,
                category=category,
                supplier=supplier,
                product_type=product_type,
                stock_unit=stock_unit,
                selling_unit=selling_unit,
                bag_size=bag_size,
                can_size=can_size,
                buying_price=buying_price,
                selling_price=selling_price,
                quantity=total_quantity,
                storage_quantity=storage_quantity,
                shop_quantity=shop_quantity,
                low_stock_level=low_stock_level,
                shop_id=current_user.shop_id
            )

            db.session.add(product)
            db.session.flush()

            # ---------------------------------
            # 6. SAVE SELLING OPTIONS
            # ---------------------------------

            for option in selling_options:
                selling_option = ProductSellingOption(
                    product_id=product.id,
                    unit_label=option["label"],
                    stock_quantity=option["quantity"],
                    selling_price=option["price"],
                    is_active=True
                )

                db.session.add(selling_option)

            # ---------------------------------
            # 7. SAVE PACKAGING AND PACKAGE STOCK
            # ---------------------------------

            for item in purchase_packaging:

                packaging = ProductPackaging(
                    product_id=product.id,
                    package_name=item["package_name"],
                    package_size=item["package_size"],
                    storage_packages=item["storage_packages"],
                    shop_packages=item["shop_packages"],
                    is_active=True
                )

                db.session.add(packaging)
                db.session.flush()

                # Storage package balance.
                db.session.add(
                    ProductContainerStock(
                        product_id=product.id,
                        packaging_id=packaging.id,
                        container_name=packaging.package_name,
                        container_size=packaging.package_size,
                        location="storage",
                        quantity=item["storage_packages"]
                    )
                )

                # Shop package balance.
                db.session.add(
                    ProductContainerStock(
                        product_id=product.id,
                        packaging_id=packaging.id,
                        container_name=packaging.package_name,
                        container_size=packaging.package_size,
                        location="shop",
                        quantity=item["shop_packages"]
                    )
                )

            # ---------------------------------
            # 8. SAVE EVERYTHING
            # ---------------------------------

            db.session.commit()

            flash(
                "Product added successfully with its packaging and opening stock.",
                "success"
            )

            return redirect(url_for("products"))

        except ValueError as e:
            db.session.rollback()
            flash(str(e), "danger")

        except Exception as e:
            db.session.rollback()
            app.logger.exception("Error adding product")
            flash(
                "An unexpected error occurred while adding the product.",
                "danger"
            )

    return render_template("add_product.html")


@app.route("/products/edit/<int:product_id>", methods=["GET", "POST"])
@login_required
def edit_product(product_id):

    product = Product.query.filter_by(
        id=product_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    if request.method == "POST":

        try:
            name = request.form.get("name", "").strip()
            category = request.form.get("category", "").strip()
            supplier = request.form.get("supplier", "").strip()

            buying_price = float(request.form.get("buying_price", ""))
            selling_price = float(request.form.get("selling_price", ""))

            low_stock_level = float(
                request.form.get("low_stock_level", "")
            )

            bag_size = product.bag_size
            can_size = product.can_size

            if product.product_type == "feed":
                bag_size = float(request.form.get("bag_size", ""))

                if not math.isfinite(bag_size) or bag_size <= 0:
                    raise ValueError(
                        "Bag weight must be greater than zero."
                    )

            elif product.product_type == "liquid":
                can_size = float(request.form.get("can_size", ""))

                if not math.isfinite(can_size) or can_size <= 0:
                    raise ValueError(
                        "Can capacity must be greater than zero."
                    )

            values = [
                buying_price,
                selling_price,
                low_stock_level
            ]

            if not all(math.isfinite(v) for v in values):
                raise ValueError(
                    "Please enter valid numerical values."
                )

            if any(v < 0 for v in values):
                raise ValueError(
                    "Prices and stock alert levels cannot be negative."
                )

            if not name or not category:
                raise ValueError(
                    "Product name and category are required."
                )

            # =========================================
            # EXISTING SELLING OPTIONS
            # =========================================

            existing_option_ids = request.form.getlist(
                "existing_selling_option_id[]"
            )

            existing_labels = request.form.getlist(
                "existing_option_label[]"
            )

            existing_quantities = request.form.getlist(
                "existing_option_quantity[]"
            )

            existing_prices = request.form.getlist(
                "existing_option_price[]"
            )

            active_option_ids = set(
                request.form.getlist("active_selling_option_ids[]")
            )

            if not (
                len(existing_option_ids)
                == len(existing_labels)
                == len(existing_quantities)
                == len(existing_prices)
            ):
                raise ValueError(
                    "Please check the existing selling options."
                )

            product_options = {
                str(option.id): option
                for option in product.selling_options
            }

            if len(set(existing_option_ids)) != len(existing_option_ids):
                raise ValueError(
                    "Duplicate selling-option records were submitted."
                )

            if set(existing_option_ids) != set(product_options.keys()):
                raise ValueError(
                    "The selling options have changed. Refresh the page "
                    "and try again."
                )

            if not active_option_ids.issubset(
                set(existing_option_ids)
            ):
                raise ValueError(
                    "Invalid selling-option selection."
                )

            selling_option_updates = []

            for option_id, label, quantity, price in zip(
                existing_option_ids,
                existing_labels,
                existing_quantities,
                existing_prices
            ):

                option = product_options[option_id]

                label = label.strip()
                quantity = float(quantity)
                price = float(price)

                if not label:
                    raise ValueError(
                        "Selling size names cannot be empty."
                    )

                if len(label) > 50:
                    raise ValueError(
                        "Selling size names cannot exceed 50 characters."
                    )

                if (
                    not math.isfinite(quantity)
                    or not math.isfinite(price)
                ):
                    raise ValueError(
                        "Selling measurements must contain valid numbers."
                    )

                if quantity <= 0 or price < 0:
                    raise ValueError(
                        "Stock quantities must be positive and prices "
                        "cannot be negative."
                    )

                # Check whether this option has been used in sales.
                has_sales = SaleItem.query.filter_by(
                    selling_option_id=option.id
                ).first() is not None

                # Historical sales retain their original values.
                # Do not change the label or stock deduction quantity
                # of an option that has already been used.
                if has_sales:

                    if (
                        label != option.unit_label
                        or not math.isclose(
                            quantity,
                            option.stock_quantity,
                            rel_tol=1e-9,
                            abs_tol=1e-9
                        )
                    ):
                        raise ValueError(
                            f"'{option.unit_label}' has already been used "
                            "in sales. Its name and stock quantity cannot "
                            "be changed. Deactivate it and add a new "
                            "selling size instead."
                        )

                selling_option_updates.append({
                    "option": option,
                    "label": label,
                    "quantity": quantity,
                    "price": price,
                    "active": option_id in active_option_ids
                })

            # =========================================
            # NEW SELLING OPTIONS
            # =========================================

            new_option_labels = request.form.getlist(
                "new_option_label[]"
            )

            new_option_quantities = request.form.getlist(
                "new_option_quantity[]"
            )

            new_option_prices = request.form.getlist(
                "new_option_price[]"
            )

            if not (
                len(new_option_labels)
                == len(new_option_quantities)
                == len(new_option_prices)
            ):
                raise ValueError(
                    "Please check the new selling options."
                )

            new_selling_options = []

            for label, quantity, price in zip(
                new_option_labels,
                new_option_quantities,
                new_option_prices
            ):

                label = label.strip()
                quantity = quantity.strip()
                price = price.strip()

                if not label and not quantity and not price:
                    continue

                if not label or not quantity or not price:
                    raise ValueError(
                        "Complete every new selling-option row."
                    )

                stock_quantity = float(quantity)
                option_price = float(price)

                if (
                    not math.isfinite(stock_quantity)
                    or not math.isfinite(option_price)
                ):
                    raise ValueError(
                        "New selling options must contain valid numbers."
                    )

                if stock_quantity <= 0 or option_price < 0:
                    raise ValueError(
                        "Selling quantities must be positive and prices "
                        "cannot be negative."
                    )

                if len(label) > 50:
                    raise ValueError(
                        "Selling size names cannot exceed 50 characters."
                    )

                new_selling_options.append({
                    "label": label,
                    "quantity": stock_quantity,
                    "price": option_price
                })

            # Check duplicate names among options that will be active.
            active_labels = set()

            for item in selling_option_updates:

                if not item["active"]:
                    continue

                normalized = item["label"].casefold()

                if normalized in active_labels:
                    raise ValueError(
                        "Active selling sizes must have unique names."
                    )

                active_labels.add(normalized)

            for item in new_selling_options:

                normalized = item["label"].casefold()

                if normalized in active_labels:
                    raise ValueError(
                        "Each active selling size must have a unique name."
                    )

                active_labels.add(normalized)

            # =========================================
            # EXISTING PURCHASE PACKAGING
            # =========================================

            existing_ids = request.form.getlist(
                "existing_packaging_id[]"
            )

            existing_names = request.form.getlist(
                "existing_package_name[]"
            )

            existing_sizes = request.form.getlist(
                "existing_package_size[]"
            )

            active_packaging_ids = set(
                request.form.getlist("active_packaging_ids[]")
            )

            if not (
                len(existing_ids)
                == len(existing_names)
                == len(existing_sizes)
            ):
                raise ValueError(
                    "Please check the existing packaging options."
                )

            product_packaging = {
                str(p.id): p
                for p in product.packaging_options
            }

            if len(set(existing_ids)) != len(existing_ids):
                raise ValueError(
                    "Duplicate packaging records were submitted."
                )

            if set(existing_ids) != set(product_packaging.keys()):
                raise ValueError(
                    "The packaging list has changed. Refresh the page."
                )

            if not active_packaging_ids.issubset(set(existing_ids)):
                raise ValueError("Invalid packaging selection.")

            packaging_updates = []
            active_package_names = set()

            for package_id, package_name, package_size in zip(
                existing_ids,
                existing_names,
                existing_sizes
            ):

                package = product_packaging[package_id]

                package_name = package_name.strip()
                package_size = float(package_size)

                if not package_name:
                    raise ValueError(
                        "Purchase packaging names cannot be empty."
                    )

                if len(package_name) > 100:
                    raise ValueError(
                        "Packaging names cannot exceed 100 characters."
                    )

                if (
                    not math.isfinite(package_size)
                    or package_size <= 0
                ):
                    raise ValueError(
                        "Package sizes must be greater than zero."
                    )

                is_active = package_id in active_packaging_ids

                # Match stock records using the exact packaging ID.
                container_records = ProductContainerStock.query.filter_by(
                    product_id=product.id,
                    packaging_id=package.id
                ).all()

                has_container_stock = any(
                    record.quantity > 0
                    for record in container_records
                )

                has_packaging_stock = (
                    package.storage_packages > 0
                    or package.shop_packages > 0
                )

                # Protect records already used in purchase orders
                # or stock movements.
                has_purchase_history = (
                    hasattr(PurchaseOrderItem, "packaging_id")
                    and PurchaseOrderItem.query.filter_by(
                        packaging_id=package.id
                    ).first() is not None
                )

                has_movement_history = (
                    hasattr(StockMovement, "packaging_id")
                    and StockMovement.query.filter_by(
                        packaging_id=package.id
                    ).first() is not None
                )

                identity_changed = (
                    package_name.casefold()
                    != package.package_name.casefold()
                    or not math.isclose(
                        package_size,
                        package.package_size,
                        rel_tol=1e-9,
                        abs_tol=1e-9
                    )
                )

                if identity_changed and (
                    has_packaging_stock
                    or has_container_stock
                    or has_purchase_history
                    or has_movement_history
                ):
                    raise ValueError(
                        f"'{package.package_name}' has stock or historical "
                        "records linked to it. Its name and size cannot be "
                        "changed. Deactivate it and add a new packaging option."
                    )

                if is_active:
                    normalized_name = package_name.casefold()

                    if normalized_name in active_package_names:
                        raise ValueError(
                            "Active packaging names must be unique."
                        )

                    active_package_names.add(normalized_name)

                packaging_updates.append({
                    "package": package,
                    "name": package_name,
                    "size": package_size,
                    "active": is_active,
                    "container_records": container_records
                })

            # =========================================
            # NEW PURCHASE PACKAGING
            # =========================================

            new_package_names = request.form.getlist(
                "purchase_package_name[]"
            )

            new_package_sizes = request.form.getlist(
                "purchase_package_size[]"
            )

            if len(new_package_names) != len(new_package_sizes):
                raise ValueError(
                    "Please check the new packaging options."
                )

            new_packaging = []

            for package_name, package_size in zip(
                new_package_names,
                new_package_sizes
            ):

                package_name = package_name.strip()
                package_size = package_size.strip()

                if not package_name and not package_size:
                    continue

                if not package_name or not package_size:
                    raise ValueError(
                        "Every new packaging option needs a name and size."
                    )

                size = float(package_size)

                if not math.isfinite(size) or size <= 0:
                    raise ValueError(
                        "New package sizes must be greater than zero."
                    )

                if len(package_name) > 100:
                    raise ValueError(
                        "Packaging names cannot exceed 100 characters."
                    )

                normalized_name = package_name.casefold()

                if normalized_name in active_package_names:
                    raise ValueError(
                        "Each active packaging option must have a unique name."
                    )

                active_package_names.add(normalized_name)

                new_packaging.append({
                    "package_name": package_name,
                    "package_size": size
                })

            # =========================================
            # UPDATE PRODUCT INFORMATION
            # =========================================

            product.name = name
            product.category = category
            product.buying_price = buying_price
            product.selling_price = selling_price
            product.low_stock_level = low_stock_level
            product.supplier = supplier or None

            product.bag_size = bag_size
            product.can_size = can_size

            # Preserve all existing stock quantities.
            # Do not change quantity, storage_quantity or shop_quantity.

            # =========================================
            # UPDATE EXISTING SELLING OPTIONS
            # =========================================

            for item in selling_option_updates:

                option = item["option"]

                option.unit_label = item["label"]
                option.stock_quantity = item["quantity"]

                # New price applies only to future sales.
                option.selling_price = item["price"]

                option.is_active = item["active"]

            # =========================================
            # ADD NEW SELLING OPTIONS
            # =========================================

            for item in new_selling_options:

                db.session.add(
                    ProductSellingOption(
                        product_id=product.id,
                        unit_label=item["label"],
                        stock_quantity=item["quantity"],
                        selling_price=item["price"],
                        is_active=True
                    )
                )

            # =========================================
            # UPDATE EXISTING PURCHASE PACKAGING
            # =========================================

            for item in packaging_updates:

                package = item["package"]

                package.package_name = item["name"]
                package.package_size = item["size"]
                package.is_active = item["active"]

                # Keep the exact linked container records updated.
                for record in item["container_records"]:
                    record.container_name = item["name"]
                    record.container_size = item["size"]

                # Create missing location records without changing
                # any existing package balances.
                existing_locations = {
                    record.location
                    for record in item["container_records"]
                }

                if "storage" not in existing_locations:
                    db.session.add(
                        ProductContainerStock(
                            product_id=product.id,
                            packaging_id=package.id,
                            container_name=item["name"],
                            container_size=item["size"],
                            location="storage",
                            quantity=int(package.storage_packages)
                        )
                    )

                if "shop" not in existing_locations:
                    db.session.add(
                        ProductContainerStock(
                            product_id=product.id,
                            packaging_id=package.id,
                            container_name=item["name"],
                            container_size=item["size"],
                            location="shop",
                            quantity=int(package.shop_packages)
                        )
                    )

            # =========================================
            # ADD NEW PURCHASE PACKAGING
            # =========================================

            for item in new_packaging:

                packaging = ProductPackaging(
                    product_id=product.id,
                    package_name=item["package_name"],
                    package_size=item["package_size"],
                    storage_packages=0,
                    shop_packages=0,
                    is_active=True
                )

                db.session.add(packaging)
                db.session.flush()

                # Create exact package identity records for both locations.
                db.session.add(
                    ProductContainerStock(
                        product_id=product.id,
                        packaging_id=packaging.id,
                        container_name=packaging.package_name,
                        container_size=packaging.package_size,
                        location="storage",
                        quantity=0
                    )
                )

                db.session.add(
                    ProductContainerStock(
                        product_id=product.id,
                        packaging_id=packaging.id,
                        container_name=packaging.package_name,
                        container_size=packaging.package_size,
                        location="shop",
                        quantity=0
                    )
                )

            db.session.commit()

            flash(
                "Product, selling options, prices and purchase packaging "
                "updated successfully!",
                "success"
            )

            return redirect(url_for("products"))

        except (ValueError, TypeError) as error:

            db.session.rollback()
            flash(str(error), "error")

        except Exception:

            db.session.rollback()

            app.logger.exception(
                "Failed to update product, selling options and packaging."
            )

            flash(
                "Unable to update the product. Please try again.",
                "error"
            )

    return render_template(
        "edit_product.html",
        product=product
    )

@app.route("/stock-history")
@login_required
def stock_history():

    # Get filter values from the URL
    search = request.args.get("search", "").strip()
    movement_type = request.args.get("movement_type", "").strip()
    selected_date = request.args.get("date", "").strip()
    delivery_id = request.args.get("delivery_id", type=int)

    # Start with this shop's stock movements only
    query = StockMovement.query.filter_by(
        shop_id=current_user.shop_id
    )

    # FILTER BY A SPECIFIC DELIVERY
    delivery = None

    if delivery_id:
        delivery = StockDelivery.query.filter_by(
            id=delivery_id,
            shop_id=current_user.shop_id
        ).first_or_404()

        query = query.filter(
            StockMovement.reference_type == "Delivery",
            StockMovement.reference_id == delivery.id
        )

    # PRODUCT SEARCH
    if search:
        query = query.join(
            Product,
            StockMovement.product_id == Product.id
        ).filter(
            Product.name.ilike(f"%{search}%"),
            Product.shop_id == current_user.shop_id
        )

    # MOVEMENT TYPE FILTER
    if movement_type:
        query = query.filter(
            StockMovement.movement_type == movement_type
        )

    # DATE FILTER
    if selected_date:
        try:
            selected_date_obj = datetime.strptime(
                selected_date,
                "%Y-%m-%d"
            )

            next_date = selected_date_obj.replace(
                hour=0,
                minute=0,
                second=0,
                microsecond=0
            )

            following_date = next_date + timedelta(days=1)

            query = query.filter(
                StockMovement.created_at >= next_date,
                StockMovement.created_at < following_date
            )

        except ValueError:
            selected_date = ""


     # GET MOVEMENTS AFTER APPLYING ALL FILTERS
    movements = query.order_by(
        StockMovement.created_at.desc()
    ).all()

    # Get delivery details using one query
    delivery_references = {}

    delivery_ids = {
        movement.reference_id
        for movement in movements
        if (
            movement.reference_type == "Delivery"
            and movement.reference_id
        )
    }

    if delivery_ids:
        deliveries = StockDelivery.query.filter(
            StockDelivery.id.in_(delivery_ids),
            StockDelivery.shop_id == current_user.shop_id
        ).all()

        deliveries_by_id = {
            item.id: item
            for item in deliveries
        }

        for movement in movements:
            if movement.reference_type == "Delivery":
                referenced_delivery = deliveries_by_id.get(
                    movement.reference_id
                )

                if referenced_delivery:
                    delivery_references[movement.id] = (
                        referenced_delivery
                    )


    # SUMMARY CARDS
    total_movements = len(movements)

    total_stock_in = sum(
        movement.quantity
        for movement in movements
        if movement.movement_type == "Stock In"
    )

    total_stock_out = sum(
        movement.quantity
        for movement in movements
        if movement.movement_type == "Stock Out"
    )

    # Current stock remains the shop's actual inventory,
    # regardless of the filters applied above.
    total_current_stock = db.session.query(
        db.func.coalesce(
            db.func.sum(Product.quantity),
            0
        )
    ).filter(
        Product.shop_id == current_user.shop_id
    ).scalar()

    # WAS A FILTER USED?
    filters_applied = bool(
        search or
        movement_type or
        selected_date or
        delivery_id
    )

    return render_template(
        "stock_history.html",
        movements=movements,
        total_movements=total_movements,
        total_stock_in=total_stock_in,
        total_stock_out=total_stock_out,
        total_current_stock=total_current_stock,
        search=search,
        movement_type=movement_type,
        selected_date=selected_date,
        filters_applied=filters_applied,
        delivery_references=delivery_references,
        delivery_id=delivery_id,
        delivery=delivery
    )

@app.route("/sales")
@login_required
def sales():

    products = Product.query.filter_by(
        shop_id=current_user.shop_id
    ).order_by(Product.name.asc()).all()

    return render_template(
        "sales.html",
        products=products
    )


@app.route("/sales/complete", methods=["POST"])
@login_required
def complete_sale():
    from flask import jsonify

    def error_response(message, status_code=400):
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify(
                success=False,
                message=message
            ), status_code

        return message, status_code

    try:
        product_id = request.form.get("product_id", type=int)

        selling_option_id = request.form.get(
            "selling_option_id", type=int
        )

        unit_code = request.form.get(
            "unit_code", ""
        ).strip().lower()

        try:
            quantity = float(request.form.get("quantity", "0"))
        except (TypeError, ValueError):
            return error_response("Please enter a valid quantity.")

        if not product_id:
            return error_response("Please select a product.")

        if not math.isfinite(quantity) or quantity <= 0:
            return error_response(
                "Quantity must be a positive number."
            )

        product = Product.query.filter_by(
            id=product_id,
            shop_id=current_user.shop_id
        ).first()

        if product is None:
            return error_response(
                "Product not found in your shop.", 404
            )

        product_type = (
            product.product_type or "general"
        ).strip().lower()

        is_liquid_product = product_type == "liquid"

        # -----------------------------------------
        # 1. DETERMINE SELLING OPTION AND CONVERSION
        # -----------------------------------------

        is_bag_sale = False
        selected_option_id = None

        if selling_option_id:

            option = ProductSellingOption.query.filter_by(
                id=selling_option_id,
                product_id=product.id,
                is_active=True
            ).first()

            if option is None:
                return error_response(
                    "The selected selling option is invalid."
                )

            unit_label = option.unit_label
            conversion = float(option.stock_quantity)
            unit_price = float(option.selling_price)

            selected_option_id = option.id

            is_bag_sale = (
                product_type == "feed"
                and "bag" in unit_label.lower()
            )

        else:

            if unit_code == "base":

                conversion = 1.0
                unit_label = product.stock_unit
                unit_price = float(product.selling_price)

            elif (
                unit_code == "subunit"
                and product_type == "feed"
                and (product.stock_unit or "").lower() == "kg"
            ):

                # 1 gram = 0.001 kg
                conversion = 0.001
                unit_label = "g"

                unit_price = (
                    float(product.selling_price) * conversion
                )

            else:
                return error_response(
                    "Please select a valid selling size."
                )

        if is_liquid_product and not selected_option_id:
            return error_response(
                "Please select a configured liquid selling size."
            )

        if (
            is_liquid_product or is_bag_sale
        ) and not quantity.is_integer():

            return error_response(
                "Liquid containers and feed bags must be sold "
                "in whole numbers."
            )

        if (
            not math.isfinite(conversion)
            or conversion <= 0
            or not math.isfinite(unit_price)
            or unit_price < 0
        ):
            return error_response(
                "The selected selling option has invalid settings."
            )

        stock_deducted = quantity * conversion
        total_amount = quantity * unit_price

        if (
            not math.isfinite(stock_deducted)
            or not math.isfinite(total_amount)
        ):
            return error_response(
                "The sale quantity or amount is too large."
            )

        # -----------------------------------------
        # 2. ALL SALES COME FROM SHOP
        # -----------------------------------------

        stock_location = "shop"

        available_stock = float(product.shop_quantity or 0)

        if stock_deducted > available_stock + 1e-9:
            return error_response(
                f"Insufficient stock in Shop. "
                f"Available: {available_stock:g} "
                f"{product.stock_unit}."
            )

        packaging_rows = ProductPackaging.query.filter_by(
            product_id=product.id,
            is_active=True
        ).all()

        shop_container_rows = ProductContainerStock.query.filter_by(
            product_id=product.id,
            location="shop"
        ).all()

        # -----------------------------------------
        # 3. FIND PHYSICAL PACKAGE RECORDS
        # -----------------------------------------

        def find_packaging(package_size):

            for packaging in packaging_rows:

                if math.isclose(
                    float(packaging.package_size),
                    package_size,
                    rel_tol=1e-9,
                    abs_tol=1e-6
                ):
                    return packaging

            return None

        def find_container(package_size):

            for container in shop_container_rows:

                if math.isclose(
                    float(container.container_size),
                    package_size,
                    rel_tol=1e-9,
                    abs_tol=1e-6
                ):
                    return container

            return None

        # -----------------------------------------
        # 4. PREPARE PACKAGE OPENING IF NECESSARY
        # -----------------------------------------

        packages_to_open = []

        if is_bag_sale:

            # A full bag must match an actual package size.
            matching_packaging = find_packaging(conversion)
            matching_container = find_container(conversion)

            if (
                matching_packaging is None
                or matching_container is None
            ):
                return error_response(
                    "The full bag package count has not been "
                    "recorded in Shop. Please check your Shop "
                    "packaging records."
                )

            packaging_count = float(
                matching_packaging.shop_packages or 0
            )

            container_count = float(
                matching_container.quantity or 0
            )

            if (
                not packaging_count.is_integer()
                or not container_count.is_integer()
                or packaging_count != container_count
            ):
                return error_response(
                    "The Shop package records do not match. "
                    "Please reconcile the package counts."
                )

            available_bags = int(packaging_count)

            if quantity > available_bags:
                return error_response(
                    f"Insufficient full bags in Shop. "
                    f"Available: {available_bags} bags."
                )

        else:

            # -------------------------------------
            # CALCULATE EXISTING LOOSE STOCK
            # -------------------------------------

            packaged_stock = 0.0

            valid_packages = []

            for packaging in packaging_rows:

                package_size = float(packaging.package_size)
                package_count = float(
                    packaging.shop_packages or 0
                )

                if (
                    not math.isfinite(package_size)
                    or package_size <= 0
                    or not math.isfinite(package_count)
                    or package_count < 0
                    or not package_count.is_integer()
                ):
                    return error_response(
                        "Invalid Shop packaging records. "
                        "Please check your inventory."
                    )

                packaged_stock += package_size * package_count

                if package_count > 0:

                    valid_packages.append({
                        "packaging": packaging,
                        "size": package_size,
                        "count": int(package_count)
                    })

            # Difference represents already-opened/loose stock.
            loose_stock = available_stock - packaged_stock

            if loose_stock < -1e-6:
                return error_response(
                    "Your Shop stock quantity is lower than the "
                    "recorded full package quantity. Please "
                    "reconcile your inventory before selling."
                )

            loose_stock = max(0.0, loose_stock)

            # -------------------------------------
            # OPEN PACKAGES IF LOOSE STOCK IS LOW
            # -------------------------------------

            shortage = stock_deducted - loose_stock

            if shortage > 1e-9:

                # Open the smallest available packages first.
                valid_packages.sort(
                    key=lambda item: item["size"]
                )

                for item in valid_packages:

                    if shortage <= 1e-9:
                        break

                    packaging = item["packaging"]
                    package_size = item["size"]
                    package_count = item["count"]

                    container = find_container(package_size)

                    if container is None:
                        return error_response(
                            "A Shop physical package record is "
                            "missing. Please check your inventory."
                        )

                    container_count = float(
                        container.quantity or 0
                    )

                    if (
                        not container_count.is_integer()
                        or int(container_count) != package_count
                    ):
                        return error_response(
                            "The physical package counts do not "
                            "match. Please reconcile your inventory."
                        )

                    packages_needed = int(
                        math.ceil(
                            shortage / package_size - 1e-12
                        )
                    )

                    packages_to_open_count = min(
                        packages_needed,
                        package_count
                    )

                    if packages_to_open_count <= 0:
                        continue

                    packages_to_open.append((
                        packaging,
                        container,
                        packages_to_open_count
                    ))

                    newly_opened_quantity = (
                        packages_to_open_count * package_size
                    )

                    shortage -= newly_opened_quantity

                if shortage > 1e-6:
                    return error_response(
                        "Insufficient loose stock and unopened "
                        "packages in Shop."
                    )

        # -----------------------------------------
        # 5. VALIDATE SHOP AND PAYMENT METHOD
        # -----------------------------------------

        shop = Shop.query.filter_by(
            id=current_user.shop_id
        ).first()

        if shop is None:
            return error_response("Shop not found.", 404)

        payment_method = request.form.get(
            "payment_method", "Cash"
        ).strip()

        if payment_method not in ["Cash", "M-Pesa", "Bank"]:
            return error_response("Invalid payment method.")

        if payment_method == "Bank" and not shop.accept_bank_transfer:
            return error_response(
                "Bank transfers are not enabled for this shop."
            )

        if payment_method == "M-Pesa" and not shop.accept_mpesa:
            return error_response(
                "M-Pesa payments are not enabled for this shop."
            )

        if payment_method == "Cash":
            payment_status = "Paid"
            amount_paid = total_amount
        else:
            payment_status = "Pending"
            amount_paid = 0.0

        # -----------------------------------------
        # 6. CREATE SALE
        # -----------------------------------------

        new_sale = Sale(
            total_amount=total_amount,
            payment_method=payment_method,
            payment_status=payment_status,
            amount_paid=amount_paid,
            payment_reference=None,
            shop_id=current_user.shop_id
        )

        db.session.add(new_sale)
        db.session.flush()

        sale_item = SaleItem(
            quantity=quantity,
            selling_price=unit_price,
            total_price=total_amount,
            stock_quantity=stock_deducted,
            unit_label=unit_label,
            selling_option_id=selected_option_id,
            sale_id=new_sale.id,
            product_id=product.id,
            shop_id=current_user.shop_id
        )

        db.session.add(sale_item)

        # -----------------------------------------
        # 7. DEDUCT STOCK FOR CONFIRMED CASH SALES
        # -----------------------------------------

        if payment_status == "Paid":

            previous_location_stock = float(
                product.shop_quantity or 0
            )

            if is_bag_sale:

                # Selling a full bag reduces one full package.
                package_count = int(quantity)

                matching_packaging.shop_packages = max(
                    0,
                    int(matching_packaging.shop_packages or 0)
                    - package_count
                )

                matching_container.quantity = max(
                    0,
                    int(matching_container.quantity or 0)
                    - package_count
                )

            else:

                # Open packages only when loose stock is insufficient.
                # Opening does not reduce the total stock quantity.
                for packaging, container, packages_opened in (
                    packages_to_open
                ):

                    packaging.shop_packages = max(
                        0,
                        int(packaging.shop_packages or 0)
                        - packages_opened
                    )

                    container.quantity = max(
                        0,
                        int(container.quantity or 0)
                        - packages_opened
                    )

            # Deduct only the actual quantity sold.
            product.shop_quantity = max(
                0.0,
                previous_location_stock - stock_deducted
            )

            # Keep total stock synchronized.
            product.quantity = (
                float(product.storage_quantity or 0)
                + float(product.shop_quantity or 0)
            )

            new_location_stock = float(
                product.shop_quantity
            )

            # Record stock movement.
            db.session.add(StockMovement(
                movement_type="Stock Out",
                quantity=stock_deducted,
                previous_quantity=previous_location_stock,
                new_quantity=new_location_stock,
                source_location="shop",
                destination_location=None,
                reference_type="Sale",
                reference_id=new_sale.id,
                notes=(
                    f"Sale #{new_sale.id}: "
                    f"{quantity:g} {unit_label}. "
                    f"Deducted from Shop."
                ),
                product_id=product.id,
                shop_id=current_user.shop_id
            ))

        # -----------------------------------------
        # 8. SAVE TRANSACTION
        # -----------------------------------------

        db.session.commit()

        sale_url = url_for(
            "sale_details",
            sale_id=new_sale.id
        )

        if request.headers.get("X-Requested-With") == "XMLHttpRequest":

            return jsonify(
                success=True,
                sale_id=new_sale.id,
                sale_url=sale_url,
                payment_method=payment_method,
                payment_status=payment_status,
                total_amount=total_amount
            )

        return redirect(sale_url)

    except Exception:
        db.session.rollback()

        app.logger.exception(
            "Failed to complete sale"
        )

        return error_response(
            "The sale could not be saved. Please try again.",
            500
        )


@app.route("/sales/history")
@login_required
def sales_history():

    # Get all sales belonging to the current shop
    sales = Sale.query.filter_by(
        shop_id=current_user.shop_id
    ).order_by(
        Sale.created_at.desc()
    ).all()

    # Only confirmed paid sales count toward sales totals
    paid_sales = [
        sale for sale in sales
        if sale.payment_status == "Paid"
    ]

    # Total number of paid sales
    total_sales = len(paid_sales)

    # Total confirmed revenue
    total_revenue = sum(
        sale.amount_paid or 0.0
        for sale in paid_sales
    )

    # Total items in paid sales
    total_items_sold = sum(
        item.quantity
        for sale in paid_sales
        for item in sale.items
    )

    # Today's paid sales
    today = db.func.date(db.func.now())

    todays_sales = Sale.query.filter(
        Sale.shop_id == current_user.shop_id,
        Sale.payment_status == "Paid",
        db.func.date(Sale.created_at) == today
    ).all()

    todays_revenue = sum(
        sale.amount_paid or 0.0
        for sale in todays_sales
    )

    return render_template(
        "sales_history.html",
        sales=sales,
        total_sales=total_sales,
        total_revenue=total_revenue,
        total_items_sold=total_items_sold,
        todays_revenue=todays_revenue
    )


@app.route("/sales/<int:sale_id>")
@login_required
def sale_details(sale_id):

    sale = Sale.query.filter_by(
        id=sale_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    return render_template(
        "sale_details.html",
        sale=sale
    )

@app.route("/sales/<int:sale_id>/confirm-bank-payment", methods=["POST"])
@login_required
def confirm_bank_payment(sale_id):

    sale = Sale.query.filter_by(
        id=sale_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    def reject(message):
        db.session.rollback()
        flash(message, "error")
        return redirect(
            url_for("sale_details", sale_id=sale.id)
        )

    if sale.payment_method != "Bank":
        return reject(
            "Only bank transfer sales can be confirmed here."
        )

    if sale.payment_status != "Pending":
        return reject(
            "This sale is not awaiting payment confirmation."
        )

    reference = request.form.get(
        "payment_reference", ""
    ).strip()

    if not reference:
        return reject(
            "Enter the bank transaction reference."
        )

    # Verify the actual bank payment before confirming.
    duplicate_reference = Sale.query.filter(
        Sale.shop_id == current_user.shop_id,
        Sale.payment_status == "Paid",
        Sale.payment_reference.isnot(None),
        db.func.lower(Sale.payment_reference)
        == reference.lower(),
        Sale.id != sale.id
    ).first()

    if duplicate_reference:
        return reject(
            "This transaction reference has already been used."
        )

    sale_items = SaleItem.query.filter_by(
        sale_id=sale.id,
        shop_id=current_user.shop_id
    ).all()

    if not sale_items:
        return reject("No items were found for this sale.")

    try:
        # ------------------------------------------------
        # 1. PREPARE VIRTUAL STOCK BALANCES
        # ------------------------------------------------

        product_states = {}
        movement_plans = []

        for item in sale_items:

            product = Product.query.filter_by(
                id=item.product_id,
                shop_id=current_user.shop_id
            ).first()

            if product is None:
                return reject(
                    "A product in this sale could not be found."
                )

            item_quantity = float(item.quantity or 0)
            stock_deducted = float(
                item.stock_quantity or 0
            )

            if (
                not math.isfinite(item_quantity)
                or item_quantity <= 0
                or not math.isfinite(stock_deducted)
                or stock_deducted <= 0
            ):
                return reject(
                    f"Invalid stock quantity recorded for "
                    f"{product.name}. Please review this sale."
                )

            product_type = (
                product.product_type or "general"
            ).strip().lower()

            is_bag_sale = (
                product_type == "feed"
                and "bag" in (item.unit_label or "").lower()
            )

            # Load each product's stock state only once.
            if product.id not in product_states:

                packaging_rows = ProductPackaging.query.filter_by(
                    product_id=product.id,
                    is_active=True
                ).all()

                container_rows = ProductContainerStock.query.filter_by(
                    product_id=product.id,
                    location="shop"
                ).all()

                package_states = []

                for packaging in packaging_rows:

                    package_size = float(
                        packaging.package_size or 0
                    )

                    package_count = float(
                        packaging.shop_packages or 0
                    )

                    if (
                        not math.isfinite(package_size)
                        or package_size <= 0
                        or not math.isfinite(package_count)
                        or package_count < 0
                        or not package_count.is_integer()
                    ):
                        return reject(
                            f"Invalid Shop packaging records for "
                            f"{product.name}."
                        )

                    matching_containers = [
                        container
                        for container in container_rows
                        if math.isclose(
                            float(container.container_size),
                            package_size,
                            rel_tol=1e-9,
                            abs_tol=1e-6
                        )
                    ]

                    if len(matching_containers) > 1:
                        return reject(
                            f"Duplicate physical package records "
                            f"found for {product.name}."
                        )

                    container = (
                        matching_containers[0]
                        if matching_containers
                        else None
                    )

                    package_states.append({
                        "packaging": packaging,
                        "container": container,
                        "size": package_size,
                        "count": int(package_count)
                    })

                product_states[product.id] = {
                    "product": product,
                    "shop_quantity": float(
                        product.shop_quantity or 0
                    ),
                    "packages": package_states
                }

            state = product_states[product.id]

            shop_before = state["shop_quantity"]

            if stock_deducted > shop_before + 1e-9:
                return reject(
                    f"Insufficient Shop stock for {product.name}. "
                    f"Available: {shop_before:g} "
                    f"{product.stock_unit}."
                )

            packages = state["packages"]
            package_changes = []

            # ------------------------------------------------
            # 2. FULL BAG SALE
            # ------------------------------------------------

            if is_bag_sale:

                if not item_quantity.is_integer():
                    return reject(
                        "Full bags must be sold in whole numbers."
                    )

                package_size = (
                    stock_deducted / item_quantity
                )

                matching_packages = [
                    package
                    for package in packages
                    if math.isclose(
                        package["size"],
                        package_size,
                        rel_tol=1e-9,
                        abs_tol=1e-6
                    )
                ]

                if len(matching_packages) != 1:
                    return reject(
                        f"The full bag package record for "
                        f"{product.name} could not be identified."
                    )

                package = matching_packages[0]
                container = package["container"]

                if container is None:
                    return reject(
                        f"The physical Shop package record for "
                        f"{product.name} is missing."
                    )

                container_count = float(
                    container.quantity or 0
                )

                if (
                    not container_count.is_integer()
                    or int(container_count) != package["count"]
                ):
                    return reject(
                        f"Package counts do not match for "
                        f"{product.name}. Reconcile the inventory."
                    )

                bags_sold = int(item_quantity)

                if bags_sold > package["count"]:
                    return reject(
                        f"Insufficient unopened bags of "
                        f"{product.name} in Shop."
                    )

                package["count"] -= bags_sold

                package_changes.append(package)

            # ------------------------------------------------
            # 3. LOOSE QUANTITY SALE
            # ------------------------------------------------

            else:

                packaged_stock = sum(
                    package["size"] * package["count"]
                    for package in packages
                )

                loose_stock = shop_before - packaged_stock

                if loose_stock < -1e-6:
                    return reject(
                        f"Shop stock and package records do not "
                        f"match for {product.name}."
                    )

                loose_stock = max(0.0, loose_stock)

                shortage = stock_deducted - loose_stock

                if shortage > 1e-9:

                    # Open the smallest available packages first.
                    available_packages = sorted(
                        packages,
                        key=lambda package: package["size"]
                    )

                    for package in available_packages:

                        if shortage <= 1e-9:
                            break

                        if package["count"] <= 0:
                            continue

                        container = package["container"]

                        if container is None:
                            return reject(
                                f"A physical Shop package record "
                                f"is missing for {product.name}."
                            )

                        container_count = float(
                            container.quantity or 0
                        )

                        if (
                            not container_count.is_integer()
                            or int(container_count) != package["count"]
                        ):
                            return reject(
                                f"Package counts do not match for "
                                f"{product.name}."
                            )

                        packages_needed = int(
                            math.ceil(
                                shortage / package["size"] - 1e-12
                            )
                        )

                        packages_opened = min(
                            packages_needed,
                            package["count"]
                        )

                        if packages_opened <= 0:
                            continue

                        package["count"] -= packages_opened

                        package_changes.append(package)

                        shortage -= (
                            packages_opened * package["size"]
                        )

                    if shortage > 1e-6:
                        return reject(
                            f"Insufficient loose stock and unopened "
                            f"packages for {product.name}."
                        )

            # Opening a package does not deduct its contents.
            # Only the actual quantity sold is deducted.
            state["shop_quantity"] = max(
                0.0,
                shop_before - stock_deducted
            )

            movement_plans.append({
                "product": product,
                "quantity": stock_deducted,
                "previous": shop_before,
                "new": state["shop_quantity"],
                "unit_label": item.unit_label,
                "sale_id": sale.id
            })

        # ------------------------------------------------
        # 4. ATOMICALLY CLAIM THE PENDING PAYMENT
        # ------------------------------------------------

        updated_rows = Sale.query.filter_by(
            id=sale.id,
            shop_id=current_user.shop_id,
            payment_method="Bank",
            payment_status="Pending"
        ).update(
            {
                "payment_status": "Paid",
                "amount_paid": sale.total_amount,
                "payment_reference": reference
            },
            synchronize_session=False
        )

        if updated_rows != 1:
            db.session.rollback()
            flash(
                "This sale was already processed. "
                "Refresh and check its status.",
                "error"
            )
            return redirect(
                url_for("sale_details", sale_id=sale.id)
            )

        # Update the in-memory sale object.
        sale.payment_status = "Paid"
        sale.amount_paid = sale.total_amount
        sale.payment_reference = reference

        # ------------------------------------------------
        # 5. APPLY PACKAGE AND PRODUCT STOCK CHANGES
        # ------------------------------------------------

        for state in product_states.values():

            product = state["product"]

            for package in state["packages"]:

                packaging = package["packaging"]
                container = package["container"]

                packaging.shop_packages = package["count"]

                if container is not None:
                    container.quantity = package["count"]

            product.shop_quantity = state["shop_quantity"]

            product.quantity = (
                float(product.storage_quantity or 0)
                + float(product.shop_quantity or 0)
            )

        # ------------------------------------------------
        # 6. RECORD STOCK MOVEMENTS
        # ------------------------------------------------

        for movement in movement_plans:

            db.session.add(StockMovement(
                movement_type="Stock Out",
                quantity=movement["quantity"],
                previous_quantity=movement["previous"],
                new_quantity=movement["new"],
                source_location="shop",
                destination_location=None,
                reference_type="Sale",
                reference_id=movement["sale_id"],
                notes=(
                    f"Bank payment confirmed for Sale "
                    f"#{movement['sale_id']}: "
                    f"{movement['unit_label']}. "
                    f"Deducted from Shop."
                ),
                product_id=movement["product"].id,
                shop_id=current_user.shop_id
            ))

        # ------------------------------------------------
        # 7. COMMIT EVERYTHING TOGETHER
        # ------------------------------------------------

        db.session.commit()

    except Exception:

        db.session.rollback()

        app.logger.exception(
            "Bank confirmation failed for sale %s",
            sale_id
        )

        flash(
            "Bank confirmation failed. Check the sale status "
            "before trying again.",
            "error"
        )

        return redirect(
            url_for("sale_details", sale_id=sale_id)
        )

    flash(
        "Bank payment confirmed and Shop stock updated successfully.",
        "success"
    )

    return redirect(
        url_for("sale_details", sale_id=sale_id)
    )


# =========================================
# SUPPLIERS
# =========================================

@app.route("/suppliers")
@login_required
def suppliers():

    suppliers = Supplier.query.filter_by(
        shop_id=current_user.shop_id
    ).order_by(
        Supplier.name.asc()
    ).all()

    return render_template(
        "suppliers.html",
        suppliers=suppliers
    )


@app.route("/suppliers/add", methods=["GET", "POST"])
@login_required
def add_supplier():

    if request.method == "POST":

        name = request.form["name"].strip()
        phone = request.form["phone"].strip()
        email = request.form["email"].strip()
        address = request.form["address"].strip()
        kra_pin = request.form["kra_pin"].strip()
        notes = request.form["notes"].strip()

        if not name:
            return "Supplier name is required."

        new_supplier = Supplier(
            name=name,
            phone=phone,
            email=email,
            address=address,
            kra_pin=kra_pin,
            notes=notes,
            shop_id=current_user.shop_id
        )

        db.session.add(new_supplier)
        db.session.commit()

        return redirect(url_for("suppliers"))

    return render_template("add_supplier.html")


@app.route("/suppliers/<int:supplier_id>/edit", methods=["GET", "POST"])
@login_required
def edit_supplier(supplier_id):

    supplier = Supplier.query.filter_by(
        id=supplier_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    if request.method == "POST":

        name = request.form["name"].strip()
        phone = request.form["phone"].strip()
        email = request.form["email"].strip()
        address = request.form["address"].strip()
        kra_pin = request.form["kra_pin"].strip()
        notes = request.form["notes"].strip()

        status = request.form.get(
            "status",
            "Active"
        )

        if not name:
            return "Supplier name is required."

        supplier.name = name
        supplier.phone = phone
        supplier.email = email
        supplier.address = address
        supplier.kra_pin = kra_pin
        supplier.notes = notes
        supplier.status= status

        db.session.commit()

        return redirect(
            url_for(
                "supplier_details",
                supplier_id=supplier.id
            )
        )

    return render_template(
        "edit_supplier.html",
        supplier=supplier
    )

# =========================================
# SUPPLIER DETAILS
# =========================================
@app.route("/suppliers/<int:supplier_id>")
@login_required
def supplier_details(supplier_id):

    supplier = Supplier.query.filter_by(
        id=supplier_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    purchase_orders = PurchaseOrder.query.filter_by(
        supplier_id=supplier.id,
        shop_id=current_user.shop_id
    ).order_by(
        PurchaseOrder.order_date.desc()
    ).all()

    deliveries = StockDelivery.query.filter_by(
        supplier_id=supplier.id,
        shop_id=current_user.shop_id
    ).order_by(
        StockDelivery.delivery_date.desc()
    ).all()

     # Load payment history for this supplier
    payments = SupplierPayment.query.filter_by(
        supplier_id=supplier.id,
        shop_id=current_user.shop_id
    ).order_by(
        SupplierPayment.payment_date.desc()
    ).all()

    # Calculate supplier totals
    total_purchase_value = sum(
        order.expected_total or 0
        for order in purchase_orders
    )


    total_purchase_value = sum(
        order.expected_total or 0
        for order in purchase_orders
    )

    total_deliveries_value = sum(
        delivery.total_amount or 0
        for delivery in deliveries
    )

    total_payments_value = (
        db.session.query(func.sum(SupplierPayment.amount))
        .filter_by(
            supplier_id=supplier.id,
            shop_id=current_user.shop_id,
            payment_status="Paid"
        )
        .scalar()
        or 0
    )

    outstanding_value = max(
        total_deliveries_value - total_payments_value,
        0
    )

    return render_template(
        "supplier_details.html",
        supplier=supplier,
        purchase_orders=purchase_orders,
        deliveries=deliveries,
        payments=payments,
        total_purchase_value=total_purchase_value,
        total_deliveries_value=total_deliveries_value,
        total_payments_value=total_payments_value,
        outstanding_value=outstanding_value
    )


@app.route("/suppliers/<int:supplier_id>/deliveries/<int:delivery_id>/pay",
    methods=["POST"]
)
@login_required
def record_supplier_payment(supplier_id, delivery_id):

    supplier = Supplier.query.filter_by(
        id=supplier_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    delivery = StockDelivery.query.filter_by(
        id=delivery_id,
        supplier_id=supplier.id,
        shop_id=current_user.shop_id
    ).first_or_404()

    # Validate the payment method.
    payment_method = request.form.get(
        "payment_method", "Cash"
    ).strip()

    if payment_method not in ["Cash", "M-Pesa", "Bank"]:
        flash("Invalid payment method.", "error")
        return redirect(
            url_for("supplier_details", supplier_id=supplier.id)
        )

    # Validate the amount.
    try:
        amount = float(request.form.get("amount", 0))
    except (ValueError, TypeError):
        flash("Please enter a valid payment amount.", "error")
        return redirect(
            url_for("supplier_details", supplier_id=supplier.id)
        )

    if not math.isfinite(amount) or amount <= 0:
        flash("Payment amount must be greater than zero.", "error")
        return redirect(
            url_for("supplier_details", supplier_id=supplier.id)
        )

    reference_number = request.form.get(
        "reference_number", ""
    ).strip()

    notes = request.form.get("notes", "").strip()

    # Bank and M-Pesa payments require a transaction reference.
    if payment_method in ["Bank", "M-Pesa"] and not reference_number:
        flash(
            "Enter the bank or M-Pesa transaction reference.",
            "error"
        )
        return redirect(
            url_for("supplier_details", supplier_id=supplier.id)
        )

    # Prevent a reference from being reused in this shop.
    if reference_number:
        duplicate_reference = SupplierPayment.query.filter(
            SupplierPayment.shop_id == current_user.shop_id,
            SupplierPayment.reference_number.isnot(None),
            func.lower(SupplierPayment.reference_number)
            == reference_number.lower()
        ).first()

        if duplicate_reference:
            flash(
                "This transaction reference has already been used.",
                "error"
            )
            return redirect(
                url_for("supplier_details", supplier_id=supplier.id)
            )

    # Only confirmed payments reduce the delivery balance.
    paid_so_far = (
        db.session.query(func.sum(SupplierPayment.amount))
        .filter_by(
            supplier_id=supplier.id,
            delivery_id=delivery.id,
            shop_id=current_user.shop_id,
            payment_status="Paid"
        )
        .scalar()
        or 0
    )

    balance = max(
        (delivery.total_amount or 0) - paid_so_far,
        0
    )

    if amount > balance:
        flash(
            f"Payment exceeds the outstanding balance of "
            f"KSh {balance:,.2f}.",
            "error"
        )
        return redirect(
            url_for("supplier_details", supplier_id=supplier.id)
        )

    # Cash is recorded as paid. Electronic payments remain pending
    # until they have been verified.
    payment_status = (
        "Paid" if payment_method == "Cash" else "Pending"
    )

    payment = SupplierPayment(
        amount=amount,
        payment_date=datetime.now(),
        payment_method=payment_method,
        reference_number=reference_number or None,
        payment_status=payment_status,
        notes=notes,
        supplier_id=supplier.id,
        delivery_id=delivery.id,
        shop_id=current_user.shop_id
    )

    try:
        db.session.add(payment)
        db.session.commit()

        if payment_status == "Paid":
            flash("Supplier payment recorded successfully!", "success")
        else:
            flash(
                f"{payment_method} payment recorded as pending. "
                "Verify the transaction before marking it paid.",
                "warning"
            )

    except Exception:
        db.session.rollback()
        flash(
            "Could not record the payment. Please try again.",
            "error"
        )

    return redirect(
        url_for("supplier_details", supplier_id=supplier.id)
    )


@app.route("/suppliers/<int:supplier_id>/payments/<int:payment_id>/confirm",methods=["POST"])
@login_required
def confirm_supplier_payment(supplier_id, payment_id):

    supplier = Supplier.query.filter_by(
        id=supplier_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    payment = SupplierPayment.query.filter_by(
        id=payment_id,
        supplier_id=supplier.id,
        shop_id=current_user.shop_id
    ).first_or_404()

    # Only pending electronic payments can be confirmed.
    if payment.payment_method not in ["Bank", "M-Pesa"]:
        flash(
            "Only pending bank or M-Pesa payments can be confirmed here.",
            "error"
        )
        return redirect(
            url_for("supplier_details", supplier_id=supplier.id)
        )

    if payment.payment_status != "Pending":
        flash(
            "This payment is not pending.",
            "warning"
        )
        return redirect(
            url_for("supplier_details", supplier_id=supplier.id)
        )

    if not payment.reference_number:
        flash(
            "A transaction reference is required before confirmation.",
            "error"
        )
        return redirect(
            url_for("supplier_details", supplier_id=supplier.id)
        )

    # Check the invoice balance using already confirmed payments.
    paid_so_far = (
        db.session.query(func.sum(SupplierPayment.amount))
        .filter_by(
            supplier_id=supplier.id,
            delivery_id=payment.delivery_id,
            shop_id=current_user.shop_id,
            payment_status="Paid"
        )
        .scalar()
        or 0
    )

    delivery = StockDelivery.query.filter_by(
        id=payment.delivery_id,
        supplier_id=supplier.id,
        shop_id=current_user.shop_id
    ).first_or_404()

    balance = max(
        (delivery.total_amount or 0) - paid_so_far,
        0
    )

    if payment.amount > balance + 0.009:
        flash(
            "This payment cannot be confirmed because it exceeds "
            "the remaining invoice balance. Please review the payments.",
            "error"
        )
        return redirect(
            url_for("supplier_details", supplier_id=supplier.id)
        )

    # Confirm only after checking the actual bank/M-Pesa transaction.
    try:
        payment.payment_status = "Paid"
        payment.confirmed_by = current_user.id
        payment.confirmed_at = datetime.now()
        db.session.commit()

        flash(
            "Payment confirmed successfully. The invoice balance has been updated.",
            "success"
        )

    except Exception:
        db.session.rollback()
        flash(
            "Could not confirm the payment. Please try again.",
            "error"
        )

    return redirect(
        url_for("supplier_details", supplier_id=supplier.id)
    )


@app.route("/supplier-debts")
@login_required
def supplier_debts():
    suppliers = Supplier.query.filter_by(
        shop_id=current_user.shop_id
    ).order_by(Supplier.name.asc()).all()

    supplier_summaries = []
    grand_total_deliveries = 0
    grand_total_payments = 0

    for supplier in suppliers:
        total_deliveries = (
            db.session.query(func.sum(StockDelivery.total_amount))
            .filter_by(
                supplier_id=supplier.id,
                shop_id=current_user.shop_id
            )
            .scalar() or 0
        )

        total_payments = (
            db.session.query(func.sum(SupplierPayment.amount))
            .filter_by(
                supplier_id=supplier.id,
                shop_id=current_user.shop_id,
                payment_status="Paid"
            )
            .scalar() or 0
        )

        outstanding = max(total_deliveries - total_payments, 0)

        supplier_summaries.append({
            "supplier": supplier,
            "total_deliveries": total_deliveries,
            "total_payments": total_payments,
            "outstanding": outstanding
        })

        grand_total_deliveries += total_deliveries
        grand_total_payments += total_payments

    return render_template(
        "supplier_debts.html",
        supplier_summaries=supplier_summaries,
        grand_total_deliveries=grand_total_deliveries,
        grand_total_payments=grand_total_payments,
        grand_total_outstanding=max(
            grand_total_deliveries - grand_total_payments, 0
        )
    )

# =========================================
# PURCHASE ORDERS
# =========================================

@app.route("/purchases")
@login_required
def purchases():

    purchase_orders = PurchaseOrder.query.filter_by(
        shop_id=current_user.shop_id
    ).order_by(
        PurchaseOrder.order_date.desc()
    ).all()

    return render_template(
        "purchases.html",
        purchase_orders=purchase_orders
    )


# =========================================
# VIEW PURCHASE ORDER
# =========================================

@app.route("/purchases/<int:purchase_id>")
@login_required
def purchase_details(purchase_id):

    purchase_order = PurchaseOrder.query.options(
        db.joinedload(PurchaseOrder.supplier),
        db.selectinload(PurchaseOrder.items).joinedload(
            PurchaseOrderItem.product
        )
    ).filter_by(
        id=purchase_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    deliveries = StockDelivery.query.options(
        db.selectinload(StockDelivery.items).joinedload(
            StockDeliveryItem.product
        )
    ).filter_by(
        purchase_order_id=purchase_order.id,
        shop_id=current_user.shop_id
    ).order_by(
        StockDelivery.delivery_date.desc()
    ).all()

    return render_template(
        "purchase_details.html",
        purchase_order=purchase_order,
        deliveries=deliveries
    )


@app.route("/deliveries")
@login_required
def deliveries():
    from datetime import datetime, timedelta
    from sqlalchemy import func

    shop_id = current_user.shop_id
    seven_days_ago = datetime.now() - timedelta(days=7)

    # Load delivery records for display
    deliveries = StockDelivery.query.filter_by(
        shop_id=shop_id
    ).order_by(
        StockDelivery.delivery_date.desc()
    ).all()

    # Calculate totals inside the database
    total_deliveries = StockDelivery.query.filter_by(
        shop_id=shop_id
    ).count()

    total_delivery_value = db.session.query(
        func.coalesce(func.sum(StockDelivery.total_amount), 0)
    ).filter(
        StockDelivery.shop_id == shop_id
    ).scalar()

    recent_deliveries = StockDelivery.query.filter(
        StockDelivery.shop_id == shop_id,
        StockDelivery.delivery_date >= seven_days_ago
    ).count()

    return render_template(
        "deliveries.html",
        deliveries=deliveries,
        total_deliveries=total_deliveries,
        total_delivery_value=total_delivery_value,
        recent_deliveries=recent_deliveries
    )

@app.route("/deliveries/<int:delivery_id>")
@login_required
def delivery_details(delivery_id):

    delivery = StockDelivery.query.filter_by(
        id=delivery_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    return render_template(
        "delivery_details.html",
        delivery=delivery
    )

# =========================================
# RECEIVE STOCK
# =========================================

@app.route(
    "/purchases/<int:purchase_id>/receive",
    methods=["GET", "POST"]
)
@login_required
def receive_purchase(purchase_id):

    purchase_order = PurchaseOrder.query.filter_by(
        id=purchase_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    if purchase_order.status == "Received":
        return redirect(
            url_for(
                "purchase_details",
                purchase_id=purchase_order.id
            )
        )

    if request.method == "POST":

        # ---------------------------------
        # DELIVERY INFORMATION
        # ---------------------------------

        delivery_number = request.form.get(
            "delivery_number", ""
        ).strip()

        invoice_number = request.form.get(
            "invoice_number", ""
        ).strip()

        delivery_date = request.form.get("delivery_date", "")
        invoice_date = request.form.get("invoice_date", "")

        notes = request.form.get("notes", "").strip()
        invoice_file = request.files.get("invoice_file")

        if not delivery_number:
            return "Delivery number is required.", 400

        if not delivery_date:
            return "Delivery date is required.", 400

        # ---------------------------------
        # VALIDATE DATES
        # ---------------------------------

        try:
            delivery_date_obj = datetime.strptime(
                delivery_date, "%Y-%m-%d"
            )
        except ValueError:
            return "Invalid delivery date.", 400

        today = datetime.now(EAT).date()

        if delivery_date_obj.date() > today:
            return "Delivery date cannot be in the future.", 400

        invoice_date_obj = None

        if invoice_date:
            try:
                invoice_date_obj = datetime.strptime(
                    invoice_date, "%Y-%m-%d"
                )
            except ValueError:
                return "Invalid invoice date.", 400

            if invoice_date_obj.date() > today:
                return "Invoice date cannot be in the future.", 400

        # ---------------------------------
        # VALIDATE INVOICE FILE
        # ---------------------------------

        if invoice_file and invoice_file.filename:

            file_extension = (
                invoice_file.filename.rsplit(".", 1)[-1].lower()
            )

            if file_extension not in ALLOWED_INVOICE_EXTENSIONS:
                return (
                    "Invalid invoice file. "
                    "Only PDF, JPG, JPEG, and PNG files are allowed.",
                    400
                )

        # ---------------------------------
        # VALIDATE RECEIVED QUANTITIES
        # ---------------------------------

        received_items = []

        for item in purchase_order.items:

            product = item.product

            product_type = (
                (product.product_type or "").strip().lower()
            )

            is_feed_or_liquid = (
                "feed" in product_type
                or "liquid" in product_type
            )

            current_received = float(
                item.quantity_received or 0
            )

            remaining = max(
                0.0,
                float(item.quantity_ordered or 0) - current_received
            )

            package_size = float(item.package_size or 0)

            # New purchase orders use packaging for ALL products.
            # Older feed/liquid orders may have package size
            # without a packaging ID.
            uses_packages = (
                bool(item.packaging_id)
                or (is_feed_or_liquid and package_size > 0)
            )

            package_count = 0
            quantity_received = 0.0
            packaging = None

            # ---------------------------------
            # PACKAGED PRODUCTS
            # ---------------------------------

            if uses_packages:

                if package_size <= 0:
                    return (
                        f"Missing or invalid package size for "
                        f"{product.name}. Check the purchase order.",
                        400
                    )

                # Verify the exact packaging belongs to this product.
                if item.packaging_id:

                    packaging = ProductPackaging.query.filter_by(
                        id=item.packaging_id,
                        product_id=product.id
                    ).first()

                    if not packaging:
                        return (
                            f"The selected packaging for "
                            f"{product.name} could not be found.",
                            400
                        )

                package_value = request.form.get(
                    f"packages_received_{item.id}",
                    "0"
                ).strip()

                try:
                    package_count_value = float(package_value)
                except (ValueError, TypeError):
                    return (
                        f"Invalid package count for {product.name}.",
                        400
                    )

                if (
                    not math.isfinite(package_count_value)
                    or package_count_value < 0
                    or not package_count_value.is_integer()
                ):
                    return (
                        f"Enter a whole number of packages "
                        f"for {product.name}.",
                        400
                    )

                package_count = int(package_count_value)

                if package_count == 0:
                    continue

                packages_ordered = float(
                    item.packages_ordered or 0
                )

                packages_already_received = float(
                    item.packages_received or 0
                )

                if packages_ordered > 0:

                    packages_remaining = max(
                        0,
                        packages_ordered - packages_already_received
                    )

                    if package_count > packages_remaining + 0.0000001:
                        return (
                            f"Cannot receive more packages than ordered "
                            f"for {product.name}. Remaining packages: "
                            f"{packages_remaining:g}.",
                            400
                        )

                quantity_received = package_count * package_size

                if quantity_received > remaining + 0.0000001:
                    return (
                        f"Cannot receive more than the remaining "
                        f"quantity for {product.name}. Remaining: "
                        f"{remaining:g} {product.stock_unit}.",
                        400
                    )

                container_size = package_size

                container_name = (
                    item.package_name
                    or f"{package_size:g} {product.stock_unit}"
                )

            # ---------------------------------
            # LEGACY UNPACKAGED GENERAL GOODS
            # ---------------------------------

            else:

                received_value = request.form.get(
                    f"received_{item.id}",
                    "0"
                ).strip()

                try:
                    quantity_received = float(received_value)
                except (ValueError, TypeError):
                    return (
                        f"Invalid quantity received for {product.name}.",
                        400
                    )

                if (
                    not math.isfinite(quantity_received)
                    or quantity_received < 0
                ):
                    return (
                        f"Invalid quantity for {product.name}.",
                        400
                    )

                if not quantity_received.is_integer():
                    return (
                        f"Enter a whole number of "
                        f"{product.stock_unit} for {product.name}.",
                        400
                    )

                if quantity_received == 0:
                    continue

                if quantity_received > remaining + 0.0000001:
                    return (
                        f"Cannot receive more than the remaining "
                        f"quantity for {product.name}. Remaining: "
                        f"{remaining:g} {product.stock_unit}.",
                        400
                    )

                package_count = int(quantity_received)
                container_size = 1.0
                container_name = product.stock_unit.capitalize()

            # ---------------------------------
            # ACTUAL BUYING PRICE
            # ---------------------------------

            actual_price_value = request.form.get(
                f"actual_buying_price_{item.id}",
                request.form.get(
                    f"buying_price_{item.id}",
                    str(item.buying_price)
                )
            ).strip()

            try:
                actual_buying_price = float(actual_price_value)
            except (ValueError, TypeError):
                return (
                    f"Invalid buying price for {product.name}.",
                    400
                )

            if (
                not math.isfinite(actual_buying_price)
                or actual_buying_price < 0
            ):
                return (
                    f"Buying price must be a valid non-negative "
                    f"number for {product.name}.",
                    400
                )

            # ---------------------------------
            # CONVERT PACKAGE PRICE TO UNIT COST
            # ---------------------------------

            if uses_packages:
                if package_size <= 0:
                    return (
                        f"Invalid package size for {product.name}.",
                        400
                    )

                unit_buying_price = (
                    actual_buying_price / package_size
                )
            else:
                unit_buying_price = actual_buying_price

            received_items.append({
                "item": item,
                "quantity": quantity_received,
                "package_count": package_count,
                "container_size": container_size,
                "container_name": container_name,
                "buying_price": actual_buying_price,
                "unit_buying_price": unit_buying_price,
                "uses_packages": uses_packages,
                "packaging": packaging
            })

        if not received_items:
            return "Enter at least one quantity received.", 400

        # ---------------------------------
        # SAVE INVOICE FILE
        # ---------------------------------

        invoice_filename = None

        if invoice_file and invoice_file.filename:

            safe_filename = secure_filename(
                invoice_file.filename
            )

            file_extension = (
                safe_filename.rsplit(".", 1)[-1].lower()
            )

            invoice_filename = (
                f"delivery_{purchase_order.id}_"
                f"{datetime.now(EAT).strftime('%Y%m%d%H%M%S')}"
                f".{file_extension}"
            )

            invoice_path = os.path.join(
                app.config["UPLOAD_FOLDER"],
                invoice_filename
            )

            invoice_file.save(invoice_path)

        # ---------------------------------
        # CREATE DELIVERY AND UPDATE STOCK
        # ---------------------------------

        try:

            delivery = StockDelivery(
                delivery_number=delivery_number,
                delivery_date=delivery_date_obj,
                invoice_number=invoice_number,
                invoice_date=invoice_date_obj,
                invoice_file=invoice_filename,
                total_amount=0,
                notes=notes,
                supplier_id=purchase_order.supplier_id,
                purchase_order_id=purchase_order.id,
                shop_id=current_user.shop_id
            )

            db.session.add(delivery)
            db.session.flush()

            delivery_total = 0.0

            # ---------------------------------
            # PROCESS RECEIVED PRODUCTS
            # ---------------------------------

            for received in received_items:

                item = received["item"]
                product = item.product

                quantity_received = received["quantity"]
                package_count = received["package_count"]

                container_size = received["container_size"]
                container_name = received["container_name"]

                actual_buying_price = received["buying_price"]
                unit_buying_price = received["unit_buying_price"]

                uses_packages = received["uses_packages"]
                packaging = received["packaging"]

                # ---------------------------------
                # EXISTING STOCK VALUES
                # ---------------------------------

                existing_quantity = float(
                    product.quantity or 0
                )

                existing_storage = float(
                    product.storage_quantity or 0
                )

                existing_shop = float(
                    product.shop_quantity or 0
                )

                existing_buying_price = float(
                    product.buying_price or 0
                )

                # ---------------------------------
                # CALCULATE NEW STOCK
                # ---------------------------------

                new_storage = (
                    existing_storage + quantity_received
                )

                new_shop = existing_shop

                new_quantity = new_storage + new_shop

                # ---------------------------------
                # WEIGHTED AVERAGE BUYING PRICE
                # ---------------------------------

                if new_quantity > 0:

                    total_stock_value = (
                        existing_quantity * existing_buying_price
                    ) + (
                        quantity_received * unit_buying_price
                    )

                    new_average_buying_price = (
                        total_stock_value / new_quantity
                    )

                else:
                    new_average_buying_price = unit_buying_price

                # ---------------------------------
                # DELIVERY ITEM
                # ---------------------------------

                total_price = (
                    quantity_received * unit_buying_price
                )

                delivery_item = StockDeliveryItem(
                    quantity_received=quantity_received,
                    buying_price=unit_buying_price,
                    total_price=total_price,
                    delivery_id=delivery.id,
                    product_id=product.id,
                    shop_id=current_user.shop_id
                )

                db.session.add(delivery_item)

                # ---------------------------------
                # UPDATE PHYSICAL PACKAGE COUNTS
                # ---------------------------------

                container_stock = ProductContainerStock.query.filter_by(
                    product_id=product.id,
                    packaging_id=item.packaging_id,
                    container_size=container_size,
                    location="storage"
                ).first()

                if container_stock is None:

                    container_stock = ProductContainerStock(
                        product_id=product.id,
                        packaging_id=item.packaging_id,
                        container_name=container_name,
                        container_size=container_size,
                        location="storage",
                        quantity=0
                    )

                    db.session.add(container_stock)

                container_stock.quantity = (
                    int(container_stock.quantity or 0)
                    + package_count
                )

                # ---------------------------------
                # UPDATE PRODUCT PACKAGING BALANCE
                # ---------------------------------

                if packaging:

                    packaging.storage_packages = (
                        float(packaging.storage_packages or 0)
                        + package_count
                    )

                # ---------------------------------
                # UPDATE PRODUCT STOCK
                # ---------------------------------

                product.storage_quantity = new_storage
                product.shop_quantity = new_shop
                product.quantity = new_quantity

                product.buying_price = (
                    new_average_buying_price
                )

                # ---------------------------------
                # CREATE STOCK MOVEMENT
                # ---------------------------------

                stock_movement = StockMovement(
                    movement_type="Stock In",
                    quantity=quantity_received,

                    previous_quantity=existing_storage,
                    new_quantity=new_storage,

                    packaging_id=item.packaging_id,
                    packages_moved=package_count,
                    package_size=container_size,

                    source_location=None,
                    destination_location="storage",

                    reference_type="Delivery",
                    reference_id=delivery.id,

                    notes=(
                        f"Received from "
                        f"{purchase_order.supplier.name} - "
                        f"Delivery {delivery.delivery_number}. "
                        f"Added to storage."
                    ),

                    product_id=product.id,
                    shop_id=current_user.shop_id
                )

                db.session.add(stock_movement)

                          # ---------------------------------
            # UPDATE PURCHASE ORDER ITEM
            # ---------------------------------

            item.quantity_received = (
                float(item.quantity_received or 0)
                + quantity_received
            )

            if uses_packages:

                item.packages_received = (
                    float(item.packages_received or 0)
                    + package_count
                )

                # Store the actual price of one complete package.
                item.package_buying_price = actual_buying_price

                # Store the calculated cost per stock unit.
                item.buying_price = unit_buying_price

            else:

                # Legacy unpackaged products use unit pricing.
                item.buying_price = unit_buying_price

            delivery_total += total_price

            # ---------------------------------
            # UPDATE DELIVERY TOTAL
            # ---------------------------------

            delivery.total_amount = delivery_total

            # ---------------------------------
            # UPDATE PURCHASE ORDER STATUS
            # ---------------------------------

            all_items = purchase_order.items

            all_fully_received = all(
                float(item.quantity_received or 0)
                >= float(item.quantity_ordered or 0) - 0.0000001
                for item in all_items
            )

            any_received = any(
                float(item.quantity_received or 0) > 0
                for item in all_items
            )

            if not any_received:
                purchase_order.status = "Pending"

            elif all_fully_received:
                purchase_order.status = "Received"

            else:
                purchase_order.status = "Partially Received"

            # ---------------------------------
            # SAVE EVERYTHING
            # ---------------------------------

            db.session.commit()

        except Exception:

            db.session.rollback()

            app.logger.exception(
                "Error receiving purchase order %s",
                purchase_order.id
            )

            return (
                "An error occurred while receiving stock. "
                "No database changes were saved.",
                500
            )

        # ---------------------------------
        # RETURN TO PURCHASE ORDER
        # ---------------------------------

        return redirect(
            url_for(
                "purchase_details",
                purchase_id=purchase_order.id
            )
        )

    # ---------------------------------
    # RECEIVE STOCK PAGE
    # ---------------------------------

    return render_template(
        "receive_purchase.html",
        purchase_order=purchase_order,
        current_date=datetime.now(EAT).strftime("%Y-%m-%d")
    )


# =========================================
# CREATE PURCHASE ORDER
# =========================================

@app.route("/purchases/add", methods=["GET", "POST"])
@login_required
def add_purchase_order():

    suppliers = Supplier.query.filter_by(
        shop_id=current_user.shop_id,
        status="Active"
    ).order_by(
        Supplier.name.asc()
    ).all()

    products = Product.query.filter_by(
        shop_id=current_user.shop_id
    ).order_by(
        Product.name.asc()
    ).all()

    if request.method == "POST":

        supplier_id = request.form.get("supplier_id", "").strip()
        order_number = request.form.get("order_number", "").strip()
        order_date = request.form.get("order_date", "")
        notes = request.form.get("notes", "").strip()

        if not supplier_id:
            return "Please select a supplier.", 400

        if not order_number:
            return "Order number is required.", 400

        try:
            supplier_id = int(supplier_id)
        except (ValueError, TypeError):
            return "Invalid supplier.", 400

        supplier = Supplier.query.filter_by(
            id=supplier_id,
            shop_id=current_user.shop_id,
            status="Active"
        ).first()

        if not supplier:
            return "Selected supplier is invalid.", 400

        if order_date:
            try:
                order_date_obj = datetime.strptime(
                    order_date,
                    "%Y-%m-%d"
                )
            except ValueError:
                return "Invalid purchase order date.", 400
        else:
            order_date_obj = datetime.now(EAT)

        product_ids = request.form.getlist("product_id[]")
        packaging_ids = request.form.getlist("packaging_id[]")
        packages_values = request.form.getlist("packages_ordered[]")
        package_prices = request.form.getlist("package_buying_price[]")

        if not (
            len(product_ids)
            == len(packaging_ids)
            == len(packages_values)
            == len(package_prices)
        ):
            return "Invalid purchase order items.", 400

        order_items = []
        expected_total = 0.0

        for product_id_value, packaging_id_value, packages_value, price_value in zip(
            product_ids,
            packaging_ids,
            packages_values,
            package_prices
        ):

            if not any([
                product_id_value.strip(),
                packaging_id_value.strip(),
                packages_value.strip(),
                price_value.strip()
            ]):
                continue

            if not all([
                product_id_value.strip(),
                packaging_id_value.strip(),
                packages_value.strip(),
                price_value.strip()
            ]):
                return "Complete all fields for each purchase item.", 400

            try:
                product_id = int(product_id_value)
                packaging_id = int(packaging_id_value)
            except (ValueError, TypeError):
                return "Invalid product or packaging selected.", 400

            product = Product.query.filter_by(
                id=product_id,
                shop_id=current_user.shop_id
            ).first()

            if not product:
                return "One of the selected products is invalid.", 400

            packaging = ProductPackaging.query.filter_by(
                id=packaging_id,
                product_id=product.id,
                is_active=True
            ).first()

            if not packaging:
                return f"Invalid packaging selected for {product.name}.", 400

            try:
                packages_ordered = float(packages_value)
            except (ValueError, TypeError):
                return f"Invalid package quantity for {product.name}.", 400

            if (
                not math.isfinite(packages_ordered)
                or packages_ordered <= 0
            ):
                return f"Package quantity must be positive for {product.name}.", 400

            try:
                package_buying_price = float(price_value)
            except (ValueError, TypeError):
                return f"Invalid package price for {product.name}.", 400

            if (
                not math.isfinite(package_buying_price)
                or package_buying_price < 0
            ):
                return f"Package price must be non-negative for {product.name}.", 400

            package_size = packaging.package_size

            if (
                package_size is None
                or not math.isfinite(package_size)
                or package_size <= 0
            ):
                return f"Invalid package size for {product.name}.", 400

            # Convert package count into standard stock quantity.
            quantity = packages_ordered * package_size

            # Calculate the effective cost per standard stock unit.
            buying_price = package_buying_price / package_size

            # Calculate the total cost of this purchase-order line.
            total_price = packages_ordered * package_buying_price

            order_items.append({
                "product": product,
                "packaging": packaging,
                "package_name": packaging.package_name,
                "packages_ordered": packages_ordered,
                "package_size": package_size,
                "package_buying_price": package_buying_price,
                "quantity": quantity,
                "buying_price": buying_price,
                "total_price": total_price
            })

            expected_total += total_price

        if not order_items:
            return "Add at least one product to the purchase order.", 400

        try:

            new_order = PurchaseOrder(
                order_number=order_number,
                order_date=order_date_obj,
                supplier_id=supplier.id,
                shop_id=current_user.shop_id,
                notes=notes,
                expected_total=expected_total
            )

            db.session.add(new_order)
            db.session.flush()

            for entry in order_items:

                order_item = PurchaseOrderItem(
                    quantity_ordered=entry["quantity"],
                    quantity_received=0.0,

                    buying_price=entry["buying_price"],
                    total_price=entry["total_price"],

                    packaging_id=entry["packaging"].id,
                    package_name=entry["package_name"],
                    packages_ordered=entry["packages_ordered"],
                    packages_received=0.0,
                    package_size=entry["package_size"],
                    package_buying_price=entry["package_buying_price"],

                    purchase_order_id=new_order.id,
                    product_id=entry["product"].id,
                    shop_id=current_user.shop_id
                )

                db.session.add(order_item)

            db.session.commit()

        except Exception:
            db.session.rollback()

            app.logger.exception(
                "Error creating purchase order"
            )

            return "An error occurred while creating the purchase order.", 500

        return redirect(url_for("purchases"))

    packaging_data = {}

    for product in products:
        packaging_data[str(product.id)] = [
            {
                "id": packaging.id,
                "name": packaging.package_name,
                "size": packaging.package_size
            }
            for packaging in product.packaging_options
            if packaging.is_active
        ]

    return render_template(
        "add_purchase_order.html",
        suppliers=suppliers,
        products=products,
        packaging_data=packaging_data
    )


@app.route("/products/delete/<int:product_id>", methods=["POST"])
@login_required
def delete_product(product_id):

    product = Product.query.filter_by(
        id=product_id,
        shop_id=current_user.shop_id
    ).first_or_404()

    db.session.delete(product)
    db.session.commit()

    return redirect(url_for("products"))


@app.route("/admin/recover-session/<int:user_id>", methods=["POST"])
@login_required
def recover_user_session(user_id):
    # Only administrators may recover another user's session.
    if getattr(current_user, "role", None) != "admin":
        abort(403)

    user = db.session.get(User, user_id)

    if not user:
        abort(404)

    user.active_session_token = None
    db.session.commit()

    flash(f"Active session cleared for {user.username}.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/logout")
@login_required
def logout():
    user = User.query.get(current_user.id)
    token = session.get("active_session_token")

    # Only release the session owned by this browser.
    if user and token and user.active_session_token == token:
        user.active_session_token = None
        db.session.commit()

    logout_user()
    session.clear()

    return redirect(url_for("login"))

# -------------------------
# Create Database and Apply Safe Schema Updates
# -------------------------

with app.app_context():
    from sqlalchemy import inspect, text

    # Create any missing tables from the current models.
    db.create_all()

    inspector = inspect(db.engine)

    # Add the default low-stock setting when missing.
    shop_columns = {
        column["name"]
        for column in inspector.get_columns("shop")
    }

    if "default_low_stock_level" not in shop_columns:
        with db.engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE shop "
                    "ADD COLUMN default_low_stock_level "
                    "INTEGER NOT NULL DEFAULT 5"
                )
            )
        print("Added default low-stock setting to the database.")

    # Add missing sales payment fields.
    inspector = inspect(db.engine)
    sale_columns = {
        column["name"]
        for column in inspector.get_columns("sale")
    }

    with db.engine.begin() as connection:
        if "payment_method" not in sale_columns:
            connection.execute(
                text(
                    "ALTER TABLE sale "
                    "ADD COLUMN payment_method "
                    "VARCHAR(20) NOT NULL DEFAULT 'Cash'"
                )
            )
            print("Added payment_method to the sales table.")

        if "payment_status" not in sale_columns:
            connection.execute(
                text(
                    "ALTER TABLE sale "
                    "ADD COLUMN payment_status "
                    "VARCHAR(20) NOT NULL DEFAULT 'Paid'"
                )
            )

        if "amount_paid" not in sale_columns:
            connection.execute(
                text(
                    "ALTER TABLE sale "
                    "ADD COLUMN amount_paid "
                    "FLOAT NOT NULL DEFAULT 0.0"
                )
            )

        if "payment_reference" not in sale_columns:
            connection.execute(
                text(
                    "ALTER TABLE sale "
                    "ADD COLUMN payment_reference VARCHAR(100)"
                )
            )

    # Refresh the sales columns after adding any missing fields.
    inspector = inspect(db.engine)
    sale_columns = {
        column["name"]
        for column in inspector.get_columns("sale")
    }

    # Preserve older cash sales as paid.
    with db.engine.begin() as connection:
        if {"payment_method", "amount_paid", "total_amount"}.issubset(sale_columns):
            connection.execute(
                text(
                    "UPDATE sale "
                    "SET amount_paid = total_amount "
                    "WHERE payment_method = 'Cash' "
                    "AND amount_paid = 0"
                )
            )

        # Keep unverified electronic payments pending.
        if {"payment_method", "payment_status", "amount_paid"}.issubset(sale_columns):
            connection.execute(
                text(
                    "UPDATE sale "
                    "SET payment_status = 'Pending', amount_paid = 0 "
                    "WHERE payment_method IN ('M-Pesa', 'Bank') "
                    "AND amount_paid = 0"
                )
            )

    # Add missing shop payment settings.
    inspector = inspect(db.engine)
    shop_columns = {
        column["name"]
        for column in inspector.get_columns("shop")
    }

    # Use SQL defaults accepted by both SQLite and PostgreSQL.
    payment_columns = {
        "bank_name": "VARCHAR(100)",
        "bank_account_name": "VARCHAR(150)",
        "bank_account_number": "VARCHAR(100)",
        "bank_branch": "VARCHAR(100)",
        "bank_payment_instructions": "TEXT",
        "accept_bank_transfer": "BOOLEAN NOT NULL DEFAULT FALSE",
        "accept_mpesa": "BOOLEAN NOT NULL DEFAULT TRUE",
    }

    with db.engine.begin() as connection:
        for column_name, column_type in payment_columns.items():
            if column_name not in shop_columns:
                connection.execute(
                    text(
                        f'ALTER TABLE shop ADD COLUMN "{column_name}" '
                        f"{column_type}"
                    )
                )
                print(f"Added {column_name} to the shop table.")

    # Add stock movement quantity fields during application startup,
    # including when the application runs under Gunicorn on Render.
    inspector = inspect(db.engine)
    stock_movement_columns = {
        column["name"]
        for column in inspector.get_columns("stock_movement")
    }

    with db.engine.begin() as connection:
        if "previous_quantity" not in stock_movement_columns:
            connection.execute(
                text(
                    "ALTER TABLE stock_movement "
                    "ADD COLUMN previous_quantity "
                    "INTEGER NOT NULL DEFAULT 0"
                )
            )
            print("Added previous_quantity to stock_movement.")

        if "new_quantity" not in stock_movement_columns:
            connection.execute(
                text(
                    "ALTER TABLE stock_movement "
                    "ADD COLUMN new_quantity "
                    "INTEGER NOT NULL DEFAULT 0"
                )
            )
            print("Added new_quantity to stock_movement.")


# -------------------------
# Run Application
# -------------------------

if __name__ == "__main__":

    with app.app_context():

        from sqlalchemy import inspect, text

        inspector = inspect(db.engine)

        columns = {
            column["name"]
            for column in inspector.get_columns("stock_movement")
        }

        with db.engine.begin() as connection:

            if "previous_quantity" not in columns:
                connection.execute(
                    text(
                        "ALTER TABLE stock_movement "
                        "ADD COLUMN previous_quantity "
                        "INTEGER NOT NULL DEFAULT 0"
                    )
                )

            if "new_quantity" not in columns:
                connection.execute(
                    text(
                        "ALTER TABLE stock_movement "
                        "ADD COLUMN new_quantity "
                        "INTEGER NOT NULL DEFAULT 0"
                    )
                )

    app.run(
        debug=os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    )