import pytest
from pydantic import ValidationError

from claimcheck.config import Config, load_api_key, load_config


def test_defaults_without_pyproject(tmp_path):
    assert load_config(tmp_path) == Config()
    assert Config().model == "gpt-6-luna" and Config().max_llm_cost_per_run == 0.01


def test_tool_section_overrides(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "x"\n\n[tool.claimcheck]\nstrict = true\nmax_llm_cost_per_run = 0.002\n'
        'ignore = ["docs/**"]\n'
    )
    config = load_config(tmp_path)
    assert (config.strict, config.max_llm_cost_per_run, config.ignore) == (True, 0.002, ["docs/**"])
    assert config.model == "gpt-6-luna"  # untouched keys keep defaults


@pytest.mark.parametrize("bad", ['reasoning_effort = "turbo"', "strct = true"])
def test_invalid_config_raises(tmp_path, bad):
    (tmp_path / "pyproject.toml").write_text(f"[tool.claimcheck]\n{bad}\n")
    with pytest.raises(ValidationError):
        load_config(tmp_path)


def test_api_key_from_env_wins(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("OPENAI_API_KEY=from-file\n")
    monkeypatch.setenv("OPENAI_API_KEY", "from-env")
    assert load_api_key(tmp_path) == "from-env"


def test_api_key_from_dotenv(tmp_path):
    (tmp_path / ".env").write_text("OTHER=1\nOPENAI_API_KEY=from-file\n")
    assert load_api_key(tmp_path) == "from-file"


def test_missing_key_is_none(tmp_path):
    assert load_api_key(tmp_path) is None


def test_pyproject_with_bom(tmp_path):
    # Windows PowerShell 5.1 `Set-Content -Encoding utf8` writes a UTF-8 BOM
    (tmp_path / "pyproject.toml").write_bytes(b"\xef\xbb\xbf[tool.claimcheck]\nstrict = true\n")
    assert load_config(tmp_path).strict is True
