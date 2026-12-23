"""Database tables. Each class is one table and each attribute is one column."""
from sqlalchemy import JSON, CheckConstraint, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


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
