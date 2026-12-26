import importlib
import json
import pytest
from click.testing import CliRunner


def test_collector_connects_profile_policy_without_model_calls(tmp_path, monkeypatch):
    m=importlib.import_module('chatglance.codex_collector')
    calls=[]
    def scan(profile, **kwargs):
        calls.append((profile, kwargs))
        return {'profile':profile,'status':'ok','token_service':'Codex','windows':[],'reset_history':[], 'reset_credits':{'available_count':2}}
    monkeypatch.setattr(m,'scan_profile',scan)
    result=m.collect_account_limits(profiles=['alpha','beta'],output_path=tmp_path/'out.json',reset_policies='{"alpha":{"enabled":true}}',no_public_reset=True,home=tmp_path)
    assert result['codex'][0]['reset_credits']['available_count']==2
    assert len(calls)==2 and not calls[0][1]['policy'].enabled
    assert not calls[1][1]['policy'].enabled
    assert all(c[1]['execute'] is False for c in calls)
    assert json.loads((tmp_path/'out.json').read_text())['codex'] == result['codex']


def test_collect_cli_defaults_cannot_execute(tmp_path, monkeypatch):
    from chatglance.cli import main
    m=importlib.import_module('chatglance.codex_collector')
    monkeypatch.setenv('CHATARCH_HOME',str(tmp_path))
    calls=[]
    monkeypatch.setattr(m,'collect_account_limits',lambda **kw:calls.append(kw) or {'codex':[],'refresh_status':{'failed_count':0}})
    r=CliRunner().invoke(main,['account-limits','collect','--profiles','work','--output',str(tmp_path/'out.json'),'--no-public-reset'])
    assert r.exit_code==0, r.output
    assert calls[0]['execute_resets'] is False
    command = ['account-limits', 'collect', '--profiles', 'work', '--output', str(tmp_path/'out.json')]
    assert CliRunner().invoke(main, [*command, '--execute-resets']).exit_code == 2
    assert len(calls) == 1
    assert CliRunner().invoke(main, [*command, '--no-execute-resets']).exit_code == 0
    assert len(calls) == 2 and calls[-1]['execute_resets'] is False


def test_explicit_no_execute_keeps_enabled_accounts_read_only(tmp_path, monkeypatch):
    m=importlib.import_module('chatglance.codex_collector')
    monkeypatch.setenv('CHATGLANCE_ACCOUNT_LIMITS_RESET_POLICIES','{"work":{"enabled":true}}')
    calls=[]
    monkeypatch.setattr(m,'scan_profile',lambda p,**kw:calls.append(kw) or {'profile':p,'status':'ok','windows':[],'reset_history':[]})
    m.collect_account_limits(profiles='work',output_path=tmp_path/'out.json',execute_resets=False,no_public_reset=True,home=tmp_path)
    assert calls[0]['execute'] is False


@pytest.mark.parametrize("execute", [True, 1, 0, "false"])
def test_collection_rejects_legacy_execution_before_configuration_or_lock(tmp_path, monkeypatch, execute):
    from chatglance import codex_collector as collector
    monkeypatch.setattr(collector, "collection_settings", lambda **kw: pytest.fail("opened settings"))
    with pytest.raises(ValueError, match="read-only"):
        collector.collect_account_limits(profiles="work", output_path=tmp_path / "out.json",
                                         home=tmp_path, execute_resets=execute)
    assert not list(tmp_path.iterdir())


def test_standalone_parser_rejects_positive_switch_and_honours_old_readonly_calls(tmp_path, monkeypatch):
    from chatglance import codex_collector as collector
    calls = []
    monkeypatch.setattr(collector, "collect_account_limits",
                        lambda **kw: calls.append(kw) or {"codex": [], "refresh_status":{"failed_count":0}})
    args = ["--profiles", "work", "--output", str(tmp_path / "out.json")]
    with pytest.raises(SystemExit) as rejected:
        collector.main([*args, "--execute-resets"])
    assert rejected.value.code == 2 and not calls
    assert collector.main(args) == collector.main([*args, "--no-execute-resets"]) == 0
    assert all(c["execute_resets"] is False for c in calls)
