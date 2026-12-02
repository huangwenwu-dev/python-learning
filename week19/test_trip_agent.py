from unittest.mock import Mock

import httpx
import pytest
from openai import APIConnectionError, APITimeoutError, AuthenticationError

import trip_agent

CONFIG = {"configurable": {"thread_id": "test-thread"}}


def _fake_request() -> httpx.Request:
    return httpx.Request("POST", "https://api.deepseek.com/v1/chat/completions")


@pytest.fixture(autouse=True)
def silence_file_log():
    """测试期间临时摘掉 trip_agent 的文件日志 handler，不让测试往 trip.log 写东西。"""
    trip_agent.logger.removeHandler(trip_agent._file_handler)
    yield
    trip_agent.logger.addHandler(trip_agent._file_handler)


@pytest.fixture(autouse=True)
def guard_llm(monkeypatch):
    """每个测试默认把 trip_agent.llm 换成一调用就报错的假对象，防止漏 mock 真调 DeepSeek。"""
    guard = Mock()
    guard.invoke.side_effect = RuntimeError("测试没有 mock trip_agent.llm，不许真调 DeepSeek")
    monkeypatch.setattr(trip_agent, "llm", guard)


# 第1组：check_budget
def test_check_budget_indoor_2days():
    state = {"style": "室内", "days": 2}
    result = trip_agent.check_budget(state, CONFIG)
    assert result["budget"] == 800


def test_check_budget_outdoor_3days():
    state = {"style": "户外", "days": 3}
    result = trip_agent.check_budget(state, CONFIG)
    assert result["budget"] == 1800


# 第2组：缓存键
def test_cache_key_harbin_2days_indoor():
    key = trip_agent._cache_key("哈尔滨", 2, "室内")
    assert key == "v1|哈尔滨|2|室内"


def test_cache_key_differs_by_days():
    key_2days = trip_agent._cache_key("哈尔滨", 2, "室内")
    key_3days = trip_agent._cache_key("哈尔滨", 3, "室内")
    assert key_3days != key_2days


# 第3组：_invoke_with_retry
def test_invoke_with_retry_succeeds_after_two_failures(monkeypatch):
    fake_llm = Mock()
    conn_err = APIConnectionError(message="连不上", request=_fake_request())
    fake_llm.invoke.side_effect = [
        conn_err,
        conn_err,
        Mock(content="测试行程"),
    ]
    monkeypatch.setattr(trip_agent, "llm", fake_llm)
    monkeypatch.setattr(trip_agent.time, "sleep", Mock())

    result = trip_agent._invoke_with_retry("随便一个prompt", "make_itinerary", CONFIG)

    assert result == "测试行程"
    assert fake_llm.invoke.call_count == 3


def test_invoke_with_retry_raises_immediately_on_auth_error(monkeypatch):
    fake_llm = Mock()
    auth_err = AuthenticationError(
        "key不对", response=httpx.Response(401, request=_fake_request()), body=None
    )
    fake_llm.invoke.side_effect = [auth_err]
    monkeypatch.setattr(trip_agent, "llm", fake_llm)
    monkeypatch.setattr(trip_agent.time, "sleep", Mock())

    with pytest.raises(AuthenticationError):
        trip_agent._invoke_with_retry("随便一个prompt", "make_itinerary", CONFIG)

    assert fake_llm.invoke.call_count == 1


def test_invoke_with_retry_succeeds_after_timeout(monkeypatch):
    fake_llm = Mock()
    timeout_err = APITimeoutError(request=_fake_request())
    fake_llm.invoke.side_effect = [
        timeout_err,
        Mock(content="测试行程"),
    ]
    monkeypatch.setattr(trip_agent, "llm", fake_llm)
    monkeypatch.setattr(trip_agent.time, "sleep", Mock())

    result = trip_agent._invoke_with_retry("随便一个prompt", "make_itinerary", CONFIG)

    assert result == "测试行程"
    assert fake_llm.invoke.call_count == 2


# 第4组：route_by_decision
def test_route_by_decision_rejects_on_reject():
    state = {"decision": "拒绝"}
    assert trip_agent.route_by_decision(state) == "replan"


def test_route_by_decision_rejects_on_typo():
    state = {"decision": "好的"}
    assert trip_agent.route_by_decision(state) == "replan"


# 第5组：validate_trip_request（投单安检门）
def test_validate_trip_request_normal_order_passes():
    result = trip_agent.validate_trip_request({"city": "哈尔滨", "days": 2})
    assert result == {"city": "哈尔滨", "days": 2}


def test_validate_trip_request_blocks_missing_days():
    result = trip_agent.validate_trip_request({"city": "哈尔滨"})
    assert result is None


def test_validate_trip_request_blocks_days_as_chinese_number():
    result = trip_agent.validate_trip_request({"city": "哈尔滨", "days": "三"})
    assert result is None


def test_validate_trip_request_blocks_days_zero():
    result = trip_agent.validate_trip_request({"city": "哈尔滨", "days": 0})
    assert result is None


def test_validate_trip_request_accepts_days_as_numeric_string():
    result = trip_agent.validate_trip_request({"city": "哈尔滨", "days": "3"})
    assert result["days"] == 3
    assert isinstance(result["days"], int)


def test_validate_trip_request_blocks_blank_city():
    result = trip_agent.validate_trip_request({"city": "   ", "days": 2})
    assert result is None