"""Portable per-match team-logo snapshots and a reusable local logo library."""
from __future__ import annotations
import base64, hashlib, json, re, struct, uuid, zlib
from pathlib import Path

MAX_BYTES=1024*1024
ASSET=re.compile(r'[0-9a-f]{64}\.png\Z')

def read(path, default):
    try:return json.loads(Path(path).read_text())
    except (OSError,ValueError):return default

def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.tmp');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2));tmp.replace(path)

def png_bytes(data_url):
    if not isinstance(data_url,str) or not data_url.startswith('data:image/png;base64,') or len(data_url)>MAX_BYTES*1.4:
        raise ValueError('请选择有效的队标图片。')
    try:raw=base64.b64decode(data_url.split(',',1)[1],validate=True)
    except ValueError:raise ValueError('队标图片内容无效。') from None
    if len(raw)>MAX_BYTES or raw[:8]!=b'\x89PNG\r\n\x1a\n':raise ValueError('队标图片内容无效。')
    pos=8;packed=b'';size=None;ended=False
    while pos+12<=len(raw):
        length=struct.unpack('>I',raw[pos:pos+4])[0];tag=raw[pos+4:pos+8];end=pos+12+length
        if end>len(raw):raise ValueError('队标图片不完整。')
        content=raw[pos+8:pos+8+length];crc=struct.unpack('>I',raw[pos+8+length:end])[0]
        if zlib.crc32(tag+content)&0xffffffff!=crc:raise ValueError('队标图片校验失败。')
        if tag==b'IHDR':
            if size is not None or pos!=8 or length!=13:raise ValueError('队标图片格式无效。')
            w,h,depth,color,comp,filt,interlace=struct.unpack('>IIBBBBB',content)
            if not (0<w<=1024 and 0<h<=1024) or depth!=8 or color not in (2,6) or (comp,filt,interlace)!=(0,0,0):raise ValueError('队标图片尺寸或格式无效。')
            size=(w,h,3 if color==2 else 4)
        elif tag==b'IDAT':packed+=content
        elif tag==b'IEND':
            if length or end!=len(raw):raise ValueError('队标图片格式无效。')
            ended=True;break
        elif tag[0]&32==0:raise ValueError('队标图片格式无效。')
        pos=end
    if not size or not ended:raise ValueError('队标图片不完整。')
    expected=size[1]*(1+size[0]*size[2]);decoder=zlib.decompressobj()
    try:decoded=decoder.decompress(packed,expected+1)
    except zlib.error:raise ValueError('队标图片内容无效。') from None
    if len(decoded)!=expected or not decoder.eof or decoder.unused_data:raise ValueError('队标图片内容无效。')
    return raw

def asset_bytes(directory,asset):
    if not isinstance(asset,str) or not ASSET.fullmatch(asset):return None
    base=Path(directory).resolve();p=base/asset
    if not p.resolve().is_relative_to(base):return None
    try:
        raw=p.read_bytes()
        if len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=asset[:-4]:return None
        return raw
    except OSError:return None

def data_uri(raw):return 'data:image/png;base64,'+base64.b64encode(raw).decode() if raw else ''

def project_logos(project):
    doc=read(Path(project)/'.jett/team-branding.json',{})
    return doc.get('teams',{}) if isinstance(doc,dict) and isinstance(doc.get('teams',{}),dict) else {}

def response(project,support,names):
    entries=project_logos(project);teams={}
    for key,name in names.items():
        item=entries.get(key,{})
        if not isinstance(item,dict):item={}
        raw=asset_bytes(Path(project)/'assets/team-logos',item.get('asset'))
        teams[key]={'name':name,'data_url':data_uri(raw),'missing':bool(item.get('asset') and not raw)}
    library=read(Path(support)/'team-logo-library.json',[]);profiles=[]
    for item in library if isinstance(library,list) else []:
        if not isinstance(item,dict):continue
        raw=asset_bytes(Path(support)/'team-logos',item.get('asset'))
        if raw:profiles.append({'id':item['id'],'name':str(item.get('name','')),'data_url':data_uri(raw)})
    return {'project':str(project),'teams':teams,'library':profiles}

def mutate(project,support,names,payload):
    if payload.get('action') == 'template':
        profiles = payload.get('profiles')
        if not isinstance(profiles, dict) or set(profiles)-set('ABCDEF'):
            raise ValueError('模板队标引用无效。')
        library = read(Path(support)/'team-logo-library.json', [])
        library = library if isinstance(library, list) else []
        pending = {}
        for key,identity in profiles.items():
            item = next((x for x in library if isinstance(x,dict) and x.get('id')==identity), None)
            raw = asset_bytes(Path(support)/'team-logos', item.get('asset')) if item else None
            if not raw: raise ValueError('模板中的常用队标已被删除，请重新选择。')
            pending[key] = raw
        entries = project_logos(project)
        directory = Path(project)/'assets/team-logos'
        if pending: directory.mkdir(parents=True,exist_ok=True)
        for key,raw in pending.items():
            asset = hashlib.sha256(raw).hexdigest()+'.png'
            (directory/asset).write_bytes(raw);entries[key]={'asset':asset}
        if pending: write(Path(project)/'.jett/team-branding.json',{'version':1,'teams':entries})
        return response(project,support,names)
    key=str(payload.get('team',''))
    if key not in names:raise ValueError('请选择本场比赛中的队伍。')
    action=payload.get('action');entries=project_logos(project)
    if action=='delete_profile':
        library=read(Path(support)/'team-logo-library.json',[])
        if not isinstance(library,list):library=[]
        write(Path(support)/'team-logo-library.json',[x for x in library if isinstance(x,dict) and x.get('id')!=payload.get('profile')])
        return response(project,support,names)
    if action=='remove':entries.pop(key,None)
    elif action in ('upload','select'):
        library=read(Path(support)/'team-logo-library.json',[])
        if not isinstance(library,list):library=[]
        if action=='select':
            item=next((x for x in library if isinstance(x,dict) and x.get('id')==payload.get('profile')),None)
            raw=asset_bytes(Path(support)/'team-logos',item.get('asset')) if item else None
            if not raw:raise ValueError('常用队标已失效，请重新上传。')
        else:raw=png_bytes(payload.get('data_url'))
        asset=hashlib.sha256(raw).hexdigest()+'.png'
        directory=Path(project)/'assets/team-logos';directory.mkdir(parents=True,exist_ok=True);(directory/asset).write_bytes(raw)
        entries[key]={'asset':asset}
        if action=='upload' and payload.get('save_library'):
            name=str(payload.get('name') or names[key]).strip()[:80]
            if not name:raise ValueError('请填写常用队标名称。')
            if not any(isinstance(x,dict) and x.get('asset')==asset and x.get('name')==name for x in library):
                if len(library)>=32:raise ValueError('常用队标已达到 32 个，请先删除不再使用的队标。')
                folder=Path(support)/'team-logos';folder.mkdir(parents=True,exist_ok=True);(folder/asset).write_bytes(raw)
                library.append({'id':uuid.uuid4().hex,'name':name,'asset':asset});write(Path(support)/'team-logo-library.json',library)
    else:raise ValueError('队标操作无效。')
    write(Path(project)/'.jett/team-branding.json',{'version':1,'teams':entries})
    return response(project,support,names)

def render_logos(project,names):
    entries=project_logos(project);result={}
    for key,name in names.items():
        item=entries.get(key,{})
        if isinstance(item,dict):
            raw=asset_bytes(Path(project)/'assets/team-logos',item.get('asset'))
            if raw:result[name]=data_uri(raw)
    return result
