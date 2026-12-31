"""Local-only chart catalogue; PNGs are the exact files produced by the renderer."""
from __future__ import annotations
import errno,hashlib,json,os,secrets,shutil,struct,tempfile,zipfile
from datetime import datetime
from pathlib import Path

CATEGORIES={'run_report':'比赛战报','match_report':'比赛战报','team_reports':'球队数据','player_cards':'球员数据卡'}
def read(path):
    try:return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}
def fingerprint(project:Path,settings:dict,app:Path)->str:
    h=hashlib.sha256();doc=read(project/'.jett/project.json') or read(project/'project.json');draft=read(project/'.jett/draft.json')
    def add(name,data):h.update(name.encode());h.update(b'\0');h.update(data)
    content={k:doc.get(k) for k in ['name','match_metadata','roster_snapshot','team_names']}
    content['shot_points']=doc.get('record_state',{}).get('shot_points',[])
    content['settings']={k:settings.get(k) for k in ['language','charts']}
    content['config']=draft.get('match_config',read(project/'match_config.json'))
    add('metadata',json.dumps(content,ensure_ascii=False,sort_keys=True).encode())
    add('events',str(draft['events_csv']).encode() if 'events_csv' in draft else (project/'events.csv').read_bytes())
    for relative in ['.jett/team-branding.json','player_minutes.csv']:
        p=project/relative
        if p.is_file():add(relative,p.read_bytes())
    for root in [project/'assets',app/'templates']:
        if root.is_dir():
            for p in sorted(root.rglob('*')):
                if p.is_file() and not p.is_symlink():add(str(p.relative_to(root)),p.read_bytes())
    # Only rendering inputs should invalidate generated charts. Changing how
    # downloads are saved does not change the cached images.
    for relative in ['main.py','tools/render_images.js','src/stats_engine.py','src/game_clock.py','src/time_mapping.py','src/image_generator.py','src/player_rating.py','assets/cover_sports.css','assets/cover_sports.js','assets/report_branding.js','assets/report_names.js','assets/report_styles.css','assets/locales.js','assets/sports-locales.js','assets/sports-locales.json','assets/i18n.js','src/localization.py']:
        p=app/relative
        if p.is_file():add(relative,p.read_bytes())
    if settings.get('charts', {}).get('city'):
        for p in sorted((app/'assets/cities').glob('*')):
            if p.is_file():add('city/'+p.name,p.read_bytes())
        for relative in ['assets/report_city.js','assets/report_city.css']:
            p=app/relative
            if p.is_file():add(relative,p.read_bytes())
    return h.hexdigest()
def preserve_images(run:Path):
    root=run/'output/images'
    if not root.is_dir():return
    cache=run/'.jett/chart-renders'/secrets.token_hex(8)/'images';cache.parent.mkdir(parents=True)
    root.rename(cache)
    # The catalogue needs the final PNGs, not temporary HTML and copied fonts.
    for p in list(cache.iterdir()):
        if p.name.startswith('_'):
            if p.is_dir():shutil.rmtree(p)
            else:p.unlink()
    dest=run/'.jett/chart-render-latest.json'
    dest.write_text(json.dumps({'path':cache.relative_to(run).as_posix()}),encoding='utf-8')

def publish(project:Path,run:Path,key:str):
    items=[];root=run/'output/images'
    saved=read(run/'.jett/chart-render-latest.json').get('path')
    if saved:
        candidate=(run/saved).resolve()
        if candidate.is_relative_to(run.resolve()) and candidate.is_dir():root=candidate
    for p in sorted(root.rglob('*.png')):
        rel=p.relative_to(root);category=CATEGORIES.get(rel.parts[0])
        if not category or p.is_symlink():continue
        with p.open('rb') as image: data=image.read(24)
        if len(data)<24 or data[:8]!=b'\x89PNG\r\n\x1a\n':continue
        width,height=struct.unpack('>II',data[16:24]);path=p.resolve().relative_to(project.resolve()).as_posix()
        items.append({'id':hashlib.sha256(path.encode()).hexdigest(),'path':path,'name':p.stem,'category':category,'width':width,'height':height,'bytes':p.stat().st_size})
    if not items:return
    value={'schema':1,'key':key,'created_at':datetime.now().astimezone().isoformat(timespec='seconds'),'items':items}
    dest=project/'.jett/chart-gallery.json';dest.parent.mkdir(parents=True,exist_ok=True);temp=dest.with_suffix('.'+secrets.token_hex(4)+'.tmp')
    try:temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temp,dest)
    finally:temp.unlink(missing_ok=True)
def manifest(project):return read(project/'.jett/chart-gallery.json')
def resolve(project:Path,item:dict)->Path:
    relative=Path(str(item.get('path','')))
    if relative.is_absolute() or '..' in relative.parts:raise ValueError('图表路径无效。')
    p=(project/relative).resolve()
    if not p.is_relative_to(project.resolve()) or not p.is_file() or p.suffix.lower()!='.png':raise ValueError('图表文件缺失，请重新生成。')
    if 'bytes' in item and item['bytes'] != p.stat().st_size:
        raise ValueError('图表文件缺失，请重新生成。')
    return p
def listing(project,key):
    doc=manifest(project);items=[]
    eligible=[i for i in doc.get('items',[]) if i.get('category') in CATEGORIES.values()]
    for item in eligible:
        try:resolve(project,item)
        except (ValueError,OSError):continue
        items.append({k:v for k,v in item.items() if k!='path'})
    return {'project':str(project),'key':doc.get('key',''),'stale':bool(items) and doc.get('key')!=key,'created_at':doc.get('created_at',''),'items':items,'missing':len(eligible)-len(items)}
def selected(project,ids,key):
    doc=manifest(project)
    if key!=doc.get('key'):raise ValueError('图表版本已变化，请刷新图库后下载。')
    if not isinstance(ids,list) or not ids or len(ids)>10000 or any(not isinstance(v,str) for v in ids):raise ValueError('请先选择要下载的图表。')
    lookup={i['id']:i for i in doc.get('items',[]) if i.get('category') in CATEGORIES.values()}
    if any(i not in lookup for i in ids):raise ValueError('所选图表已变化，请刷新图库。')
    return [(lookup[i],resolve(project,lookup[i])) for i in dict.fromkeys(ids)]
def _exclusive_image_copy(source, target):
    try:
        os.link(source, target)
    except FileExistsError:
        raise
    except OSError:
        # USB/exFAT and some Windows shares do not support hard links.
        with source.open('rb') as image:
            output = target.open('xb')
            try:
                with output:
                    shutil.copyfileobj(image, output)
            except OSError:
                target.unlink(missing_ok=True)
                raise


def _names(target):
    yield target
    number = 2
    while True:
        yield target.with_name(f'{target.stem} ({number}){target.suffix}')
        number += 1


def _save_file(source, target):
    # A previous download or another running export may already own this name.
    for candidate in _names(target):
        try:
            _exclusive_image_copy(source, candidate)
            return candidate
        except FileExistsError:
            continue


def _write_download(entries, destination, archive):
    name = 'JETT_图表_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '_' + secrets.token_hex(3)
    with tempfile.TemporaryDirectory(prefix='.jett-charts-', dir=destination, ignore_cleanup_errors=True) as tmp:
        stage = Path(tmp)
        if archive:
            temporary = stage / 'charts.zip'
            with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_STORED) as z:
                for item, source in entries:
                    parts = Path(item['path']).parts
                    if 'images' not in parts:
                        raise ValueError('图表路径无效。')
                    relative = Path(*parts[parts.index('images') + 1:])
                    z.write(source, relative.as_posix())
            return _save_file(temporary, destination / (name + '.zip'))

        # Keep all selected PNGs visible together. Copy bytes only, never the
        # cache's macOS hidden flag, and let the filesystem decide name equality.
        images = stage / 'png'
        images.mkdir()
        for _, source in entries:
            filename = source.name.lstrip('.')
            temporary = next(p for p in _names(images / filename) if not p.exists())
            shutil.copyfile(source, temporary)
            if len(entries) == 1:
                return _save_file(temporary, destination / filename)
        result = next(p for p in _names(destination / name) if not p.exists() and not p.is_symlink())
        images.rename(result)
        return result


def export(project: Path, ids: list, key: str, destination: Path, archive=True):
    entries = selected(project, ids, key)
    try:
        destination = Path(destination).resolve()
        if not destination.is_dir():
            raise ValueError('下载文件夹不可用。')
        result = _write_download(entries, destination, archive)
    except OSError as exc:
        if exc.errno == errno.ENOSPC:
            raise ValueError('磁盘空间不足，请清理空间或选择其他文件夹。') from exc
        if exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
            raise ValueError('无法保存图表，请检查文件夹写入权限或选择其他位置。') from exc
        raise
    return {'path': str(result), 'count': len(entries), 'archive': archive}
