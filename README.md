# solarlink — قراءة وتحكم Deye وFelicity عبر الشبكة

هيدا قلب البرنامج (الخطوة 2). بيقرا الإنفرترات والبطاريات ويغيّر الإعدادات، وبيشتغل على 4 أجهزة وأكتر بنفس الوقت. الواجهة (الخطوة 3) رح تنبني فوقو.

## الأجهزة المدعومة

| الملف | الأجهزة | قيم | إعدادات |
|---|---|---|---|
| `deye_hybrid` | Deye SUN-xK-SG03LP1 / SG04LP1 / SG05LP1 (فاز واحد) | 197 | 96 |
| `deye_p3` | Deye SUN-xK-SG04LP3 / SG05LP3 (`mod 0`) و SG01HP3 / SG02HP3 (`mod 1`) | 227 | 100 |
| `deye_string` | Deye on-grid SUN-xK-G | 60 | 3 |
| `deye_micro` | Deye micro SUN-M | 60 | 17 |
| `felicity_ivem` | Felicity IVEM3024 / 5048 / 6048 (RS232، 2400) | 20 | 9 |
| `felicity_trex_5k` | Felicity T-REX-5K/6K، IVGM5048/6048 (2400) | 185 | 40 |
| `felicity_trex_10k` | Felicity T-REX-10K-P3، IVGM10048 (2400) | 261 | 40 |
| `felicity_trex_25k` / `_50k` | Felicity T-REX-25K/50K HV (9600) | 314 | 77 |
| `felicity_ivam_6k` | Felicity IVAM6048 (قراءة بس) | 40 | 0 |
| `felicity_battery` | بطاريات Felicity LPBF / LPBA / FLB (RS485، 9600) | 44 | 0 |

ناقص: عائلة Felicity IVGM 8K / 10-20K / 50K الجديدة، خرائطها مبنية بطريقة بدها تحويل يدوي.

## طرق الاتصال

- `rtu_tcp`: محوّل RS485/RS232 to Ethernet بوضع **Transparent**. بيشتغل مع كل الأجهزة، وهو الوحيد يلي بيشتغل مع بطاريات Felicity.
- `modbus_tcp`: المحوّل بوضع Modbus TCP to RTU.
- `solarman`: الـ logger تبع Deye (LSW-3 / LSE-3 / LSW-5) على البورت 8899، بدها رقم الـ logger.
- `serial`: كابل USB-RS485 أو USB-RS232 (للتجربة على الطاولة).

إعدادات المحوّل: Deye و Felicity T-REX-25/50 والبطاريات 9600 8N1. Felicity IVEM و T-REX-5/10 على 2400 8N1.

## الأمان بالكتابة

- ما في تغيير بينبعت بلا `confirm=True` (الشاشة بتسأل قبل).
- القيم برا الحدود بتنرفض قبل ما توصل للجهاز.
- بعد الكتابة البرنامج بيرجع يقرا القيمة ليتأكد إنها انحفظت.
- كل تغيير بينكتب بـ `data/changes.jsonl` مع القيمة القديمة والجديدة.
- فيك تحط أي جهاز `read_only` فما بيقبل ولا تغيير.

## التشغيل

```
pip install -r requirements.txt
python -m solarlink models
python -m solarlink read --model deye_hybrid --host 192.168.1.200
python -m solarlink read --model deye_hybrid --host 192.168.1.50 --type solarman --serial 2712345678
python -m solarlink settings --model felicity_ivem --host 192.168.1.201
python -m solarlink write --model deye_hybrid --host 192.168.1.200 --key battery_max_charging_current --value 80
python -m solarlink poll --config devices.example.json
python -m solarlink simulate --model deye_hybrid --port 5020
python -m pytest tests
```

## المصادر (كلها MIT، الرخص بـ `third_party_licenses/`)

- Deye: خرائط [ha-solarman](https://github.com/davidrapan/ha-solarman) المبنية على Deye Modbus V118 و V105.
- Felicity T-REX / IVAM: [ha_felicity](https://github.com/partach/ha_felicity)، محوّلة بـ `tools/convert_felicity.py`.
- Felicity IVEM: [Felicity-Inverter-Monitor](https://github.com/dj-nitehawk/Felicity-Inverter-Monitor).
- بطاريات Felicity: [felicity-battery-modbus](https://github.com/KrzysztofHajdamowicz/felicity-battery-modbus).
