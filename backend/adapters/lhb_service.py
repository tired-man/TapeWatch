from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

EM_DATA_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"


class LHBService:
    """A-Share Dragon-Tiger List (龙虎榜) service backed by EastMoney public datacenter API."""

    def __init__(self) -> None:
        self._list_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self._seat_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}

    async def get_lhb_list(self, limit: int = 40, symbol: str | None = None) -> list[dict[str, Any]]:
        code = None
        if symbol and symbol.startswith("CN:"):
            code = symbol.split(":", 1)[1].strip()
        cache_key = f"{code or 'ALL'}:{limit}"
        now = time.time()
        cached = self._list_cache.get(cache_key)
        if cached and now - cached[0] < 300.0:
            return cached[1]

        params: dict[str, str] = {
            "sortColumns": "TRADE_DATE,BILLBOARD_NET_AMT",
            "sortTypes": "-1,-1",
            "pageSize": str(min(limit, 80)),
            "pageNumber": "1",
            "reportName": "RPT_DAILYBILLBOARD_DETAILSNEW",
            "columns": (
                "SECURITY_CODE,SECURITY_NAME_ABBR,TRADE_DATE,CLOSE_PRICE,CHANGE_RATE,"
                "EXPLANATION,BILLBOARD_NET_AMT,BILLBOARD_BUY_AMT,BILLBOARD_SELL_AMT,"
                "TURNOVERRATE,ACCUM_AMOUNT"
            ),
        }
        if code:
            params["filter"] = f'(SECURITY_CODE="{code}")'

        rows: list[dict[str, Any]] = []
        try:
            async with httpx.AsyncClient(timeout=10.0, headers={"User-Agent": "Mozilla/5.0 TapeWatch/1.0"}) as client:
                r = await client.get(EM_DATA_URL, params=params)
                r.raise_for_status()
                raw_data = r.json().get("result", {}).get("data") or []
                seen: set[tuple[str, str]] = set()
                for item in raw_data:
                    sec_code = str(item.get("SECURITY_CODE") or "")
                    trade_date = str(item.get("TRADE_DATE") or "")[:10]
                    if not sec_code or (sec_code, trade_date) in seen:
                        continue
                    seen.add((sec_code, trade_date))
                    rows.append(
                        {
                            "symbol": f"CN:{sec_code}",
                            "code": sec_code,
                            "name": item.get("SECURITY_NAME_ABBR") or sec_code,
                            "trade_date": trade_date,
                            "close_price": float(item.get("CLOSE_PRICE") or 0),
                            "change_rate": round(float(item.get("CHANGE_RATE") or 0), 2),
                            "explanation": item.get("EXPLANATION") or "",
                            "net_amt": round(float(item.get("BILLBOARD_NET_AMT") or 0), 2),
                            "buy_amt": round(float(item.get("BILLBOARD_BUY_AMT") or 0), 2),
                            "sell_amt": round(float(item.get("BILLBOARD_SELL_AMT") or 0), 2),
                            "turnover_rate": round(float(item.get("TURNOVERRATE") or 0), 2),
                        }
                    )
        except Exception as exc:
            logger.warning("LHB list fetch failed: %s", exc)

        if rows:
            self._list_cache[cache_key] = (now, rows)
        return rows

    async def get_lhb_seats(self, code: str, trade_date: str) -> dict[str, Any]:
        clean_code = code.split(":", 1)[-1].strip()
        clean_date = trade_date[:10]
        key = (clean_code, clean_date)
        now = time.time()
        cached = self._seat_cache.get(key)
        if cached and now - cached[0] < 600.0:
            return cached[1]

        async def _fetch_side(report_name: str, sort_col: str) -> list[dict[str, Any]]:
            params = {
                "sortColumns": sort_col,
                "sortTypes": "-1",
                "pageSize": "10",
                "pageNumber": "1",
                "reportName": report_name,
                "columns": "OPERATEDEPT_NAME,BUY,SELL,NET,EXPLANATION",
                "filter": f'(SECURITY_CODE="{clean_code}")(TRADE_DATE=\'{clean_date}\')',
            }
            async with httpx.AsyncClient(timeout=10.0, headers={"User-Agent": "Mozilla/5.0 TapeWatch/1.0"}) as client:
                r = await client.get(EM_DATA_URL, params=params)
                r.raise_for_status()
                raw = r.json().get("result", {}).get("data") or []
                dedup: list[dict[str, Any]] = []
                seen_names: set[str] = set()
                for row in raw:
                    dept = str(row.get("OPERATEDEPT_NAME") or "").strip()
                    if not dept or dept in seen_names:
                        continue
                    seen_names.add(dept)
                    dedup.append(
                        {
                            "dept": dept,
                            "buy": round(float(row.get("BUY") or 0), 2),
                            "sell": round(float(row.get("SELL") or 0), 2),
                            "net": round(float(row.get("NET") or 0), 2),
                            "is_institution": "机构专用" in dept or "深股通" in dept or "沪股通" in dept,
                        }
                    )
                    if len(dedup) >= 5:
                        break
                return dedup

        try:
            buy_seats, sell_seats = await asyncio.gather(
                _fetch_side("RPT_BILLBOARD_DAILYDETAILSBUY", "BUY"),
                _fetch_side("RPT_BILLBOARD_DAILYDETAILSSELL", "SELL"),
            )
        except Exception as exc:
            logger.warning("LHB seats fetch failed for %s %s: %s", clean_code, clean_date, exc)
            buy_seats, sell_seats = [], []

        result = {
            "code": clean_code,
            "symbol": f"CN:{clean_code}",
            "trade_date": clean_date,
            "buy_seats": buy_seats,
            "sell_seats": sell_seats,
        }
        if buy_seats or sell_seats:
            self._seat_cache[key] = (now, result)
        return result
