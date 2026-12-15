# SolarLink — قراءة وتحكم انفرترات وبطاريات عبر الشبكة

برنامج Windows بيقرا الانفرترات والبطاريات عبر الـ Ethernet، وبيغيّر الإعدادات بأمان، لحد 32 جهاز بنفس الوقت.

**50 عائلة انفرترات (116 موديل) من 26 ماركة، و11 طريقة لقراءة البطاريات مباشرة.**
ولا خريطة منهن انجرّبت لسا على جهاز حقيقي من خلال SolarLink؛ كلهن مجرّبين على المحاكي. خرائط ha-solarman مجرّبة من مستخدمين هيداك المشروع.

## الانفرترات

| الماركة | العائلة | الموديلات | الملف | قيم | إعدادات |
|---|---|---|---|---|---|
| Afore | BNT-TL string (T4 protocol) | Afore BNT004-030KTL (older) | `afore_BNTxxxKTL-2mppt` | 33 | 0 |
| Afore | BNT-TL string (T6 protocol) | Afore BNT004-030KTL (serial T6...) | `afore_2mppt` | 23 | 0 |
| Afore | Hybrid three phase (LV battery) | Afore AF3-12K-TH, BlueSun BSE15KH3 | `afore_hybrid` | 72 | 18 |
| ANENJI | Off-grid hybrid | ANENJI ANJ 4-11KW | `anenji_hybrid` | 21 | 0 |
| Astro-Energy | Microinverter | Astro TM-L series | `astro-energy_micro` | 20 | 0 |
| CHINT | CPS SCE hybrid three phase | CPS SCE5-12KTL-HO | `chint_cps-scetl` | 103 | 0 |
| Deye | Hybrid single phase (LV battery) | SUN-3.6/5/6/8/10/12/16K-SG03LP1, SG04LP1, SG05LP1, Sunsynk ECCO / Max single phase, Sol-Ark 12K / 15K | `deye_hybrid` | 197 | 96 |
| Deye | Hybrid three phase | SUN-5..25K-SG04LP3 / SG05LP3, SUN-5..50K-SG01HP3 / SG02HP3, Sunsynk three phase, Sol-Ark 30K / 60K | `deye_p3` | 227 | 100 |
| Deye | Microinverter | SUN-M60/80/100G, SUN-M130..225G, SUN600/800/1000G3 | `deye_micro` | 60 | 17 |
| Deye | On-grid string | SUN-xK-G, SUN-xK-G03/G04/G05 | `deye_string` | 60 | 3 |
| Felicity | IVAM 6K (monitoring only) | IVAM6048P1G1 | `felicity_ivam_6k` | 40 | 0 |
| Felicity | IVEM series | IVEM3024, IVEM5048, IVEM6048 | `felicity_ivem` | 20 | 9 |
| Felicity | IVGM 10/15/20K three phase (provisional) | IVGM-10KLP3G1, IVGM-15KLP3G1, IVGM-20KLP3G1 | `felicity_ivgm_3p` | 363 | 43 |
| Felicity | IVGM 50K | IVGM-50K | `felicity_ivgm_50k` | 314 | 77 |
| Felicity | IVGM 8K single phase (provisional) | IVGM-8KLP1G1 | `felicity_ivgm_8k` | 322 | 43 |
| Felicity | T-REX 10K three phase | T-REX-10K-P3G01, IVGM10048 | `felicity_trex_10k` | 261 | 40 |
| Felicity | T-REX 25K HV three phase | T-REX-25KHP3G01 | `felicity_trex_25k` | 314 | 77 |
| Felicity | T-REX 50K HV three phase | T-REX-50KHP3G01 | `felicity_trex_50k` | 314 | 77 |
| Felicity | T-REX 5K/6K single phase | T-REX-5K-P1G01, T-REX-6KLP1G01, IVGM5048, IVGM6048 | `felicity_trex_5k` | 185 | 40 |
| GoodWe | ET / EH / BT / BH hybrid | GW5K-ET .. GW10K-ET, ET Plus+, GW3648-EH .. GW6000-EH, GW5K-BT .. GW10K-BT, BH series | `goodwe_et` | 197 | 3 |
| Growatt | Hybrid / on-grid (protocol v1.24) | SPH 3000-6000, SPH 4000-10000TL3 BH, SPA 1000-3000, MOD 3-15KTL3-XH, MIN 2500-6000TL-XH, MID 15-25KTL3-X, MIC 750-3300TL-X | `growatt_hybrid` | 1238 | 68 |
| Growatt | SPF off-grid (protocol v0.14) | SPF 3000TL LVM, SPF 5000ES, SPF 6000ES Plus, SPF 3500-5000 LVM-ES | `growatt_spf` | 151 | 23 |
| Hinen | Hybrid single phase | Hinen H3000-H6000 | `hinen_hybrid` | 42 | 0 |
| Huawei | SUN2000 (+ LUNA2000 battery, DTSU666 meter) | SUN2000-2..6KTL-L1, SUN2000-3..10KTL-M1, SUN2000-5..12K-MB0, SUN2000-8..20KTL-M2, SUN2000-15..25K-MB0 | `huawei_sun2000` | 66 | 5 |
| INVT | XD / XG hybrid | INVT XD3.6-12KTL, INVT XG | `invt_xd-tl` | 69 | 1 |
| KSTAR | Hybrid | KSTAR BluE-S 3.6/5/6K, KSTAR E10KT | `kstar_hybrid` | 115 | 15 |
| Luxpower / EG4 | EG4 3000EHV off-grid | EG4 3000EHV-48 | `eg4_3000ehv` | 61 | 17 |
| Luxpower / EG4 | Hybrid (protocol v58) | Luxpower LXP-LB 3-6K, Luxpower SNA 5000 / 6000, Luxpower LXP 12K, EG4 18kPV / 12kPV, EG4 6000XP | `luxpower_eg4` | 569 | 99 |
| MAXGE | String | MAXGE MGEA6KSI11 | `maxge_string` | 16 | 0 |
| Megarevo | Hybrid three phase | Megarevo R6-15KH3 | `megarevo_r-3h` | 60 | 2 |
| Renon Power | IFL hybrid | Renon IFL 3.6-6K | `renon_ifl` | 42 | 0 |
| Sigineer | Off-grid (protocol v0.11) | Sigineer M-series 3-6K | `sigineer` | 197 | 23 |
| SMA | Sunny Island | SI 4.4M / 6.0H / 8.0H | `sma_sunny_island` | 27 | 0 |
| Sofar | HYD 3PH hybrid (G3) | HYD 5-20KTL-3PH, ZCS Azzurro 3PH HYD | `sofar_g3hyd` | 132 | 14 |
| Sofar | HYD-ES / ME storage | HYD 3000-6000-ES, ME 3000-SP | `sofar_hybrid` | 89 | 26 |
| Sofar | KTLX-G3 / HYD-EP | Sofar 3.3-12KTLX-G3, HYD 3000-6000-EP, ZCS Azzurro 3PH KTL-V3 | `sofar_g3` | 45 | 2 |
| Sofar | String (older KTL) | Sofar 1.1-3.3KTLM, Sofar 4-20KTL | `sofar_string` | 36 | 0 |
| Solis | Hybrid single phase | RHI-1P3..6K-48ES-5G, S5-EH1P | `solis_hybrid` | 81 | 15 |
| Solis | Hybrid three phase HV | RHI-3P5..10K-HVES-5G, S6-EH3P | `solis_3p-5g` | 66 | 0 |
| Solis | On-grid single phase 5G | Solis 1P2.5..8K-5G | `solis_1p-5g` | 31 | 0 |
| Solis | On-grid three phase 4G | Solis 3P5..10K-4G | `solis_3p-4g` | 28 | 0 |
| Solis | S6 on-grid single phase | S6-GR1P2.5..6K | `solis_s6-gr1p` | 18 | 0 |
| SRNE | ASF three phase hybrid | SRNE ASF 8-12K | `srne_asf` | 59 | 4 |
| SRNE | Off-grid & hybrid (protocol v1.96) | SRNE HF2430 / HF4850, SRNE HES / ASP / ML, PowMr POW-HVM / POW-LVM (SRNE inside) | `srne_hf` | 87 | 0 |
| Sungrow | SH hybrid | SH3.0-6.0RS, SH5.0-10RT, SH5-25T, SH8-15RT-V112 | `sungrow_sh` | 99 | 9 |
| Swatten | SiH three phase hybrid (HV) | Swatten SiH-5..10kW-TH | `swatten_sih-th` | 41 | 1 |
| TSUN | Microinverter | TSUN TSOL-MS300..800 | `tsun_tsol-ms` | 18 | 0 |
| Victron | GX system totals | Cerbo GX, Venus GX, Color Control GX | `victron_gx_system` | 35 | 0 |
| Victron | MultiPlus / Quattro (VE.Bus) via GX | MultiPlus-II, MultiPlus, Quattro, EasySolar | `victron_vebus` | 129 | 0 |
| Voltronic / Axpert | Off-grid & hybrid (PI30: QPIGS) | Axpert King / King II, Axpert VM II / VM III / VM IV, Axpert MKS / MKS II, Axpert MAX 7.2K / 8K / 11K, MPP Solar PIP / LV, EASUN ISolar SMV / SMH, MUST PH1800, PowMr / Mecer / InfiniSolar (PI30 models) | `voltronic_pi30` | 46 | 10 |

## البطاريات (قراءة مباشرة بلا انفرتر)

| الماركة | العائلة | الموديلات | الملف | قيم | إعدادات |
|---|---|---|---|---|---|
| Any CAN battery | CAN bus (listen only) | Pylontech, Dyness, Deye, Felicity, Seplos, PACE, JK-PB ... (Pylon CAN protocol) | `can_battery` | 15 | 0 |
| Daly | Daly smart BMS | Daly smart BMS 4S-24S (UART / RS485) | `daly_bms` | 54 | 0 |
| Felicity | LiFePO4 battery (Voltronic LIB) | LPBF24xxx, LPBF48100, LPBF48150, LPBF48200, LPBF48300, LPBA48xxx, FLB48100, FLB48314TG1 | `felicity_battery` | 44 | 0 |
| Felicity | Voltronic LIB BMS (protocol v1.1) | Felicity / Voltronic LIB batteries (alternative map) | `voltronic_bms` | 161 | 0 |
| JK BMS | JK BMS (RS485 / UART) | JK B1A..B2A 8S-24S, JK BD4A / BD6A, JK-PB (UART port) | `jk_bms` | 55 | 0 |
| PACE BMS | Modbus (protocol v1.3) | PACE P16S100A / P16S200A and rebrands | `pace_bms` | 93 | 9 |
| PACE BMS | RS485 ASCII (Pylon-style) | 48V wall / rack batteries with a PACE board (many Chinese brands) | `pace_rs485` | 45 | 0 |
| Pylontech | Force H1/H2/H3 (HV) | Force H1, Force H2, Force H3 | `pylontech_force` | 39 | 0 |
| Pylontech | LV batteries over RS485 | US2000C / US3000C / US5000, UP5000, Force L1/L2, Dyness, Deye SE-G5.1, Shoto (Pylon protocol) | `pylontech_rs485` | 72 | 0 |
| Seplos | BMS V2 (RS485 ASCII) | Seplos 1101 / 1101-SP, Seplos 16S V2 packs | `seplos_v2` | 46 | 0 |
| Seplos | BMS V3 (Modbus) | Seplos 10E / 3.0 BMS | `seplos_v3` | 38 | 0 |

### تنبيه مهم عن خط RS485
على خط RS485 في جهاز واحد بس بيسأل (master). إذا الانفرتر موصول على البطارية وعم يقراها على نفس الخط،
ما فيك تحط البرنامج كمان يسأل على نفس الخط. الحلول:
- اقرا البطارية من الانفرتر نفسه (معظم الانفرترات بتعطي SOC وفولت وتيار البطارية).
- أو استعمل **CAN** (`can_battery`): البرنامج بيسمع بس وما بيبعت شي، فبيضل الانفرتر على نفس الخط بلا مشكلة. بدها محوّل CAN-to-Ethernet (USR-CANET200 أو Waveshare 2-CH-CAN-TO-ETH) على 500 kbit/s.
- أو استعمل بورت RS485 تاني فاضي على البطارية (في بطاريات فيها بورتين).

## طرق الاتصال

- `rtu_tcp`: محوّل RS485/RS232/CAN to Ethernet بوضع **Transparent**. بيشتغل مع كل الأجهزة، وهو الوحيد يلي بيشتغل مع البروتوكولات يلي مش Modbus (Voltronic PI30، Pylontech، Seplos V2، PACE، JK، Daly، CAN).
- `modbus_tcp`: محوّل بوضع Modbus TCP، أو الجهاز نفسه إذا فيه Modbus TCP (Huawei SDongle، Sungrow WiNet/LAN، Victron GX، SMA).
- `solarman`: الـ logger تبع Deye / Sofar / Solis / SRNE ... على البورت 8899، بدها رقم الـ logger.
- `serial`: كبل USB-RS485 أو USB-RS232 على نفس الكمبيوتر.

## الأمان بالكتابة

- ما في تغيير بينبعت بلا تأكيد (الشاشة بتسأل قبل).
- القيم برا الحدود بتنرفض قبل ما توصل للجهاز.
- بعد الكتابة البرنامج بيرجع يقرا القيمة ليتأكد إنها انحفظت.
- كل تغيير بينكتب بـ `changes.jsonl` مع القيمة القديمة والجديدة.
- فيك تحط أي جهاز "قراءة بس".
- البطاريات كلها قراءة بس. خرائط Victron و SMA قراءة بس.

## التشغيل

```
pip install -r requirements.txt
python -m solarlink.server                 # الواجهة
python -m solarlink models
python -m solarlink read --model voltronic_pi30 --host 192.168.1.200 --port 8899
python -m solarlink simulate --model pylontech_rs485 --port 5020 --slave 2
python -m pytest tests
```

## المصادر والرخص (بـ `third_party_licenses/`)

- [ha-solarman](https://github.com/davidrapan/ha-solarman) (MIT): Deye، Sofar، Solis، SRNE ASF، KSTAR، Afore، Megarevo، CHINT، INVT، Hinen، Renon، Swatten، ANENJI، TSUN، Astro، MAXGE، Pylontech Force.
- [PythonProtocolGateway](https://github.com/HotNoob/PythonProtocolGateway) (Apache-2.0): Growatt، Luxpower/EG4، SRNE HF، Sigineer، PACE Modbus، Voltronic BMS، Victron GX، SMA Sunny Island. محوّلة بـ `tools/convert_ppg.py`.
- [goodwe](https://github.com/marcelblijleven/goodwe) (MIT): GoodWe ET. محوّلة بـ `tools/convert_goodwe.py`.
- [Sungrow-SHx-Inverter-Modbus-Home-Assistant](https://github.com/mkaiser/Sungrow-SHx-Inverter-Modbus-Home-Assistant) (MIT): Sungrow SH. محوّلة بـ `tools/convert_ha_modbus.py`.
- Huawei SUN2000، Seplos V3، وكل البروتوكولات يلي مش Modbus (`solarlink/protocols.py`) مكتوبين من المواصفات المنشورة. خرائطها بتنعمل بـ `tools/make_protocol_maps.py`.
- Felicity: [ha_felicity](https://github.com/partach/ha_felicity)، [Felicity-Inverter-Monitor](https://github.com/dj-nitehawk/Felicity-Inverter-Monitor)، [felicity-battery-modbus](https://github.com/KrzysztofHajdamowicz/felicity-battery-modbus) (MIT).
