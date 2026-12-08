"""Scoped administration and secret-free audit exports, including native SkillSwap events."""
import base64
import csv
from datetime import datetime, timezone, timedelta
import hashlib
import hmac
import io
import json
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlencode
import zipfile
from xml.sax.saxutils import escape
import requests
from flask import Response, abort, g, jsonify, render_template, request

def node_request(app,who,path):
    origin=app.config.get('SKILLSWAP_ORIGIN','');secret=app.config.get('SKILLSWAP_BRIDGE_SECRET','')
    if not origin or not secret:raise ValueError('SkillSwap service is not configured; no partial combined export was generated.')
    identity={'email':who['email'],'name':who['name'],'sid':who['id'],'csrf':who['csrf'],'manager':True,'at':time.time()}
    encoded=base64.urlsafe_b64encode(json.dumps(identity,separators=(',',':')).encode()).decode().rstrip('=')
    signature=hmac.new(secret.encode(),'\n'.join(['GET',path,hashlib.sha256(b'').hexdigest(),encoded]).encode(),hashlib.sha256).hexdigest()
    try:
        r=requests.get(origin+path,headers={'X-PunithHub-Identity':encoded,'X-PunithHub-Signature':signature},timeout=25,allow_redirects=False)
        if r.status_code!=200:raise ValueError('SkillSwap logs unavailable; retry before exporting all logs.')
        return r.json()
    except requests.RequestException:raise ValueError('SkillSwap is offline; no partial combined export was generated.') from None

def safe_cell(value):
    text=str(value if value is not None else '')
    return "'"+text if text.lstrip().startswith(('=','+','-','@','\t','\r')) else text

def export_rows(records,fmt):
    headings=['app','time_utc','actor','action','details']
    values=[headings]+[[str(r.get(k,'') or '') for k in headings] for r in records]
    if fmt=='csv':
        out=io.StringIO();w=csv.writer(out);w.writerows([[safe_cell(v) for v in row] for row in values]);return ('\ufeff'+out.getvalue()).encode('utf-8'),'text/csv; charset=utf-8'
    if fmt!='xlsx':raise ValueError('Choose csv or xlsx.')
    out=io.BytesIO()
    def clean(t):return escape(re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]','',t))
    sheet='<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+''.join('<row r="'+str(i)+'">'+''.join('<c t="inlineStr"><is><t xml:space="preserve">'+clean(v)+'</t></is></c>' for v in row)+'</row>' for i,row in enumerate(values,1))+'</sheetData></worksheet>'
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml','<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Activity logs" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml',sheet)
    return out.getvalue(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'

def install_admin_tools(app,store,login_required):
    @app.get('/projects/<slug>/admin')
    @login_required
    def project_admin(slug):
        if not store.can_manage(g.user,slug):abort(403)
        with store.db() as db:
            if not db.execute('SELECT 1 FROM projects WHERE slug=?',(slug,)).fetchone():abort(404)
        return render_template('index.html',page='admin',slug=slug)
    @app.get('/api/manage/logs')
    @login_required
    def logs():
        selected=request.args.get('app','all');action=request.args.get('action','').strip()[:100];actor=request.args.get('actor','').strip()[:254]
        if not re.fullmatch('[a-z][a-z0-9-]{0,39}',selected):raise ValueError('Invalid project filter.')
        if selected in ('all','hub') and not g.user['is_admin']:abort(403)
        if selected not in ('all','hub') and not store.can_manage(g.user,selected):abort(403)
        def date_arg(name,default):
            text=request.args.get(name) or default
            try:return datetime.strptime(text,'%Y-%m-%d').replace(tzinfo=timezone.utc)
            except ValueError:raise ValueError('Dates must be YYYY-MM-DD.') from None
        start=date_arg('start','1970-01-01');end=date_arg('end','2099-12-31')+timedelta(days=1)
        if start>=end:raise ValueError('Start date must be before end date.')
        records=[]
        with store.db() as db:
            for r in db.execute('SELECT a.*,p.email FROM audit a LEFT JOIN people p ON p.id=a.actor WHERE a.at>=? AND a.at<? ORDER BY a.id',(start.timestamp(),end.timestamp())):
                d=json.loads(r['details']);scope=d.get('slug','hub') if isinstance(d,dict) else 'hub'
                if selected not in ('all',scope):continue
                records.append({'app':scope,'time_utc':datetime.fromtimestamp(r['at'],timezone.utc).isoformat(),'actor':r['email'] or '', 'action':r['action'],'details':r['details']})
        if selected in ('all','skillswap') and app.config.get('SKILLSWAP_ORIGIN'):
            offset=0
            while True:
                page=node_request(app,g.user,'/api/admin/logs?'+urlencode({'start':start.strftime('%Y-%m-%d'),'end':(end-timedelta(days=1)).strftime('%Y-%m-%d'),'action':action,'offset':offset}))
                records.extend({'app':'skillswap','time_utc':str(r['at'])+'Z','actor':r['actor'] or '', 'action':r['action'],'details':json.dumps(r['details'])} for r in page)
                if len(page)<1000:break
                offset+=1000
        if selected in ('all','signallab'):
            path=Path(app.config['DATA_DIR'])/'signallab.sqlite3'
            if path.exists():
                db=sqlite3.connect(f'{path.resolve().as_uri()}?mode=ro',uri=True);db.row_factory=sqlite3.Row
                try:
                    for r in db.execute('SELECT a.*,u.email FROM audit_events a LEFT JOIN users u ON u.id=a.actor_id'):
                        stamp=r['created_at'];dt=datetime.fromisoformat(str(stamp).replace('Z','+00:00')).replace(tzinfo=timezone.utc) if isinstance(stamp,str) else datetime.fromtimestamp(stamp,timezone.utc)
                        if start<=dt<end:records.append({'app':'signallab','time_utc':dt.isoformat(),'actor':r['email'] or '', 'action':r['action'],'details':r['details_json']})
                finally:db.close()
        records=[r for r in records if action.lower() in r['action'].lower() and actor.lower() in r['actor'].lower()]
        records.sort(key=lambda r:r['time_utc'])
        if request.args.get('format'):
            fmt=request.args['format'];body,mime=export_rows(records,fmt)
            return Response(body,content_type=mime,headers={'Content-Disposition':f'attachment; filename="punithhub-{selected}-logs.{fmt}"'})
        return jsonify(total=len(records),logs=records[-100:])
