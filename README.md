# Stock Data Intelligence Dashboard

## Project Overview

This project is a production-ready stock analytics dashboard built for a software internship assignment. It fetches one year of daily NSE stock data using `yfinance`, enriches it with moving averages and a custom volatility metric, stores it in SQLite, exposes it through a FastAPI backend, and serves a responsive single-file frontend dashboard with Chart.js.

## Tech Stack

- Backend: FastAPI
- Database: SQLite with SQLAlchemy ORM
- Data Processing: pandas, numpy, yfinance
- Frontend: Single HTML file with embedded CSS/JS and Chart.js
- Deployment: Render

## Local Setup Instructions

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Fetch and store stock data:

```bash
python data_ingestion.py
```

3. Start the FastAPI application:

```bash
uvicorn main:app --reload
```

4. Open the dashboard:

```text
http://localhost:8000
```

## Render Deployment Steps

1. Push the project to GitHub.
2. Connect the repository on Render.
3. Render will auto-configure the service using `render.yaml`.
4. Once the deploy completes, the live link is ready.

## API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/` | Serves the dashboard frontend |
| GET | `/companies` | Lists all tracked companies with latest close, return, 52-week high, and 52-week low |
| GET | `/data/{symbol}?days=30` | Returns the last 7, 30, or 90 days of OHLCV data and calculated metrics |
| GET | `/summary/{symbol}` | Returns 52-week high/low, average close, average volume, volatility score, and best/worst daily returns |
| GET | `/compare?symbol1=INFY.NS&symbol2=TCS.NS` | Compares two symbols with daily return arrays, correlation coefficient, and period percentage change |
| GET | `/top-movers` | Returns the latest top 3 gainers and top 3 losers |
| GET | `/docs` | Swagger UI documentation |

## Custom Metric Explanation

`volatility_score` is a 14-day rolling standard deviation of `daily_return`. It measures how sharply a stock's daily percentage returns are fluctuating. Higher values indicate greater short-term price instability, while lower values indicate relatively steadier movement.

## Notes

- The SQLite database file is created in the project root as `stocks.db`.
- `data_ingestion.py` prints progress logs for each symbol and continues processing even if one symbol fails.
- The FastAPI app includes CORS middleware and returns structured API errors using `HTTPException`.
