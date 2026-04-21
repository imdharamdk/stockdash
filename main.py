from __future__ import annotations

import os
from pathlib import Path
from typing import Generator

import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import Column, Date, Float, Integer, String, UniqueConstraint, create_engine, func
from sqlalchemy.orm import Session, declarative_base, sessionmaker


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "stocks.db"
DATABASE_URL = f"sqlite:///{DB_PATH}"
ALLOWED_DAYS = {7, 30, 90}

Base = declarative_base()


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


engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False}, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

app = FastAPI(
    title="Stock Data Intelligence Dashboard",
    description="FastAPI backend serving NSE stock intelligence data and a single-page dashboard.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_database_exists() -> None:
    if not DB_PATH.exists():
        raise HTTPException(
            status_code=500,
            detail="Database not found. Run `python data_ingestion.py` before starting the API.",
        )


def normalize_symbol(symbol: str) -> str:
    return symbol.strip().upper()


def serialize_row(row: StockPrice) -> dict:
    return {
        "date": row.date.isoformat(),
        "open": round(row.open, 2),
        "high": round(row.high, 2),
        "low": round(row.low, 2),
        "close": round(row.close, 2),
        "volume": int(row.volume),
        "daily_return": round(row.daily_return, 2),
        "ma_7": round(row.ma_7, 2),
        "ma_30": round(row.ma_30, 2),
        "volatility_score": round(row.volatility_score, 2),
    }


def get_latest_row(db: Session, symbol: str) -> StockPrice | None:
    return (
        db.query(StockPrice)
        .filter(StockPrice.symbol == symbol)
        .order_by(StockPrice.date.desc())
        .first()
    )


@app.get("/", include_in_schema=False)
def serve_dashboard() -> FileResponse:
    template_path = BASE_DIR / "templates" / "index.html"
    if not template_path.exists():
        raise HTTPException(status_code=500, detail="Dashboard template not found.")
    return FileResponse(template_path)


@app.get("/companies")
def get_companies(db: Session = Depends(get_db)) -> list[dict]:
    ensure_database_exists()
    try:
        symbols = [item[0] for item in db.query(StockPrice.symbol).distinct().all()]
        companies: list[dict] = []

        for symbol in sorted(symbols):
            latest = get_latest_row(db, symbol)
            if latest is None:
                continue

            high_low = (
                db.query(func.max(StockPrice.high), func.min(StockPrice.low))
                .filter(StockPrice.symbol == symbol)
                .one()
            )

            companies.append(
                {
                    "symbol": symbol,
                    "name": latest.company_name,
                    "latest_close": round(latest.close, 2),
                    "daily_return": round(latest.daily_return, 2),
                    "52w_high": round(high_low[0] or 0, 2),
                    "52w_low": round(high_low[1] or 0, 2),
                }
            )

        if not companies:
            raise HTTPException(status_code=404, detail="No company data available.")
        return companies
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to fetch companies: {exc}") from exc


@app.get("/data/{symbol}")
def get_symbol_data(
    symbol: str,
    days: int = Query(default=30, description="Allowed values: 7, 30, 90"),
    db: Session = Depends(get_db),
) -> dict:
    ensure_database_exists()
    normalized_symbol = normalize_symbol(symbol)
    if days not in ALLOWED_DAYS:
        raise HTTPException(status_code=400, detail="days must be one of 7, 30, or 90")

    try:
        rows = (
            db.query(StockPrice)
            .filter(StockPrice.symbol == normalized_symbol)
            .order_by(StockPrice.date.desc())
            .limit(days)
            .all()
        )

        if not rows:
            raise HTTPException(status_code=404, detail=f"No data found for symbol {normalized_symbol}")

        ordered_rows = list(reversed(rows))
        latest = ordered_rows[-1]
        return {
            "symbol": normalized_symbol,
            "name": latest.company_name,
            "days": days,
            "data": [serialize_row(row) for row in ordered_rows],
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to fetch symbol data: {exc}") from exc


@app.get("/summary/{symbol}")
def get_summary(symbol: str, db: Session = Depends(get_db)) -> dict:
    ensure_database_exists()
    normalized_symbol = normalize_symbol(symbol)

    try:
        stats = (
            db.query(
                func.max(StockPrice.high),
                func.min(StockPrice.low),
                func.avg(StockPrice.close),
                func.avg(StockPrice.volume),
                func.max(StockPrice.daily_return),
                func.min(StockPrice.daily_return),
            )
            .filter(StockPrice.symbol == normalized_symbol)
            .one()
        )

        latest = get_latest_row(db, normalized_symbol)
        if latest is None:
            raise HTTPException(status_code=404, detail=f"No summary found for symbol {normalized_symbol}")

        return {
            "symbol": normalized_symbol,
            "name": latest.company_name,
            "52w_high": round(stats[0] or 0, 2),
            "52w_low": round(stats[1] or 0, 2),
            "avg_close": round(stats[2] or 0, 2),
            "avg_volume": int(stats[3] or 0),
            "current_volatility_score": round(latest.volatility_score, 2),
            "best_day_return": round(stats[4] or 0, 2),
            "worst_day_return": round(stats[5] or 0, 2),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to fetch summary: {exc}") from exc


@app.get("/compare")
def compare_symbols(
    symbol1: str = Query(...),
    symbol2: str = Query(...),
    db: Session = Depends(get_db),
) -> dict:
    ensure_database_exists()
    first = normalize_symbol(symbol1)
    second = normalize_symbol(symbol2)

    if first == second:
        raise HTTPException(status_code=400, detail="symbol1 and symbol2 must be different")

    try:
        rows1 = (
            db.query(StockPrice)
            .filter(StockPrice.symbol == first)
            .order_by(StockPrice.date.asc())
            .all()
        )
        rows2 = (
            db.query(StockPrice)
            .filter(StockPrice.symbol == second)
            .order_by(StockPrice.date.asc())
            .all()
        )

        if not rows1 or not rows2:
            raise HTTPException(status_code=404, detail="Comparison data missing for one or both symbols")

        series1 = {row.date.isoformat(): row for row in rows1}
        series2 = {row.date.isoformat(): row for row in rows2}
        common_dates = sorted(set(series1).intersection(series2))
        if not common_dates:
            raise HTTPException(status_code=404, detail="No overlapping dates available for comparison")

        returns1 = [round(series1[date].daily_return, 2) for date in common_dates]
        returns2 = [round(series2[date].daily_return, 2) for date in common_dates]

        correlation = float(np.corrcoef(returns1, returns2)[0, 1]) if len(common_dates) > 1 else 0.0
        if np.isnan(correlation):
            correlation = 0.0

        start_1, end_1 = series1[common_dates[0]].close, series1[common_dates[-1]].close
        start_2, end_2 = series2[common_dates[0]].close, series2[common_dates[-1]].close

        change_1 = ((end_1 - start_1) / start_1 * 100) if start_1 else 0.0
        change_2 = ((end_2 - start_2) / start_2 * 100) if start_2 else 0.0

        return {
            "symbol1": {
                "symbol": first,
                "daily_returns": returns1,
                "percent_change_over_period": round(change_1, 2),
            },
            "symbol2": {
                "symbol": second,
                "daily_returns": returns2,
                "percent_change_over_period": round(change_2, 2),
            },
            "dates": common_dates,
            "correlation_coefficient": round(correlation, 4),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to compare symbols: {exc}") from exc


@app.get("/top-movers")
def get_top_movers(db: Session = Depends(get_db)) -> dict:
    ensure_database_exists()

    try:
        symbols = [item[0] for item in db.query(StockPrice.symbol).distinct().all()]
        latest_rows: list[StockPrice] = []
        for symbol in symbols:
            latest = get_latest_row(db, symbol)
            if latest:
                latest_rows.append(latest)

        if not latest_rows:
            raise HTTPException(status_code=404, detail="No movers data available.")

        sorted_rows = sorted(latest_rows, key=lambda row: row.daily_return, reverse=True)
        gainers = sorted_rows[:3]
        losers = sorted(sorted_rows, key=lambda row: row.daily_return)[:3]

        def mover_payload(row: StockPrice) -> dict:
            return {
                "symbol": row.symbol,
                "name": row.company_name,
                "latest_close": round(row.close, 2),
                "daily_return": round(row.daily_return, 2),
            }

        return {
            "top_gainers": [mover_payload(row) for row in gainers],
            "top_losers": [mover_payload(row) for row in losers],
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to fetch top movers: {exc}") from exc


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
