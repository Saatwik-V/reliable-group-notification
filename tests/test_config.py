import pytest

from server.config import ConfigError, ServerConfig, config_from_env, parse_config
from server.reliability import ReliabilityConfig


def test_defaults_are_safe_and_match_original_behaviour():
    c = ServerConfig()
    assert (c.host, c.port) == ("127.0.0.1", 5000)  # loopback only unless asked otherwise
    assert c.reliability.initial_rto == 0.5  # the original fixed timeout is the starting point
    assert c.reliability.max_retries >= 3


def test_precedence_defaults_then_env_then_flags():
    env = {"UDPALERTS_PORT": "6001", "UDPALERTS_MAX_RETRIES": "9", "UDPALERTS_HOST": "0.0.0.0"}
    assert parse_config([], env).port == 6001
    c = parse_config(["--port", "6002", "--max-retries", "2"], env)
    assert (c.host, c.port, c.reliability.max_retries) == ("0.0.0.0", 6002, 2)


def test_every_env_var_is_honoured():
    env = {
        "UDPALERTS_HOST": "10.1.1.1", "UDPALERTS_PORT": "7", "UDPALERTS_INITIAL_RTO": "0.3",
        "UDPALERTS_MIN_RTO": "0.01", "UDPALERTS_MAX_RTO": "4", "UDPALERTS_MAX_RETRIES": "5",
        "UDPALERTS_CLIENT_TIMEOUT": "30", "UDPALERTS_MAX_IN_FLIGHT": "8",
        "UDPALERTS_LOG_LEVEL": "debug",
    }
    c = config_from_env(env)
    assert (c.host, c.port, c.client_timeout, c.max_in_flight, c.log_level) == (
        "10.1.1.1", 7, 30.0, 8, "debug")
    assert c.reliability == ReliabilityConfig(0.3, 0.01, 4.0, 5)


def test_empty_env_values_are_ignored():
    assert config_from_env({"UDPALERTS_PORT": ""}).port == 5000


def test_order_of_interdependent_values_does_not_matter():
    c = parse_config(["--initial-rto", "0.02", "--min-rto", "0.01"], {})
    assert c.reliability.min_rto == 0.01 and c.reliability.initial_rto == 0.02


@pytest.mark.parametrize(
    "env, message",
    [
        ({"UDPALERTS_PORT": "abc"}, "UDPALERTS_PORT must be an integer"),
        ({"UDPALERTS_MAX_RTO": "fast"}, "UDPALERTS_MAX_RTO must be a number"),
        ({"UDPALERTS_PORT": "70000"}, "port must be"),
        ({"UDPALERTS_MAX_RETRIES": "-1"}, "max_retries"),
        ({"UDPALERTS_MAX_IN_FLIGHT": "0"}, "max_in_flight"),
        ({"UDPALERTS_CLIENT_TIMEOUT": "0"}, "client_timeout"),
        ({"UDPALERTS_MIN_RTO": "2"}, "min_rto"),
        ({"UDPALERTS_LOG_LEVEL": "loud"}, "log level"),
    ],
)
def test_bad_values_fail_fast_with_a_clear_message(env, message):
    with pytest.raises(ConfigError, match=message):
        parse_config([], env)


def test_cli_flags_validated_too():
    with pytest.raises(ConfigError):
        parse_config(["--port", "-5"], {})
    with pytest.raises(SystemExit):  # argparse's own error for a non-number
        parse_config(["--port", "abc"], {})
