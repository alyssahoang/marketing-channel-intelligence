"""B8h hosting prep: config for hosted mode, guardrails, health, headers, access code, Power BI identity and
the fallback to the saved data. Offline: a fake assistant, a loopback server on a free port, no Azure, no API."""

import http.client
import json
import threading
from types import SimpleNamespace

import pytest
from ask_mci import config
from ask_mci.app import LIVE_BANNER, SAVED_DATA_BANNER, Handler, banner_text, client_ip, make_server, public_error
from ask_mci.assistant import Answer, Assistant
from ask_mci.config import Config, load_config
from ask_mci.executors import (
    PBI_SCOPE,
    ExecutorError,
    FallbackExecutor,
    FixtureExecutor,
    PowerBIRestExecutor,
    make_executor,
)
from ask_mci.guardrails import Guardrails
from ask_mci.tool_schema import validate_request

ENV = [
    "ASK_MCI_HOSTED",
    "PORT",
    "ASK_MCI_PORT",
    "ASK_MCI_HOST",
    "ASK_MCI_EXECUTOR",
    "ASK_MCI_FALLBACK",
    "ASK_MCI_PROBE",
    "ASK_MCI_PBI_AUTH",
    "ASK_MCI_GUARDRAILS",
    "ASK_MCI_ACCESS_CODE",
    "ASK_MCI_DATASET_ID",
    "ASK_MCI_WORKSPACE_ID",
    "ASK_MCI_RATE_PER_IP_HOUR",
    "ASK_MCI_DAILY_QUESTIONS",
    "ASK_MCI_DAILY_SPEND_USD",
    "ASK_MCI_MAX_QUESTION_CHARS",
    "ASK_MCI_LOG_DIR",
    "ASK_MCI_MODEL",
]


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(config, "LOCAL_CONFIG", tmp_path / "absent.json")
    return monkeypatch


# -- config ------------------------------------------------------------------------------------------
def test_local_defaults_unchanged(clean_env):
    clean_env.setenv("PORT", "9999")  # ignored locally
    cfg = load_config()
    assert (cfg.host, cfg.port, cfg.executor, cfg.hosted) == ("127.0.0.1", 8765, "fixture", False)
    assert (cfg.guardrails, cfg.fallback, cfg.probe, cfg.pbi_auth) == (False, "none", False, "az")


def test_hosted_binds_port_from_environment(clean_env):
    clean_env.setenv("ASK_MCI_HOSTED", "true")
    clean_env.setenv("PORT", "8181")
    cfg = load_config()
    assert (cfg.host, cfg.port) == ("0.0.0.0", 8181)
    assert (cfg.guardrails, cfg.fallback, cfg.probe, cfg.pbi_auth) == (True, "fixture", True, "identity")
    assert (cfg.rate_per_ip_hour, cfg.daily_questions, cfg.daily_spend_usd, cfg.max_question_chars) == (
        20,
        300,
        1.0,
        500,
    )
    clean_env.delenv("PORT")
    assert load_config().port == config.HOSTED_PORT


def test_access_code_env_only_and_hidden(clean_env, tmp_path):
    clean_env.setenv("ASK_MCI_ACCESS_CODE", "s3cret-code")
    cfg = load_config()
    assert cfg.access_code == "s3cret-code" and "s3cret-code" not in repr(cfg)
    f = tmp_path / "local.json"
    f.write_text(json.dumps({"access_code": "x"}), encoding="utf-8")
    clean_env.setattr(config, "LOCAL_CONFIG", f)
    with pytest.raises(ValueError):
        load_config()


def test_bad_fallback_value_rejected(clean_env):
    clean_env.setenv("ASK_MCI_FALLBACK", "maybe")
    with pytest.raises(ValueError):
        load_config()


# -- guardrails -------------------------------------------------------------------------------------
class Clock:
    def __init__(self, t=1_796_000_000.0):  # a fixed UTC time, not midnight
        self.t = t

    def __call__(self):
        return self.t


def _guard(tmp_path, clock=None, **kw):
    return Guardrails(Config(log_dir=tmp_path, **kw), clock=clock or Clock())


def test_rate_limit_per_visitor(tmp_path):
    clock = Clock()
    g = _guard(tmp_path, clock, rate_per_ip_hour=2)
    assert g.admit("1.1.1.1") is None and g.admit("1.1.1.1") is None
    r = g.admit("1.1.1.1")
    assert r and r.status == 429 and r.reason == "visitor_hour" and "2 questions in the last hour" in r.message
    assert 0 < r.retry_after_s <= 3601
    assert g.admit("2.2.2.2") is None  # another visitor is not affected
    clock.t += 3601
    assert g.admit("1.1.1.1") is None  # the hour has passed


def test_daily_question_cap(tmp_path):
    g = _guard(tmp_path, daily_questions=3, rate_per_ip_hour=100)
    for ip in ("a", "b", "c"):
        assert g.admit(ip) is None
    r = g.admit("d")
    assert r.reason == "daily_questions" and "midnight UTC" in r.message and "3 questions today" in r.message


def test_daily_spend_cap_persists_and_resets_at_midnight(tmp_path):
    clock = Clock()
    g = _guard(tmp_path, clock, daily_spend_usd=1.0)
    for _ in range(2):
        assert g.admit("a") is None
        g.record_cost(0.6)
    r = g.admit("a")
    assert r.reason == "daily_spend" and "today's budget" in r.message and "report itself still works" in r.message
    # a restart reads today's usage file, so the cap still holds
    g2 = _guard(tmp_path, clock, daily_spend_usd=1.0)
    assert g2.admit("a").reason == "daily_spend"
    assert g2.status()["questions"] == 2 and g2.status()["cost_usd_est"] == 1.2
    clock.t += 86_400
    assert g2.admit("a") is None


def test_refusal_messages_are_plain(tmp_path):
    g = _guard(tmp_path, rate_per_ip_hour=1)
    g.admit("x")
    msg = g.admit("x").message
    assert "—" not in msg and "429" not in msg and msg.endswith(".")


# -- assistant token cap ----------------------------------------------------------------------------
def test_per_question_token_cap_stops_the_loop():
    tool_input = {
        "metric": "cpql",
        "period": "2026",
        "compare": "YoY",
        "slice_by": "none",
        "filters": {
            "attribution_model": "Linear",
            "channel": None,
            "channel_group": None,
            "region": None,
            "business_segment": None,
            "scenario": None,
        },
    }
    usage = SimpleNamespace(
        input_tokens=6000, output_tokens=0, cache_creation_input_tokens=0, cache_read_input_tokens=0
    )
    resp = SimpleNamespace(
        stop_reason="tool_use",
        usage=usage,
        _request_id=None,
        content=[SimpleNamespace(type="tool_use", id="t", name="get_metric", input=tool_input)],
    )
    calls = []
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: calls.append(kw) or resp))
    from ask_mci.url_contract import parse_view

    ans = Assistant(
        FixtureExecutor(), client=client, model="m", log=False, max_tokens=1234, max_question_tokens=10_000
    ).ask("q", parse_view(""))
    assert ans.model_calls == 2 and "narrower question" in ans.error
    assert calls[0]["max_tokens"] == 1234


# -- executors: identity token and fallback -----------------------------------------------------------
class FakeCredential:
    def __init__(self, fail=False):
        self.fail, self.scopes = fail, []

    def get_token(self, scope):
        self.scopes.append(scope)
        if self.fail:
            raise RuntimeError("ManagedIdentityCredential: no identity endpoint\nsecond line")
        return SimpleNamespace(token="tok-123", expires_on=4_102_444_800)


def test_identity_token_path():
    ex = PowerBIRestExecutor("ds", "ws", auth="identity", credential=FakeCredential())
    assert ex._access_token() == "tok-123" and ex._access_token() == "tok-123"
    assert ex._credential.scopes == [PBI_SCOPE] == ["https://analysis.windows.net/powerbi/api/.default"]


def test_identity_token_failure_is_an_executor_error():
    ex = PowerBIRestExecutor("ds", "ws", auth="identity", credential=FakeCredential(fail=True))
    with pytest.raises(ExecutorError) as e:
        ex._access_token()
    assert "RuntimeError" in str(e.value) and "second line" not in str(e.value)


def _req():
    return validate_request(
        {
            "metric": "marketing_spend",
            "period": "2026",
            "compare": "YoY",
            "slice_by": "none",
            "filters": {
                "attribution_model": "Linear",
                "channel": None,
                "channel_group": None,
                "region": None,
                "business_segment": None,
                "scenario": None,
            },
        }
    )


class Broken(PowerBIRestExecutor):
    def __init__(self):
        super().__init__("ds", "ws", auth="identity", credential=FakeCredential(fail=True))


def test_fallback_switches_to_saved_data_and_retries_later():
    clock = Clock()
    fb = FallbackExecutor(Broken(), FixtureExecutor(), retry_after_s=600, clock=clock)
    assert fb.name == "powerbi" and not fb.using_fallback
    res = fb.run(_req())  # Power BI fails, the saved data answers the same request
    assert res.source == "fixture" and fb.using_fallback and fb.name == "fixture"
    assert banner_text(fb) == SAVED_DATA_BANNER
    clock.t += 601
    assert not fb.using_fallback  # tries Power BI again after the wait


def test_make_executor_falls_back_when_not_configured():
    cfg = Config(executor="powerbi", fallback="fixture", dataset_id="")
    ex = make_executor(cfg=cfg)
    assert isinstance(ex, FallbackExecutor) and ex.using_fallback and "dataset id" in ex.reason
    assert banner_text(ex).startswith("Answers use a saved copy of the report data")


def test_make_executor_probe_failure_falls_back(monkeypatch):
    def boom(self):
        raise ExecutorError("executeQueries returned HTTP 401")

    monkeypatch.setattr(PowerBIRestExecutor, "probe", boom)
    cfg = Config(executor="powerbi", fallback="fixture", dataset_id="ds", probe=True, pbi_auth="identity")
    ex = make_executor(cfg=cfg)
    assert ex.using_fallback and "401" in ex.reason


def test_make_executor_without_fallback_still_fails_locally():
    with pytest.raises(ExecutorError):
        make_executor(cfg=Config(executor="powerbi", fallback="none", dataset_id=""))


def test_live_banner():
    assert banner_text(PowerBIRestExecutor("ds", auth="identity", credential=FakeCredential())) == LIVE_BANNER


# -- HTTP: health, headers, limits, access code, errors --------------------------------------------------
class FakeAssistant:
    def __init__(self, cost=0.001, boom=False, error=None):
        self.cost, self.boom, self.error, self.questions = cost, boom, error, []

    def ask(self, question, view):
        if self.boom:
            raise RuntimeError("internal detail /secret/path")
        self.questions.append(question)
        return Answer(
            question=question,
            view=view.as_dict(),
            data=None if self.error else {"headline": "ok"},
            error=self.error,
            cost_usd=self.cost,
            model_calls=2,
        )


@pytest.fixture
def serve(tmp_path):
    servers = []

    def start(assistant=None, guard=None, **cfg_kw):
        cfg = Config(host="127.0.0.1", port=0, log_dir=tmp_path, **cfg_kw)
        srv = make_server(cfg, executor=FixtureExecutor(), assistant=assistant or FakeAssistant(), guard=guard)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return srv.server_address[1]

    yield start
    for s in servers:
        s.shutdown()
        s.server_close()


def call(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json", **(headers or {})}
    conn.request(method, path, body=data, headers=h)
    r = conn.getresponse()
    out = r.status, {k.lower(): v for k, v in r.getheaders()}, r.read().decode("utf-8")
    conn.close()
    return out


def test_health_and_security_headers(serve):
    port = serve()
    status, h, body = call(port, "GET", "/health")
    data = json.loads(body)
    assert status == 200 and data["status"] == "ok" and data["executor"] == "fixture" and data["saved_data"]
    assert h["x-content-type-options"] == "nosniff" and h["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'self'" in h["content-security-policy"] and h["x-frame-options"] == "SAMEORIGIN"
    assert "strict-transport-security" not in h  # local
    assert "Python" not in h.get("server", "")


def test_page_shows_saved_data_banner(serve):
    status, _, body = call(serve(), "GET", "/?page=channel")
    assert status == 200 and "Answers use a saved copy of the report data" in body


def test_hosted_adds_hsts_and_redirects_plain_http(serve):
    port = serve(hosted=True)
    status, h, _ = call(port, "GET", "/health")
    assert status == 200 and h["strict-transport-security"].startswith("max-age=")
    status, h, _ = call(port, "GET", "/?page=2", headers={"X-Forwarded-Proto": "http", "Host": "mci-ask-x.example"})
    assert status == 301 and h["location"] == "https://mci-ask-x.example/?page=2"


def test_reply_carries_no_cost(serve):
    status, _, body = call(serve(), "POST", "/api/ask", {"question": "Which channel?", "view": "page=channel"})
    assert status == 200 and set(json.loads(body)) == {"data", "error"}


def test_http_rate_limit_uses_forwarded_ip(serve, tmp_path):
    guard = Guardrails(Config(log_dir=tmp_path, rate_per_ip_hour=2), clock=Clock())
    port = serve(guard=guard, hosted=True)
    hdr = {"X-Forwarded-For": "203.0.113.7:51234, 10.0.0.1", "X-Forwarded-Proto": "https"}
    for _ in range(2):
        assert call(port, "POST", "/api/ask", {"question": "q"}, hdr)[0] == 200
    status, h, body = call(port, "POST", "/api/ask", {"question": "q"}, hdr)
    assert status == 429 and int(h["retry-after"]) > 0 and "limit for one visitor" in json.loads(body)["error"]
    other = {"X-Forwarded-For": "198.51.100.2", "X-Forwarded-Proto": "https"}
    assert call(port, "POST", "/api/ask", {"question": "q"}, other)[0] == 200


def test_http_spend_cap_reads_server_side_cost(serve, tmp_path):
    guard = Guardrails(Config(log_dir=tmp_path, daily_spend_usd=0.01), clock=Clock())
    port = serve(assistant=FakeAssistant(cost=0.006), guard=guard)
    assert call(port, "POST", "/api/ask", {"question": "q"})[0] == 200
    assert call(port, "POST", "/api/ask", {"question": "q"})[0] == 200
    status, _, body = call(port, "POST", "/api/ask", {"question": "q"})
    assert status == 429 and "budget" in json.loads(body)["error"]
    assert (tmp_path / f"usage-{guard.status()['date']}.json").exists()


def test_question_length_cap(serve):
    port = serve(max_question_chars=20)
    status, _, body = call(port, "POST", "/api/ask", {"question": "x" * 21})
    assert status == 400 and "under 20 characters" in json.loads(body)["error"]


def test_no_stack_trace_to_client(serve):
    status, _, body = call(serve(assistant=FakeAssistant(boom=True)), "POST", "/api/ask", {"question": "q"})
    assert status == 500 and "Traceback" not in body and "secret" not in body
    assert json.loads(body)["error"].startswith("Something went wrong")


def test_hosted_hides_setup_errors():
    assert public_error("The Anthropic API key in ANTHROPIC_API_KEY was rejected.", True).startswith(
        "The assistant cannot answer right now"
    )
    assert public_error("The Anthropic API key in ANTHROPIC_API_KEY was rejected.", False).startswith("The Anthropic")
    assert public_error("Try a narrower question.", True) == "Try a narrower question."


def test_access_code_path_cookie_and_refusal(serve):
    port = serve(access_code="demo-42")
    assert call(port, "GET", "/?page=overview")[0] == 403
    assert call(port, "GET", "/k/wrong/?page=overview")[0] == 403
    assert call(port, "POST", "/api/ask", {"question": "q"})[0] == 403
    status, h, body = call(port, "GET", "/k/demo-42/?page=channel&year=2026")
    assert status == 200 and "Insights Assistant" in body
    cookie = h["set-cookie"].split(";")[0]
    assert "demo-42" not in cookie and "HttpOnly" in h["set-cookie"] and "SameSite=Strict" in h["set-cookie"]
    assert call(port, "POST", "/api/ask", {"question": "q"}, {"Cookie": cookie})[0] == 200
    assert call(port, "GET", "/?code=demo-42")[0] == 200
    assert call(port, "GET", "/health")[0] == 200  # the health check needs no code


def test_client_ip_parsing():
    h = {"X-Forwarded-For": "[2001:db8::1]:443, 10.0.0.1"}
    assert client_ip(h, "10.0.0.9", True) == "2001:db8::1"
    assert client_ip({"X-Forwarded-For": "2001:db8::2"}, "p", True) == "2001:db8::2"
    assert client_ip({"X-Forwarded-For": "1.2.3.4"}, "p", False) == "p"  # local: never trust the header


def test_handler_has_no_class_banner_attribute_left():
    # the banner follows the live executor (fallback can switch mid-session)
    assert isinstance(Handler.banner, property)
