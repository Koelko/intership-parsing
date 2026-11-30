import logging, asyncio, os
import curl_cffi, yaml, copy
from typing import Any
from models import Vacancy
from database import VacancyRespository
from dotenv import load_dotenv
from tenacity import retry, stop_after_attempt, retry_if_exception_type
from error import RetryableError, retry_wait
from pydantic import ValidationError
load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@retry(stop=stop_after_attempt(5), retry=retry_if_exception_type((RetryableError)), wait=retry_wait)
async def api_requests(session, method, url, payload):
    if method == "GET":
        response = await session.get(url, params=payload)
    elif method == "POST":
        response = await session.post(url, json=payload)
    logger.info(f"Page {url}: {response.status_code}")
    if response.status_code in (429, 500, 502, 503, 504):
        raise RetryableError(response=response)
    if response.status_code >= 400:
        logger.error(f"Error {response.status_code} from {url}: {response.text}")
    response.raise_for_status()
    data = response.json()
    return data

async def fetch_all(source_config: dict):
    all_items = []
    headers = source_config["headers"]
    payload = source_config["payload"]
    mapping = source_config.get("mapping")
    cookie = source_config.get("cookie_env")
    if cookie and (cookie_val := os.getenv(cookie)): headers["cookie"] = cookie_val
    payload = copy.deepcopy(payload)
    paging = source_config.get("paging")
    async with curl_cffi.AsyncSession(headers=headers, impersonate=source_config.get("impersonate"), verify=source_config.get("verify", True)) as client:
        if warmup_url := source_config.get("warmup_url"): await client.get(warmup_url)
        method = source_config.get("method", "POST").upper()
        while True:
            data = await api_requests(client, method, source_config["url"], payload)
            items = extract_field(data, mapping["items_key"]) or []
            if not items:
                break
            all_items.extend(items)
            total = int(extract_field(data, mapping["total_key"]) or 0)
            if not paging or (len(all_items) >= int(total)):
                break
            increment_field(payload, paging["field"], paging["step"])
            await asyncio.sleep(0.5)
    logger.info(len(all_items))
    return all_items

def increment_field(data: dict, path: str, step: int) -> None:
    parts = path.split(".")
    current = data
    for part in parts[:-1]:
        current = current[part]
    current[parts[-1]] += step

def extract_field(items: dict, path: str) -> Any:
    parts = path.split(".")
    current = items
    for part in parts:
        current = current.get(part) if isinstance(current, dict) else None
    return current

def normalize_vacancy(items: list[dict], source_config: dict) -> list[Vacancy]:
    mapping = source_config["mapping"]
    fields = mapping.get("fields")
    url_template = mapping.get("url_template")
    value_maps = mapping.get("value_maps", {})
    result: list[Vacancy] = []
    for item in items:
        vacancy_data = {"source": source_config["name"]}
        for target_fields, source_path in fields.items():
            val = extract_field(item, source_path)
            if target_fields == "work_formats" and isinstance(val, str):
                val = [val] if val else []
            if target_fields in value_maps and val is not None:
                f_map = value_maps[target_fields]
                if isinstance(val, list):
                    val = [f_map.get(v, v) for v in val]
                else:
                    val = f_map.get(val, val)
            if target_fields == "city" and isinstance(val, list):
                val = ", ".join(val) if val else None
            vacancy_data[target_fields] = val
        if url_template:
            real_url = url_template.format(**item)
            vacancy_data["url"] = real_url
        if vacancy_data.get("external_id") is not None:
            vacancy_data["external_id"] = str(vacancy_data["external_id"])
        try:
            vacancy = Vacancy(**vacancy_data)
            result.append(vacancy)
        except ValidationError as e:
            logger.error(e)
    return result 

async def main():
    repo = VacancyRespository()
    await repo.init_db()
    try:
        with open("config/sources.yaml", encoding="utf-8") as f:
            params = yaml.safe_load(f)
        all_vacancies = []
        for source in params["sources"]:
            result = await fetch_all(source)
            vacancies = normalize_vacancy(result, source)
            all_vacancies.extend(vacancies)
        new_vacancies = await repo.save_new_vacancies(all_vacancies)
        logger.info(f"Всего собрано: {len(all_vacancies)}, новых сохранено: {len(new_vacancies)}")
    finally:
        await repo.close()
asyncio.run(main())