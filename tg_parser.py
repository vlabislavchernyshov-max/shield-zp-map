import asyncio
from collections import deque
from datetime import datetime, timezone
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

_default_channels = [
    "eyes_everywhere_ua",
    "gnilayachereha",
    "operatyvnohlep",
    "ukraine_3CY_HUB",
]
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

LOG_SKIPPED_TO_CONSOLE = True
LOG_SKIPPED_FILE = BASE_DIR / "skipped_posts.log"
LOG_NO_TYPE_WITH_LOC = True
LOG_NO_TYPE_GENERIC = False
MATCHER_RELOAD_SEC = 1800
CHANNEL_CONTEXT_TTL_SEC = 1200
DEFAULT_COUNT_TYPE = os.getenv("DEFAULT_COUNT_TYPE", "Невідомий БпЛА").strip()

APOSTROPHES = str.maketrans({"’": "'", "`": "'", "ʼ": "'", "‘": "'", "ˈ": "'"})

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
        r"(?:\bреактивн\w*\s+(?:бпла|шахед\w*|геран\w*|дрон\w*|мопед\w*|ціл\w*|цел\w*)|"
        r"\bреактив(?:и|ів|а|у|ом|ами|ах|ов|ы|ых|чик\w*|н(?:ий|ій|е|є|і|а|ої|у|ою|ого|ому|им|их|іх|ый|ое|ые|ая|ой|ую|ым|ых))?\b"
        r"(?!\s+(?:артил|систем|залп|снаряд|вогн|огн|рсзв|рсзо|міномет|миномет|авіац|авиац|літак|самолет|двигун|двигател|бомб|ракет|удар|постріл|выстрел|пуск|обстріл|обстрел|режим|тяг|струм|палив|топлив))|"
        r"\bshahed[\s-]?238\b|\bгерань[\s-]?[34]\b|\bджет[\s-]?бпла\b)",
    ),
    ("FPV-дрон", r"\b(?:fpv|фпв)\b"),
    ("Ланцет", r"\b(?:ланцет\w*|lancet)\b"),
    ("БпЛА Молнія", r"\b(?:молн(?:і[яїюєю]|и[яию]|ией)|molniya)\b"),
    ("Бандероль", r"\bбандерол\w*\b"),
    (
        "Розвідувальний БпЛА",
        r"\b(?:розвід\w*|развед\w*|орлан\w*|orlan|zala|зала|supercam|суперкам|крил[оа]|крыл[оа])\b",
    ),
    ("Шахед", r"\b(?:шахед\w*|shahed\w*|геран[ьіиюї]\w*|мопед\w*)\b"),
    (
        "Балістика",
        r"\b(?:баліст\w*|баллист\w*|іскандер\w*|искандер\w*|кинджал\w*|кинжал\w*|"
        r"с[\s-]?300|с[\s-]?400|швидкісн\w*|скоростн\w*)\b",
    ),
    ("КАБ", r"\b(?:каб(?:а|и|ів|у|ом|ами|ов|ы|ах)?|фаб(?:и|ів|ом|ами|ы|ов)?|умпк|авіабомб\w*|авиабомб\w*)\b"),
    ("РСЗВ", r"\b(?:рсзв|рсзо|град(?:и|ів|ами|ы|ов)?|ураган\w*|смерч\w*|торнадо)\b"),
    ("Артилерія", r"\b(?:артил\w*|арт(?:а|и|у|ою|ею|ой)|міномет\w*|миномет\w*|ствольн\w*|снаряд\w*)\b"),
    (
        "Ракета",
        r"\b(?:ракет\w*|крилат\w*|крылат\w*|[хx][\s-]?(?:59|69|101|22|31|35)|калібр\w*|калибр\w*|кр)\b",
    ),
    (
        "Авіація",
        r"\b(?:авіац\w*|авиац\w*|літак\w*|самолет\w*|сушк[аиу]?|м[іи]г[\s-]?(?:29|31)|"
        r"тактичн\w*\s+авіац\w*|тактическ\w*\s+авиац\w*|пуск[иі]?\s+каб|зліт|вылет|виліт)\b",
    ),
    ("Невідомий БпЛА", r"\b(?:бпла|uav|дрон\w*|бпа|ударн\w*\s+бпл?а)\b"),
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

CLEAR_RE = re.compile(
    r"(?:відбій|отбой|локаційно\s+чисто|локационно\s+чисто|не\s+фіксуєт\w*|не\s+фиксирует\w*|"
    r"\bзбит[оаі]?\b|\bсбит[оаы]?\b|\bмінус\b|\bминус\b|припинив\s+існування|"
    r"прекратил\s+существование|впав\s+у\s+полі|упал\s+в\s+поле|подавлен\w*|приглушен\w*)",
    re.IGNORECASE,
)

OFFICIAL_CLEAR_RE = re.compile(r"(?:відбій|отбой)", re.IGNORECASE)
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

COUNT_LOC_RE = re.compile(r"^\s*\d{1,2}\s+[a-zа-яіїєґ]", re.IGNORECASE)

CONTINUATION_HINT_RE = re.compile(
    r"(?:\b(?:курсом|курс|заверта\w*|поверта\w*|розверта\w*|розворот\w*|"
    r"відвер\w*|отвер\w*|знову|снова|повз|мимо|повтор\w*|пуск\w*|"
    r"далі|дальше|далее|переліт\w*|перелет\w*|підліт\w*|подлет\w*|кружля\w*|"
    r"пряму\w*|летит\w*|летять|рухаєт\w*|рухаються|движет\w*|заход\w*|виход\w*|"
    r"проліт\w*|пролет\w*|аеродром\w*|"
    r"напрям\w*|направлен\w*|в\s+бік|у\s+бік|в\s+сторону|у\s+сторону|"
    r"вектор|над|біля|возле|поряд|поруч)\b|"
    r"^(?:на|до|в|у|к)\s+|^\d{1,2}\s+[a-zа-яіїєґ]|→|->|=>)",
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
    t = str(text or "").lower().translate(APOSTROPHES)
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


def calc_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    dlon = (lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    dlat = lat2 - lat1
    return int((math.degrees(math.atan2(dlon, dlat)) + 360) % 360)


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
            if len(tokens) == 1 and len(anorm) >= 5:
                for st in generate_stems(anorm):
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
        used = set()
        i = 0
        while i < len(tokens):
            matched = None
            matched_len = 0
            for n in range(min(self.max_ngram, len(tokens) - i), 0, -1):
                phrase = " ".join(tokens[i : i + n])
                if phrase in self.exact_map:
                    matched = self.exact_map[phrase]
                    matched_len = n
                    break
            if not matched and len(tokens[i]) >= 5:
                for st in generate_stems(tokens[i]):
                    if st in self.stem_map:
                        matched = self.stem_map[st]
                        matched_len = 1
                        break

            if matched and matched_len == 1 and self._is_directional_phrase(tokens, i):
                matched = None

            if matched:
                if matched["location_id"] not in used:
                    found.append(matched)
                    used.add(matched["location_id"])
                i += matched_len
            else:
                i += 1
        return found


def detect_target_type(text: str) -> str | None:
    low = text.lower()
    for tname, pattern in TYPE_RULES:
        if re.search(pattern, low, re.IGNORECASE):
            return tname
    return None


def detect_bearing(text: str) -> int | None:
    low = text.lower()
    for pattern, deg in COMPASS_WORDS:
        if re.search(pattern, low, re.IGNORECASE):
            return deg
    return None


def _split_origin_dest(text: str, matcher: LocationMatcher) -> tuple[dict | None, dict | None]:
    m_dir = STRONG_DIR_SPLIT_RE.search(text)
    if m_dir:
        before_locs = matcher.find_all(text[: m_dir.start()])
        after_locs = matcher.find_all(text[m_dir.end() :])
        if before_locs and after_locs:
            origin = before_locs[0]
            dest = after_locs[0] if after_locs[0]["location_id"] != origin["location_id"] else None
            return origin, dest
        if before_locs:
            return before_locs[0], None
        if after_locs:
            return after_locs[0], None

    for m_weak in WEAK_DIR_SPLIT_RE.finditer(text):
        before_locs = matcher.find_all(text[: m_weak.start()])
        after_locs = matcher.find_all(text[m_weak.end() :])
        if before_locs and after_locs:
            origin = before_locs[0]
            dest = after_locs[0] if after_locs[0]["location_id"] != origin["location_id"] else None
            return origin, dest

    locs = matcher.find_all(text)
    if not locs:
        return None, None
    origin = locs[0]
    dest = locs[1] if len(locs) > 1 and locs[1]["location_id"] != origin["location_id"] else None
    return origin, dest


def _try_parse_clear(text: str, matcher: LocationMatcher) -> tuple[dict | None, tuple[str, str] | None]:
    if not CLEAR_RE.search(text):
        return None, None

    is_official = bool(OFFICIAL_CLEAR_RE.search(text))
    ttype = detect_target_type(text)
    locs = matcher.find_all(text)

    if is_official:
        if CITY_ONLY_KEEP_OBLAST_RE.search(text):
            return {"action": "clear", "scope": "city", "loc": ZP_CITY, "target_type": ttype}, None
        if locs:
            return {"action": "clear", "scope": "loc", "loc": locs[0], "target_type": ttype}, None
        if CITY_WORD_RE.search(text):
            return {"action": "clear", "scope": "city", "loc": ZP_CITY, "target_type": ttype}, None
        if OBLAST_WORD_RE.search(text):
            return {"action": "clear", "scope": "oblast", "loc": ZP_CITY, "target_type": ttype}, None
        return None, ("CLEAR_NO_LOC", ttype or "відбій без локації")

    if ACTIVE_THREAT_HINT_RE.search(text):
        return None, None

    if locs:
        return {"action": "clear", "scope": "loc", "loc": locs[0], "target_type": ttype}, None
    if re.search(r"локаційно\s+чисто|локационно\s+чисто", text, re.IGNORECASE):
        if CITY_WORD_RE.search(text):
            return {"action": "clear", "scope": "city", "loc": ZP_CITY, "target_type": ttype}, None
        if OBLAST_WORD_RE.search(text):
            return {"action": "clear", "scope": "oblast", "loc": ZP_CITY, "target_type": ttype}, None
    return None, ("CLEAR_NO_LOC", ttype or "без типа")


def _parse_single_upsert(
    text: str,
    matcher: LocationMatcher,
    fallback_type: str | None = None,
    from_channel_ctx: bool = False,
    from_default_count: bool = False,
) -> tuple[dict | None, tuple[str, str] | None]:
    explicit_type = detect_target_type(text)
    ttype = explicit_type or fallback_type
    if not ttype:
        locs = matcher.find_all(text)
        if locs and LOG_NO_TYPE_WITH_LOC:
            return None, ("NO_TYPE_LOC", f"локация='{locs[0]['name']}'")
        if LOG_NO_TYPE_GENERIC:
            return None, ("NO_TYPE", "")
        return None, None

    origin, dest = _split_origin_dest(text, matcher)
    if not origin:
        if from_channel_ctx and not explicit_type:
            return None, None
        return None, ("NO_LOC", ttype)

    bearing = detect_bearing(text)
    if dest:
        bearing = calc_bearing(origin["lat"], origin["lon"], dest["lat"], dest["lon"])

    return {
        "action": "upsert",
        "target_type": ttype,
        "origin": origin,
        "dest": dest,
        "bearing": bearing,
        "raw": re.sub(r"\s+", " ", text).strip()[:160],
        "from_ctx": bool(from_channel_ctx and not explicit_type),
        "from_default_count": bool(from_default_count and not explicit_type),
    }, None


def parse_message_events(
    text: str,
    matcher: LocationMatcher,
    channel_fallback_type: str | None = None,
) -> tuple[list[dict], list[tuple[str, str, str]]]:
    cleaned = clean_message_text(text)
    if not cleaned or len(cleaned) < 4:
        return [], []

    m_noise = NOISE_RE.search(cleaned)
    if m_noise:
        ttype = detect_target_type(cleaned)
        locs = matcher.find_all(cleaned)
        if ttype or locs:
            loc_str = f" @ {locs[0]['name']}" if locs else ""
            return [], [("NOISE", f"слово='{m_noise.group(0)}', {ttype or '-'}{loc_str}", cleaned)]
        return [], []

    clear_evt, clear_skip = _try_parse_clear(cleaned, matcher)
    if clear_evt:
        return [clear_evt], []
    if clear_skip and len(cleaned.splitlines()) == 1:
        return [], [(clear_skip[0], clear_skip[1], cleaned)]

    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    events: list[dict] = []
    skips: list[tuple[str, str, str]] = []
    short_multiline_track = len(lines) <= 4 and all(len(ln.split()) <= 5 for ln in lines)
    carried_type: str | None = channel_fallback_type if short_multiline_track else None
    pending_header_skip: tuple[str, str, str] | None = None

    if len(lines) > 1:
        for ln in lines:
            ln_clear, ln_clear_skip = _try_parse_clear(ln, matcher)
            if ln_clear:
                if pending_header_skip:
                    skips.append(pending_header_skip)
                    pending_header_skip = None
                events.append(ln_clear)
                continue
            if ln_clear_skip:
                if pending_header_skip:
                    skips.append(pending_header_skip)
                    pending_header_skip = None
                skips.append((ln_clear_skip[0], ln_clear_skip[1], ln))
                continue

            explicit_t = detect_target_type(ln)
            ln_fallback = carried_type
            ln_from_def = False
            if (
                not explicit_t
                and not ln_fallback
                and DEFAULT_COUNT_TYPE in TARGET_SPECS
                and COUNT_LOC_RE.search(ln)
                and len(ln.split()) <= 5
                and matcher.find_all(ln)
            ):
                ln_fallback = DEFAULT_COUNT_TYPE
                ln_from_def = True

            evt, skip = _parse_single_upsert(
                ln,
                matcher,
                fallback_type=ln_fallback,
                from_channel_ctx=bool(ln_fallback and not explicit_t),
                from_default_count=ln_from_def,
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
                pending_header_skip = (skip[0], skip[1], ln)
                carried_type = explicit_t
            elif skip:
                skips.append((skip[0], skip[1], ln))

        if pending_header_skip:
            skips.append(pending_header_skip)
        if events:
            return events, skips

    is_short_loc_ping = bool(
        channel_fallback_type
        and len(cleaned.split()) <= 5
        and len(cleaned) <= 60
        and matcher.find_all(cleaned)
    )
    use_ctx = bool(
        channel_fallback_type
        and (CONTINUATION_HINT_RE.search(cleaned) or is_short_loc_ping)
    )
    fallback_t = channel_fallback_type if use_ctx else None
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
        from_channel_ctx=bool(use_ctx or from_default_count),
        from_default_count=from_default_count,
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


def build_description(parsed: dict, prev_description: str | None = None) -> str:
    spec = TARGET_SPECS[parsed["target_type"]]
    bearing = parsed["bearing"]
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

    parts = [parsed["raw"]]
    if bearing is not None:
        parts.append(f"курс:{bearing}")
    parts.append(f"выс:{spec['alt']}")
    parts.append(f"скор:{spec['speed']}")
    parts.append(f"траект:{spec['mode']}")
    if dest_tag:
        parts.append(dest_tag)
    return " | ".join(parts)


async def process_parsed_event(pool: asyncpg.Pool, parsed: dict, channel: str) -> str:
    async with pool.acquire() as conn:
        if parsed["action"] == "clear":
            scope = parsed.get("scope", "loc")
            loc = parsed["loc"]
            ttype = parsed["target_type"]
            cat_filter = CAT_TO_TYPES.get(TARGET_SPECS[ttype]["cat"]) if ttype else None

            if scope == "oblast":
                if cat_filter:
                    deleted = await conn.execute(
                        "DELETE FROM targets WHERE status = 'active' AND target_type = ANY($1::text[]);",
                        cat_filter,
                    )
                else:
                    deleted = await conn.execute("DELETE FROM targets WHERE status = 'active';")
                return f"CLEAR ОБЛАСТЬ ({ttype or 'все'}) ({deleted})"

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
            return f"CLEAR {loc['name']} [{ttype or 'все'}] ({deleted})"

        ttype = parsed["target_type"]
        spec = TARGET_SPECS[ttype]
        cat = spec["cat"]
        origin = parsed["origin"]
        ctx_tag = (
            " (def)"
            if parsed.get("from_default_count")
            else (" (ctx)" if parsed.get("from_ctx") else "")
        )

        candidates = await conn.fetch(
            """
            SELECT id, target_type, description, source_channel, seen_count,
                   ST_Distance(
                       geom::geography,
                       ST_SetSRID(ST_MakePoint($1, $2), 4326)::geography
                   ) AS dist_m
            FROM targets
            WHERE status = 'active'
              AND (expires_at IS NULL OR expires_at >= (NOW() AT TIME ZONE 'UTC'))
              AND updated_at >= (NOW() AT TIME ZONE 'UTC') - make_interval(mins => $3)
              AND ST_DWithin(
                  geom::geography,
                  ST_SetSRID(ST_MakePoint($1, $2), 4326)::geography,
                  $4
              )
            ORDER BY dist_m ASC
            LIMIT 8;
            """,
            origin["lon"], origin["lat"], spec["merge_min"], float(spec["radius_m"]),
        )

        match = None
        for row in candidates:
            existing_spec = TARGET_SPECS.get(row["target_type"])
            if existing_spec and existing_spec["cat"] == cat:
                match = row
                break

        if match:
            existing_spec = TARGET_SPECS[match["target_type"]]
            final_type = ttype if spec["prio"] >= existing_spec["prio"] else match["target_type"]
            ch_list = [c.strip() for c in (match["source_channel"] or "").split(",") if c.strip()]
            if channel not in ch_list:
                ch_list.append(channel)
            merged_channels = ", ".join(ch_list)
            desc = build_description(parsed, prev_description=match["description"])

            new_seen = await conn.fetchval(
                """
                UPDATE targets
                SET target_type = $1,
                    description = $2,
                    source_channel = $3,
                    location_id = $4,
                    geom = ST_SetSRID(ST_MakePoint($5, $6), 4326),
                    seen_count = seen_count + 1,
                    updated_at = (NOW() AT TIME ZONE 'UTC'),
                    expires_at = (NOW() AT TIME ZONE 'UTC') + make_interval(mins => $7)
                WHERE id = $8
                RETURNING seen_count;
                """,
                final_type, desc, merged_channels, origin["location_id"],
                origin["lon"], origin["lat"], spec["ttl_min"], match["id"],
            )
            return (
                f"MERGED -> #{match['id']} {final_type}{ctx_tag} @ {origin['name']} "
                f"(seen={new_seen}) [{merged_channels}] ({int(match['dist_m'])} м)"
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
                'active', (NOW() AT TIME ZONE 'UTC'), (NOW() AT TIME ZONE 'UTC'),
                1, (NOW() AT TIME ZONE 'UTC') + make_interval(mins => $7)
            )
            RETURNING id;
            """,
            ttype, desc, channel, origin["location_id"],
            origin["lon"], origin["lat"], spec["ttl_min"],
        )
        return f"NEW #{new_id} {ttype}{ctx_tag} @ {origin['name']} (seen=1) [{channel}]"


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

    seen_msg_keys: set[tuple[int, int]] = set()
    seen_msg_order: deque[tuple[int, int]] = deque(maxlen=500)
    channel_last_ctx: dict[str, tuple[str, float]] = {}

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

                @client.on(events.NewMessage(chats=valid_chats))
                async def handler(event):
                    msg_key = (int(event.chat_id), int(event.id))
                    if msg_key in seen_msg_keys:
                        return
                    if len(seen_msg_order) == seen_msg_order.maxlen:
                        old = seen_msg_order.popleft()
                        seen_msg_keys.discard(old)
                    seen_msg_order.append(msg_key)
                    seen_msg_keys.add(msg_key)

                    text = event.raw_text or ""
                    if not text:
                        return
                    chat = await event.get_chat()
                    channel = (
                        getattr(chat, "username", None)
                        or getattr(chat, "title", None)
                        or str(event.chat_id)
                    )

                    now_mono = time.monotonic()
                    ctx = channel_last_ctx.get(channel)
                    fallback_type = (
                        ctx[0]
                        if ctx and (now_mono - ctx[1]) <= CHANNEL_CONTEXT_TTL_SEC
                        else None
                    )

                    parsed_events, skips = parse_message_events(
                        text,
                        matcher_box["matcher"],
                        channel_fallback_type=fallback_type,
                    )
                    for parsed in parsed_events:
                        try:
                            result = await process_parsed_event(pool, parsed, channel)
                            if parsed["action"] == "upsert" and not parsed.get("from_default_count"):
                                channel_last_ctx[channel] = (
                                    parsed["target_type"],
                                    time.monotonic(),
                                )
                            elif parsed["action"] == "clear":
                                ctype = parsed.get("target_type")
                                scope = parsed.get("scope")
                                if scope == "oblast" or (scope == "city" and not ctype):
                                    if not ctype:
                                        channel_last_ctx.pop(channel, None)
                                    else:
                                        prev = channel_last_ctx.get(channel)
                                        if (
                                            prev
                                            and TARGET_SPECS[prev[0]]["cat"]
                                            == TARGET_SPECS[ctype]["cat"]
                                        ):
                                            channel_last_ctx.pop(channel, None)
                            set_status(last_event_at=datetime.now(timezone.utc).isoformat())
                            print(f"[{channel}] {result}", flush=True)
                        except Exception as exc:
                            print(f"[DB ERROR] {exc}", flush=True)
                    for reason, detail, snippet in skips:
                        log_skipped(channel, reason, detail, snippet)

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
        ("operatyvnohlep", "🟢Відбій тривоги для міста Для області зберігається небезпека @operatyvnohlep"),
        ("eyes_everywhere_ua", "1 Долинське"),
        ("eyes_everywhere_ua", "На Космосі шахед летить на Піски\nПідписуйся на канал | Донат на ППО"),
        ("eyes_everywhere_ua", "1 Червонодніпровка"),
        ("eyes_everywhere_ua", "Біленьке"),
        ("eyes_everywhere_ua", "Далі на Острів"),
        ("eyes_everywhere_ua", "Відвернув на Мар’ївку"),
        ("eyes_everywhere_ua", "Реактив з заходу курсом на Бабурку!"),
        ("eyes_everywhere_ua", "Повторні пуски в напрямку Комишувахи/Щасливого"),
        ("eyes_everywhere_ua", "Завертає до Калинівки"),
        ("eyes_everywhere_ua", "По західному перетині курс північний"),
        ("eyes_everywhere_ua", "1 реактив в районі Малокатеринівки, кружляє."),
        ("eyes_everywhere_ua", "Третій підлітає по ТОТ в бік Василівки зі сходу"),
        ("eyes_everywhere_ua", "1 реактив Лисогірка"),
        ("eyes_everywhere_ua", "1 реактив Кам'янське"),
        ("eyes_everywhere_ua", "Реактивний на Михайло-Лукашеве"),
        ("gnilayachereha", "БпЛА в районі Пісків"),
        ("eyes_everywhere_ua", "Поточна обстановка:\n• Су-34 біля Мелітополя\n• Над Оріховом накрило артою"),
        ("chan_c", "Над Космосом збито 1 шахед, ще 2 летять на центр"),
        ("chan_d", "Внаслідок атаки є постраждалі, рятувальники ДСНС працюють"),
        ("chan_e", "Шахед біля НевідомогоСела123"),
        ("chan_f", "Збито шахед біля Дослідної, локаційно чисто"),
    ]
    mode_lbl = "ЗАПИСЬ В БД (--test-db)" if write_db else "DRY-RUN без изменений БД"
    print(f"=== ТЕСТ ПАРСЕРА ({mode_lbl}) ===")
    ctx_map: dict[str, str] = {}
    for ch, msg in samples:
        events, skips = parse_message_events(
            msg,
            matcher,
            channel_fallback_type=ctx_map.get(ch),
        )
        for evt in events:
            if evt["action"] == "upsert" and not evt.get("from_default_count"):
                ctx_map[ch] = evt["target_type"]
            if write_db:
                res = await process_parsed_event(pool, evt, ch)
                print(f"[{ch}] {res}")
            elif evt["action"] == "clear":
                print(f"[{ch}] CLEAR scope={evt['scope']} loc={evt['loc']['name']} type={evt['target_type'] or 'все'}")
            else:
                dest_s = f" -> {evt['dest']['name']}" if evt["dest"] else ""
                ctx_s = (
                    " (def)"
                    if evt.get("from_default_count")
                    else (" (ctx)" if evt.get("from_ctx") else "")
                )
                print(f"[{ch}] UPSERT {evt['target_type']}{ctx_s} @ {evt['origin']['name']}{dest_s} (brg={evt['bearing']})")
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
