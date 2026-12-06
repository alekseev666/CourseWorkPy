"""HTTP-интерфейс для работы с текстом и схемами Маркова"""

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.help import HELP
from core.markov import count_rule_uses, restore_steps, run_with_steps
from core.schemes import SCHEMES, encode_part, parse_scheme, read_scheme, validate_document
from storage.app_log import configure_logging, log
from storage.scheme_files import checked_file, write_scheme

try:
    import psycopg
    from storage.database import Database
except ImportError:
    psycopg = None
    Database = None

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("NAM_DATA_DIR", ROOT.parent / "data"))
try:
    DATA.mkdir(parents=True, exist_ok=True)
except OSError as error:
    raise RuntimeError("Не удалось создать папку данных") from error
LOG_PATH = configure_logging(DATA)
app = FastAPI(title="Алгорифмы Маркова")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


class RunInput(BaseModel):
    """Исходный текст и схема для одного запуска"""

    source: str = Field(max_length=100_000)
    rules: str = Field(max_length=20_000)
    name: str = Field(default="Свои правила", max_length=200)


class SchemeInput(BaseModel):
    """Новая версия схемы и содержимое до редактирования"""

    document: dict
    previous: dict | None = None


def error_response(status, message):
    """Возвращает понятное сообщение вместо технических подробностей"""
    return JSONResponse(status_code=status, content={"detail": message})


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    """Обрабатывает ошибки формата запроса"""
    log.warning("Некорректные данные запроса")
    return error_response(422, "Проверьте поля и размер введённых данных")


@app.exception_handler(ValueError)
async def value_error(request: Request, error: ValueError):
    """Показывает ошибку правил или содержимого файла"""
    log.warning("Некорректные данные или конфликт версии файла")
    # Ошибки разбора JSON могут содержать лишние технические подробности
    if isinstance(error, UnicodeError):
        return error_response(400, "Файл должен быть в кодировке UTF-8")
    return error_response(400, "Некорректный JSON" if type(error).__name__ == "JSONDecodeError" else str(error).rstrip("."))


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, error: StarletteHTTPException):
    """Заменяет стандартные ошибки маршрутов русскими сообщениями"""
    detail = {"Not Found": "Страница не найдена", "Method Not Allowed": "Действие недоступно"}.get(str(error.detail), str(error.detail))
    return error_response(error.status_code, detail.rstrip("."))


@app.exception_handler(OSError)
async def file_error(request: Request, error: OSError):
    """Обрабатывает ошибки файловой системы без вывода путей"""
    log.error("Ошибка файла, errno=%s", error.errno)
    return error_response(500, "Не удалось прочитать или записать файл")


@app.exception_handler(Exception)
async def unexpected_error(request: Request, error: Exception):
    """Перехватывает неожиданные ошибки на границе API"""
    log.error("Ошибка веб-приложения: %s", type(error).__name__)
    return error_response(500, "Внутренняя ошибка приложения")


def db_call(operation, *args):
    """Выполняет запрос к PostgreSQL с обработкой недоступности базы"""
    if Database is None:
        log.error("Драйвер PostgreSQL не установлен")
        raise HTTPException(503, "Драйвер PostgreSQL не установлен")
    try:
        return getattr(Database(), operation)(*args)
    except (psycopg.Error, OSError) as error:
        log.error("PostgreSQL: %s, %s", operation, type(error).__name__)
        raise HTTPException(503, "Не удалось подключиться к PostgreSQL") from error


def scheme_path(name):
    """Разрешает работать только с JSON-файлами в папке данных"""
    if not name or len(name) > 120 or name.strip() != name or any(c in name for c in '/\\:*?"<>|\x00') or any(ord(c) < 32 for c in name) or name in (".", ".."):
        raise ValueError("Недопустимое имя схемы")
    path = DATA / (name + ".json")
    if path.is_symlink():
        raise ValueError("Недопустимый файл схемы")
    return path


def pack_run(name, source, rules, result, history, reason):
    """Передаёт историю компактно, без копии текста для каждого шага"""
    return {"name": name, "source": source, "rules": rules, "result": result,
            "reason": reason, "scheme": history.rules, "numbers": history.numbers,
            "positions": history.positions, "counts": count_rule_uses(history.rules, history)}


@app.get("/", include_in_schema=False)
def index():
    """Открывает страницу редактора"""
    return FileResponse(ROOT / "index.html")


@app.get("/api/help")
def help_text():
    """Возвращает общую справку"""
    return {"text": HELP}


@app.get("/api/schemes")
def list_schemes():
    """Возвращает готовые схемы и имена пользовательских файлов"""
    examples = [{"name": name, "rules": [f"{encode_part(a)}={encode_part(b)}" for a, b in rules]}
                for name, rules in SCHEMES.values()]
    return {"examples": examples, "saved": sorted(p.stem for p in DATA.glob("*.json") if p.is_file() and not p.is_symlink())}


@app.get("/api/schemes/{name}")
def get_scheme(name: str):
    """Читает выбранную пользовательскую схему"""
    path = scheme_path(name)
    if not path.is_file():
        raise HTTPException(404, "Схема не найдена")
    return read_scheme(path)


@app.put("/api/schemes/{name}")
def save_scheme(name: str, data: SchemeInput):
    """Сохраняет схему с проверкой конфликтов редактирования"""
    path = scheme_path(name)
    validate_document(data.document)
    # Проверка существования выполняется под общей блокировкой
    if data.previous is None:
        with checked_file(path, None):
            if path.exists():
                raise HTTPException(409, "Схема с таким именем уже существует")
            # Запись уже защищена блокировкой, повторно её не захватываем
            write_scheme(path, data.document, locked=True)
    else:
        write_scheme(path, data.document, data.previous)
    log.info("Схема сохранена в JSON")
    return data.document


@app.delete("/api/schemes/{name}")
def delete_scheme(name: str, data: SchemeInput):
    """Удаляет схему только если она не изменилась после открытия"""
    path = scheme_path(name)
    with checked_file(path, data.document):
        path.unlink()
    log.info("Схема удалена")
    return {"deleted": True}


@app.post("/api/validate")
def check_scheme(data: SchemeInput):
    """Проверяет импортируемый или экспортируемый JSON"""
    return validate_document(data.document)


@app.post("/api/run")
def run(data: RunInput):
    """Выполняет общий алгорифм и сохраняет историю запуска"""
    scheme = parse_scheme(data.rules)
    result, history, reason = run_with_steps(data.source, scheme)
    response = pack_run(data.name, data.source, data.rules, result, history, reason)
    log.info("Обработка завершена: шагов=%d, остановка=%s", len(history), reason)
    try:
        response["id"] = db_call("save_run", data.name, data.source, data.rules, result, history.numbers, reason)
    except HTTPException:
        # Ошибка базы не должна лишать пользователя результата
        response["warning"] = "Результат получен, но запуск не сохранён в PostgreSQL"
    return response


@app.get("/api/history")
def list_history():
    """Возвращает список сохранённых запусков"""
    return [{"id": i, "date": date, "name": name, "steps": steps, "reason": reason}
            for i, date, name, steps, reason in db_call("list_runs")]


@app.get("/api/history/{run_id}")
def get_history(run_id: int):
    """Восстанавливает историю по номерам правил из базы"""
    record = db_call("load_run", run_id)
    if not record:
        raise HTTPException(404, "Запуск не найден")
    name, document, numbers, reason = record
    try:
        scheme = parse_scheme(document["rules"])
        history = restore_steps(document["source"], scheme, numbers)
        if history.result != document["result"]:
            raise ValueError("Итог не совпадает с историей")
    except (ValueError, KeyError, TypeError) as error:
        log.error("Некорректная запись истории, запуск №%s", run_id)
        raise HTTPException(500, "Не удалось восстановить запись истории") from error
    return pack_run(name, document["source"], document["rules"], history.result, history, reason)


@app.get("/api/log")
def read_log(level: str = "all"):
    """Читает журнал веб-приложения с фильтром по уровню"""
    if level not in ("all", "INFO", "WARNING", "ERROR"):
        raise ValueError("Неизвестный уровень журнала")
    if LOG_PATH is None:
        raise HTTPException(503, "Файл журнала недоступен")
    lines = LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
    return {"text": "\n".join(line for line in lines if level == "all" or f" | {level} | " in line)}
