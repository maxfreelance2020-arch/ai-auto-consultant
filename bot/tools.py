"""Validated, deterministic tools. Monetary results are rounded to whole RUB."""
import asyncio
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Literal

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .knowledge import RATES


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Car(Arguments):
    price_jpy_or_krw: int = Field(gt=0, le=1_000_000_000, description="Цена в JPY или KRW")
    engine_cc: int = Field(ge=300, le=10_000, description="Объём ДВС в см³")
    year: int = Field(ge=1980, le=datetime.now(timezone.utc).year)
    country: Literal["Japan", "Korea"]

    @field_validator("price_jpy_or_krw", "engine_cc", "year", mode="before")
    @classmethod
    def whole_number(cls, value):
        if isinstance(value, bool):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str):
            cleaned = re.sub(r"[ \u00a0\u202f]", "", value.strip())
            if re.fullmatch(r"\d+(?:\.0+)?", cleaned):
                return int(float(cleaned))
        return value

    @field_validator("country", mode="before")
    @classmethod
    def country_name(cls, value):
        if isinstance(value, str):
            aliases = {"япония": "Japan", "jp": "Japan", "japan": "Japan",
                       "корея": "Korea", "южная корея": "Korea", "kr": "Korea", "korea": "Korea"}
            return aliases.get(value.strip().lower(), value)
        return value


class Lead(Arguments):
    name: str = Field(min_length=2, max_length=60, pattern=r"^[a-zA-Zа-яА-ЯёЁ][a-zA-Zа-яА-ЯёЁ '.-]+$")
    phone: str = Field(min_length=10, max_length=25, description="Российский номер +7XXXXXXXXXX")
    car_request: str = Field(min_length=2, max_length=300, pattern=r"^[^\x00-\x1f]+$")
    budget: int = Field(gt=0, le=1_000_000_000, description="Бюджет в рублях")

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, phone: str) -> str:
        value = re.sub(r"[ ()-]", "", phone)
        if not re.fullmatch(r"(?:(?:\+?7|8))?[0-9]{10}", value):
            raise ValueError("Введите российский номер телефона")
        return "+7" + value[-10:]


def rub(amount: Decimal) -> int:
    return int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def calculate_car_cost(price_jpy_or_krw: int, engine_cc: int, year: int, country: str) -> dict:
    car = Car(price_jpy_or_krw=price_jpy_or_krw, engine_cc=engine_cc, year=year, country=country)
    market = RATES["markets"][car.country]
    age = datetime.now(timezone.utc).year - year
    price = rub(price_jpy_or_krw * Decimal(str(market["rub_per_unit"])))
    eur = RATES["eur_rub"]
    if age < 3:
        band = next(b for b in RATES["duty_under_3"] if price <= b["max_eur"] * eur)
        duty = max(Decimal(price) * band["percent"] / 100,
                   Decimal(str(band["min_per_cc"])) * engine_cc * eur)
    else:
        band = next(b for b in RATES["duty_eur_per_cc"] if engine_cc <= b["max_cc"])
        duty = Decimal(str(band["older" if age > 5 else "regular"])) * engine_cc * eur
    parts = dict(price=price, duty=rub(duty), freight=market["freight"],
                 broker=RATES["broker"], commission=RATES["commission"])
    return {**parts, "total": sum(parts.values()), "currency": "RUB", "estimate": True}


class LeadStore:
    """Persist before sending. A retry of the same application on the same UTC day is safe."""

    def __init__(self, path: Path, bot: Bot | None = None, manager: int | None = None):
        self.path, self.bot, self.manager = path, bot, manager
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS leads (
                    id INTEGER PRIMARY KEY,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    day TEXT NOT NULL DEFAULT CURRENT_DATE,
                    name TEXT NOT NULL, phone TEXT NOT NULL,
                    car_request TEXT NOT NULL, budget INTEGER NOT NULL,
                    delivery TEXT NOT NULL DEFAULT 'pending',
                    UNIQUE(day, name, phone, car_request, budget)
                )
            """)

    def _insert(self, lead: Lead) -> tuple[int, str, bool]:
        with closing(sqlite3.connect(self.path)) as db, db:
            values = lead.model_dump()
            row = db.execute("""
                INSERT INTO leads (name, phone, car_request, budget)
                VALUES (:name, :phone, :car_request, :budget)
                ON CONFLICT DO NOTHING RETURNING id, delivery
            """, values).fetchone()
            if row:
                return *row, True
            row = db.execute("""
                SELECT id, delivery FROM leads WHERE day=CURRENT_DATE
                    AND name=:name AND phone=:phone AND car_request=:car_request AND budget=:budget
            """, values).fetchone()
            return *row, False

    def _set_status(self, lead_id: int, delivery: str):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE leads SET delivery=? WHERE id=?", (delivery, lead_id))

    async def create_lead(self, name: str, phone: str, car_request: str, budget: int) -> dict:
        lead = Lead(name=name, phone=phone, car_request=car_request, budget=budget)
        lead_id, status, created = await asyncio.to_thread(self._insert, lead)
        if created:
            status = "disabled"
            if self.bot and self.manager:
                try:
                    async with asyncio.timeout(10):
                        await self.bot.send_message(
                            self.manager,
                            f"APEX AUTO AI · Заявка №{lead_id}\n"
                            f"Клиент: {lead.name}\nТелефон: {lead.phone}\n"
                            f"Автомобиль: {lead.car_request}\n"
                            f"Бюджет: {format(lead.budget, ',').replace(',', ' ')} ₽",
                            disable_web_page_preview=True,
                        )
                    status = "sent"
                except (TelegramAPIError, TimeoutError, OSError):
                    status = "unconfirmed"
            await asyncio.to_thread(self._set_status, lead_id, status)
        return {"id": lead_id, "delivery": status, "created": created}
