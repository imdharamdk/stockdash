from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
from sqlalchemy import Column, Date, Float, Integer, String, UniqueConstraint, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "stocks.db"
DATABASE_URL = f"sqlite:///{DB_PATH}"

Base = declarative_base()

STOCKS = {
    "RELIANCE.NS": "Reliance Industries",
    "TCS.NS": "Tata Consultancy Services",
    "INFY.NS": "Infosys",
    "HDFCBANK.NS": "HDFC Bank",
    "WIPRO.NS": "Wipro",
    "TATAMOTORS.NS": "Tata Motors",
    "BAJFINANCE.NS": "Bajaj Finance",
    "SBIN.NS": "State Bank of India",
    "ADANIENT.NS": "Adani Enterprises",
    "ICICIBANK.NS": "ICICI Bank",
}


class StockPrice(Base):
    __tablename__ = "stock_prices"
    __table_args__ = (UniqueConstraint("symbol", "date", name="uq_symbol_date"),)

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String, index=True, nullable=False)
    company_name = Column(String, nullable=False)
    date = Column(Date, index=True, nullable=False)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    volume = Column(Float, nullable=False)
    daily_return = Column(Float, nullable=False)
    ma_7 = Column(Float, nullable=False)
    ma_30 = Column(Float, nullable=False)
    volatility_score = Column(Float, nullable=False)


engine = create_engine(DATABASE_URL, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def log(message: str) -> None:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {message}")


def prepare_dataframe(data: pd.DataFrame, symbol: str, company_name: str) -> pd.DataFrame:
    df = data.copy()
    if df.empty:
        raise ValueError(f"No data returned for {symbol}")

    df = df.rename(columns=str.lower).reset_index()
    df.columns = [str(col).lower() for col in df.columns]

    if "date" not in df.columns:
        raise ValueError(f"Date column missing for {symbol}")

    expected_columns = ["open", "high", "low", "close", "volume"]
    missing_columns = [column for column in expected_columns if column not in df.columns]
    if missing_columns:
        raise ValueError(f"Missing columns for {symbol}: {', '.join(missing_columns)}")

    df["date"] = pd.to_datetime(df["date"]).dt.date
    df = df.sort_values("date").drop_duplicates(subset=["date"])

    numeric_columns = expected_columns
    df[numeric_columns] = df[numeric_columns].apply(pd.to_numeric, errors="coerce")
    df[numeric_columns] = df[numeric_columns].replace([np.inf, -np.inf], np.nan)
    df[numeric_columns] = df[numeric_columns].ffill().bfill()

    # Remove rows that remain incomplete after forward/backward filling.
    df = df.dropna(subset=numeric_columns)
    if df.empty:
        raise ValueError(f"All rows became invalid after cleaning for {symbol}")

    safe_open = df["open"].replace(0, np.nan)
    df["daily_return"] = ((df["close"] - df["open"]) / safe_open) * 100
    df["daily_return"] = df["daily_return"].replace([np.inf, -np.inf], np.nan).fillna(0.0)
    df["ma_7"] = df["close"].rolling(window=7, min_periods=1).mean()
    df["ma_30"] = df["close"].rolling(window=30, min_periods=1).mean()
    df["volatility_score"] = df["daily_return"].rolling(window=14, min_periods=1).std().fillna(0.0)

    df["symbol"] = symbol
    df["company_name"] = company_name

    for column in ["open", "high", "low", "close", "volume", "daily_return", "ma_7", "ma_30", "volatility_score"]:
        df[column] = df[column].astype(float).round(4)

    return df[
        [
            "symbol",
            "company_name",
            "date",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "daily_return",
            "ma_7",
            "ma_30",
            "volatility_score",
        ]
    ]


def fetch_symbol_history(symbol: str, company_name: str) -> pd.DataFrame:
    log(f"Fetching 1 year of data for {symbol} ({company_name})")
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=370)

    data = yf.download(
        symbol,
        start=start_date.date().isoformat(),
        end=end_date.date().isoformat(),
        interval="1d",
        auto_adjust=False,
        progress=False,
        threads=False,
    )

    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)

    return prepare_dataframe(data, symbol, company_name)


def rebuild_database() -> None:
    log(f"Preparing SQLite database at {DB_PATH}")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def ingest_data() -> None:
    rebuild_database()
    session = SessionLocal()
    inserted_rows = 0
    failures: list[str] = []

    try:
        for symbol, company_name in STOCKS.items():
            try:
                df = fetch_symbol_history(symbol, company_name)
                records = [StockPrice(**row) for row in df.to_dict(orient="records")]
                session.bulk_save_objects(records)
                session.commit()
                inserted_rows += len(records)
                log(f"Stored {len(records)} cleaned rows for {symbol}")
            except Exception as exc:
                session.rollback()
                failures.append(f"{symbol}: {exc}")
                log(f"Failed to process {symbol}: {exc}")
    finally:
        session.close()

    log(f"Data ingestion complete. Inserted {inserted_rows} rows.")
    if failures:
        log("Some symbols failed during ingestion:")
        for failure in failures:
            log(f"  - {failure}")
    else:
        log("All symbols ingested successfully.")


if __name__ == "__main__":
    ingest_data()
