"""Resolve explicit video references without requiring Windows symlink privileges."""
from __future__ import annotations
import json
from pathlib import Path


def read(path):
    try:return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}


def references(project, document=None):
    root=Path(project)
    doc=document if document is not None else (read(root/'.jett/project.json') or read(root/'project.json'))
    result={}
    for name,entry in doc.get('video_imports',{}).items():
        if not isinstance(entry,dict) or entry.get('mode')!='reference' or not entry.get('source'):continue
        if not name or '/' in name or '\\' in name or name in {'.','..'}:continue
        result['videos/'+name]=Path(entry['source'])
    for name,source in read(root/'.jett/media-links.json').items():
        parts=Path(name.replace('\\','/'))
        if parts.is_absolute() or '..' in parts.parts:continue
        result[parts.as_posix()]=Path(source)
    return result


def resolve_media(project, candidate):
    root=Path(project);path=Path(candidate)
    if not path.is_absolute():path=root/path
    if path.is_file():return path
    try:relative=path.relative_to(root).as_posix()
    except ValueError:return path
    return references(root).get(relative,path)
