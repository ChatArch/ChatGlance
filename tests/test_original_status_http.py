"""Real original refresh HTTP path; auth/CSRF and snapshot boundaries."""
import json,re
import pytest
from test_reset_control import control,request,COOKIE,ORIGIN
from chatglance import reset_control as api
from chatglance.config import ChatGlanceConfig


def test_original_status_refresh_http_success_and_csrf_one_use(control,monkeypatch):
 server,store,base=control;calls=[]
 def read(profile,home,options):
  assert options["token_service"]=="CRS"
  calls.append(profile);return {'profile':profile,'status':'ok','observed_at':'2027-01-01T01:00:00+00:00','windows':[]}
 monkeypatch.setattr(api,'read_status_account',read)
 code,html,_=request(base);token=re.search(r'<form id="status-refresh".*?name="csrf" value="([^"]+)"',html,re.S).group(1)
 before=store.load_active(ChatGlanceConfig)
 values={'profile':'demo','csrf':token}
 code,body,_=request(base,'/refresh-status',values=values);assert code==200 and json.loads(body)['state']=='success'
 assert calls==['demo'] and store.load_active(ChatGlanceConfig)==before
 assert request(base,'/refresh-status',values=values)[0]==403
 assert request(base,'/refresh-status',values={'profile':'demo','csrf':'x'},cookie=None)[0]==401
 assert request(base,'/refresh-status',values={'profile':'demo','csrf':'x'},origin='https://evil.invalid')[0]==403


def test_status_reader_is_explicitly_nonconsuming(monkeypatch):
 from chatglance import codex_resets
 seen={}
 monkeypatch.setattr(codex_resets,'scan_profile',lambda profile,**kw:seen.update(kw) or {'profile':profile})
 api.read_status_account('demo',None,{'token_service':'CRS','client_factory':lambda: None})
 assert not seen.get('execute', False) and seen['token_service']=='CRS' and seen['timeout']==8
 assert 'policy' not in seen and 'forecast' not in seen
