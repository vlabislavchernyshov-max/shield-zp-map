import asyncio
from collections import deque
from datetime import datetime, timedelta, timezone
import hashlib
import logging
import math
import os
from pathlib import Path
import re
import sys
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
import asyncpg


def load_env_file(env_path: Path) -> None:
    """Лёгкий загрузчик .env без сторонних библиотек (не перетирает переменные ОС)."""
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, val)
    except OSError as exc:
        print(f"[ENV ERROR] {exc}", flush=True)


BASE_DIR = Path(__file__).resolve().parent
load_env_file(BASE_DIR / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
DB_SSL = os.getenv("DB_SSL", "false").lower() in ("1", "true", "yes")

_raw_api_id = os.getenv("TG_API_ID", "").strip()
API_ID = int(_raw_api_id) if _raw_api_id.isdigit() else 0
API_HASH = os.getenv("TG_API_HASH", "").strip()
SESSION_NAME = os.getenv("TG_SESSION_NAME", str(BASE_DIR / "shield_zp_session"))
SESSION_STRING = os.getenv("TG_SESSION_STRING", "").strip()

_default_channels = ["eyes_everywhere_ua"]
_env_channels = os.getenv("TG_CHANNELS", "").strip()
CHANNELS = (
    [c.strip().lstrip("@") for c in _env_channels.split(",") if c.strip()]
    if _env_channels
    else _default_channels
)

ZP_CITY = {
    "location_id": None,
    "name": "Запоріжжя (місто)",
    "lat": 47.8388,
    "lon": 35.1396,
    "priority": 100,
}

# Резервные локации и сленг из radar_v2.py + внешние направления из radar_bot.py.py.
# Стороны света (північ/південь/схід/захід) намеренно исключены, чтобы не мешать ORIGIN_COMPASS.
FALLBACK_LOCATIONS: list[dict[str, Any]] = [
    # === ЗАПОРОЖЬЕ И СЛЕНГ ===
    {"name": "Запоріжжя", "lat": 47.8388, "lon": 35.1396, "priority": 95, "aliases": ["запоріжжя", "зп", "центр", "вознесенівський", "соборний"]},
    {"name": "Фестивальна", "lat": 47.8385, "lon": 35.1380, "priority": 85, "aliases": ["фестивальна"]},
    {"name": "Маяковського", "lat": 47.8442, "lon": 35.1255, "priority": 85, "aliases": ["маяковського"]},
    {"name": "Райдуга", "lat": 47.8458, "lon": 35.1172, "priority": 85, "aliases": ["райдуга"]},
    {"name": "Пушкіна", "lat": 47.8265, "lon": 35.1575, "priority": 85, "aliases": ["пушкіна"]},
    {"name": "Парк Перемоги", "lat": 47.8328, "lon": 35.1565, "priority": 85, "aliases": ["парк перемоги"]},
    {"name": "Славутич Арена", "lat": 47.8575, "lon": 35.0985, "priority": 85, "aliases": ["славутич арена"]},
    {"name": "Соцмісто", "lat": 47.8572, "lon": 35.1025, "priority": 85, "aliases": ["соцмісто"]},
    {"name": "Металургів", "lat": 47.8585, "lon": 35.1055, "priority": 85, "aliases": ["металургів"]},
    {"name": "Лівий берег", "lat": 47.8360, "lon": 35.1780, "priority": 85, "aliases": ["лівий берег", "лівий", "ліве"]},
    {"name": "Правий берег", "lat": 47.8680, "lon": 35.0580, "priority": 85, "aliases": ["правий берег", "правий", "праве"]},
    {"name": "ЗТЗ", "lat": 47.8885, "lon": 35.0725, "priority": 85, "aliases": ["зтз", "трансформаторний"]},
    {"name": "Каховське водосховище", "lat": 47.7650, "lon": 35.1350, "priority": 80, "aliases": ["водосховище", "каховське водосховище"]},
    {"name": "Річпорт", "lat": 47.8655, "lon": 35.0920, "priority": 85, "aliases": ["річпорт", "річковий порт", "порт"]},
    {"name": "Олександрівський", "lat": 47.8165, "lon": 35.1740, "priority": 85, "aliases": ["олександрівський"]},
    {"name": "Малий ринок", "lat": 47.8140, "lon": 35.1680, "priority": 85, "aliases": ["малий ринок", "малий"]},
    {"name": "Анголенко", "lat": 47.8065, "lon": 35.1815, "priority": 85, "aliases": ["анголенко"]},
    {"name": "Дубовка", "lat": 47.8085, "lon": 35.1580, "priority": 85, "aliases": ["дубовка", "дубовий гай"]},
    {"name": "Набережна", "lat": 47.8240, "lon": 35.1280, "priority": 85, "aliases": ["набережна"]},
    {"name": "Автовокзал", "lat": 47.7955, "lon": 35.1820, "priority": 85, "aliases": ["автовокзал"]},
    {"name": "Запоріжжя-1", "lat": 47.7915, "lon": 35.1840, "priority": 85, "aliases": ["запоріжжя-1"]},
    {"name": "Шевченківський", "lat": 47.8445, "lon": 35.2140, "priority": 85, "aliases": ["шевчік", "шевчик", "шевченківський"]},
    {"name": "1-й Шевчік", "lat": 47.8410, "lon": 35.2050, "priority": 88, "aliases": ["1-й шевчік", "1-й шевчик"]},
    {"name": "2-й Шевчік", "lat": 47.8470, "lon": 35.2210, "priority": 88, "aliases": ["2-й шевчік", "2-й шевчик"]},
    {"name": "3-й Шевчік", "lat": 47.8540, "lon": 35.2360, "priority": 88, "aliases": ["3-й шевчік", "3-й шевчик"]},
    {"name": "Зелений Яр", "lat": 47.8360, "lon": 35.2320, "priority": 85, "aliases": ["зелений яр"]},
    {"name": "Дімітрова", "lat": 47.8560, "lon": 35.2220, "priority": 85, "aliases": ["дімітрова"]},
    {"name": "Військбуд", "lat": 47.8380, "lon": 35.2680, "priority": 85, "aliases": ["військбуд"]},
    {"name": "Калантирівка", "lat": 47.8220, "lon": 35.2280, "priority": 85, "aliases": ["калантирівка"]},
    {"name": "Мотор Січ", "lat": 47.8250, "lon": 35.2050, "priority": 85, "aliases": ["мотор січ"]},
    {"name": "Космос", "lat": 47.7755, "lon": 35.1920, "priority": 88, "aliases": ["космос", "комунарський"]},
    {
        "name": "Дослідна",
        "lat": 47.76508916456053,
        "lon": 35.207219285503335,
        "priority": 90,
        "override_coords": True,
        "aliases": ["дослідна", "дослідне", "дослідна станція", "дослідній", "дослідної", "опытная"],
    },
    {"name": "Піски", "lat": 47.7580, "lon": 35.1880, "priority": 88, "aliases": ["піски", "південний"]},
    {"name": "Гребний канал", "lat": 47.7620, "lon": 35.1680, "priority": 85, "aliases": ["гребний канал"]},
    {"name": "Бабурка", "lat": 47.8480, "lon": 35.0480, "priority": 88, "aliases": ["бабурка", "хортицький", "хортицький район"]},
    {"name": "Село Бабурка", "lat": 47.8260, "lon": 34.9920, "priority": 92, "aliases": ["село бабурка", "бабурка село", "с.бабурка", "с бабурка"]},
    {"name": "Кічкас", "lat": 47.8825, "lon": 35.1610, "priority": 88, "aliases": ["кічкас", "павло-кічкас", "заводський"]},
    {"name": "Промзона", "lat": 47.8750, "lon": 35.1650, "priority": 85, "aliases": ["промзона"]},
    {"name": "Запоріжсталь", "lat": 47.8720, "lon": 35.1680, "priority": 85, "aliases": ["запоріжсталь"]},
    {"name": "Бородінський", "lat": 47.8920, "lon": 35.0580, "priority": 88, "aliases": ["бородінський", "бородок"]},
    {"name": "Осипенківський", "lat": 47.8780, "lon": 35.0420, "priority": 88, "aliases": ["осипенківський", "осипок"]},
    {"name": "Дніпровський", "lat": 47.8780, "lon": 35.0580, "priority": 88, "aliases": ["дд", "дніпровський"]},
    {"name": "Великий Луг", "lat": 47.9080, "lon": 35.0550, "priority": 85, "aliases": ["великий луг"]},
    {"name": "ДніпроГЕС", "lat": 47.8692, "lon": 35.0875, "priority": 90, "aliases": ["дніпрогес", "гребля", "гес"]},
    {"name": "Мости Преображенського", "lat": 47.8152, "lon": 35.1068, "priority": 85, "aliases": ["мости преображенського"]},
    {"name": "Вантовий міст", "lat": 47.8315, "lon": 35.0985, "priority": 85, "aliases": ["вантовий міст", "мости", "міст"]},
    {"name": "Арочний міст", "lat": 47.8468, "lon": 35.0685, "priority": 85, "aliases": ["арочний міст"]},
    {"name": "Хортиця", "lat": 47.8180, "lon": 35.0820, "priority": 88, "aliases": ["хортиця"]},
    {"name": "Верхня Хортиця", "lat": 47.8320, "lon": 35.0520, "priority": 88, "aliases": ["верхня хортиця"]},
    {"name": "Нижня Хортиця", "lat": 47.7680, "lon": 35.0720, "priority": 90, "aliases": ["нх", "н.х", "н х", "нижня хортиця", "нижняя хортица"]},
    {"name": "Аеропорт", "lat": 47.8669, "lon": 35.3156, "priority": 88, "aliases": ["аеропорт", "мокре"]},
    {"name": "Левада", "lat": 47.8580, "lon": 35.2950, "priority": 85, "aliases": ["левада"]},

    # === ЗАПОРОЖСКИЙ РАЙОН ===
    {"name": "Нове Запоріжжя", "lat": 47.8260, "lon": 34.9380, "priority": 85, "aliases": ["нове запоріжжя", "новое запорожье"]},
    {"name": "Червонодніпровка", "lat": 47.6030, "lon": 35.0120, "priority": 85, "aliases": ["червонодніпровка", "красноднепровка"]},
    {"name": "Лежине", "lat": 47.7215, "lon": 35.2545, "priority": 85, "aliases": ["лежине", "лещине", "листівка"]},
    {"name": "Малишівка", "lat": 47.9280, "lon": 35.0120, "priority": 85, "aliases": ["малишівка", "малышивка"]},
    {"name": "Наталівка", "lat": 47.8325, "lon": 35.3490, "priority": 80, "aliases": ["наталівка"]},
    {"name": "Черепівське", "lat": 47.8120, "lon": 35.3650, "priority": 80, "aliases": ["черепівське"]},
    {"name": "Балабине", "lat": 47.7445, "lon": 35.2210, "priority": 85, "aliases": ["балабине"]},
    {"name": "Кушугум", "lat": 47.6750, "lon": 35.2120, "priority": 85, "aliases": ["кушугум"]},
    {"name": "Малокатеринівка", "lat": 47.6580, "lon": 35.2420, "priority": 85, "aliases": ["малокатеринівка"]},
    {"name": "Комишуваха", "lat": 47.7167, "lon": 35.3583, "priority": 85, "aliases": ["комишуваха"]},
    {"name": "Новоолександрівка", "lat": 47.7520, "lon": 35.3490, "priority": 80, "aliases": ["новоолександрівка"]},
    {"name": "Григорівка", "lat": 47.6940, "lon": 35.3514, "priority": 80, "aliases": ["григорівка"]},
    {"name": "Веселянка", "lat": 47.6720, "lon": 35.3680, "priority": 80, "aliases": ["веселянка"]},
    {"name": "Юльївка", "lat": 47.6480, "lon": 35.4210, "priority": 80, "aliases": ["юльївка"]},
    {"name": "Зарічне", "lat": 47.6840, "lon": 35.4250, "priority": 80, "aliases": ["зарічне"]},
    {"name": "Таврійське", "lat": 47.6580, "lon": 35.5340, "priority": 80, "aliases": ["таврійське"]},
    {"name": "Кирпотине", "lat": 47.6850, "lon": 35.5420, "priority": 80, "aliases": ["кирпотине"]},
    {"name": "Степне", "lat": 47.7950, "lon": 35.3080, "priority": 80, "aliases": ["степне"]},
    {"name": "Розумівка", "lat": 47.7520, "lon": 35.1340, "priority": 80, "aliases": ["розумівка"]},
    {"name": "Біленьке", "lat": 47.6210, "lon": 35.0420, "priority": 85, "aliases": ["біленьке"]},
    {"name": "Лисогірка", "lat": 47.6650, "lon": 35.1050, "priority": 80, "aliases": ["лисогірка"]},
    {"name": "Канівське", "lat": 47.6980, "lon": 35.0850, "priority": 80, "aliases": ["канівське"]},
    {"name": "Мар'ївка", "lat": 47.6890, "lon": 35.0350, "priority": 80, "aliases": ["мар'ївка"]},
    {"name": "Сонячне", "lat": 47.8820, "lon": 35.0080, "priority": 80, "aliases": ["сонячне"]},
    {"name": "Новослобідка", "lat": 47.8550, "lon": 34.9920, "priority": 80, "aliases": ["новослобідка"]},
    {"name": "Долинське", "lat": 47.8150, "lon": 34.9650, "priority": 80, "aliases": ["долинське"]},
    {"name": "Новий Світ", "lat": 47.8050, "lon": 34.9480, "priority": 80, "aliases": ["новий світ"]},
    {"name": "Високогірне", "lat": 47.7850, "lon": 34.9850, "priority": 80, "aliases": ["високогірне"]},
    {"name": "Широке", "lat": 47.9120, "lon": 34.9450, "priority": 80, "aliases": ["широке"]},
    {"name": "Відрадне", "lat": 47.9450, "lon": 35.0580, "priority": 80, "aliases": ["відрадне"]},
    {"name": "Августинівка", "lat": 48.0320, "lon": 35.0480, "priority": 80, "aliases": ["августинівка"]},
    {"name": "Лукашеве", "lat": 47.9580, "lon": 34.9620, "priority": 80, "aliases": ["лукашеве"]},
    {"name": "Новопетрівка", "lat": 48.0550, "lon": 35.0020, "priority": 80, "aliases": ["новопетрівка"]},
    {"name": "Федорівка", "lat": 48.0620, "lon": 35.0950, "priority": 80, "aliases": ["федорівка"]},
    {"name": "Веселе Запорізьке", "lat": 47.9880, "lon": 34.9520, "priority": 80, "aliases": ["веселе запорізьке"]},
    {"name": "Ручаївка", "lat": 47.8950, "lon": 34.8850, "priority": 80, "aliases": ["ручаївка"]},

    # === ВОЛЬНЯНСКИЙ И НОВОНИКОЛАЕВСКИЙ СЕКТОРА ===
    {"name": "Вільнянськ", "lat": 47.9430, "lon": 35.4320, "priority": 85, "aliases": ["вільнянськ"]},
    {"name": "Матвіївка", "lat": 47.8860, "lon": 35.3240, "priority": 80, "aliases": ["матвіївка"]},
    {"name": "Українка", "lat": 47.8950, "lon": 35.3650, "priority": 80, "aliases": ["українка"]},
    {"name": "Спасівка", "lat": 47.9180, "lon": 35.4750, "priority": 80, "aliases": ["спасівка"]},
    {"name": "Вільноандріївка", "lat": 47.9720, "lon": 35.1650, "priority": 80, "aliases": ["вільноандріївка"]},
    {"name": "Соколівка", "lat": 48.0050, "lon": 35.2250, "priority": 80, "aliases": ["соколівка"]},
    {"name": "Михайлівка", "lat": 47.9540, "lon": 35.2580, "priority": 80, "aliases": ["михайлівка"]},
    {"name": "Петро-Михайлівка", "lat": 48.0340, "lon": 35.2350, "priority": 80, "aliases": ["петро-михайлівка"]},
    {"name": "Гнаровське", "lat": 48.0250, "lon": 35.2850, "priority": 80, "aliases": ["гнаровське"]},
    {"name": "Люцерна", "lat": 47.9120, "lon": 35.3720, "priority": 80, "aliases": ["люцерна"]},
    {"name": "Богатирівка", "lat": 47.9210, "lon": 35.3350, "priority": 85, "aliases": ["богатирівка", "бакарівка"]},
    {"name": "Михайло-Лукашеве", "lat": 47.9580, "lon": 35.5920, "priority": 80, "aliases": ["михайло-лукашеве"]},
    {"name": "Антонівка", "lat": 47.9820, "lon": 35.6850, "priority": 80, "aliases": ["антонівка"]},
    {"name": "Максимівка", "lat": 48.0250, "lon": 35.6250, "priority": 80, "aliases": ["максимівка"]},
    {"name": "Новогупалівка", "lat": 48.0350, "lon": 35.4450, "priority": 80, "aliases": ["новогупалівка"]},
    {"name": "Новософіївка", "lat": 47.8850, "lon": 35.5450, "priority": 80, "aliases": ["новософіївка"]},
    {"name": "Дружелюбівка", "lat": 47.8950, "lon": 35.4850, "priority": 80, "aliases": ["дружелюбівка"]},
    {"name": "Кам'яне", "lat": 47.8650, "lon": 35.4450, "priority": 80, "aliases": ["кам'яне"]},
    {"name": "Терсянка", "lat": 47.8850, "lon": 35.8150, "priority": 80, "aliases": ["терсянка"]},
    {"name": "Різдвянка", "lat": 47.8420, "lon": 35.8550, "priority": 80, "aliases": ["різдвянка"]},
    {"name": "Новомиколаївка", "lat": 47.9760, "lon": 35.9080, "priority": 80, "aliases": ["новомиколаївка"]},
    {"name": "Тернувате", "lat": 47.8280, "lon": 36.1280, "priority": 80, "aliases": ["тернувате"]},
    {"name": "Любицьке", "lat": 47.8680, "lon": 35.9820, "priority": 80, "aliases": ["любицьке"]},
    {"name": "Барвінівка", "lat": 47.8120, "lon": 35.9620, "priority": 80, "aliases": ["барвінівка"]},
    {"name": "Стовбине", "lat": 48.0250, "lon": 35.8350, "priority": 80, "aliases": ["стовбине"]},
    {"name": "Підгородне", "lat": 48.0150, "lon": 35.9650, "priority": 80, "aliases": ["підгородне"]},

    # === ВАСИЛЬЕВСКИЙ И СТЕПНОГОРСКИЙ СЕКТОРА ===
    {"name": "Степногірськ", "lat": 47.5892, "lon": 35.3611, "priority": 85, "aliases": ["степногірськ"]},
    {"name": "Приморське", "lat": 47.6190, "lon": 35.2910, "priority": 85, "aliases": ["приморське"]},
    {"name": "Річне", "lat": 47.6380, "lon": 35.2750, "priority": 80, "aliases": ["річне"]},
    {"name": "Кам'янське", "lat": 47.5410, "lon": 35.3730, "priority": 85, "aliases": ["кам'янське"]},
    {"name": "Лобкове", "lat": 47.5250, "lon": 35.4380, "priority": 80, "aliases": ["лобкове"]},
    {"name": "П'ятихатки", "lat": 47.5080, "lon": 35.4680, "priority": 80, "aliases": ["п'ятихатки"]},
    {"name": "Малі Щербаки", "lat": 47.5380, "lon": 35.5450, "priority": 80, "aliases": ["малі щербаки"]},
    {"name": "Щербаки", "lat": 47.5420, "lon": 35.5720, "priority": 80, "aliases": ["щербаки"]},
    {"name": "Степове", "lat": 47.5450, "lon": 35.4850, "priority": 80, "aliases": ["степове"]},
    {"name": "Лук'янівське", "lat": 47.5950, "lon": 35.4350, "priority": 80, "aliases": ["лук'янівське"]},
    {"name": "Павлівка", "lat": 47.6120, "lon": 35.4820, "priority": 80, "aliases": ["павлівка"]},
    {"name": "Новояковлівка", "lat": 47.6380, "lon": 35.4950, "priority": 80, "aliases": ["новояковлівка"]},
    {"name": "Василівка", "lat": 47.4367, "lon": 35.2800, "priority": 85, "aliases": ["василівка"]},
    {"name": "Зелений Гай", "lat": 47.4150, "lon": 35.3550, "priority": 80, "aliases": ["зелений гай"]},
    {"name": "Дніпрорудне", "lat": 47.3766, "lon": 34.9781, "priority": 85, "aliases": ["дніпрорудне"]},
    {"name": "Мала Білозерка", "lat": 47.2480, "lon": 34.9180, "priority": 80, "aliases": ["мала білозерка"]},
    {"name": "Велика Білозерка", "lat": 47.2680, "lon": 34.7120, "priority": 80, "aliases": ["велика білозерка"]},
    {"name": "Енергодар", "lat": 47.4989, "lon": 34.6558, "priority": 85, "aliases": ["енергодар"]},
    {"name": "ЗАЕС", "lat": 47.5080, "lon": 34.5850, "priority": 88, "aliases": ["заес"]},
    {"name": "Дніпровка", "lat": 47.4280, "lon": 34.6120, "priority": 80, "aliases": ["дніпровка"]},
    {"name": "Кам'янка-Дніпровська", "lat": 47.4850, "lon": 34.4150, "priority": 85, "aliases": ["кам'янка-дніпровська"]},
    {"name": "Водяне", "lat": 47.4820, "lon": 34.5020, "priority": 80, "aliases": ["водяне"]},
    {"name": "Благовіщенка", "lat": 47.4480, "lon": 34.8120, "priority": 80, "aliases": ["благовіщенка"]},
    {"name": "Велика Знам'янка", "lat": 47.4320, "lon": 34.3350, "priority": 80, "aliases": ["велика знам'янка"]},

    # === ОРЕХОВСКИЙ, ГУЛЯЙПОЛЬСКИЙ И ПОЛОГОВСКИЙ СЕКТОРА ===
    {"name": "Оріхів", "lat": 47.5667, "lon": 35.7833, "priority": 85, "aliases": ["оріхів"]},
    {"name": "Преображенка", "lat": 47.5890, "lon": 35.8020, "priority": 80, "aliases": ["преображенка"]},
    {"name": "Мала Токмачка", "lat": 47.5350, "lon": 35.8920, "priority": 80, "aliases": ["мала токмачка"]},
    {"name": "Новоданилівка", "lat": 47.5180, "lon": 35.8050, "priority": 80, "aliases": ["новоданилівка"]},
    {"name": "Роботине", "lat": 47.4480, "lon": 35.8380, "priority": 80, "aliases": ["роботине"]},
    {"name": "Вербове", "lat": 47.4350, "lon": 35.9750, "priority": 80, "aliases": ["вербове"]},
    {"name": "Новоандріївка", "lat": 47.5480, "lon": 35.7020, "priority": 80, "aliases": ["новоандріївка"]},
    {"name": "Нестерянка", "lat": 47.4880, "lon": 35.6720, "priority": 80, "aliases": ["нестерянка"]},
    {"name": "Копані", "lat": 47.4520, "lon": 35.7350, "priority": 80, "aliases": ["копані"]},
    {"name": "Білогір'я", "lat": 47.5280, "lon": 35.9920, "priority": 80, "aliases": ["білогір'я"]},
    {"name": "Чарівне", "lat": 47.5520, "lon": 36.0820, "priority": 80, "aliases": ["чарівне"]},
    {"name": "Мирне", "lat": 47.5080, "lon": 36.0580, "priority": 80, "aliases": ["мирне"]},
    {"name": "Омельник", "lat": 47.6380, "lon": 35.8220, "priority": 80, "aliases": ["омельник"]},
    {"name": "Єгорівка", "lat": 47.6680, "lon": 35.8650, "priority": 80, "aliases": ["єгорівка"]},
    {"name": "Новоселівка", "lat": 47.6980, "lon": 35.9120, "priority": 80, "aliases": ["новоселівка"]},
    {"name": "Гуляйполе", "lat": 47.6610, "lon": 36.2650, "priority": 85, "aliases": ["гуляйполе"]},
    {"name": "Залізничне", "lat": 47.6480, "lon": 36.1650, "priority": 80, "aliases": ["залізничне"]},
    {"name": "Долинка", "lat": 47.6850, "lon": 36.0680, "priority": 80, "aliases": ["долинка"]},
    {"name": "Верхня Терса", "lat": 47.7280, "lon": 36.0850, "priority": 80, "aliases": ["верхня терса"]},
    {"name": "Цвіткове", "lat": 47.7320, "lon": 36.1480, "priority": 80, "aliases": ["цвіткове"]},
    {"name": "Воздвижівка", "lat": 47.7480, "lon": 36.2150, "priority": 80, "aliases": ["воздвижівка"]},
    {"name": "Успенівка", "lat": 47.7880, "lon": 36.3850, "priority": 80, "aliases": ["успенівка"]},
    {"name": "Малинівка", "lat": 47.6750, "lon": 36.4720, "priority": 80, "aliases": ["малинівка"]},
    {"name": "Темирівка", "lat": 47.8280, "lon": 36.5650, "priority": 80, "aliases": ["темирівка"]},
    {
        "name": "Перетин трьох областей",
        "lat": 47.8280,
        "lon": 36.6450,
        "priority": 88,
        "aliases": ["перетин трьох областей", "пересечение трех областей", "стык трех областей"],
    },
    {"name": "Пологи", "lat": 47.4760, "lon": 36.2540, "priority": 85, "aliases": ["пологи"]},
    {"name": "Інженерне", "lat": 47.4950, "lon": 36.1520, "priority": 80, "aliases": ["інженерне"]},
    {"name": "Воскресенка", "lat": 47.4680, "lon": 36.3650, "priority": 80, "aliases": ["воскресенка"]},
    {"name": "Більмак", "lat": 47.3580, "lon": 36.6480, "priority": 80, "aliases": ["більмак", "кам'янка"]},
    {"name": "Розівка", "lat": 47.3880, "lon": 37.0650, "priority": 80, "aliases": ["розівка"]},

    # === ЮГ ОБЛАСТИ ===
    {"name": "Токмак", "lat": 47.2478, "lon": 35.7022, "priority": 85, "aliases": ["токмак"]},
    {"name": "Молочанськ", "lat": 47.2060, "lon": 35.5950, "priority": 80, "aliases": ["молочанськ"]},
    {"name": "Чернігівка", "lat": 47.1880, "lon": 36.2050, "priority": 80, "aliases": ["чернігівка"]},
    {"name": "Веселе", "lat": 47.0150, "lon": 34.9150, "priority": 80, "aliases": ["веселе"]},
    {"name": "Мелітополь", "lat": 46.8489, "lon": 35.3653, "priority": 85, "aliases": ["мелітополь"]},
    {"name": "Якимівка", "lat": 46.6980, "lon": 35.1580, "priority": 80, "aliases": ["якимівка"]},
    {"name": "Кирилівка", "lat": 46.3760, "lon": 35.3680, "priority": 80, "aliases": ["кирилівка"]},
    {"name": "Приазовське", "lat": 46.7380, "lon": 35.6350, "priority": 80, "aliases": ["приазовське"]},
    {"name": "Бердянськ", "lat": 46.7556, "lon": 36.7889, "priority": 85, "aliases": ["бердянськ"]},
    {"name": "Приморськ", "lat": 46.7250, "lon": 36.3530, "priority": 80, "aliases": ["приморськ"]},

    # === ВНЕШНИЕ НАПРАВЛЕНИЯ (radar_v2.py + radar_bot.py.py) ===
    {"name": "Донецьк", "lat": 48.0150, "lon": 37.8020, "priority": 80, "aliases": ["донецьк", "донецк"]},
    {"name": "Донеччина", "lat": 48.0500, "lon": 37.5500, "priority": 80, "aliases": ["донеччина", "донецька область"]},
    {"name": "Луганщина", "lat": 48.5500, "lon": 38.4500, "priority": 80, "aliases": ["луганщина", "луганська область"]},
    {"name": "Курахове", "lat": 47.9850, "lon": 37.2950, "priority": 80, "aliases": ["курахове"]},
    {"name": "Покровськ", "lat": 48.2820, "lon": 37.1750, "priority": 80, "aliases": ["покровськ"]},
    {"name": "Мирноград", "lat": 48.2950, "lon": 37.2650, "priority": 80, "aliases": ["мирноград"]},
    {"name": "Селидове", "lat": 48.1480, "lon": 37.3050, "priority": 80, "aliases": ["селидове"]},
    {"name": "Добропілля", "lat": 48.4680, "lon": 37.0850, "priority": 80, "aliases": ["добропілля"]},
    {"name": "Вугледар", "lat": 47.7790, "lon": 37.2480, "priority": 80, "aliases": ["вугледар"]},
    {"name": "Велика Новосілка", "lat": 47.8380, "lon": 36.8350, "priority": 80, "aliases": ["велика новосілка"]},
    {"name": "Курахівка", "lat": 48.0350, "lon": 37.3650, "priority": 80, "aliases": ["курахівка"]},
    {"name": "Гірник", "lat": 48.0550, "lon": 37.3750, "priority": 80, "aliases": ["гірник"]},
    {"name": "Дніпропетровщина", "lat": 48.1800, "lon": 35.6500, "priority": 80, "aliases": ["дніпропетровщина", "дніпропетровська область"]},
    {"name": "Нікополь", "lat": 47.5710, "lon": 34.3960, "priority": 80, "aliases": ["нікополь"]},
    {"name": "Марганець", "lat": 47.6450, "lon": 34.6250, "priority": 80, "aliases": ["марганець"]},
    {"name": "Покров", "lat": 47.6530, "lon": 34.0840, "priority": 80, "aliases": ["покров"]},
    {"name": "Томаківка", "lat": 47.8180, "lon": 34.7450, "priority": 80, "aliases": ["томаківка"]},
    {"name": "Солоне", "lat": 48.2060, "lon": 34.8720, "priority": 80, "aliases": ["солоне"]},
    {"name": "Дніпро", "lat": 48.4647, "lon": 35.0462, "priority": 80, "aliases": ["дніпро"]},
    {"name": "Синельникове", "lat": 48.3180, "lon": 35.5120, "priority": 80, "aliases": ["синельникове"]},
    {"name": "Васильківка", "lat": 48.2050, "lon": 36.0280, "priority": 80, "aliases": ["васильківка"]},
    {"name": "Павлоград", "lat": 48.5340, "lon": 35.8710, "priority": 80, "aliases": ["павлоград"]},
    {"name": "Покровське", "lat": 47.9820, "lon": 36.2350, "priority": 80, "aliases": ["покровське"]},
    {"name": "Великомихайлівка", "lat": 47.9650, "lon": 36.4680, "priority": 80, "aliases": ["великомихайлівка"]},
    {"name": "Просяна", "lat": 48.1280, "lon": 36.3420, "priority": 80, "aliases": ["просяна"]},
    {"name": "Межова", "lat": 48.2550, "lon": 36.7350, "priority": 80, "aliases": ["межова"]},
]

_RAW_STOP_PLACE_WORDS = (
    "напрям", "напрямок", "напрямку", "напрямки", "направление",
    "курс", "курсом", "сторона", "сторону", "сторон",
    "район", "районі", "району", "область", "області", "области",
    "бік", "боку", "вектор", "вибух", "вибухи", "взрыв", "взрывы",
    "тривога", "тривоги", "тревога", "відбій", "отбой", "чисто",
    "загроза", "небезпека", "угроза", "опасность",
    "пуск", "пуски", "повторний", "повторні", "повторный",
    "рухається", "рухаються", "прямує", "прямують", "летить", "летять",
    "підліт", "переліт", "проліт", "підльотом",
    "захід", "схід", "північ", "південь", "запад", "восток", "север", "юг",
    "шахед", "дрон", "бпла", "каб", "ракета", "реактив", "арта", "рсзв",
    "балістика", "авіація", "кружляє", "барражує", "баражує", "відворот",
    "аеродром", "моніторинг", "увага", "терміново", "локаційно",
    "невідомий", "невстановлений", "неустановленный",
)

LOG_SKIPPED_TO_CONSOLE = True
LOG_SKIPPED_FILE = BASE_DIR / "skipped_posts.log"
LOG_NO_TYPE_WITH_LOC = True
LOG_NO_TYPE_GENERIC = False
MATCHER_RELOAD_SEC = 1800
CHANNEL_CONTEXT_TTL_SEC = 1200
HISTORY_WARMUP_SEC = int(os.getenv("HISTORY_WARMUP_SEC", "600"))
HISTORY_WARMUP_LIMIT = 30
TG_MSG_CACHE_MAX = 600
DEFAULT_COUNT_TYPE = os.getenv("DEFAULT_COUNT_TYPE", "Невідомий БпЛА").strip()

APOSTROPHES = str.maketrans({"’": "'", "`": "'", "ʼ": "'", "‘": "'", "ˈ": "'"})
LAT_TO_CYR = str.maketrans("ioaecpx", "іоаесрх")

TARGET_SPECS = {
    "Су-57":               {"cat": "air",       "prio": 10, "alt": 11800, "speed": 1400, "mode": "curve",     "radius_m": 28000, "merge_min": 12, "ttl_min": 15},
    "Су-35":               {"cat": "air",       "prio": 9,  "alt": 10500, "speed": 1250, "mode": "curve",     "radius_m": 28000, "merge_min": 12, "ttl_min": 15},
    "Су-34":               {"cat": "air",       "prio": 9,  "alt": 8800,  "speed": 980,  "mode": "curve",     "radius_m": 28000, "merge_min": 12, "ttl_min": 15},
    "Су-30":               {"cat": "air",       "prio": 9,  "alt": 9600,  "speed": 1120, "mode": "curve",     "radius_m": 28000, "merge_min": 12, "ttl_min": 15},
    "Авіація":             {"cat": "air",       "prio": 4,  "alt": 8200,  "speed": 900,  "mode": "curve",     "radius_m": 28000, "merge_min": 12, "ttl_min": 14},
    "Реактивний БпЛА":     {"cat": "uav",       "prio": 9,  "alt": 2400,  "speed": 520,  "mode": "curve",     "radius_m": 15000, "merge_min": 9,  "ttl_min": 14},
    "FPV-дрон":            {"cat": "uav",       "prio": 8,  "alt": 140,   "speed": 95,   "mode": "zigzag",    "radius_m": 4000,  "merge_min": 5,  "ttl_min": 8},
    "Ланцет":              {"cat": "uav",       "prio": 8,  "alt": 600,   "speed": 130,  "mode": "orbit",     "radius_m": 6500,  "merge_min": 7,  "ttl_min": 10},
    "БпЛА Молнія":         {"cat": "uav",       "prio": 8,  "alt": 450,   "speed": 110,  "mode": "straight",  "radius_m": 7000,  "merge_min": 6,  "ttl_min": 10},
    "Розвідувальний БпЛА": {"cat": "uav",       "prio": 8,  "alt": 3200,  "speed": 115,  "mode": "orbit",     "radius_m": 11000, "merge_min": 12, "ttl_min": 20},
    "Шахед":               {"cat": "uav",       "prio": 7,  "alt": 1100,  "speed": 185,  "mode": "zigzag",    "radius_m": 12000, "merge_min": 10, "ttl_min": 18},
    "Невідомий БпЛА":      {"cat": "uav",       "prio": 3,  "alt": 900,   "speed": 150,  "mode": "zigzag",    "radius_m": 12000, "merge_min": 10, "ttl_min": 15},
    "Бандероль":           {"cat": "missile",   "prio": 8,  "alt": 1500,  "speed": 580,  "mode": "curve",     "radius_m": 16000, "merge_min": 6,  "ttl_min": 9},
    "КАБ":                 {"cat": "missile",   "prio": 9,  "alt": 6500,  "speed": 680,  "mode": "glide",     "radius_m": 15000, "merge_min": 5,  "ttl_min": 6},
    "Балістика":           {"cat": "missile",   "prio": 10, "alt": 26000, "speed": 5200, "mode": "ballistic", "radius_m": 25000, "merge_min": 4,  "ttl_min": 4},
    "Ракета":              {"cat": "missile",   "prio": 7,  "alt": 280,   "speed": 860,  "mode": "curve",     "radius_m": 20000, "merge_min": 6,  "ttl_min": 7},
    "РСЗВ":                {"cat": "artillery", "prio": 8,  "alt": 4800,  "speed": 1650, "mode": "ballistic", "radius_m": 11000, "merge_min": 4,  "ttl_min": 5},
    "Артилерія":           {"cat": "artillery", "prio": 6,  "alt": 3200,  "speed": 1400, "mode": "ballistic", "radius_m": 9000,  "merge_min": 4,  "ttl_min": 5},
}

CAT_TO_TYPES: dict[str, list[str]] = {}
for _name, _spec in TARGET_SPECS.items():
    CAT_TO_TYPES.setdefault(_spec["cat"], []).append(_name)

TYPE_RULES = [
    ("Су-57", r"\b(?:су[\s-]?57|su[\s-]?57)\b"),
    ("Су-35", r"\b(?:су[\s-]?35|su[\s-]?35)\b"),
    ("Су-34", r"\b(?:су[\s-]?34|su[\s-]?34)\b"),
    ("Су-30", r"\b(?:су[\s-]?30|su[\s-]?30)\b"),
    (
        "Реактивний БпЛА",
        r"(?:\b(?:реактивн|швидкісн|скоростн)\w*\s+(?:бпла|шахед\w*|геран\w*|дрон\w*|мопед\w*|ціл\w*|цел\w*)|"
        r"\bреактив(?:и|ів|а|у|ом|ами|ах|ов|ы|ых|чик\w*|н(?:ий|ій|е|є|і|а|ої|у|ою|ого|ому|им|их|іх|ый|ое|ые|ая|ой|ую|ым|ых))?\b"
        r"(?!\s+(?:артил|систем|залп|снаряд|вогн|огн|рсзв|рсзо|міномет|миномет|авіац|авиац|літак|самолет|двигун|двигател|бомб|ракет|удар|постріл|выстрел|пуск|обстріл|обстрел|режим|тяг|струм|палив|топлив))|"
        r"\bshahed[\s-]?238\b|\bгерань[\s-]?[34]\b|\bджет[\s-]?бпла\b)",
    ),
    ("FPV-дрон", r"\b(?:fpv|фпв|камікадзе|камикадзе|коптер\w*)\b"),
    ("Ланцет", r"\b(?:ланцет\w*|lancet)\b"),
    ("БпЛА Молнія", r"\b(?:молн(?:і[яїюєю]|и[яию]|ией)|molniya|блискавк\w*)\b"),
    ("Бандероль", r"\bбандерол\w*\b"),
    (
        "Розвідувальний БпЛА",
        r"\b(?:розвід\w*|развед\w*|орлан\w*|orlan|zala|зала|supercam|суперкам\w*|мерл[іи]н\w*|крил[оа]|крыл[оа])\b",
    ),
    ("Шахед", r"\b(?:шахед\w*|shahed\w*|геран[ьіиюї]\w*|мопед\w*|балалайк\w*)\b"),
    (
        "Балістика",
        r"\b(?:баліст\w*|баллист\w*|іскандер\w*(?![\s-]?к\b)|искандер\w*(?![\s-]?к\b)|"
        r"кинджал\w*|кинжал\w*|с[\s-]?300|с[\s-]?400|"
        r"(?:швидкісн\w*|скоростн\w*)(?!\s+(?:бпла|дрон\w*|шахед\w*|мопед\w*)))\b",
    ),
    ("КАБ", r"\b(?:каб(?:а|и|ів|у|ом|ами|ов|ы|ах)?|уаб\w*|фаб(?:и|ів|ом|ами|ы|ов)?|умпк|авіабомб\w*|авиабомб\w*)\b"),
    ("РСЗВ", r"\b(?:рсзв|рсзо|град(?:и|ів|ами|ы|ов)?|ураган\w*|смерч\w*|торнадо)\b"),
    ("Артилерія", r"\b(?:артил\w*|арт(?:а|и|у|ою|ею|ой)|обстріл\w*|обстрел\w*|міномет\w*|миномет\w*|ствольн\w*|снаряд\w*)\b"),
    (
        "Ракета",
        r"\b(?:ракет\w*|крилат\w*|крылат\w*|іскандер[\s-]?к|искандер[\s-]?к|"
        r"[хx][\s-]?(?:59|69|101|22|31|35)|калібр\w*|калибр\w*|кр)\b",
    ),
    (
        "Авіація",
        r"\b(?:авіац\w*|авиац\w*|літак\w*|самолет\w*|сушк\w*|сучк\w*|борт(?:и|ів|а|ом)?|"
        r"винищувач\w*|истребител\w*|м[іи]г[\s-]?(?:29|31)|"
        r"тактичн\w*\s+авіац\w*|тактическ\w*\s+авиац\w*|зліт|виліт|вылет)\b",
    ),
    ("Невідомий БпЛА", r"\b(?:бпла|uav|дрон\w*|бпа|невідом\w*\s+бпла|невстановлен\w*\s+бпла|ударн\w*\s+бпл?а)\b"),
]

PROMO_LINE_RE = re.compile(
    r"(?:підписуй\w*|підписат\w*|подписывай\w*|подписат\w*|надіслати\s+новину|"
    r"прислать\s+новость|запропонувати\s+новину|реквізит\w*|банка\s*:|"
    r"\bдонат\w*|\bзбір\b|\bсбор\b|\bреклам\w*|t\.me/|https?://)",
    re.IGNORECASE,
)
PROMO_TAIL_RE = re.compile(
    r"(?:\s*[|•—–-]\s*|\s+)(?:підписуй\w*|підписат\w*|подписывай\w*|донат\w*|реклам\w*).*$",
    re.IGNORECASE,
)
MENTION_RE = re.compile(r"@[A-Za-z0-9_]{3,}")

NOISE_RE = re.compile(
    r"(?:загиб\w*|поранен\w*|постражд\w*|пострадавш\w*|жертв\w*|наслідк\w*|последств\w*|"
    r"рятувал\w*|спасател\w*|дснс|гсчс|графік\w*\s+відкл|світл[оа]\s+нема|"
    r"в\s+результаті\s+атак|внаслідок\s+(?:атак|обстріл|удар)|руйнуван\w*|разрушен\w*|"
    r"вибухов\w*\s+хвил|пошкоджен\w*\s+будин|поврежден\w*\s+дом)",
    re.IGNORECASE,
)
SUMMARY_RE = re.compile(
    r"(?:\b(?:загалом|всього)\b|област[іь]\s*/\s*міст)",
    re.IGNORECASE,
)

# Слова прекращения/сбития (без «приліт» и «вибух», чтобы не сносить живой трек рядом)
CLEAR_RE = re.compile(
    r"(?:відбій|отбой|локаційно\s+чисто|локационно\s+чисто|\bчисто\b(?!\s+неб)|"
    r"не\s+фіксуєт\w*|не\s+фиксирует\w*|не\s+спостерігаєт\w*|"
    r"\bзник\w*|\bпропа\w*\s+з\s+радар\w*|\bвпа(?:в|ло|ли)\b|\bупал\w*\b|"
    r"\bзбит[оаі]?\b|\bзбили\b|\bсбит[оаы]?\b|\bсбили\b|"
    r"\bмінус\b|\bминус\b|\bліквідован\w*|\bликвидирован\w*|"
    r"припинив\s+існування|прекратил\s+существование|"
    r"подавлен\w*|приглушен\w*|\bбездіє\b|\bзнижує\b)",
    re.IGNORECASE,
)

OFFICIAL_CLEAR_RE = re.compile(r"(?:відбій|отбой)", re.IGNORECASE)
STANDALONE_CLEAR_RE = re.compile(r"(?:локаційно\s+чисто|локационно\s+чисто|\bчисто\b(?!\s+неб))", re.IGNORECASE)
CITY_ONLY_KEEP_OBLAST_RE = re.compile(
    r"(?:для|по|у|в)\s+(?:запорізьк\w*\s+)?област\w*\s+(?:зберігаєт\w*|триває|залишаєт\w*|небезпека|загроза)|"
    r"област\w*\s+(?:ще|поки|досі)\s+(?:в\s+)?(?:небезпец|загроз|тривоз)|"
    r"по\s+області\s+тривога\s+триває",
    re.IGNORECASE,
)
CITY_WORD_RE = re.compile(
    r"\b(?:для\s+міста|по\s+місту|у\s+місті|в\s+місті|для\s+города|по\s+городу|"
    r"для\s+зп|по\s+зп|в\s+зп|у\s+зп|місто|запоріжж[яюі]|запорожь[ея])\b",
    re.IGNORECASE,
)
OBLAST_WORD_RE = re.compile(
    r"\b(?:по\s+всій\s+області|по\s+області|для\s+області|по\s+области|для\s+области|"
    r"запорізької\s+області|запорожской\s+области|відбій\s+повітряної\s+тривоги|"
    r"відбій\s+тривоги|отбой\s+тревоги)\b",
    re.IGNORECASE,
)
ACTIVE_THREAT_HINT_RE = re.compile(
    r"(?:\bще\s+(?:\d+|один|одна|кілька|несколько)\b|\bінш[іи]\b|\bдругие\b|"
    r"\bлетить\b|\bлетять\b|\bлетит\b|\bлетят\b|\bпрямує\b|\bпрямують\b|"
    r"\bрухаєт\w*\b|\bдвижет\w*\b|\bкурсом\s+на\b|\bзалишаєт\w*\s+в\s+повітр)",
    re.IGNORECASE,
)

# ORBIT_WORDS / RETURN_WORDS / NEW_TARGET_WORDS из radar_v2.py и radar_bot.py.py
ORBIT_RE = re.compile(
    r"\b(?:кружля\w*|крутит\w*|круги|барражу\w*|баражу\w*|висит\w*|завис\w*|маневр\w*|розвідує)\b",
    re.IGNORECASE,
)
RETURN_RE = re.compile(
    r"(?:\b(?:відворот\w*|відвер\w*|поверта\w*|назад)\b|на\s+аеродром|до\s+моря)",
    re.IGNORECASE,
)
TRUE_RETURN_RE = re.compile(
    r"(?:\b(?:відворот\w*|назад)\b|на\s+аеродром|до\s+моря)",
    re.IGNORECASE,
)
FORCE_NEW_RE = re.compile(
    r"(?:\b(?:новий|нова|нове|нові|другий|третій|четвертий)\b|\bще\s+|\+[123]\b)",
    re.IGNORECASE,
)
SAME_LOC_REPLY_RE = re.compile(r"\b(?:туди\s+ж|туда\s+же)\b", re.IGNORECASE)
EXIT_CITY_RE = re.compile(r"\b(?:з|із|покидає)\s+міст[ао]\b", re.IGNORECASE)

COUNT_LOC_RE = re.compile(
    r"^\s*\d{1,2}(?!\s*[-:.,]|\s*(?:км|м|хв|мин|год|час|сек|с)\b)\s+[a-zа-яіїєґ]",
    re.IGNORECASE,
)

CONTINUATION_HINT_RE = re.compile(
    r"(?:\b(?:курсом|курс|заверта\w*|поверта\w*|розверта\w*|розворот\w*|"
    r"відворот\w*|відвер\w*|отвер\w*|знову|снова|повз|мимо|повтор\w*|пуск\w*|"
    r"далі|дальше|далее|переліт\w*|перелет\w*|підліт\w*|подлет\w*|"
    r"кружля\w*|крутит\w*|барражу\w*|баражу\w*|висит\w*|завис\w*|маневр\w*|"
    r"пряму\w*|летит\w*|летять|рухаєт\w*|рухаються|движет\w*|заход\w*|виход\w*|"
    r"проліт\w*|пролет\w*|аеродром\w*|назад|"
    r"напрям\w*|направлен\w*|в\s+бік|у\s+бік|в\s+сторону|у\s+сторону|"
    r"вектор|над|біля|возле|поряд|поруч)\b|"
    r"^(?:на|до|в|у|к)\s+|"
    r"^\s*\d{1,2}(?!\s*[-:])\s+[a-zа-яіїєґ]|→|->|=>)",
    re.IGNORECASE,
)

STRONG_DIR_SPLIT_RE = re.compile(
    r"(?:\b(?:курсом\s+на|курс\s+на|в\s+напрямку|у\s+напрямку|напрямок|"
    r"в\s+сторону|у\s+сторону|в\s+бік|у\s+бік|прямує\s+(?:на|до)|прямують\s+(?:на|до)|"
    r"летить\s+(?:на|до)|летять\s+(?:на|до)|рухається\s+(?:на|до)|рухаються\s+(?:на|до)|"
    r"летит\s+(?:на|к|в)|летят\s+(?:на|к|в)|движется\s+(?:на|к|в)|вектор\s+на)\b|→|->|=>)",
    re.IGNORECASE,
)
WEAK_DIR_SPLIT_RE = re.compile(r"\b(?:на|до)\b", re.IGNORECASE)

ORIGIN_COMPASS = [
    (r"(?:зі|з|із)\s+сходу", 90, "зі сходу"),
    (r"(?:з|із)\s+півдня", 180, "з півдня"),
    (r"(?:з|із)\s+півночі", 0, "з півночі"),
    (r"(?:із|з)\s+заходу", 270, "із заходу"),
]

COMPASS_WORDS = [
    (r"(?:північно[\s-]?захід\w*|северо[\s-]?запад\w*|\bпн[\s-]?зх\b|\bс[\s-]?з\b)", 315),
    (r"(?:північно[\s-]?схід\w*|северо[\s-]?восток\w*|\bпн[\s-]?сх\b|\bс[\s-]?в\b)", 45),
    (r"(?:південно[\s-]?захід\w*|юго[\s-]?запад\w*|\bпд[\s-]?зх\b|\bю[\s-]?з\b)", 225),
    (r"(?:південно[\s-]?схід\w*|юго[\s-]?восток\w*|\bпд[\s-]?сх\b|\bю[\s-]?в\b)", 135),
    (r"(?:північ\w*|север\w*)", 0),
    (r"(?:південь|південн\w*|\bюг\b|южн\w*)", 180),
    (r"(?:схід\w*|восток\w*|восточн\w*)", 90),
    (r"(?:захід\w*|запад\w*|западн\w*)", 270),
]

DIRECTION_STEMS = {"захидн", "схидн", "пивничн", "пивденн"}
DIRECTION_NEXT_PREFIXES = (
    "перетин", "напрям", "направлен", "околиц", "окраин",
    "частин", "част", "сторон", "сектор", "фланг", "рубеж",
    "периметр", "кордон", "меж", "край", "краю", "бик", "бок",
    "боц", "виезд", "виизд", "вызд", "визд", "обход", "охват",
    "берег", "схил", "склон", "виход", "выход", "вход",
)

ENDINGS = (
    "ами", "ями", "ого", "ому", "ему", "ои", "еи", "ии", "ий", "им",
    "их", "ом", "ем", "ам", "ям", "ах", "ях", "ою", "ею", "ив", "ов",
    "ев", "а", "я", "у", "ю", "е", "и", "о",
)

_ALT_PAIR_RE = re.compile(r"висот[аиу]?\s*(\d{3,5})\s*(?:та|і|-|–)\s*(\d{3,5})\s*(?:метрів|метра|м)?", re.IGNORECASE)
_ALT_SINGLE_RE = re.compile(r"висот[аиу]?\s*(\d{3,5})\s*(?:метрів|метра|м)?", re.IGNORECASE)
_ALT_METERS_RE = re.compile(r"\b(\d{3,5})\s*(?:метрів|метра|м)\b", re.IGNORECASE)

_NO_SPLIT_BEFORE_NUM_WORDS = {
    "су", "su", "міг", "миг", "mig", "с", "х", "x",
    "ще", "еще", "на", "до", "за", "по", "о", "в", "у", "з", "із",
    "від", "от", "через", "близько", "район", "районі", "району",
    "висота", "висоті", "висотою", "высота", "курс", "курсом",
    "запоріжжя", "запоріжжі",
}


class _SuppressTelegramNoiseFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "PersistentTimestampOutdatedError" not in record.getMessage()


def normalize_db_config(raw_url: str, default_ssl: bool = False) -> tuple[str, Any, bool]:
    """Приводит DATABASE_URL к виду, совместимому с asyncpg, Neon и Supabase."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    parsed = urlparse(url)
    qs = parse_qs(parsed.query, keep_blank_values=True)

    ssl_arg: Any = "require" if default_ssl else False
    if "sslmode" in qs:
        mode = (qs.pop("sslmode")[0] or "").lower()
        ssl_arg = False if mode == "disable" else "require"
    if "ssl" in qs:
        val = (qs.pop("ssl")[0] or "").lower()
        if val in ("false", "0", "disable"):
            ssl_arg = False
        elif val in ("true", "1", "require"):
            ssl_arg = "require"

    for bad_key in ("channel_binding", "target_session_attrs", "options"):
        qs.pop(bad_key, None)

    host = (parsed.hostname or "").lower()
    is_pooler = ("-pooler" in host) or (parsed.port == 6543)
    if not ssl_arg and host.endswith((".neon.tech", ".supabase.co", ".supabase.com", ".render.com")):
        ssl_arg = "require"

    clean_url = urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))
    return clean_url, ssl_arg, is_pooler


async def create_db_pool(min_size: int = 1, max_size: int = 8) -> asyncpg.Pool:
    if not DATABASE_URL:
        raise RuntimeError("Не задан DATABASE_URL (добавь его в .env или Environment Variables).")
    dsn, ssl_arg, is_pooler = normalize_db_config(DATABASE_URL, default_ssl=DB_SSL)
    kwargs: dict[str, Any] = {
        "min_size": min_size,
        "max_size": max_size,
        "ssl": ssl_arg,
        "command_timeout": 30,
    }
    if is_pooler:
        kwargs["statement_cache_size"] = 0
    else:
        kwargs["server_settings"] = {"timezone": "UTC"}
    return await asyncpg.create_pool(dsn, **kwargs)


def normalize_text(text: str) -> str:
    t = str(text or "").lower().translate(APOSTROPHES).translate(LAT_TO_CYR)
    t = t.replace("'", "").replace("-", " ")
    t = (
        t.replace("ё", "е")
        .replace("ґ", "г")
        .replace("ї", "и")
        .replace("і", "и")
        .replace("є", "е")
        .replace("ы", "и")
    )
    t = re.sub(r"[^a-zа-я0-9 ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


STOP_PLACE_WORDS = {normalize_text(w) for w in _RAW_STOP_PLACE_WORDS if normalize_text(w)}


def generate_stems(word: str) -> list[str]:
    if len(word) < 5:
        return []
    stems: list[str] = []
    base = word[:-1] if word.endswith("ь") else word
    st1 = base
    for suf in ENDINGS:
        if base.endswith(suf) and len(base) - len(suf) >= 4:
            st1 = base[: -len(suf)]
            break
    if len(st1) >= 4:
        stems.append(st1)
    if base.endswith("ив") and len(base) >= 5:
        ov_stem = base[:-2] + "ов"
        if ov_stem not in stems:
            stems.append(ov_stem)
    if base.endswith(("ов", "ев")) and len(base) >= 5 and base not in stems:
        stems.append(base)
    return stems


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1, rlon1 = math.radians(lat1), math.radians(lon1)
    rlat2, rlon2 = math.radians(lat2), math.radians(lon2)
    dlat, dlon = rlat2 - rlat1, rlon2 - rlon1
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    return 6371.0 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def calc_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    dlon = (lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    dlat = lat2 - lat1
    return int((math.degrees(math.atan2(dlon, dlat)) + 360) % 360)


def project_point(lat: float, lon: float, bearing_deg: float, distance_km: float) -> tuple[float, float]:
    r_earth = 6371.0
    br = math.radians(bearing_deg)
    rlat1 = math.radians(lat)
    rlon1 = math.radians(lon)
    rlat2 = math.asin(
        math.sin(rlat1) * math.cos(distance_km / r_earth)
        + math.cos(rlat1) * math.sin(distance_km / r_earth) * math.cos(br)
    )
    rlon2 = rlon1 + math.atan2(
        math.sin(br) * math.sin(distance_km / r_earth) * math.cos(rlat1),
        math.cos(distance_km / r_earth) - math.sin(rlat1) * math.sin(rlat2),
    )
    return round(math.degrees(rlat2), 5), round(math.degrees(rlon2), 5)


def _same_loc(a: dict, b: dict) -> bool:
    if a.get("location_id") is not None and b.get("location_id") is not None:
        return a["location_id"] == b["location_id"]
    return a.get("name") == b.get("name")


def clean_message_text(text: str) -> str:
    kept_lines = []
    for raw_line in (text or "").splitlines():
        line = MENTION_RE.sub("", raw_line).strip()
        if not line:
            continue
        if PROMO_LINE_RE.search(line):
            stripped = PROMO_TAIL_RE.sub("", line).strip(" |-•–—")
            if stripped and not PROMO_LINE_RE.search(stripped):
                kept_lines.append(stripped)
            continue
        kept_lines.append(line)
    return "\n".join(kept_lines).strip()


def log_skipped(channel: str, reason: str, detail: str, text: str) -> None:
    snippet = re.sub(r"\s+", " ", text or "").strip()[:220]
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    detail_part = f" ({detail})" if detail else ""
    line = f"[{ts}] [{channel}] SKIP [{reason}]{detail_part} | {snippet}"
    if LOG_SKIPPED_TO_CONSOLE:
        print(line, flush=True)
    try:
        with open(LOG_SKIPPED_FILE, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def extract_altitude(text: str) -> tuple[int | None, str]:
    """Достаёт высоту в метрах и вырезает её из текста, чтобы не путалась с количеством целей."""
    cleaned = text or ""
    alt_m: int | None = None
    m_pair = _ALT_PAIR_RE.search(cleaned)
    if m_pair:
        alt_m = int((int(m_pair.group(1)) + int(m_pair.group(2))) / 2)
        cleaned = _ALT_PAIR_RE.sub(" ", cleaned)
    else:
        m_single = _ALT_SINGLE_RE.search(cleaned)
        if m_single:
            alt_m = int(m_single.group(1))
            cleaned = _ALT_SINGLE_RE.sub(" ", cleaned)
        else:
            m_meters = _ALT_METERS_RE.search(cleaned)
            if m_meters:
                alt_m = int(m_meters.group(1))
                cleaned = _ALT_METERS_RE.sub(" ", cleaned)
    return alt_m, re.sub(r"\s+", " ", cleaned).strip()


def extract_count(text_no_alt: str) -> int:
    low = (text_no_alt or "").lower().translate(APOSTROPHES).translate(LAT_TO_CYR)
    m_grp = re.search(
        r"(?<!\w)(\d{1,2})\s*(?:х|x|×|\*|шт\.?|реактив|каб|шахед|бпла|дрон|суч|борт|ракет)",
        low,
    )
    if m_grp:
        return max(1, min(int(m_grp.group(1)), 50))
    m_lead = re.match(r"^\s*\+?\s*(\d{1,2})(?!\s*[-:])\b", low)
    if m_lead:
        return max(1, min(int(m_lead.group(1)), 50))
    return 1


def split_blocks(text: str) -> list[str]:
    """Делит сообщение на отдельные цели (объединённые правила из radar_v2.py и radar_bot.py.py)."""
    def _maybe_split_num(m: re.Match) -> str:
        prev_word = m.group(1).lower()
        if prev_word in _NO_SPLIT_BEFORE_NUM_WORDS:
            return m.group(0)
        return f"{m.group(1)}\n{m.group(2)} "

    expanded = re.sub(
        r"([а-яіїєґa-z]+)\s+(\d{1,2})(?!\s*[-:])\s+(?=(?!метр|м\b|км|год|хв|с\b|сек)[а-яіїєґa-z])",
        _maybe_split_num,
        (text or "").strip(),
        flags=re.IGNORECASE,
    )
    expanded = re.sub(r",\s*(?=ще\s+\d)", "\n", expanded, flags=re.IGNORECASE)
    expanded = re.sub(
        r"[,;]\s*(?=(?:один|одна|одне|два|дві|три|реактив|шахед|бпла|каб|ракета)\b)",
        "\n",
        expanded,
        flags=re.IGNORECASE,
    )
    parts = [p.strip(" ,.-—•⚡⚠") for p in re.split(r"\n+|\s{2,}", expanded) if p.strip(" ,.-—•⚡⚠")]
    return parts if parts else ([text.strip()] if text.strip() else [])


class LocationMatcher:
    def __init__(self, exact_map: dict[str, dict], stem_map: dict[str, dict], max_ngram: int):
        self.exact_map = exact_map
        self.stem_map = stem_map
        self.max_ngram = max_ngram

    @classmethod
    async def load(cls, pool: asyncpg.Pool) -> "LocationMatcher":
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT a.alias_norm, a.priority,
                       l.id AS location_id, l.name,
                       COALESCE(LOWER(l.kind), 'place') AS kind,
                       ST_Y(l.geom::geometry) AS lat,
                       ST_X(l.geom::geometry) AS lon
                FROM location_aliases a
                JOIN locations l ON l.id = a.location_id
                ORDER BY a.priority DESC,
                         CASE COALESCE(LOWER(l.kind), 'place')
                             WHEN 'city' THEN 5
                             WHEN 'town' THEN 4
                             WHEN 'suburb' THEN 3
                             WHEN 'district' THEN 3
                             WHEN 'neighbourhood' THEN 3
                             WHEN 'quarter' THEN 3
                             WHEN 'village' THEN 2
                             WHEN 'settlement' THEN 2
                             WHEN 'hamlet' THEN 1
                             ELSE 2
                         END DESC,
                         LENGTH(a.alias_norm) ASC;
                """
            )
        exact_map: dict[str, dict] = {}
        stem_map: dict[str, dict] = {}
        max_ngram = 1
        for r in rows:
            anorm = r["alias_norm"]
            info = {
                "location_id": r["location_id"],
                "name": r["name"],
                "lat": float(r["lat"]),
                "lon": float(r["lon"]),
                "priority": int(r["priority"]),
            }
            if anorm not in exact_map:
                exact_map[anorm] = info
            tokens = anorm.split()
            max_ngram = max(max_ngram, min(len(tokens), 4))
            if len(tokens) == 1 and len(anorm) >= 5 and anorm not in STOP_PLACE_WORDS:
                for st in generate_stems(anorm):
                    if st not in stem_map:
                        stem_map[st] = info

        # Подмешиваем недостающий сленг, села и внешние точки из старых кодов
        for loc in FALLBACK_LOCATIONS:
            base_name = loc["name"]
            lat = float(loc["lat"])
            lon = float(loc["lon"])
            prio = int(loc.get("priority", 80))
            override = bool(loc.get("override_coords", False))

            existing_id = None
            for al in loc["aliases"]:
                an = normalize_text(al)
                if an in exact_map and exact_map[an].get("location_id") is not None:
                    existing_id = exact_map[an]["location_id"]
                    break

            for al in loc["aliases"]:
                an = normalize_text(al)
                if not an or an in STOP_PLACE_WORDS:
                    continue
                if an in exact_map:
                    if override:
                        exact_map[an]["lat"] = lat
                        exact_map[an]["lon"] = lon
                    continue
                info = {
                    "location_id": existing_id,
                    "name": base_name,
                    "lat": lat,
                    "lon": lon,
                    "priority": prio,
                }
                exact_map[an] = info
                tokens = an.split()
                max_ngram = max(max_ngram, min(len(tokens), 4))
                if len(tokens) == 1 and len(an) >= 5:
                    for st in generate_stems(an):
                        if st not in stem_map:
                            stem_map[st] = info

        return cls(exact_map, stem_map, max_ngram)

    @staticmethod
    def _is_directional_phrase(tokens: list[str], idx: int) -> bool:
        if idx + 1 >= len(tokens):
            return False
        next_tok = tokens[idx + 1]
        if not (
            next_tok.startswith(DIRECTION_NEXT_PREFIXES)
            and not next_tok.startswith("перетина")
        ):
            return False
        return any(st in DIRECTION_STEMS for st in generate_stems(tokens[idx]))

    def find_all(self, text: str) -> list[dict]:
        norm = normalize_text(text)
        if not norm:
            return []
        tokens = norm.split()
        found = []
        used: set[Any] = set()
        i = 0
        while i < len(tokens):
            matched = None
            matched_len = 0
            for n in range(min(self.max_ngram, len(tokens) - i), 0, -1):
                phrase = " ".join(tokens[i : i + n])
                if n == 1 and phrase in STOP_PLACE_WORDS:
                    continue
                if phrase in self.exact_map:
                    matched = self.exact_map[phrase]
                    matched_len = n
                    break
            if not matched and len(tokens[i]) >= 5 and tokens[i] not in STOP_PLACE_WORDS:
                for st in generate_stems(tokens[i]):
                    if st in self.stem_map:
                        matched = self.stem_map[st]
                        matched_len = 1
                        break

            if matched and matched_len == 1 and self._is_directional_phrase(tokens, i):
                matched = None

            if matched:
                loc_key = (
                    matched["location_id"]
                    if matched["location_id"] is not None
                    else f"name:{matched['name']}"
                )
                if loc_key not in used:
                    found.append(matched)
                    used.add(loc_key)
                i += matched_len
            else:
                i += 1
        return found


def detect_target_type(text: str) -> str | None:
    low = (text or "").lower().translate(APOSTROPHES)
    for tname, pattern in TYPE_RULES:
        if re.search(pattern, low, re.IGNORECASE):
            return tname
    low_cyr = low.translate(LAT_TO_CYR)
    if low_cyr != low:
        for tname, pattern in TYPE_RULES:
            if re.search(pattern, low_cyr, re.IGNORECASE):
                return tname
    return None


def detect_bearing(text: str) -> int | None:
    low = (text or "").lower()
    for pattern, deg in COMPASS_WORDS:
        if re.search(pattern, low, re.IGNORECASE):
            return deg
    return None


def _split_origin_dest(text: str, matcher: LocationMatcher) -> tuple[dict | None, dict | None]:
    if EXIT_CITY_RE.search(text):
        ex_lat, ex_lon = project_point(ZP_CITY["lat"], ZP_CITY["lon"], 315, 12.0)
        exit_pt = {
            "location_id": None,
            "name": "вихід з міста",
            "lat": ex_lat,
            "lon": ex_lon,
            "priority": 50,
        }
        return ZP_CITY, exit_pt

    m_dir = STRONG_DIR_SPLIT_RE.search(text)
    if m_dir:
        before_locs = matcher.find_all(text[: m_dir.start()])
        after_locs = matcher.find_all(text[m_dir.end() :])
        if before_locs and after_locs:
            origin = before_locs[0]
            dest = after_locs[0] if not _same_loc(origin, after_locs[0]) else None
            return origin, dest
        if before_locs:
            origin, dest = before_locs[0], None
        elif after_locs:
            origin, dest = after_locs[0], None
        else:
            return None, None
    else:
        origin, dest = None, None
        for m_weak in WEAK_DIR_SPLIT_RE.finditer(text):
            before_locs = matcher.find_all(text[: m_weak.start()])
            after_locs = matcher.find_all(text[m_weak.end() :])
            if before_locs and after_locs:
                origin = before_locs[0]
                dest = after_locs[0] if not _same_loc(origin, after_locs[0]) else None
                break
        if origin is None:
            locs = matcher.find_all(text)
            if not locs:
                return None, None
            if len(locs) >= 2 and re.search(r"\bміж\b", text, re.IGNORECASE):
                mid = {
                    "location_id": None,
                    "name": f"між {locs[0]['name']} та {locs[1]['name']}",
                    "lat": round((locs[0]["lat"] + locs[1]["lat"]) / 2.0, 5),
                    "lon": round((locs[0]["lon"] + locs[1]["lon"]) / 2.0, 5),
                    "priority": 70,
                }
                dest = locs[2] if len(locs) > 2 else None
                return mid, dest
            origin = locs[0]
            dest = locs[1] if len(locs) > 1 and not _same_loc(origin, locs[1]) else None

    # «з заходу / зі сходу / з півдня / з півночі» + 1 локация -> точка входа за 14 км
    if origin and not dest:
        for pat, from_deg, label in ORIGIN_COMPASS:
            if re.search(pat, text, re.IGNORECASE):
                plat, plon = project_point(origin["lat"], origin["lon"], from_deg, 14.0)
                start_pt = {
                    "location_id": None,
                    "name": label,
                    "lat": plat,
                    "lon": plon,
                    "priority": 40,
                }
                return start_pt, origin

    return origin, dest


def _try_parse_clear(
    text: str,
    matcher: LocationMatcher,
    fallback_loc: dict | None = None,
    fallback_type: str | None = None,
    fallback_target_ids: list[int] | None = None,
) -> tuple[dict | None, tuple[str, str] | None]:
    if not CLEAR_RE.search(text):
        return None, None

    is_official = bool(OFFICIAL_CLEAR_RE.search(text))
    is_standalone_clean = bool(STANDALONE_CLEAR_RE.search(text))
    ttype = detect_target_type(text)
    locs = matcher.find_all(text)

    if is_official:
        if CITY_ONLY_KEEP_OBLAST_RE.search(text):
            return {"action": "clear", "scope": "city", "loc": ZP_CITY, "target_type": ttype}, None
        if locs:
            return {"action": "clear", "scope": "loc", "loc": locs[0], "target_type": ttype}, None
        if CITY_WORD_RE.search(text):
            return {"action": "clear", "scope": "city", "loc": ZP_CITY, "target_type": ttype}, None
        if OBLAST_WORD_RE.search(text) or len(text.split()) <= 5:
            return {"action": "clear", "scope": "oblast", "loc": ZP_CITY, "target_type": ttype}, None
        if fallback_target_ids:
            return {"action": "clear", "scope": "ids", "loc": fallback_loc or ZP_CITY, "target_type": ttype, "target_ids": fallback_target_ids}, None
        if fallback_loc:
            return {"action": "clear", "scope": "loc", "loc": fallback_loc, "target_type": ttype or fallback_type}, None
        return None, ("CLEAR_NO_LOC", ttype or "відбій без локації")

    if ACTIVE_THREAT_HINT_RE.search(text):
        return None, None

    if locs:
        return {"action": "clear", "scope": "loc", "loc": locs[0], "target_type": ttype}, None
    if is_standalone_clean:
        if CITY_WORD_RE.search(text):
            return {"action": "clear", "scope": "city", "loc": ZP_CITY, "target_type": ttype}, None
        if OBLAST_WORD_RE.search(text) or len(text.split()) <= 5:
            return {"action": "clear", "scope": "oblast", "loc": ZP_CITY, "target_type": ttype}, None
    if fallback_target_ids:
        return {"action": "clear", "scope": "ids", "loc": fallback_loc or ZP_CITY, "target_type": ttype, "target_ids": fallback_target_ids}, None
    if fallback_loc:
        return {"action": "clear", "scope": "loc", "loc": fallback_loc, "target_type": ttype or fallback_type}, None
    return None, ("CLEAR_NO_LOC", ttype or "без типа")


def _parse_single_upsert(
    text: str,
    matcher: LocationMatcher,
    fallback_type: str | None = None,
    fallback_loc: dict | None = None,
    from_channel_ctx: bool = False,
    from_default_count: bool = False,
    from_reply_ctx: bool = False,
    multi_item: bool = False,
) -> tuple[dict | None, tuple[str, str] | None]:
    alt_m, text_no_alt = extract_altitude(text)
    explicit_type = detect_target_type(text_no_alt)
    ttype = explicit_type or fallback_type
    if not ttype:
        locs = matcher.find_all(text_no_alt)
        if locs and LOG_NO_TYPE_WITH_LOC:
            return None, ("NO_TYPE_LOC", f"локация='{locs[0]['name']}'")
        if LOG_NO_TYPE_GENERIC:
            return None, ("NO_TYPE", "")
        return None, None

    is_orbit = bool(ORBIT_RE.search(text_no_alt))
    is_return = bool(RETURN_RE.search(text_no_alt))
    is_true_return = bool(TRUE_RETURN_RE.search(text_no_alt))
    force_new = bool(FORCE_NEW_RE.search(text_no_alt))

    origin, dest = _split_origin_dest(text_no_alt, matcher)
    if not origin and fallback_loc and (SAME_LOC_REPLY_RE.search(text_no_alt) or is_true_return or is_orbit):
        origin = fallback_loc
    if not origin:
        if (from_channel_ctx or from_reply_ctx) and not explicit_type:
            return None, None
        return None, ("NO_LOC", ttype)

    bearing = detect_bearing(text_no_alt)
    if dest:
        bearing = calc_bearing(origin["lat"], origin["lon"], dest["lat"], dest["lon"])

    return {
        "action": "upsert",
        "target_type": ttype,
        "origin": origin,
        "dest": dest,
        "bearing": bearing,
        "alt_override": alt_m,
        "count": extract_count(text_no_alt),
        "is_orbit": is_orbit,
        "is_return": is_return,
        "short_ttl_return": is_true_return,
        "force_new": force_new,
        "multi_item": multi_item,
        "raw": re.sub(r"\s+", " ", text).strip()[:160],
        "from_ctx": bool(from_channel_ctx and not explicit_type and not from_reply_ctx),
        "from_reply": bool(from_reply_ctx and not explicit_type),
        "from_default_count": bool(from_default_count and not explicit_type),
    }, None


def parse_message_events(
    text: str,
    matcher: LocationMatcher,
    channel_fallback_type: str | None = None,
    reply_ctx: dict[str, Any] | None = None,
) -> tuple[list[dict], list[tuple[str, str, str]]]:
    cleaned = clean_message_text(text)
    if not cleaned or len(cleaned) < 2:
        return [], []

    if SUMMARY_RE.search(cleaned):
        return [], [("NOISE", "сводка", cleaned)]

    reply_type = (reply_ctx or {}).get("type")
    reply_origin = (reply_ctx or {}).get("origin")
    reply_tids = (reply_ctx or {}).get("target_ids") or []
    effective_fallback = reply_type or channel_fallback_type
    has_reply_type = bool(reply_type)

    m_noise = NOISE_RE.search(cleaned)
    if m_noise:
        ttype = detect_target_type(cleaned)
        locs = matcher.find_all(cleaned)
        if ttype or locs:
            loc_str = f" @ {locs[0]['name']}" if locs else ""
            return [], [("NOISE", f"слово='{m_noise.group(0)}', {ttype or '-'}{loc_str}", cleaned)]
        return [], []

    clear_evt, clear_skip = _try_parse_clear(
        cleaned,
        matcher,
        fallback_loc=reply_origin,
        fallback_type=reply_type,
        fallback_target_ids=reply_tids,
    )
    if clear_evt:
        return [clear_evt], []
    if clear_skip and len(split_blocks(cleaned)) == 1:
        return [], [(clear_skip[0], clear_skip[1], cleaned)]

    blocks = split_blocks(cleaned)
    events: list[dict] = []
    skips: list[tuple[str, str, str]] = []
    multi_item = len(blocks) > 1
    short_multi = len(blocks) <= 4 and all(len(b.split()) <= 6 for b in blocks)
    carried_type: str | None = effective_fallback if (has_reply_type or short_multi) else None
    pending_header_skip: tuple[str, str, str] | None = None

    if multi_item:
        for blk in blocks:
            blk_clear, blk_clear_skip = _try_parse_clear(
                blk,
                matcher,
                fallback_loc=reply_origin,
                fallback_type=reply_type,
                fallback_target_ids=reply_tids if not multi_item else None,
            )
            if blk_clear:
                if pending_header_skip:
                    skips.append(pending_header_skip)
                    pending_header_skip = None
                if blk_clear.get("target_type"):
                    carried_type = blk_clear["target_type"]
                events.append(blk_clear)
                continue
            if blk_clear_skip:
                if pending_header_skip:
                    skips.append(pending_header_skip)
                    pending_header_skip = None
                skips.append((blk_clear_skip[0], blk_clear_skip[1], blk))
                continue

            explicit_t = detect_target_type(blk)
            blk_fallback = carried_type
            blk_from_def = False
            blk_from_reply = bool(has_reply_type and not explicit_t and blk_fallback == reply_type)
            if (
                not explicit_t
                and not blk_fallback
                and DEFAULT_COUNT_TYPE in TARGET_SPECS
                and COUNT_LOC_RE.search(blk)
                and len(blk.split()) <= 5
                and matcher.find_all(blk)
            ):
                blk_fallback = DEFAULT_COUNT_TYPE
                blk_from_def = True

            evt, skip = _parse_single_upsert(
                blk,
                matcher,
                fallback_type=blk_fallback,
                fallback_loc=reply_origin,
                from_channel_ctx=bool(blk_fallback and not explicit_t and not blk_from_reply),
                from_default_count=blk_from_def,
                from_reply_ctx=blk_from_reply,
                multi_item=True,
            )
            if evt:
                events.append(evt)
                if explicit_t:
                    if pending_header_skip:
                        skips.append(pending_header_skip)
                    pending_header_skip = None
                    carried_type = explicit_t
                else:
                    pending_header_skip = None
            elif explicit_t and skip and skip[0] == "NO_LOC":
                if pending_header_skip:
                    skips.append(pending_header_skip)
                pending_header_skip = (skip[0], skip[1], blk)
                carried_type = explicit_t
            elif skip:
                skips.append((skip[0], skip[1], blk))

        if pending_header_skip:
            skips.append(pending_header_skip)
        if events:
            return events, skips

    is_short_loc_ping = bool(
        effective_fallback
        and len(cleaned.split()) <= 5
        and len(cleaned) <= 60
        and matcher.find_all(cleaned)
    )
    use_reply = bool(has_reply_type)
    use_ctx = bool(
        not use_reply
        and channel_fallback_type
        and (CONTINUATION_HINT_RE.search(cleaned) or is_short_loc_ping)
    )
    fallback_t = reply_type if use_reply else (channel_fallback_type if use_ctx else None)
    from_default_count = False
    if (
        not fallback_t
        and DEFAULT_COUNT_TYPE in TARGET_SPECS
        and COUNT_LOC_RE.search(cleaned)
        and not detect_target_type(cleaned)
        and len(cleaned.split()) <= 5
        and matcher.find_all(cleaned)
    ):
        fallback_t = DEFAULT_COUNT_TYPE
        from_default_count = True

    evt, skip = _parse_single_upsert(
        cleaned,
        matcher,
        fallback_type=fallback_t,
        fallback_loc=reply_origin,
        from_channel_ctx=bool(use_ctx or from_default_count),
        from_default_count=from_default_count,
        from_reply_ctx=use_reply,
        multi_item=False,
    )
    if evt:
        return [evt], []
    if skips:
        return [], skips
    if skip:
        return [], [(skip[0], skip[1], cleaned)]
    if clear_skip:
        return [], [(clear_skip[0], clear_skip[1], cleaned)]
    return [], []


def resolve_reply_chain(
    tg_msg_cache: dict[tuple[int, int], dict[str, Any]],
    chat_id: int,
    reply_to_id: int | None,
    max_depth: int = 10,
) -> dict[str, Any]:
    """Идёт по цепочке reply_to_msg_id (до 10 шагов), собирая тип, локацию и id целей."""
    result: dict[str, Any] = {"type": None, "origin": None, "dest": None, "target_ids": []}
    cur_id = reply_to_id
    visited: set[int] = set()
    for _ in range(max_depth):
        if not cur_id or cur_id in visited:
            break
        visited.add(cur_id)
        entry = tg_msg_cache.get((chat_id, int(cur_id)))
        if not entry:
            break
        if not result["target_ids"] and entry.get("target_ids"):
            result["target_ids"] = list(entry["target_ids"])
        if result["type"] is None and entry.get("type"):
            result["type"] = entry["type"]
        if result["origin"] is None and entry.get("origin"):
            result["origin"] = entry["origin"]
        if result["dest"] is None and entry.get("dest"):
            result["dest"] = entry["dest"]
        if result["type"] and result["origin"] and result["target_ids"]:
            break
        cur_id = entry.get("reply_to")
    return result


def cache_tg_msg(
    tg_msg_cache: dict[tuple[int, int], dict[str, Any]],
    tg_msg_order: deque[tuple[int, int]],
    key: tuple[int, int],
    entry: dict[str, Any],
) -> None:
    if key not in tg_msg_cache:
        if len(tg_msg_order) == tg_msg_order.maxlen:
            old = tg_msg_order.popleft()
            tg_msg_cache.pop(old, None)
        tg_msg_order.append(key)
    tg_msg_cache[key] = entry


def predict_target_pos(
    prev_lat: float,
    prev_lon: float,
    prev_desc: str | None,
    updated_at: datetime | None,
    now_utc: datetime,
    default_speed_kmh: float,
) -> tuple[float, float]:
    """Прогнозная точка цели с зажатием frac <= 1.0 (из radar_bot.py.py, без перелёта)."""
    if not prev_desc or updated_at is None:
        return prev_lat, prev_lon
    m_dest = re.search(
        r"(?:^|\|)\s*цель\s*:\s*(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)",
        prev_desc,
        re.IGNORECASE,
    )
    if not m_dest:
        return prev_lat, prev_lon
    dest_lat, dest_lon = float(m_dest.group(1)), float(m_dest.group(2))
    m_spd = re.search(r"(?:^|\|)\s*скор\s*:\s*(\d+(?:\.\d+)?)", prev_desc, re.IGNORECASE)
    speed_kmh = float(m_spd.group(1)) if m_spd else default_speed_kmh
    upd_naive = updated_at.astimezone(timezone.utc).replace(tzinfo=None) if updated_at.tzinfo else updated_at
    now_naive = now_utc.astimezone(timezone.utc).replace(tzinfo=None) if now_utc.tzinfo else now_utc
    elapsed_sec = max(0.0, (now_naive - upd_naive).total_seconds())
    total_km = max(0.5, haversine_km(prev_lat, prev_lon, dest_lat, dest_lon))
    travel_km = speed_kmh * (elapsed_sec / 3600.0)
    frac = min(1.0, max(0.0, travel_km / total_km))
    return (
        prev_lat + (dest_lat - prev_lat) * frac,
        prev_lon + (dest_lon - prev_lon) * frac,
    )


def build_description(
    parsed: dict,
    prev_description: str | None = None,
    auto_bearing: int | None = None,
) -> str:
    spec = TARGET_SPECS[parsed["target_type"]]
    bearing = parsed["bearing"]
    if bearing is None and auto_bearing is not None:
        bearing = auto_bearing
    dest_tag = None

    if parsed["dest"]:
        dest_tag = f"цель:{parsed['dest']['lat']:.5f},{parsed['dest']['lon']:.5f}"
    elif prev_description and bearing is None:
        m_prev_b = re.search(r"(?:^|\|)\s*(курс\s*:\s*\d{1,3})", prev_description, re.IGNORECASE)
        m_prev_d = re.search(
            r"(?:^|\|)\s*(цель\s*:\s*-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?)",
            prev_description,
            re.IGNORECASE,
        )
        if m_prev_b:
            bearing = int(m_prev_b.group(1).split(":")[1].strip())
        if m_prev_d:
            dest_tag = m_prev_d.group(1).replace(" ", "")

    raw = parsed["raw"]
    count = int(parsed.get("count", 1))
    if count > 1 and not raw.startswith(f"x{count} "):
        raw = f"x{count} {raw}"

    alt_val = int(parsed["alt_override"]) if parsed.get("alt_override") else spec["alt"]
    mode = "orbit" if parsed.get("is_orbit") else spec["mode"]
    parts = [raw]
    if bearing is not None:
        parts.append(f"курс:{bearing}")
    parts.append(f"выс:{alt_val}")
    parts.append(f"скор:{spec['speed']}")
    parts.append(f"траект:{mode}")
    if dest_tag:
        parts.append(dest_tag)
    return " | ".join(parts)


async def process_parsed_event(
    pool: asyncpg.Pool,
    parsed: dict,
    channel: str,
    target_routes: dict[int, deque[tuple[float, float]]] | None = None,
    preferred_target_ids: list[int] | None = None,
    exclude_ids: set[int] | None = None,
    event_dt: datetime | None = None,
    is_edit: bool = False,
) -> tuple[str, int | None]:
    now_utc = datetime.now(timezone.utc)
    now_naive = now_utc.replace(tzinfo=None)
    evt_naive = (
        event_dt.astimezone(timezone.utc).replace(tzinfo=None)
        if (event_dt is not None and event_dt.tzinfo is not None)
        else (event_dt or now_naive)
    )

    async with pool.acquire() as conn:
        if parsed["action"] == "clear":
            scope = parsed.get("scope", "loc")
            loc = parsed["loc"]
            ttype = parsed["target_type"]
            cat_filter = CAT_TO_TYPES.get(TARGET_SPECS[ttype]["cat"]) if ttype else None

            if scope == "ids" and parsed.get("target_ids"):
                ids = [int(x) for x in parsed["target_ids"]]
                deleted = await conn.execute(
                    "DELETE FROM targets WHERE status = 'active' AND id = ANY($1::bigint[]);",
                    ids,
                )
                return f"CLEAR REPLY ({deleted})", None

            if scope == "oblast":
                if cat_filter:
                    deleted = await conn.execute(
                        "DELETE FROM targets WHERE status = 'active' AND target_type = ANY($1::text[]);",
                        cat_filter,
                    )
                else:
                    deleted = await conn.execute("DELETE FROM targets WHERE status = 'active';")
                return f"CLEAR ОБЛАСТЬ ({ttype or 'все'}) ({deleted})", None

            radius = (
                18000.0
                if scope == "city"
                else (25000.0 if (ttype and TARGET_SPECS[ttype]["cat"] == "air") else 15000.0)
            )
            if cat_filter:
                deleted = await conn.execute(
                    """
                    DELETE FROM targets
                    WHERE status = 'active'
                      AND target_type = ANY($4::text[])
                      AND ST_DWithin(
                          geom::geography,
                          ST_SetSRID(ST_MakePoint($1, $2), 4326)::geography,
                          $3
                      );
                    """,
                    loc["lon"], loc["lat"], radius, cat_filter,
                )
            else:
                deleted = await conn.execute(
                    """
                    DELETE FROM targets
                    WHERE status = 'active'
                      AND ST_DWithin(
                          geom::geography,
                          ST_SetSRID(ST_MakePoint($1, $2), 4326)::geography,
                          $3
                      );
                    """,
                    loc["lon"], loc["lat"], radius,
                )
            return f"CLEAR {loc['name']} [{ttype or 'все'}] ({deleted})", None

        ttype = parsed["target_type"]
        spec = TARGET_SPECS[ttype]
        cat = spec["cat"]
        origin = parsed["origin"]
        count = int(parsed.get("count", 1))
        ttl_min = 3 if parsed.get("short_ttl_return") else spec["ttl_min"]
        expires_naive = evt_naive + timedelta(minutes=ttl_min)

        if event_dt is not None and expires_naive <= now_naive:
            return f"HIST SKIPPED EXPIRED {ttype} @ {origin['name']}", None

        count_tag = f" x{count}" if count > 1 else ""
        tags = []
        if is_edit:
            tags.append("edit")
        if parsed.get("from_reply"):
            tags.append("reply")
        elif parsed.get("from_default_count"):
            tags.append("def")
        elif parsed.get("from_ctx"):
            tags.append("ctx")
        if parsed.get("is_orbit"):
            tags.append("орбіта")
        if parsed.get("is_return"):
            tags.append("відворот")
        if parsed.get("force_new"):
            tags.append("new")
        ctx_tag = f" ({', '.join(tags)})" if tags else ""

        match = None
        excl = exclude_ids or set()

        if not parsed.get("force_new") or is_edit:
            # 1. Для одиночного reply или редактирования поста приоритет у привязанной цели
            if preferred_target_ids and (is_edit or not parsed.get("multi_item")):
                pref_clean = [int(x) for x in preferred_target_ids if int(x) not in excl]
                if pref_clean:
                    pref_rows = await conn.fetch(
                        """
                        SELECT id, target_type, description, source_channel, seen_count, updated_at,
                               ST_Y(geom::geometry) AS prev_lat,
                               ST_X(geom::geometry) AS prev_lon,
                               ST_Distance(
                                   geom::geography,
                                   ST_SetSRID(ST_MakePoint($1, $2), 4326)::geography
                               ) AS dist_m
                        FROM targets
                        WHERE id = ANY($3::bigint[])
                          AND status = 'active'
                          AND (expires_at IS NULL OR expires_at >= (NOW() AT TIME ZONE 'UTC'))
                        ORDER BY updated_at DESC
                        LIMIT 1;
                        """,
                        origin["lon"], origin["lat"], pref_clean,
                    )
                    if pref_rows:
                        match = pref_rows[0]

            # 2. Иначе ищем ближайшую цель той же категории (с учётом прогнозной точки)
            if not match and not is_edit:
                candidates = await conn.fetch(
                    """
                    SELECT id, target_type, description, source_channel, seen_count, updated_at,
                           ST_Y(geom::geometry) AS prev_lat,
                           ST_X(geom::geometry) AS prev_lon,
                           ST_Distance(
                               geom::geography,
                               ST_SetSRID(ST_MakePoint($1, $2), 4326)::geography
                           ) AS dist_m
                    FROM targets
                    WHERE status = 'active'
                      AND (expires_at IS NULL OR expires_at >= (NOW() AT TIME ZONE 'UTC'))
                      AND updated_at >= $5::timestamp - make_interval(mins => $3)
                      AND ST_DWithin(
                          geom::geography,
                          ST_SetSRID(ST_MakePoint($1, $2), 4326)::geography,
                          $4
                      )
                    ORDER BY dist_m ASC
                    LIMIT 10;
                    """,
                    origin["lon"], origin["lat"], spec["merge_min"], float(spec["radius_m"]), evt_naive,
                )
                best_eff_m = float(spec["radius_m"]) + 1.0
                for row in candidates:
                    if int(row["id"]) in excl:
                        continue
                    existing_spec = TARGET_SPECS.get(row["target_type"])
                    if not (existing_spec and existing_spec["cat"] == cat):
                        continue
                    p_lat, p_lon = predict_target_pos(
                        float(row["prev_lat"]),
                        float(row["prev_lon"]),
                        row["description"],
                        row["updated_at"],
                        evt_naive,
                        float(existing_spec["speed"]),
                    )
                    pred_m = haversine_km(p_lat, p_lon, origin["lat"], origin["lon"]) * 1000.0
                    eff_m = min(float(row["dist_m"]), pred_m)
                    if eff_m < best_eff_m:
                        best_eff_m = eff_m
                        match = row

        if match:
            tid = int(match["id"])
            existing_spec = TARGET_SPECS.get(match["target_type"], spec)
            final_type = ttype if spec["prio"] >= existing_spec["prio"] else match["target_type"]
            ch_list = [c.strip() for c in (match["source_channel"] or "").split(",") if c.strip()]
            if channel not in ch_list:
                ch_list.append(channel)
            merged_channels = ", ".join(ch_list)

            dist_m = int(match["dist_m"])
            auto_brg = None
            if parsed["bearing"] is None and not parsed["dest"] and dist_m >= 300:
                auto_brg = calc_bearing(
                    float(match["prev_lat"]),
                    float(match["prev_lon"]),
                    origin["lat"],
                    origin["lon"],
                )

            desc = build_description(
                parsed, prev_description=match["description"], auto_bearing=auto_brg
            )
            seen_inc = 0 if is_edit else 1

            new_seen = await conn.fetchval(
                """
                UPDATE targets
                SET target_type = $1,
                    description = $2,
                    source_channel = $3,
                    location_id = $4,
                    geom = ST_SetSRID(ST_MakePoint($5, $6), 4326),
                    seen_count = seen_count + $7,
                    updated_at = $8::timestamp,
                    expires_at = $9::timestamp
                WHERE id = $10
                RETURNING seen_count;
                """,
                final_type, desc, merged_channels, origin["location_id"],
                origin["lon"], origin["lat"], seen_inc, evt_naive, expires_naive, tid,
            )

            pts_tag = ""
            if target_routes is not None:
                pts = target_routes.setdefault(tid, deque(maxlen=8))
                if not pts:
                    pts.append((float(match["prev_lat"]), float(match["prev_lon"])))
                cur_pt = (origin["lat"], origin["lon"])
                if not pts or pts[-1] != cur_pt:
                    pts.append(cur_pt)
                pts_tag = f", pts={len(pts)}"
                if len(target_routes) > 300:
                    target_routes.pop(next(iter(target_routes)), None)

            return (
                f"MERGED -> #{tid} {final_type}{count_tag}{ctx_tag} @ {origin['name']} "
                f"(seen={new_seen}{pts_tag}) [{merged_channels}] ({dist_m} м)",
                tid,
            )

        desc = build_description(parsed)
        new_id = await conn.fetchval(
            """
            INSERT INTO targets (
                target_type, description, source_channel, location_id,
                geom, status, created_at, updated_at, seen_count, expires_at
            )
            VALUES (
                $1, $2, $3, $4,
                ST_SetSRID(ST_MakePoint($5, $6), 4326),
                'active', $7::timestamp, $7::timestamp,
                1, $8::timestamp
            )
            RETURNING id;
            """,
            ttype, desc, channel, origin["location_id"],
            origin["lon"], origin["lat"], evt_naive, expires_naive,
        )
        new_tid = int(new_id)
        if target_routes is not None:
            target_routes[new_tid] = deque([(origin["lat"], origin["lon"])], maxlen=8)
        return f"NEW #{new_tid} {ttype}{count_tag}{ctx_tag} @ {origin['name']} (seen=1) [{channel}]", new_tid


async def ttl_cleanup_loop(pool: asyncpg.Pool):
    while True:
        try:
            async with pool.acquire() as conn:
                res = await conn.execute(
                    """
                    DELETE FROM targets
                    WHERE status = 'active'
                      AND expires_at IS NOT NULL
                      AND expires_at < (NOW() AT TIME ZONE 'UTC');
                    """
                )
                if res != "DELETE 0":
                    print(f"[TTL] Удалено устаревших целей: {res}", flush=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[TTL ERROR] {exc}", flush=True)
        await asyncio.sleep(30)


async def run_parser_service(pool: asyncpg.Pool, status_dict: dict[str, Any] | None = None):
    def set_status(**kwargs: Any) -> None:
        if status_dict is not None:
            status_dict.update(kwargs)

    set_status(enabled=True, state="starting", last_error=None)
    matcher_box = {"matcher": await LocationMatcher.load(pool)}
    alias_count = len(matcher_box["matcher"].exact_map)
    set_status(aliases=alias_count)
    print(f"[PARSER] Загружено алиасов/сёл/сленга: {alias_count}", flush=True)

    async def reload_matcher_loop():
        while True:
            await asyncio.sleep(MATCHER_RELOAD_SEC)
            try:
                fresh = await LocationMatcher.load(pool)
                matcher_box["matcher"] = fresh
                set_status(aliases=len(fresh.exact_map))
                print(f"[MATCHER] Обновлено алиасов из БД: {len(fresh.exact_map)}", flush=True)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[MATCHER ERROR] {exc}", flush=True)

    cleanup_task = asyncio.create_task(ttl_cleanup_loop(pool))
    reload_task = asyncio.create_task(reload_matcher_loop())

    if not API_ID or not API_HASH or not CHANNELS:
        msg = "Не заданы TG_API_ID, TG_API_HASH или TG_CHANNELS"
        print(f"[PARSER ERROR] {msg}", flush=True)
        set_status(state="config_error", last_error=msg)
        try:
            await asyncio.Event().wait()
        finally:
            cleanup_task.cancel()
            reload_task.cancel()
            await asyncio.gather(cleanup_task, reload_task, return_exceptions=True)
        return

    from telethon import TelegramClient, events
    from telethon.sessions import StringSession

    for logger_name in ("telethon.client.updates", "telethon.network"):
        tg_logger = logging.getLogger(logger_name)
        if not any(isinstance(f, _SuppressTelegramNoiseFilter) for f in tg_logger.filters):
            tg_logger.addFilter(_SuppressTelegramNoiseFilter())

    msg_text_hashes: dict[tuple[int, int], str] = {}
    msg_hash_order: deque[tuple[int, int]] = deque(maxlen=1000)
    channel_last_ctx: dict[str, tuple[str, float]] = {}
    tg_msg_cache: dict[tuple[int, int], dict[str, Any]] = {}
    tg_msg_order: deque[tuple[int, int]] = deque(maxlen=TG_MSG_CACHE_MAX)
    target_routes: dict[int, deque[tuple[float, float]]] = {}

    async def handle_message_obj(
        chat_id: int,
        msg_id: int,
        channel: str,
        raw_text: str,
        reply_to_id: int | None,
        msg_dt: datetime | None = None,
        is_edit: bool = False,
        source_tag: str = "NEW",
        fetch_reply_cb=None,
    ) -> None:
        cleaned = clean_message_text(raw_text)
        if not cleaned:
            return
        msg_key = (chat_id, msg_id)
        txt_hash = hashlib.md5(cleaned.encode("utf-8")).hexdigest()
        if msg_text_hashes.get(msg_key) == txt_hash:
            return
        if msg_key not in msg_text_hashes:
            if len(msg_hash_order) == msg_hash_order.maxlen:
                msg_text_hashes.pop(msg_hash_order.popleft(), None)
            msg_hash_order.append(msg_key)
        msg_text_hashes[msg_key] = txt_hash

        if reply_to_id and (chat_id, int(reply_to_id)) not in tg_msg_cache and fetch_reply_cb is not None:
            try:
                parent_msg = await asyncio.wait_for(fetch_reply_cb(), timeout=3.0)
                if parent_msg and getattr(parent_msg, "raw_text", None):
                    p_clean = clean_message_text(parent_msg.raw_text)
                    p_type = detect_target_type(p_clean)
                    p_orig, p_dest = _split_origin_dest(p_clean, matcher_box["matcher"])
                    cache_tg_msg(
                        tg_msg_cache,
                        tg_msg_order,
                        (chat_id, int(parent_msg.id)),
                        {
                            "type": p_type,
                            "origin": p_orig,
                            "dest": p_dest,
                            "target_ids": [],
                            "reply_to": getattr(parent_msg, "reply_to_msg_id", None),
                            "ts": time.monotonic(),
                        },
                    )
            except Exception:
                pass

        reply_ctx = (
            resolve_reply_chain(tg_msg_cache, chat_id, int(reply_to_id))
            if reply_to_id
            else {"type": None, "origin": None, "dest": None, "target_ids": []}
        )

        now_mono = time.monotonic()
        ctx = channel_last_ctx.get(channel)
        fallback_type = (
            ctx[0]
            if ctx and (now_mono - ctx[1]) <= CHANNEL_CONTEXT_TTL_SEC
            else None
        )

        parsed_events, skips = parse_message_events(
            raw_text,
            matcher_box["matcher"],
            channel_fallback_type=fallback_type,
            reply_ctx=reply_ctx,
        )

        cache_type = detect_target_type(cleaned) or reply_ctx.get("type")
        cache_orig, cache_dest = _split_origin_dest(cleaned, matcher_box["matcher"])
        if not cache_orig:
            cache_orig = reply_ctx.get("origin")

        prev_entry = tg_msg_cache.get(msg_key) or {}
        edit_tids = list(prev_entry.get("target_ids") or []) if is_edit else []
        touched_tids: list[int] = []
        used_in_msg_ids: set[int] = set()

        for parsed in parsed_events:
            try:
                pref_ids = edit_tids if is_edit else reply_ctx.get("target_ids")
                result, tid = await process_parsed_event(
                    pool,
                    parsed,
                    channel,
                    target_routes=target_routes,
                    preferred_target_ids=pref_ids,
                    exclude_ids=used_in_msg_ids,
                    event_dt=msg_dt if source_tag == "HIST" else None,
                    is_edit=is_edit,
                )
                if tid is not None:
                    touched_tids.append(tid)
                    used_in_msg_ids.add(tid)
                if parsed["action"] == "upsert":
                    cache_type = parsed["target_type"]
                    cache_orig = parsed["origin"]
                    cache_dest = parsed["dest"]
                    if not parsed.get("from_default_count"):
                        channel_last_ctx[channel] = (parsed["target_type"], time.monotonic())
                elif parsed["action"] == "clear":
                    ctype = parsed.get("target_type")
                    scope = parsed.get("scope")
                    if scope == "oblast" or (scope == "city" and not ctype):
                        if not ctype:
                            channel_last_ctx.pop(channel, None)
                        else:
                            prev = channel_last_ctx.get(channel)
                            if prev and TARGET_SPECS[prev[0]]["cat"] == TARGET_SPECS[ctype]["cat"]:
                                channel_last_ctx.pop(channel, None)
                set_status(last_event_at=datetime.now(timezone.utc).isoformat())
                print(f"[{channel}] [{source_tag}] {result}", flush=True)
            except Exception as exc:
                print(f"[DB ERROR] {exc}", flush=True)

        cache_tg_msg(
            tg_msg_cache,
            tg_msg_order,
            msg_key,
            {
                "type": cache_type,
                "origin": cache_orig,
                "dest": cache_dest,
                "target_ids": touched_tids or edit_tids,
                "reply_to": int(reply_to_id) if reply_to_id else None,
                "ts": time.monotonic(),
            },
        )

        for reason, detail, snippet in skips:
            log_skipped(channel, reason, detail, snippet)

    try:
        while True:
            client = None
            try:
                if SESSION_STRING:
                    client = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH)
                    await client.connect()
                    if not await client.is_user_authorized():
                        msg = "TG_SESSION_STRING не авторизован (создай заново через export_session.py)"
                        print(f"[PARSER ERROR] {msg}", flush=True)
                        set_status(state="auth_error", last_error=msg)
                        await asyncio.Event().wait()
                        return
                else:
                    client = TelegramClient(SESSION_NAME, API_ID, API_HASH)
                    if sys.stdin and sys.stdin.isatty():
                        await client.start()
                    else:
                        await client.connect()
                        if not await client.is_user_authorized():
                            msg = "Нет TG_SESSION_STRING и не найден авторизованный .session файл"
                            print(f"[PARSER ERROR] {msg}", flush=True)
                            set_status(state="auth_error", last_error=msg)
                            await asyncio.Event().wait()
                            return

                valid_chats = []
                connected_names = []
                for ch in CHANNELS:
                    try:
                        ent = await client.get_entity(ch)
                        valid_chats.append(ent)
                        connected_names.append(ch)
                        print(f"  ✓ Канал подключён: {ch}", flush=True)
                    except Exception as exc:
                        print(f"  ✗ Не удалось подключить {ch}: {exc}", flush=True)

                if not valid_chats:
                    msg = "Ни один канал не подключился"
                    print(f"[PARSER ERROR] {msg}", flush=True)
                    set_status(state="reconnecting", last_error=msg, channels=[])
                    await asyncio.sleep(60)
                    continue

                # Прогрев истории при старте (последние 30 постов за HISTORY_WARMUP_SEC)
                if HISTORY_WARMUP_SEC > 0:
                    now_utc = datetime.now(timezone.utc)
                    for ent, ch_name in zip(valid_chats, connected_names):
                        try:
                            hist = []
                            async for m in client.iter_messages(ent, limit=HISTORY_WARMUP_LIMIT):
                                if m and m.id and m.raw_text:
                                    hist.append(m)
                                    h_clean = clean_message_text(m.raw_text)
                                    h_orig, h_dest = _split_origin_dest(h_clean, matcher_box["matcher"])
                                    cache_tg_msg(
                                        tg_msg_cache,
                                        tg_msg_order,
                                        (int(ent.id), int(m.id)),
                                        {
                                            "type": detect_target_type(h_clean),
                                            "origin": h_orig,
                                            "dest": h_dest,
                                            "target_ids": [],
                                            "reply_to": int(m.reply_to_msg_id) if m.reply_to_msg_id else None,
                                            "ts": time.monotonic(),
                                        },
                                    )
                            for m in reversed(hist):
                                msg_dt = m.date.astimezone(timezone.utc) if m.date else now_utc
                                if (now_utc - msg_dt).total_seconds() <= HISTORY_WARMUP_SEC:
                                    await handle_message_obj(
                                        chat_id=int(ent.id),
                                        msg_id=int(m.id),
                                        channel=ch_name,
                                        raw_text=m.raw_text,
                                        reply_to_id=int(m.reply_to_msg_id) if m.reply_to_msg_id else None,
                                        msg_dt=msg_dt,
                                        is_edit=False,
                                        source_tag="HIST",
                                    )
                        except Exception as exc:
                            print(f"[HIST WARN] {ch_name}: {exc}", flush=True)

                @client.on(events.NewMessage(chats=valid_chats))
                async def new_msg_handler(event):
                    if not event.raw_text:
                        return
                    chat = await event.get_chat()
                    channel = (
                        getattr(chat, "username", None)
                        or getattr(chat, "title", None)
                        or str(event.chat_id)
                    )
                    reply_id = getattr(event.message, "reply_to_msg_id", None) if getattr(event, "message", None) else None
                    await handle_message_obj(
                        chat_id=int(event.chat_id),
                        msg_id=int(event.id),
                        channel=channel,
                        raw_text=event.raw_text,
                        reply_to_id=int(reply_id) if reply_id else None,
                        is_edit=False,
                        source_tag="NEW",
                        fetch_reply_cb=event.get_reply_message,
                    )

                @client.on(events.MessageEdited(chats=valid_chats))
                async def edit_msg_handler(event):
                    if not event.raw_text:
                        return
                    chat = await event.get_chat()
                    channel = (
                        getattr(chat, "username", None)
                        or getattr(chat, "title", None)
                        or str(event.chat_id)
                    )
                    reply_id = getattr(event.message, "reply_to_msg_id", None) if getattr(event, "message", None) else None
                    await handle_message_obj(
                        chat_id=int(event.chat_id),
                        msg_id=int(event.id),
                        channel=channel,
                        raw_text=event.raw_text,
                        reply_to_id=int(reply_id) if reply_id else None,
                        is_edit=True,
                        source_tag="EDIT",
                        fetch_reply_cb=event.get_reply_message,
                    )

                set_status(state="running", channels=connected_names, last_error=None)
                print(
                    f"[PARSER] Слушаю {len(valid_chats)} каналов 24/7 (UTC-режим)...",
                    flush=True,
                )
                await client.run_until_disconnected()

                print("[PARSER] Связь с Telegram закрыта, повтор через 30 сек...", flush=True)
                set_status(state="reconnecting")
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                err_name = type(exc).__name__
                print(f"[PARSER ERROR] {err_name}: {exc}", flush=True)
                if any(k in err_name for k in ("AuthKey", "SessionRevoked", "Unauthorized")):
                    set_status(state="auth_error", last_error=f"{err_name}: {exc}")
                    await asyncio.Event().wait()
                    return
                set_status(state="reconnecting", last_error=f"{err_name}: {exc}")
                await asyncio.sleep(30)
            finally:
                if client is not None:
                    try:
                        await client.disconnect()
                    except Exception:
                        pass
    finally:
        cleanup_task.cancel()
        reload_task.cancel()
        await asyncio.gather(cleanup_task, reload_task, return_exceptions=True)


async def run_selftest(pool: asyncpg.Pool, matcher: LocationMatcher, write_db: bool = False):
    samples = [
        ("operatyvnohlep", "🟢Відбій тривоги для міста Для області зберігається небезпека @operatyvnohlep", False),
        ("eyes_everywhere_ua", "Невстановлений БпЛА над НХ", False),
        ("eyes_everywhere_ua", "Швидкісний БпЛА висота 1500 м біля Дослідної", False),
        ("eyes_everywhere_ua", "1 шахед над Космосом, ще 2 на Бабурку", False),
        ("eyes_everywhere_ua", "Реактив з заходу курсом на Бабурку!", False),
        ("eyes_everywhere_ua", "1 реактив в районі Малокатеринівки, кружляє.", False),
        ("eyes_everywhere_ua", "Відворот на аеродром", True),
        ("eyes_everywhere_ua", "С.Бабурка", False),
        ("eyes_everywhere_ua", "1 Біленьке", False),
        ("eyes_everywhere_ua", "Повторні пуски в напрямку Комишувахи/Щасливого", False),
        ("eyes_everywhere_ua", "Відвернув на Мар’ївку", False),
        ("eyes_everywhere_ua", "Шахед біля Покровська", False),
        ("eyes_everywhere_ua", "Туди ж", True),
        ("eyes_everywhere_ua", "Над Космосом збито 1 шахед, ще 2 летять на центр", False),
        ("eyes_everywhere_ua", "Загалом по області / місту 5 цілей", False),
        ("eyes_everywhere_ua", "Внаслідок атаки є постраждалі, рятувальники ДСНС працюють", False),
    ]
    mode_lbl = "ЗАПИСЬ В БД (--test-db)" if write_db else "DRY-RUN без изменений БД"
    print(f"=== ТЕСТ ПАРСЕРА ({mode_lbl}) ===")
    ctx_map: dict[str, str] = {}
    last_reply: dict[str, dict[str, Any]] = {}
    routes: dict[int, deque[tuple[float, float]]] = {}
    for ch, msg, is_reply in samples:
        r_ctx = last_reply.get(ch) if is_reply else None
        events, skips = parse_message_events(
            msg,
            matcher,
            channel_fallback_type=ctx_map.get(ch),
            reply_ctx=r_ctx,
        )
        for evt in events:
            if evt["action"] == "upsert":
                last_reply[ch] = {"type": evt["target_type"], "origin": evt["origin"], "dest": evt["dest"], "target_ids": []}
                if not evt.get("from_default_count"):
                    ctx_map[ch] = evt["target_type"]
            if write_db:
                res, _ = await process_parsed_event(pool, evt, ch, target_routes=routes)
                print(f"[{ch}] {res}")
            elif evt["action"] == "clear":
                print(f"[{ch}] CLEAR scope={evt['scope']} loc={evt['loc']['name']} type={evt['target_type'] or 'все'}")
            else:
                dest_s = f" -> {evt['dest']['name']}" if evt["dest"] else ""
                cnt_s = f" x{evt['count']}" if evt.get("count", 1) > 1 else ""
                alt_s = f" alt={evt['alt_override']}m" if evt.get("alt_override") else ""
                tags = []
                if evt.get("from_reply"):
                    tags.append("reply")
                elif evt.get("from_default_count"):
                    tags.append("def")
                elif evt.get("from_ctx"):
                    tags.append("ctx")
                if evt.get("is_orbit"):
                    tags.append("орбіта")
                if evt.get("is_return"):
                    tags.append("відворот")
                if evt.get("force_new"):
                    tags.append("new")
                tag_s = f" ({', '.join(tags)})" if tags else ""
                print(
                    f"[{ch}] UPSERT {evt['target_type']}{cnt_s}{tag_s} @ "
                    f"{evt['origin']['name']}{dest_s} (brg={evt['bearing']}{alt_s})"
                )
        for reason, detail, snippet in skips:
            log_skipped(ch, reason, detail, snippet)


async def main():
    pool = await create_db_pool(min_size=1, max_size=8)
    try:
        if "--test-db" in sys.argv:
            matcher = await LocationMatcher.load(pool)
            print(f"Загружено алиасов/сёл/сленга: {len(matcher.exact_map)}")
            await run_selftest(pool, matcher, write_db=True)
            return
        if "--test" in sys.argv:
            matcher = await LocationMatcher.load(pool)
            print(f"Загружено алиасов/сёл/сленга: {len(matcher.exact_map)}")
            await run_selftest(pool, matcher, write_db=False)
            return

        await run_parser_service(pool)
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
