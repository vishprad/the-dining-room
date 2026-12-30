import json, sys, tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from backend import db
from backend.app import app
with tempfile.TemporaryDirectory() as temp:
    db.DB_PATH = Path(temp) / 'staff-test.db'
    with TestClient(app) as client:
        for line in sys.stdin:
            try:
                q=json.loads(line)
                args={'json':q['body']} if q.get('body') is not None else {}
                res=client.request(q.get('method','GET'),q['path'],**args)
                print(json.dumps({'id':q['id'],'status':res.status_code,'body':res.json()}),flush=True)
            except Exception as err:
                print(json.dumps({'id':q['id'],'status':500,'body':{'error':str(err)}}),flush=True)
