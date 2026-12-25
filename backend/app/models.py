"""Database tables. Each class is one table and each attribute is one column."""
from datetime import UTC, datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, TypeDecorator
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class UtcDateTime(TypeDecorator):
    """A date and time in UTC. SQLite forgets the time zone, so we put it back when reading."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class City(Base):
    """A city we deliver in. Its centre is the default location for users without coordinates."""

    __tablename__ = "cities"

    name: Mapped[str] = mapped_column(primary_key=True)
    center_lat: Mapped[float]
    center_lng: Mapped[float]


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(primary_key=True)  # "R001", kept from the dataset
    name: Mapped[str]
    city_name: Mapped[str] = mapped_column(ForeignKey("cities.name"), index=True)
    cuisine: Mapped[str] = mapped_column(index=True)
    description: Mapped[str]  # safe text: the only description other code should use
    description_raw: Mapped[str]  # untrusted original, kept for auditing, never returned
    description_flagged: Mapped[bool]  # True when the original contained anything extra
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]  # display only; is_open decides
    is_open: Mapped[bool]
    price_band: Mapped[int]

    dishes: Mapped[list["Dish"]] = relationship(back_populates="restaurant")


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name="valid_veg_type"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="valid_spice_level"),
        CheckConstraint("price > 0", name="positive_price"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)  # "D0001", kept from the dataset
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list[str]] = mapped_column(JSON)  # empty means none declared
    price: Mapped[int]  # whole rupees, so totals never suffer rounding errors
    prep_minutes: Mapped[int]
    rating: Mapped[float]

    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name="valid_diet"),
        CheckConstraint("budget > 0", name="positive_budget"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str | None] = mapped_column(unique=True)  # empty for automated test users
    password_hash: Mapped[str | None]
    name: Mapped[str]
    diet: Mapped[str]
    allergens: Mapped[list[str]] = mapped_column(JSON)
    city_name: Mapped[str] = mapped_column(ForeignKey("cities.name"))
    address: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    budget: Mapped[int | None]  # rupees per order; empty means no limit
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=lambda: datetime.now(UTC))


class CartItem(Base):
    """One dish in one user's cart. A user's rows together are their cart."""

    __tablename__ = "cart_items"
    __table_args__ = (CheckConstraint("quantity BETWEEN 1 AND 50", name="valid_cart_quantity"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]

    dish: Mapped[Dish] = relationship()


class OrderPreview(Base):
    """A confirmation id: permission to place one exact cart, once, for a short time."""

    __tablename__ = "order_previews"

    id: Mapped[str] = mapped_column(primary_key=True)  # the confirmation id
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    cart_hash: Mapped[str]
    asked_reasons: Mapped[list[str]] = mapped_column(JSON, default=list)  # what we have asked again about
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(primary_key=True)
    # Unique: even if our code has a bug, the database refuses a second order for one confirmation.
    confirmation_id: Mapped[str] = mapped_column(ForeignKey("order_previews.id"), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    total: Mapped[int]
    eta_minutes: Mapped[int]
    delivery_address: Mapped[str]
    placed_at: Mapped[datetime] = mapped_column(UtcDateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    restaurant: Mapped[Restaurant] = relationship()
    items: Mapped[list["OrderItem"]] = relationship(order_by="OrderItem.dish_id")


class OrderItem(Base):
    """Name and price are copied, so a later menu change cannot rewrite an old order."""

    __tablename__ = "order_items"

    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    name: Mapped[str]
    unit_price: Mapped[int]
    quantity: Mapped[int]


class Conversation(Base):
    """One user's current chat with Genie. Kept on the server, so a browser cannot fake a preview."""

    __tablename__ = "conversations"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    messages: Mapped[list[dict]] = mapped_column(JSON, default=list)
    pending: Mapped[dict | None] = mapped_column(JSON)  # the preview that the next message may say yes to
    asked_last: Mapped[bool] = mapped_column(default=False)  # was Genie's last reply a question?
