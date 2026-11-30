"""Join Dubach option and spot Parquets with daily FRED Treasury rates."""

import argparse
from pathlib import Path


def prepare(options, underlying, rates, output):
    import duckdb

    with duckdb.connect() as db:
        db.read_parquet(str(options)).create_view("option_data")
        db.read_parquet(str(underlying)).create_view("spot_data")
        db.read_csv(str(rates), header=True, all_varchar=True).create_view("rate_data")
        date_column = next(name for name in db.table("rate_data").columns
                           if name.lower() in ("date", "observation_date"))
        db.sql(f"""
            with spot as (
                select symbol, date::date as day, close as spot
                from spot_data
                where close > 0
            ), rates as (
                select {date_column}::date as day, try_cast(DGS3MO as double) / 100 as rate
                from rate_data
                where try_cast(DGS3MO as double) is not null
            ), quotes as (
                select date::date as day, symbol as ticker, expiration::date as expiration,
                       lower(type) as type, strike, bid, ask
                from option_data
                where regexp_full_match(contract_id, symbol || '[0-9]{{6}}[CP][0-9]{{8}}')
                  and bid > 0 and ask > bid
            )
            select q.day as date, q.ticker, q.expiration, q.type, q.strike, s.spot,
                   q.bid, q.ask, r.rate
            from quotes q
            join spot s on q.day = s.day and q.ticker = s.symbol
            asof left join rates r on q.day >= r.day
            where date_diff('day', q.day, q.expiration) between 15 and 90
              and q.strike / s.spot between 0.9 and 1.1
            order by q.day, q.expiration, q.type, q.strike
        """).write_csv(str(output), header=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("options", "underlying", "rates", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    prepare(args.options, args.underlying, args.rates, args.output)


if __name__ == "__main__":
    main()
