"""Проверки FastAPI без обязательного подключения к PostgreSQL"""

from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from web import api


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Изолирует файлы схем от рабочих данных приложения"""
    monkeypatch.setattr(api, "DATA", tmp_path)
    yield TestClient(api.app)


@pytest.fixture
def fake_database(monkeypatch):
    """Подменяет запросы к базе для проверки полного цикла истории"""
    records = {}

    def call(operation, *args):
        """Сохраняет и возвращает записи в памяти вместо PostgreSQL"""
        if operation == "save_run":
            name, source, rules, result, numbers, reason = args
            run_id = len(records) + 1
            records[run_id] = (name, {"source": source, "rules": rules, "result": result}, numbers, reason)
            return run_id
        if operation == "list_runs":
            return [(i, datetime.now(timezone.utc), record[0], len(record[2]), record[3]) for i, record in records.items()]
        if operation == "load_run":
            return records.get(args[0])
        raise AssertionError("Неизвестный запрос к базе")

    monkeypatch.setattr(api, "db_call", call)
    return records


def test_page_help_and_examples(client):
    """Проверяет страницу, справку и готовые схемы"""
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200
    assert "Алексеев" in client.get("/api/help").json()["text"]
    assert len(client.get("/api/schemes").json()["examples"]) == 3


def test_run_and_history(client, fake_database):
    """Проверяет обработку текста с эмодзи и восстановление запуска"""
    response = client.post("/api/run", json={"source": "😀кот кот!", "rules": "кот=кит\n!=*", "name": "Тест"})
    assert response.status_code == 200
    data = response.json()
    assert data["result"] == "😀кит кит"
    assert data["numbers"] == [1, 1, 2]
    assert data["positions"] == [1, 5, 8]
    assert data["counts"] == [2, 1]
    assert data["reason"] == "final_rule"
    assert client.get("/api/history").json()[0]["id"] == data["id"]
    restored = client.get(f"/api/history/{data['id']}").json()
    assert restored == {key: value for key, value in data.items() if key != "id"}
    assert client.get("/api/history/999").status_code == 404


@pytest.mark.parametrize("rules,source,reason,result", [
    ("x=x", "x", "limit", "x"),
    ("x=", "x", "no_match", ""),
    ("x=y", "abc", "no_match", "abc"),
])
def test_stop_reasons(client, fake_database, rules, source, reason, result):
    """Проверяет причины остановки и сохранение пустого результата"""
    response = client.post("/api/run", json={"source": source, "rules": rules})
    assert response.status_code == 200
    assert response.json()["reason"] == reason
    assert response.json()["result"] == result


def test_database_unavailable(client, monkeypatch):
    """Проверяет сохранение результата при ошибке базы"""
    def unavailable(*args):
        """Имитирует недоступную базу"""
        raise HTTPException(503, "Не удалось подключиться к PostgreSQL")

    monkeypatch.setattr(api, "db_call", unavailable)
    response = client.post("/api/run", json={"source": "a", "rules": "a=b"})
    assert response.json()["result"] == "b"
    assert "не сохранён" in response.json()["warning"]
    assert client.get("/api/history").status_code == 503


def test_scheme_crud_and_conflicts(client):
    """Проверяет создание, изменение, конфликт и удаление JSON"""
    path = "/api/schemes/Пример"
    first, second = {"rules": ["а=б"]}, {"rules": ["а=в"]}
    assert client.put(path, json={"document": first}).status_code == 200
    assert client.put(path, json={"document": first}).status_code == 409
    assert client.get(path).json() == first
    assert client.get("/api/schemes").json()["saved"] == ["Пример"]
    assert client.put(path, json={"document": second, "previous": first}).status_code == 200
    assert client.put(path, json={"document": first, "previous": first}).status_code == 400
    assert client.request("DELETE", path, json={"document": first}).status_code == 400
    assert client.request("DELETE", path, json={"document": second}).status_code == 200
    assert client.get(path).status_code == 404


@pytest.mark.parametrize("payload,status", [
    ({"source": "x", "rules": "ошибка"}, 400),
    ({"source": "x", "rules": ""}, 400),
    ({"source": 42, "rules": "x=y"}, 422),
    ({"source": "x" * 100001, "rules": "x=y"}, 422),
])
def test_invalid_run(client, payload, status):
    """Проверяет собственные сообщения об ошибках запроса"""
    response = client.post("/api/run", json=payload)
    assert response.status_code == status
    assert isinstance(response.json()["detail"], str)
    assert not response.json()["detail"].endswith(".")


def test_invalid_document_and_log(client, tmp_path, monkeypatch):
    """Проверяет ошибку JSON и фильтр событий журнала"""
    assert client.post("/api/validate", json={"document": {"rules": [42]}}).status_code == 400
    assert client.put("/api/schemes/a%3Ab", json={"document": {"rules": ["x=y"]}}).status_code == 400
    path = tmp_path / "app.log"
    path.write_text(" | INFO | Запуск\n | ERROR | Ошибка\n", encoding="utf-8")
    monkeypatch.setattr(api, "LOG_PATH", path)
    assert client.get("/api/log?level=ERROR").json()["text"] == " | ERROR | Ошибка"
    assert client.get("/api/log?level=bad").status_code == 400
