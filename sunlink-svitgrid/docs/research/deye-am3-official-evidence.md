# Official Deye documents applicable to SUN-12K-SG02LP1-EU-AM3

Stage 94 audit, 2026-12-04. `websearch` integration was unavailable (HTTP 401), so the
De website and GitHub APIs were queried directly with `curl`/`webfetch`.

## 1. User manual (found, official)

| Field | Value |
|---|---|
| Title (PDF metadata) | `【B】30240301003929-使用说明书-储能单相-SUN-(5-12)K-SG02LP1-EU-AM3-德业英文-封面彩印-封面封底157g-内页70g铜版纸-142.5x210mm-V3.3.0` |
| Document code / version | `30240301003929`, `V3.3.0` |
| Created / modified | `2026-05-18 14:10 +09:00` / `2026-05-18 14:18 +08:00`; uploaded to Deye site `2026-05-19` |
| URL | `https://hqcdn.hqsmartcloud.com/deyeinverter/2026/05/19/BManualSUN-5-12K-SG02LP1-EU-AM320260519en.pdf` |
| SHA-256 | `a022c0382292deb645c5d6193c439be6811554fc817d6de594d2d9bbe992b6c8` |
| Pages | 55 |
| Applicability | Cover page explicitly lists `SUN-10K-SG02LP1-EU-AM3` and **`SUN-12K-SG02LP1-EU-AM3`** (together with AM2 models) — **applicable to our exact model** |
| Locally extracted pages | `docs/research/deye-am3-manual-extract.txt` (pages 1, 7, 25, 35–38, 42, 49–50) |
| Binary in repo? | No — 8.6 MB PDF not duplicated; URL + SHA-256 + text extract are committed |

### What it actually says

- RS485 present on the communication interface (p. 49), RJ45 pinout for RS485/BMS (p. 50), RS485 port on the device (pp. 5, 14, 20–21).
- `Modbus SN` is the Modbus address configured in **parallel** setups: master `01`, slaves `02`, `03` (p. 25); p. 42 repeats `Slave` / `Modbus SN` setup. This is **parallel-system addressing**, not a register map.
- LCD menu semantics: `Max A Charge`, `Max A Discharge` (p. 35), `Grid Charge`, `Gen Charge`, `Time Of Use` with per-slot SOC targets (pp. 35–38), `Energy Pattern` (p. 37), `Time of use function` (p. 7).
- **No Modbus function codes, no register addresses, no scaling, no register map anywhere in the 55 pages.**

Conclusion: this is an official AM3 document, but it confirms *feature semantics only*. It cannot upgrade any of the 11 Stage 93 command addresses to `CONFIRMED_MODEL`.

## 2. Official Modbus protocol register map for AM3 — not found

Checked `https://www.deyeinverter.com/download/product-manual/`, `/download/product-2/`,
`/download/company-documents-brand-resources/`, `/download/marketing-resources/` and the
product page `sun7-6-8-10-12ksg02lp1euam2-am3-...html`.

- Deye publishes AM3 **user manuals** for several models, including our exact model (above).
- The only Modbus/protocol PDFs on those pages are for an `SUN-E-60-110-G4-EU-Q0-RS485`
  manual and **Eastron SDM230/SDM630 meter** manuals — none applies to the inverter register map.
- No `SUN-12K-SG02LP1-EU-AM3 Modbus Protocol / Register Map` document was found.

Therefore: **no primary AM3 register map exists in the accessible documentation.**
We do not fabricate one.

## 3. Independent comparative sources (not model confirmation)

| Source | Version / date | What it gives | Limitation |
|---|---|---|---|
| `maxbanton/hass-deye-local` | commit `8658e8604b3f`, Release 0.7.0, `2026-11-25`, MIT | Single-phase hybrid control registers: `max_charge_current 0x00D2 (210)`, `max_discharge_current 0x00D3 (211)`, `grid_charge_current 0x00E6 (230)`, `time_of_use 0x00F8 (248, mask 0x0001)`, TOU time `0x00FA (250)`, power `0x0100 (256)`, voltage `0x0106 (262)`, SOC `0x010C (268)`, charge `0x0112 (274, bit0 grid / bit1 gen)`. `tou_controls()` gives 6 slots by `+i`. | Unofficial integration; explicitly documents that a `SUN-10K-SG02LP1-EU-AM3` has **different scaling** (grid/CT/load power in 10 W, battery current in 0.1 A) than the documented AM2. Family-level map, not a model-specific register map. |
| `kbialek/deye-inverter-mqtt`, `docs/metric_group_deye_sg02lp1_timeofuse.md` | commit `7b41b67b4855`, `2025-07-23`, Apache 2.0 | Same TOU block: 248 enable, 250–255 time, 256–261 power, 262–267 voltage ×0.01, 268–273 SOC, 274–279 enable. | Family `SG02LP1`, not AM3-specific. |
| `docs/stages/stage62-parameter-catalog.json` | Stage 62 (local) | Legacy gateway control registers 230/232/233 and TOU block 248–279; confidence CODE_ONLY/CONFLICT/INDEPENDENT_SOURCE. | Legacy gateway notes explicitly forbid writes; no AM3 verification. |
| `docs/modbus-register-map.md`, `docs/research/third-party-deye-mqtt-mcp-projects.md` | local audit | Family map, MarkLabs level B, kbialek level B; TOU offsets confirmed by independent sources. | MarkLabs/kbialek are **family** sources; AM3 applicability unverified. |

### Directly relevant contradiction

Stage 93 catalog lists `config.max_solar_power_limit @230`, `config.max_charge_current @232`,
`config.max_discharge_current @233` from the **legacy gateway**. The current independent
single-phase map uses **230 = grid charge current**, **210 = max charge current**, **211 = max
discharge current**, and has **no max-solar-power control for single-phase** (only LP3).
Same address (230) — different meaning. This is precisely why "same address" is not proof of
same purpose, and why all three stay `UNKNOWN` / write-forbidden.

## 4. Physical-verification prerequisites

1. Written owner permission for read-only probing on the real AM3 (no writes at any stage).
2. Confirm the inverter is not in a parallel master/slave arrangement; otherwise `Modbus SN` 01/02/03 changes the unit ID and a wrong slave could be addressed.
3. Read (FC03 only) candidate addresses 210/211/230/232/233/248/250–279 through the **existing single Modbus owner**, one request per connection, and compare with the LCD menu values shown at the same moment.
4. For TOU, use the official manual pages 35–38 to set distinct, harmless values on the inverter screen first, then verify which register changes; never write from software.
5. Record firmware version, unit ID, date and each observed raw/decoded value as evidence. Only then may a confidence level be upgraded.

## 5. Manufacturer query (ready to send)

> Subject: Request for SUN-12K-SG02LP1-EU-AM3 Modbus register map (read-only verification)
>
> We are integrating a SUN-12K-SG02LP1-EU-AM3 (hybrid single-phase, LV battery) via Modbus
> RTU/TCP. The user manual V3.3.0 (doc 30240301003929, 2026-05-18) describes the LCD
> settings but contains no register addresses, function codes, scaling or data types.
>
> Please provide the official Modbus Protocol / Register Map for this exact model and
> firmware, or confirm in writing:
> 1. Unit ID / `Modbus SN` used for a standalone inverter.
> 2. Address, function code, data type, scale and valid range for: battery max charge
>    current, battery max discharge current, grid charge current, time-of-use global
>    enable (and bit layout), TOU slot 1–6 time / power / voltage / SOC / charge flags.
> 3. Whether address 256 is TOU slot-1 **power** or **SOC**, and whether SOC slot 1 is
>    at 256 or 268.
> 4. Whether addresses 230/232/233 are supported on this model and what they mean.
> 5. Which function codes are supported (FC03/FC04 reads; FC06/FC16 writes), and what
>    safety interlocks apply.
> 6. Firmware versions to which the document applies.
