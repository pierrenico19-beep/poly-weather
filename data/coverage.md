# Daily temperature coverage

48 cities with orderable outcomes · 48 highs · 24 lows · 14 in window with weather

201 distinct events · 2167 orderable outcomes · 2167 books returned.

Source event counts overlap and are deduplicated by event ID. daily-temperature 201 · highest-temperature 134 · lowest-temperature 67 · weather 201.

All dates are included in the high and low counts. Only the market's own local date from 16:00 through midnight can trigger paper entries. Returned books still have to pass quote and depth checks. The table updates when coverage changes. See [run times and individual warnings](https://github.com/pierrenico19-beep/poly-weather/actions).

| City | Station | Local time zone | High buckets | Low buckets | Books / orderable | Status |
|---|---|---|---:|---:|---:|---|
| Amsterdam | EHAM | Europe/Amsterdam | 33 | 33 | 66/66 | In window · 9 books unavailable or stale |
| Ankara | LTAC | Europe/Istanbul | 33 | 33 | 66/66 | In window · 1 books unavailable or stale |
| Atlanta | KATL | America/New_York | 33 | 0 | 33/33 | Outside window |
| Austin | KAUS | America/Chicago | 33 | 33 | 66/66 | Outside window |
| Beijing | ZBAA | Asia/Shanghai | 22 | 22 | 44/44 | Outside window |
| Buenos Aires | SAEZ | America/Argentina/Buenos_Aires | 33 | 0 | 33/33 | Outside window |
| Busan | RKPK | Asia/Seoul | 22 | 0 | 22/22 | Outside window |
| Cape Town | FACT | Africa/Johannesburg | 33 | 0 | 33/33 | In window · 8 books unavailable or stale |
| Chengdu | ZUUU | Asia/Shanghai | 22 | 22 | 44/44 | Outside window |
| Chicago | KORD | America/Chicago | 33 | 0 | 33/33 | Outside window |
| Chongqing | ZUCK | Asia/Shanghai | 22 | 0 | 22/22 | Outside window |
| Dallas | KDAL | America/Chicago | 33 | 0 | 33/33 | Outside window |
| Denver | KDEN | America/Denver | 33 | 0 | 33/33 | Outside window |
| Guangzhou | ZGGG | Asia/Shanghai | 22 | 0 | 22/22 | Outside window |
| Helsinki | EFHK | Europe/Helsinki | 33 | 33 | 66/66 | In window · 7 books unavailable or stale |
| Hong Kong | HKO | Asia/Hong_Kong | 55 | 55 | 110/110 | Outside window |
| Houston | KHOU | America/Chicago | 33 | 0 | 33/33 | Outside window |
| Istanbul | LTFM | Europe/Istanbul | 33 | 0 | 33/33 | In window · 5 books unavailable or stale |
| Jeddah | OEJN | Asia/Riyadh | 33 | 33 | 66/66 | In window · 10 books unavailable or stale |
| Jinan | Unverified | Asia/Shanghai | 0 | 0 | 0/0 | No orderable outcomes |
| Kuala Lumpur | WMKK | Asia/Kuala_Lumpur | 22 | 0 | 22/22 | Outside window |
| London | EGLC | Europe/London | 33 | 33 | 66/66 | In window · 2 books unavailable or stale |
| Los Angeles | KLAX | America/Los_Angeles | 33 | 33 | 66/66 | Outside window |
| Lucknow | VILK | Asia/Kolkata | 33 | 0 | 33/33 | Outside window |
| Madrid | LEMD | Europe/Madrid | 33 | 0 | 33/33 | In window · 7 books unavailable or stale |
| Manila | RPLL | Asia/Manila | 22 | 0 | 22/22 | Outside window |
| Mexico City | MMMX | America/Mexico_City | 33 | 33 | 66/66 | Outside window |
| Miami | KMIA | America/New_York | 33 | 33 | 66/66 | Outside window |
| Milan | LIMC | Europe/Rome | 33 | 33 | 66/66 | In window · 2 books unavailable or stale |
| Moscow | UUWW | Europe/Moscow | 33 | 33 | 66/66 | In window · 3 books unavailable or stale |
| Munich | EDDM | Europe/Berlin | 33 | 33 | 66/66 | In window · 4 books unavailable or stale |
| NYC | KLGA | America/New_York | 33 | 33 | 66/66 | Outside window |
| Panama City | MPMG | America/Panama | 33 | 0 | 33/33 | Outside window |
| Paris | LFPB | Europe/Paris | 33 | 33 | 66/66 | In window · 5 books unavailable or stale |
| Qingdao | ZSQD | Asia/Shanghai | 22 | 0 | 22/22 | Outside window |
| San Francisco | KSFO | America/Los_Angeles | 33 | 0 | 33/33 | Outside window |
| Sao Paulo | SBGR | America/Sao_Paulo | 33 | 33 | 66/66 | Outside window |
| Seattle | KSEA | America/Los_Angeles | 33 | 0 | 33/33 | Outside window |
| Seoul | RKSI | Asia/Seoul | 22 | 22 | 44/44 | Outside window |
| Shanghai | ZSPD | Asia/Shanghai | 22 | 22 | 44/44 | Outside window |
| Shenzhen | ZGSZ | Asia/Shanghai | 22 | 22 | 44/44 | Outside window |
| Singapore | WSSS | Asia/Singapore | 22 | 0 | 22/22 | Outside window |
| Taipei | RCSS | Asia/Taipei | 22 | 0 | 22/22 | Outside window |
| Tel Aviv | LLBG | Asia/Jerusalem | 33 | 0 | 33/33 | In window · 3 books unavailable or stale |
| Tokyo | RJTT | Asia/Tokyo | 22 | 22 | 44/44 | Outside window |
| Toronto | CYYZ | America/Toronto | 33 | 0 | 33/33 | Outside window |
| Warsaw | EPWA | Europe/Warsaw | 33 | 33 | 66/66 | In window · 3 books unavailable or stale |
| Wellington | NZWN | Pacific/Auckland | 22 | 22 | 44/44 | Outside window |
| Wuhan | ZHHH | Asia/Shanghai | 22 | 0 | 22/22 | Outside window |
| Zhengzhou | Unverified | Asia/Shanghai | 0 | 0 | 0/0 | No orderable outcomes |

## Latest scan decisions

- no_valid_ask · 151
- wrong or stale book · 69
- reachable · 40
- price · 3
- already_recorded · 1

[Decision history by UTC day](weather-decisions/)
