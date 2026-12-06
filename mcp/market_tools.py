from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any


_BASE="https://query1.finance.yahoo.com"
_RANGES={
    "private-choice-1":"1d","private-choice-2":"5d","private-choice-3":"1mo",
    "private-choice-4":"3mo","ytd":"ytd","private-choice-6":"1y",
    "private-choice-7":"5y","private-choice-8":"10y","max":"max",
}


def _get_json(url:str)->dict[str,Any]:
    request=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0 (compatible; postgres-common-mcp/1.0)",
                                                "Accept":"application/json"})
    try:
        with urllib.request.urlopen(request,timeout=15) as response:
            payload=json.loads(response.read(8*1024*1024+1).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Yahoo Finance returned HTTP {exc.code}.") from None
    except (urllib.error.URLError,TimeoutError):
        raise RuntimeError("Yahoo Finance request failed or timed out.") from None
    except (UnicodeError,json.JSONDecodeError):
        raise RuntimeError("Yahoo Finance returned invalid JSON.") from None
    if not isinstance(payload,dict): raise RuntimeError("Yahoo Finance returned an unexpected response.")
    return payload


def _chart(symbol:str,range_name:str,interval:str)->dict[str,Any]:
    encoded=urllib.parse.quote(symbol,safe="-^=.")
    query=urllib.parse.urlencode({"range":range_name,"interval":interval,"events":"div,splits"})
    payload=_get_json(f"{_BASE}/v8/finance/chart/{encoded}?{query}")
    chart=payload.get("chart",{})
    error=chart.get("error")
    if error:
        message=error.get("description") if isinstance(error,dict) else None
        raise RuntimeError(str(message or "Yahoo Finance could not find data for the symbol.")[:300])
    results=chart.get("result") or []
    if not results or not isinstance(results[0],dict):
        raise RuntimeError("Yahoo Finance returned no data for the symbol.")
    return results[0]


def _quote_row(symbol:str,crypto:bool)->dict[str,Any]:
    query_symbol=symbol.upper()
    if crypto and "-" not in query_symbol: query_symbol=f"{query_symbol}-USD"
    result=_chart(query_symbol,"1d","1d")
    meta=result.get("meta",{})
    indicators=result.get("indicators",{})
    bars=(indicators.get("quote") or [{}])[0]
    closes=bars.get("close") or []
    last_close=next((value for value in reversed(closes) if value is not None),None)
    return {"symbol":symbol,"query_symbol":query_symbol,"currency":meta.get("currency"),
            "exchange":meta.get("fullExchangeName") or meta.get("exchangeName"),"instrument_type":meta.get("instrumentType"),
            "price":meta.get("regularMarketPrice",last_close),"previous_close":meta.get("chartPreviousClose"),
            "day_high":meta.get("regularMarketDayHigh"),"day_low":meta.get("regularMarketDayLow"),
            "volume":meta.get("regularMarketVolume"),"fifty_two_week_high":meta.get("fiftyTwoWeekHigh"),
            "fifty_two_week_low":meta.get("fiftyTwoWeekLow"),"market_state":meta.get("marketState")}


def run(name:str,args:dict[str,Any])->dict[str,Any]:
    if name=="stock_search":
        query=str(args["query"]).strip()
        if not query: raise ValueError("query must not be empty")
        params=urllib.parse.urlencode({"q":query,"quotesCount":20,"newsCount":0})
        payload=_get_json(f"{_BASE}/v1/finance/search?{params}")
        results=[]
        for item in payload.get("quotes",[])[:20]:
            if not isinstance(item,dict): continue
            results.append({"symbol":item.get("symbol"),"name":item.get("longname") or item.get("shortname"),
                            "exchange":item.get("exchange") or item.get("exchDisp"),"quote_type":item.get("quoteType"),
                            "currency":item.get("currency"),"score":item.get("score")})
        return {"query":query,"results":results,"result_count":len(results)}

    if name=="stock_quote":
        raw=args["symbols"]
        symbols=[str(item).strip() for item in raw] if isinstance(raw,list) else [item.strip() for item in str(raw).replace(","," ").split()]
        symbols=list(dict.fromkeys(symbol.upper() for symbol in symbols if symbol))
        if not symbols or len(symbols)>10: raise ValueError("symbols must contain between 1 and 10 symbols")
        quotes=[]; errors=[]
        for symbol in symbols:
            try: quotes.append(_quote_row(symbol,bool(args.get("crypto",False))))
            except (RuntimeError,ValueError) as exc: errors.append({"symbol":symbol,"error":str(exc)})
        return {"quotes":quotes,"errors":errors,"quote_count":len(quotes)}

    if name=="stock_history":
        symbol=str(args["symbol"]).strip().upper()
        if not symbol: raise ValueError("symbol must not be empty")
        range_alias=str(args.get("range","private-choice-3"))
        try: range_name=_RANGES[range_alias]
        except KeyError: raise ValueError("range is not supported") from None
        crypto=bool(args.get("crypto",False))
        query_symbol=symbol if not crypto or "-" in symbol else f"{symbol}-USD"
        interval="1d" if args.get("include_daily",False) else "1wk"
        result=_chart(query_symbol,range_name,interval)
        timestamps=result.get("timestamp") or []
        quotes=(result.get("indicators",{}).get("quote") or [{}])[0]
        adjusted=(result.get("indicators",{}).get("adjclose") or [{}])[0].get("adjclose") or []
        rows=[]
        count=min(len(timestamps),5000)
        for index in range(count):
            timestamp=timestamps[index]
            row={"timestamp":datetime.fromtimestamp(int(timestamp),timezone.utc).isoformat().replace("+00:00","Z")}
            for field in ("open","high","low","close","volume"):
                values=quotes.get(field) or []
                if index<len(values): row[field]=values[index]
            if index<len(adjusted): row["adjusted_close"]=adjusted[index]
            rows.append(row)
        meta=result.get("meta",{})
        return {"symbol":symbol,"query_symbol":query_symbol,"range":range_name,"interval":interval,
                "currency":meta.get("currency"),"exchange":meta.get("fullExchangeName") or meta.get("exchangeName"),
                "prices":rows,"point_count":len(rows),"truncated":len(timestamps)>count}

    raise NotImplementedError(name)
