"""
Unit tests for Neo4jClient.

No real Neo4j server required — the driver is mocked at the
``neo4j.GraphDatabase.driver`` level.
"""

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

HERE = Path(__file__).resolve()
LEGACYLENS_ROOT = HERE.parent.parent.parent.parent
if str(LEGACYLENS_ROOT) not in sys.path:
    sys.path.insert(0, str(LEGACYLENS_ROOT))

from analyzer.graph.neo4j_client import Neo4jClient


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_client(**kwargs) -> Neo4jClient:
    return Neo4jClient(
        uri=kwargs.get("uri", "bolt://localhost:7687"),
        username=kwargs.get("username", "neo4j"),
        password=kwargs.get("password", "secret"),
        database=kwargs.get("database", "neo4j"),
    )


def _mock_driver():
    """Return a MagicMock that looks enough like a neo4j Driver."""
    driver = MagicMock()
    session = MagicMock()
    driver.session.return_value.__enter__ = MagicMock(return_value=session)
    driver.session.return_value.__exit__ = MagicMock(return_value=False)
    return driver, session


# ===========================================================================
# Construction
# ===========================================================================


def test_client_stores_uri():
    c = _make_client(uri="bolt://db:7687")
    assert c._uri == "bolt://db:7687"


def test_client_stores_database():
    c = _make_client(database="mydb")
    assert c.database == "mydb"


def test_client_default_database():
    c = _make_client()
    assert c.database == "neo4j"


def test_client_driver_none_before_connect():
    c = _make_client()
    assert c._driver is None


# ===========================================================================
# from_env
# ===========================================================================


def test_from_env_reads_variables(monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "bolt://host:7687")
    monkeypatch.setenv("NEO4J_USERNAME", "user1")
    monkeypatch.setenv("NEO4J_PASSWORD", "pass1")
    monkeypatch.setenv("NEO4J_DATABASE", "testdb")

    c = Neo4jClient.from_env()
    assert c._uri == "bolt://host:7687"
    assert c._username == "user1"
    assert c._password == "pass1"
    assert c._database == "testdb"


def test_from_env_default_database(monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "bolt://host:7687")
    monkeypatch.setenv("NEO4J_USERNAME", "u")
    monkeypatch.setenv("NEO4J_PASSWORD", "p")
    monkeypatch.delenv("NEO4J_DATABASE", raising=False)

    c = Neo4jClient.from_env()
    assert c._database == "neo4j"


def test_from_env_missing_uri_raises(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    monkeypatch.setenv("NEO4J_USERNAME", "u")
    monkeypatch.setenv("NEO4J_PASSWORD", "p")

    with pytest.raises(EnvironmentError, match="NEO4J_URI"):
        Neo4jClient.from_env()


def test_from_env_missing_password_raises(monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "bolt://h:7687")
    monkeypatch.setenv("NEO4J_USERNAME", "u")
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)

    with pytest.raises(EnvironmentError, match="NEO4J_PASSWORD"):
        Neo4jClient.from_env()


def test_from_env_missing_username_raises(monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "bolt://h:7687")
    monkeypatch.delenv("NEO4J_USERNAME", raising=False)
    monkeypatch.setenv("NEO4J_PASSWORD", "p")

    with pytest.raises(EnvironmentError, match="NEO4J_USERNAME"):
        Neo4jClient.from_env()


# ===========================================================================
# connect / close
# ===========================================================================


def test_connect_creates_driver():
    c = _make_client()
    with patch("analyzer.graph.neo4j_client.GraphDatabase.driver") as mock_driver:
        mock_driver.return_value = MagicMock()
        c.connect()
        mock_driver.assert_called_once_with(
            "bolt://localhost:7687", auth=("neo4j", "secret")
        )
        assert c._driver is not None


def test_connect_idempotent():
    """Calling connect() twice must not open a second driver."""
    c = _make_client()
    with patch("analyzer.graph.neo4j_client.GraphDatabase.driver") as mock_drv:
        mock_drv.return_value = MagicMock()
        c.connect()
        c.connect()
        assert mock_drv.call_count == 1


def test_close_sets_driver_none():
    c = _make_client()
    with patch("analyzer.graph.neo4j_client.GraphDatabase.driver") as mock_drv:
        drv = MagicMock()
        mock_drv.return_value = drv
        c.connect()
        c.close()
        drv.close.assert_called_once()
        assert c._driver is None


def test_close_without_connect_is_safe():
    c = _make_client()
    c.close()  # must not raise


# ===========================================================================
# Context manager
# ===========================================================================


def test_context_manager_connects_and_closes():
    with patch("analyzer.graph.neo4j_client.GraphDatabase.driver") as mock_drv:
        drv = MagicMock()
        mock_drv.return_value = drv
        c = _make_client()
        with c:
            assert c._driver is not None
        drv.close.assert_called_once()
        assert c._driver is None


# ===========================================================================
# execute_query
# ===========================================================================


def _client_with_mock_session(records=None):
    """Return a (client, session_mock) pair."""
    if records is None:
        records = []
    c = _make_client()
    driver_mock = MagicMock()
    session_mock = MagicMock()

    # Records returned by tx.run(...)
    record_mocks = [MagicMock() for _ in records]
    for rm, data in zip(record_mocks, records):
        rm.data.return_value = data

    tx_mock = MagicMock()
    result_mock = MagicMock()
    result_mock.__iter__ = MagicMock(return_value=iter(record_mocks))
    tx_mock.run.return_value = result_mock

    # session.execute_write calls the callback with tx_mock
    def _execute_write(fn):
        return fn(tx_mock)

    session_mock.execute_write.side_effect = _execute_write
    driver_mock.session.return_value.__enter__ = MagicMock(return_value=session_mock)
    driver_mock.session.return_value.__exit__ = MagicMock(return_value=False)

    c._driver = driver_mock
    return c, tx_mock, session_mock


def test_execute_query_calls_run():
    c, tx, _ = _client_with_mock_session()
    c.execute_query("RETURN 1", {"x": 1})
    tx.run.assert_called_once_with("RETURN 1", x=1)


def test_execute_query_returns_records():
    records = [{"n": 1}, {"n": 2}]
    c, _, _ = _client_with_mock_session(records)
    result = c.execute_query("RETURN n")
    assert result == records


def test_execute_query_empty_params():
    c, tx, _ = _client_with_mock_session()
    c.execute_query("MATCH (n) RETURN n")
    tx.run.assert_called_once_with("MATCH (n) RETURN n")


def test_execute_query_auto_connects():
    """execute_query should call connect() if driver is None."""
    c = _make_client()
    with patch.object(c, "connect") as mock_connect:
        driver_mock = MagicMock()
        session_mock = MagicMock()
        tx_mock = MagicMock()
        result_mock = MagicMock()
        result_mock.__iter__ = MagicMock(return_value=iter([]))
        tx_mock.run.return_value = result_mock

        def _execute_write(fn):
            return fn(tx_mock)

        session_mock.execute_write.side_effect = _execute_write
        driver_mock.session.return_value.__enter__ = MagicMock(return_value=session_mock)
        driver_mock.session.return_value.__exit__ = MagicMock(return_value=False)

        def _side_connect():
            c._driver = driver_mock

        mock_connect.side_effect = _side_connect

        c.execute_query("RETURN 1")
        mock_connect.assert_called_once()
