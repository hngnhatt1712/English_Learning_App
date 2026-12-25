"""User-authorized, single-registration BE13 acceptance harness, never broad dispatch.

Default observe is read-only. Explicit send delegates to the production dispatcher;
no SQL business-data writes other than its normal ledger path, no retry loop.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import DeviceToken, ReminderAttempt, ReminderEvent, ReminderReceipt
from app.repositories import reminder_dispatch_repository as ledger
from app.services.cli_environment import load_env_file
from app.services.notification_facts_service import collect_notification_facts
from app.services.notification_payload import NotificationPayload
from app.services.notification_service import NotificationService
from app.services.reminder_dispatch import DispatchCounts, ReminderDispatcher
from app.services.reminder_policy import eligible_types, reminder_payload
from app.services.reminder_runtime import firebase_config, firebase_service
from tests.s10_be13_dev import gate, snapshot

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'app/build/s10-be13-live'
# The registration under test comes from the environment, never from source code.
# These placeholders match no row, so every check fails until configure_target() runs.
USER = DEVICE = UUID(int=0)
EXPECTED_FP = FIREBASE_PROJECT = ''
TARGET_VARIABLES = {
    'S10_BE13_USER_ID': 'user UUID',
    'S10_BE13_DEVICE_ID': 'device_tokens.id UUID',
    'S10_BE13_TOKEN_SHA256': 'SHA-256 of the FCM token, 64 lowercase hex characters',
    'S10_BE13_FIREBASE_PROJECT': 'Firebase project ID',
}
# Empty outside Windows: the offline guard tests import this module on any system.
ADB = str(Path(os.environ.get('LOCALAPPDATA', ''))/'Android/Sdk/platform-tools/adb.exe')
SERIAL = 'emulator-5554'
PKG = 'com.nhom21.english_learning_app'


def configure_target():
    """Read the single registration this harness may touch; name every bad variable, never its value."""
    global USER, DEVICE, EXPECTED_FP, FIREBASE_PROJECT
    values={name:os.environ.get(name,'').strip() for name in TARGET_VARIABLES}
    def valid(name,value):
        if name.endswith('_ID'):
            try: return UUID(value).int!=0
            except ValueError: return False
        return re.fullmatch('[0-9a-f]{64}' if name.endswith('_SHA256') else '[a-z][a-z0-9-]{4,28}[a-z0-9]',value) is not None
    bad=[f'{name} ({TARGET_VARIABLES[name]})' for name,value in values.items() if not valid(name,value)]
    if bad: raise SystemExit('Set these environment variables before running, missing or invalid: '+', '.join(bad))
    USER,DEVICE=UUID(values['S10_BE13_USER_ID']),UUID(values['S10_BE13_DEVICE_ID'])
    EXPECTED_FP,FIREBASE_PROJECT=values['S10_BE13_TOKEN_SHA256'],values['S10_BE13_FIREBASE_PROJECT']


def save(name, value):
    (OUT/(name+'.json')).write_text(json.dumps(value,default=str,indent=2)+'\n',encoding='utf8')


def preferences():
    raw=subprocess.run([ADB,'-s',SERIAL,'exec-out','run-as',PKG,'cat',
        'files/datastore/user_prefs.preferences_pb'],capture_output=True,check=True,timeout=30).stdout
    def fields(data):
        def number(pos):
            value=shift=0
            while True:
                byte=data[pos]; pos+=1; value|=(byte&127)<<shift
                if byte<128: return value,pos
                shift+=7
        pos=0
        while pos<len(data):
            tag,pos=number(pos)
            if tag&7==0: value,pos=number(pos)
            elif tag&7==2:
                size,pos=number(pos); value=data[pos:pos+size]; pos+=size
            else: raise ValueError('Unexpected preferences wire type')
            yield tag>>3,value
    result={}
    for field,entry in fields(raw):
        if field!=1: continue
        pair=dict(fields(entry)); key=pair[1].decode(); value=dict(fields(pair[2]))
        if 5 in value: result[key]=value[5].decode()
    return result


def binding(db):
    row = db.get(DeviceToken, DEVICE)
    assert row is not None and row.user_id==USER and row.platform=='android'
    assert row.generation==1 and row.registration_revision==2
    assert hashlib.sha256(row.fcm_token.encode()).hexdigest()==EXPECTED_FP
    assert db.scalar(select(text('count(*)')).select_from(DeviceToken).where(DeviceToken.user_id==USER))==1
    return row


def observe(engine):
    now=datetime.now(UTC)
    with Session(engine) as db, db.begin():
        db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        row=binding(db)
        facts=collect_notification_facts(db,USER,now=now)
        assert facts is not None
        token=row.fcm_token
        result={'at':now,'registration':{'id':row.id,'owner':row.user_id,'platform':row.platform,'generation':row.generation,'revision':row.registration_revision,'created_at':row.created_at,'updated_at':row.updated_at,'fingerprint':EXPECTED_FP},'facts':asdict(facts),'eligible_types':eligible_types(facts,facts.business_date),'ledger':{}}
        for model in (ReminderEvent,ReminderReceipt,ReminderAttempt):
            rows=db.scalars(select(model)).all()
            result['ledger'][model.__tablename__]=[{c.name:getattr(r,c.name) for c in model.__table__.columns} for r in rows]
    prefs=preferences()
    result['android']={'jwt_present':bool(prefs.get('access_token')),'synced':prefs.get('fcm_sync_status')=='synced','token_exact_match':prefs.get('fcm_registration_token')==token}
    assert result['android']['jwt_present'] and result['android']['token_exact_match']
    with httpx.Client(timeout=15) as client:
        response=client.get('http://127.0.0.1:8000/api/v1/auth/me',headers={'Authorization':'Bearer '+prefs['access_token']})
        assert response.status_code==200 and response.json()['data']['id']==str(USER)
        result['android']['restored_jwt_me_status']=response.status_code
    return result


class AudienceTransport:
    def __init__(self, engine, delegate):
        self.engine=engine
        self.delegate=delegate
        self.results=[]

    def send(self, *, token, data):
        with Session(self.engine) as db, db.begin():
            db.execute(text('SET TRANSACTION READ ONLY'))
            assert binding(db).fcm_token==token
        assert not self.results, 'One transport success maximum per invocation'
        value=self.delegate.send(token=token,payload=NotificationPayload.from_data(data))
        self.results.append({'at':datetime.now(UTC),'message_id':value,'project':FIREBASE_PROJECT})
        save('provider-result',self.results)
        return value


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('observe','backup','init','dry-run','send','dedup'))
    args=parser.parse_args()
    load_env_file(str(ROOT/'backend/.env'))
    configure_target()
    OUT.mkdir(exist_ok=True)
    assert os.environ.get('FCM_ENABLED','false').lower()=='false'
    engine,url,identity,_=gate()
    assert url.username is not None and url.database is not None
    cfg=Config(); cfg.set_main_option('script_location',str(ROOT/'backend/alembic'))
    heads=ScriptDirectory.from_config(cfg).get_heads()
    with engine.connect() as conn,conn.begin():
        conn.execute(text('SET TRANSACTION READ ONLY'))
        identity['revision']=conn.scalar(text('SELECT version_num FROM alembic_version'))
    assert heads==[identity['revision']]
    report={'mode':args.mode,'at':datetime.now(UTC),'db':identity,'source_heads':heads,'sender_before':False}
    try:
        report['observation']=observe(engine)
        if args.mode=='dry-run':
            with engine.connect() as c,c.begin():
                c.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
                report['baseline_before']=snapshot(c)
            with Session(engine) as db,db.begin():
                db.execute(text('SET TRANSACTION READ ONLY'))
                binding(db)
                facts=collect_notification_facts(db,USER,now=datetime.now(UTC))
                assert facts is not None
                report['selected_bindings']=[str(r[0]) for r in db.execute(ledger.available_devices(USER,facts.business_date,'daily_reminder').where(DeviceToken.id==DEVICE)).all()]
                report['payload']=reminder_payload('daily_reminder',facts.due_count).to_data()
            with engine.connect() as c,c.begin():
                c.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
                assert snapshot(c)==report['baseline_before']
            report['zero_writes_verified']=True
        if args.mode=='backup':
            directory=ROOT/'backend/backups'/('s10_be13_live_'+datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ'))
            directory.mkdir()
            principal=subprocess.check_output(['whoami'],text=True).strip()
            subprocess.run(['icacls',str(directory),'/inheritance:r','/grant:r',principal+':(OI)(CI)F','*S-1-5-18:(OI)(CI)F'],capture_output=True,check=True)
            archive=directory/'before.dump'
            with archive.open('wb') as output:
                subprocess.run(['docker','exec','english_learning_app_db','pg_dump','-U',url.username,'-d',url.database,'-Fc'],stdout=output,stderr=subprocess.PIPE,check=True,timeout=90)
            subprocess.run(['docker','exec','-i','english_learning_app_db','pg_restore','--list'],input=archive.read_bytes(),capture_output=True,check=True,timeout=30)
            report['backup']={'private_path':str(archive.relative_to(ROOT)),'bytes':archive.stat().st_size,'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'list_readable':True,'restore_tested':False,'acl_restricted':True}
            with engine.connect() as c,c.begin():
                c.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
                report['baseline']=snapshot(c)
        elif args.mode in ('init','send','dedup'):
            os.environ['FCM_ENABLED']='true'
            try:
                config=firebase_config()
                import contextlib
                import io

                from app.cli.send_reminders import main as cli_main
                os.environ['OWLA_REMINDER_DATABASE_URL']=url.render_as_string(hide_password=False)
                capture=io.StringIO()
                with contextlib.redirect_stdout(capture):
                    report['cli_preflight_exit']=cli_main(['--preflight'])
                report['cli_preflight']=json.loads(capture.getvalue())
                assert report['cli_preflight_exit']==0
                real=firebase_service(config)
                from firebase_admin import get_app
                report['firebase_project']=get_app('owla-reminders').project_id
                assert report['firebase_project']==FIREBASE_PROJECT
                if args.mode in ('send','dedup'):
                    assert (OUT/'backup.json').exists()
                    assert json.loads((OUT/'dry-run.json').read_text())['zero_writes_verified']
                    obs=report['observation']; day=datetime.fromisoformat(str(obs['at'])).astimezone(__import__('zoneinfo').ZoneInfo('Asia/Ho_Chi_Minh')).date()
                    assert 'daily_reminder' in obs['eligible_types']
                    transport=AudienceTransport(engine,real)
                    service=NotificationService(transport)
                    counts=DispatchCounts()
                    with Session(engine) as db,db.begin():
                        binding(db)
                        available=db.execute(ledger.available_devices(USER,day,'daily_reminder').where(DeviceToken.id==DEVICE)).all()
                        report['selected_bindings']=[str(r[0]) for r in available]
                        if available:
                            assert args.mode=='send', 'Dedup must not claim another available binding'
                            event=ledger.event_id_for(db,USER,day,'daily_reminder')
                        else: event=None
                    if event:
                        ReminderDispatcher(engine,service,simulated=False).deliver(ledger.ReceiptKey(event,DEVICE,1),USER,day,'daily_reminder',uuid4(),counts)
                    report['dispatch_counts']=asdict(counts)
                    report['provider_results']=transport.results
                    report['after']=observe(engine)
            finally:
                os.environ['FCM_ENABLED']='false'
                os.environ.pop('OWLA_REMINDER_DATABASE_URL',None)
        report['status']='completed'
    except Exception as exc:  # noqa: BLE001 -- driver/SDK messages can expose credentials.
        report.update(status='blocked_or_failed',safe_error_type=type(exc).__name__)
        # Never emit raw driver/SDK messages or tracebacks.
    finally:
        report['sender_after']=os.environ.get('FCM_ENABLED','false')
        save(args.mode,report)
        print(json.dumps({k:v for k,v in report.items() if k not in ('baseline','observation','after')},default=str))
        engine.dispose()
    return 0 if report['status']=='completed' else 1


if __name__=='__main__':
    raise SystemExit(main())
