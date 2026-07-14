from app.agent.prompts import build_system_prompt


def test_system_prompt_lists_configured_accounts():
    prompt = build_system_prompt()

    # config/accounts.json seeds the "personal" account for real local/dev runs
    assert "personal" in prompt
