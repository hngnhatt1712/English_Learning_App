"""Offline guard tests; no SDK send or application database access."""
import hashlib
from types import SimpleNamespace
from uuid import uuid4

import pytest

from tests import s10_be13_live as live


@pytest.fixture
def row(monkeypatch):
    token='synthetic-guard-token'
    monkeypatch.setattr(live,'USER',uuid4())
    monkeypatch.setattr(live,'DEVICE',uuid4())
    monkeypatch.setattr(live,'EXPECTED_FP',hashlib.sha256(token.encode()).hexdigest())
    return SimpleNamespace(user_id=live.USER,platform='android',generation=1,
                           registration_revision=2,fcm_token=token)


@pytest.mark.parametrize('field,value', [('user_id',uuid4()),('platform','web'),
    ('generation',2),('registration_revision',3),('fcm_token','different')])
def test_changed_binding_rejected(row,field,value):
    setattr(row,field,value)
    db=SimpleNamespace(get=lambda *a:row,scalar=lambda *a:1)
    with pytest.raises(AssertionError):
        live.binding(db)


def test_missing_binding_rejected():
    with pytest.raises(AssertionError):
        live.binding(SimpleNamespace(get=lambda *a:None))


def test_multiple_registrations_rejected(row):
    with pytest.raises(AssertionError):
        live.binding(SimpleNamespace(get=lambda *a:row,scalar=lambda *a:2))


def test_matching_binding_allowed(row):
    assert live.binding(SimpleNamespace(get=lambda *a:row,scalar=lambda *a:1)) is row


def test_transport_rechecks_and_caps_success(row,monkeypatch,tmp_path):
    class Context:
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def begin(self): return self
        def execute(self,*a): pass
    monkeypatch.setattr(live,'Session',lambda *a:Context())
    monkeypatch.setattr(live,'binding',lambda *a:row)
    monkeypatch.setattr(live,'OUT',tmp_path)
    calls=[]
    def send(**values):
        calls.append(values)
        return 'projects/synthetic/messages/test'
    wrapper=live.AudienceTransport(None,SimpleNamespace(send=send))
    data=live.reminder_payload('daily_reminder',0).to_data()
    with pytest.raises(AssertionError): wrapper.send(token='different',data=data)
    assert calls==[]
    assert wrapper.send(token=row.fcm_token,data=data)=='projects/synthetic/messages/test'
    assert len(calls)==1 and calls[0]['payload'].to_data()==data
    with pytest.raises(AssertionError): wrapper.send(token=row.fcm_token,data=data)
    assert len(calls)==1


def target_environment(monkeypatch):
    values={'S10_BE13_USER_ID':str(uuid4()),'S10_BE13_DEVICE_ID':str(uuid4()),
            'S10_BE13_TOKEN_SHA256':hashlib.sha256(b'synthetic').hexdigest(),
            'S10_BE13_FIREBASE_PROJECT':'synthetic-project'}
    for name in ('USER','DEVICE','EXPECTED_FP','FIREBASE_PROJECT'):
        monkeypatch.setattr(live,name,getattr(live,name))  # Restored after the test.
    for name,value in values.items(): monkeypatch.setenv(name,value)
    return values


def test_target_is_read_from_the_environment(monkeypatch):
    values=target_environment(monkeypatch)
    live.configure_target()
    assert [str(live.USER),str(live.DEVICE),live.EXPECTED_FP,live.FIREBASE_PROJECT]==list(values.values())


@pytest.mark.parametrize('value',[None,'','not-valid!','00000000-0000-0000-0000-000000000000'])
@pytest.mark.parametrize('name',list(live.TARGET_VARIABLES))
def test_missing_or_invalid_target_stops_before_the_database(monkeypatch,name,value):
    values=target_environment(monkeypatch)
    if value is None: monkeypatch.delenv(name)
    else: monkeypatch.setenv(name,value)
    monkeypatch.setattr(live,'load_env_file',lambda *a:None)
    monkeypatch.setattr(live,'gate',lambda:pytest.fail('Reached the database'))
    monkeypatch.setattr('sys.argv',['s10_be13_live','observe'])
    with pytest.raises(SystemExit) as stopped: live.main()
    message=str(stopped.value)
    assert name in message and not any(other in message for other in values if other!=name)
    assert not any(secret in message for secret in values.values()) and 'not-valid!' not in message


def test_source_has_no_real_target():
    assert live.USER.int==live.DEVICE.int==0 and live.EXPECTED_FP==live.FIREBASE_PROJECT==''
