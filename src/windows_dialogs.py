"""Authenticated current-user pipe to the Windows desktop's native dialogs."""
from __future__ import annotations
import json,os,re


def choose(kind,prompt):
    pipe=os.environ.get('JETT_DIALOG_PIPE','');token=os.environ.get('JETT_DIALOG_TOKEN','')
    if not re.fullmatch(r'jett-[A-Za-z0-9-]+',pipe) or not token:
        raise ValueError('请从 JETT DATA 桌面应用打开文件选择窗口。')
    try:
        with open('\\\\.\\pipe\\'+pipe,'r+b',buffering=0) as connection:
            request=json.dumps({'token':token,'kind':kind,'prompt':prompt},ensure_ascii=False).encode('utf-8')+b'\n'
            connection.write(request)
            raw=connection.readline(1024*1024)
        result=json.loads(raw.decode('utf-8'))
        if result.get('error'):raise ValueError(result['error'])
        paths=result.get('paths')
        if paths is None:return None
        if not isinstance(paths,list) or any(not isinstance(p,str) or not p or '\0' in p for p in paths):raise ValueError('文件选择结果无效。')
        return paths or None
    except (OSError,ValueError) as error:
        if isinstance(error,ValueError) and not isinstance(error,json.JSONDecodeError):raise
        raise ValueError('无法打开文件选择窗口，请重试。') from error
