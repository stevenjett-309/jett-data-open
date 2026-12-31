from pathlib import Path
import errno
from unittest.mock import patch
import json,os,stat,tempfile,unittest,zipfile
from src.chart_gallery import fingerprint,publish,listing,selected,export,preserve_images
import struct,zlib
def sample_png():
    def chunk(tag,data):return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',2,2,8,6,0,0,0))+chunk(b'IDAT',zlib.compress((b'\x00'+bytes([0,0,0,255])*2)*2))+chunk(b'IEND',b'')

class ChartGalleryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.project=self.root/'match';self.project.mkdir();self.app=self.root/'app';self.app.mkdir();self.settings={'language':'zh','charts':{'style':'arena'}}
        (self.project/'events.csv').write_text('Team,Player,Time,Event,Info,Object,Description\nA,p,1 - 0 : 10,2分球出手,进球,,\n');(self.project/'match_config.json').write_text('{"match_mode":"run"}');(self.project/'project.json').write_text('{"name":"赛", "roster_snapshot":{"A":[{"name":"p"}]}}')
        self.run=self.project/'.jett/runs/test';images=self.run/'output/images';self.images=images
        for name in ['run_report/总表.png','player_cards/A/同名.png','player_cards/B/同名.png','highlight_covers/A/封面.png']:
            p=images/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(sample_png())
        self.key=fingerprint(self.project,self.settings,self.app);publish(self.project,self.run,self.key)
    def test_final_pngs_survive_engine_cleanup_and_match_delivery_bytes(self):
        original={str(p.relative_to(self.images)):p.read_bytes() for p in self.images.rglob('*.png') if 'highlight_covers' not in p.parts}
        (self.images/'_html').mkdir();(self.images/'_html/temporary.html').write_text('temporary')
        preserve_images(self.run)
        self.assertFalse(self.images.exists())
        publish(self.project,self.run,self.key)
        data=listing(self.project,self.key);self.assertEqual(len(data['items']),3)
        self.assertFalse(list((self.run/'.jett/chart-renders').rglob('*.html')))
        self.assertEqual(sorted(original.values()),sorted(selected(self.project,[i['id'] for i in data['items']],self.key)[j][1].read_bytes() for j in range(3)))

    def test_same_png_catalogue_and_no_duplicate_shared_reports(self):
        data=listing(self.project,self.key);self.assertEqual(len(data['items']),3);self.assertFalse(data['stale']);self.assertEqual({i['category'] for i in data['items']},{'比赛战报','球员数据卡'});self.assertNotIn('path',data['items'][0]);self.assertTrue(all(i['width']==2 for i in data['items']))
    def test_new_scores_style_logo_roster_and_template_invalidate(self):
        for name,mutate in [
            ('scores',lambda:(self.project/'events.csv').write_text('changed')),
            ('style',lambda:self.settings.update(charts={'style':'classic'})),
            ('logo',lambda:((self.project/'assets').mkdir(exist_ok=True),(self.project/'assets/logo.png').write_bytes(b'logo'))),
            ('roster',lambda:(self.project/'project.json').write_text('{"roster_snapshot":{"A":[{"name":"new"}]}}')),
            ('template',lambda:((self.app/'templates').mkdir(exist_ok=True),(self.app/'templates/report.html').write_text('new'))),
        ]:
            before=fingerprint(self.project,self.settings,self.app);mutate();self.assertNotEqual(before,fingerprint(self.project,self.settings,self.app),name)
    def test_volatile_completion_fields_do_not_invalidate(self):
        p=self.project/'project.json';doc=json.loads(p.read_text());doc.update(updated_at='later',result_path='new',result_data_version='new',completed_at='later');p.write_text(json.dumps(doc));self.assertEqual(self.key,fingerprint(self.project,self.settings,self.app))
    def test_zip_selection_duplicates_and_same_name_players(self):
        data=listing(self.project,self.key);ids=[i['id'] for i in data['items'] if i['category']=='球员数据卡'];result=export(self.project,ids+ids,self.key,self.root)
        self.assertEqual(result['count'],2)
        with zipfile.ZipFile(result['path']) as z:
            self.assertEqual(set(z.namelist()),{'player_cards/A/同名.png','player_cards/B/同名.png'})
            for name in z.namelist():self.assertEqual(z.read(name),(self.images/name).read_bytes())
    def test_single_png_original_quality_and_never_overwrites(self):
        item=listing(self.project,self.key)['items'][0];a=export(self.project,[item['id']],self.key,self.root,False);b=export(self.project,[item['id']],self.key,self.root,False);self.assertNotEqual(a['path'],b['path']);self.assertEqual(Path(a['path']).read_bytes(),Path(b['path']).read_bytes());self.assertEqual(Path(a['path']).suffix,'.png')
    def test_original_png_downloads_are_visible_without_changing_hidden_cache(self):
        items=listing(self.project,self.key)['items'];ids=[item['id'] for item in items]
        sources=selected(self.project,ids,self.key)
        can_hide=hasattr(os,'chflags') and hasattr(stat,'UF_HIDDEN')
        if can_hide:
            for _,source in sources:os.chflags(source,source.stat().st_flags|stat.UF_HIDDEN)
        for identities in [ids,ids[:1],ids[:1]]:
            with self.subTest(count=len(identities)):
                result=export(self.project,identities,self.key,self.root,False);path=Path(result['path'])
                downloads=list(path.rglob('*.png')) if path.is_dir() else [path]
                self.assertEqual(len(downloads),len(identities))
                self.assertEqual(sorted(p.read_bytes() for p in downloads),sorted(p.read_bytes() for _,p in selected(self.project,identities,self.key)))
                self.assertTrue(all(not p.name.startswith('.') for p in downloads))
                if can_hide:self.assertTrue(all(not p.stat().st_flags&stat.UF_HIDDEN for p in downloads))
        if can_hide:self.assertTrue(all(p.stat().st_flags&stat.UF_HIDDEN for _,p in sources))
        self.assertFalse(list(self.root.glob('.jett-charts-*')))
    def test_missing_file_is_reported(self):
        item=next(self.images.rglob('*.png'));item.unlink();data=listing(self.project,self.key);self.assertEqual(data['missing'],1);self.assertEqual(len(data['items']),2)
    def test_wrong_version_unknown_ids_and_path_escape_are_rejected(self):
        ids=[listing(self.project,self.key)['items'][0]['id']]
        for identity,key in [(ids,'wrong'),(['../secret'],self.key),([],self.key)]:
            with self.assertRaises(ValueError):selected(self.project,identity,key)
        p=self.project/'.jett/chart-gallery.json';doc=json.loads(p.read_text());doc['items'][0]['path']='../secret.png';p.write_text(json.dumps(doc))
        with self.assertRaises(ValueError):selected(self.project,ids,self.key)
    def test_old_catalogue_covers_are_hidden_and_cannot_be_downloaded(self):
        p=self.project/'.jett/chart-gallery.json';doc=json.loads(p.read_text());cover={'id':'old-cover','category':'集锦封面','path':str((self.images/'highlight_covers/A/封面.png').relative_to(self.project))};doc['items'].append(cover);p.write_text(json.dumps(doc))
        data=listing(self.project,self.key);self.assertEqual(len(data['items']),3);self.assertEqual(data['missing'],0)
        with self.assertRaises(ValueError):selected(self.project,['old-cover'],self.key)
    def test_video_files_do_not_affect_stat_chart_cache(self):
        (self.project/'videos').mkdir();p=self.project/'videos/a.mov';p.write_bytes(b'video');self.assertEqual(self.key,fingerprint(self.project,self.settings,self.app));p.unlink();self.assertEqual(self.key,fingerprint(self.project,self.settings,self.app))

    def test_external_symlink_is_rejected(self):
        item=next(self.images.rglob('*.png'));outside=self.root/'secret.png';outside.write_bytes(item.read_bytes());item.unlink();item.symlink_to(outside);self.assertEqual(listing(self.project,self.key)['missing'],1)

    def test_batch_pngs_are_together_visible_and_same_name_players_are_distinct(self):
        ids = [item['id'] for item in listing(self.project,self.key)['items']]
        result = export(self.project, ids + ids, self.key, self.root, False)
        folder = Path(result['path'])
        self.assertEqual(result['count'],3)
        self.assertEqual({p.name for p in folder.iterdir()}, {'同名.png','同名 (2).png','总表.png'})
        self.assertTrue(all(p.read_bytes() == sample_png() for p in folder.iterdir()))
        self.assertFalse(list(self.root.glob('.jett-charts-*')))

    def test_truncated_chart_does_not_block_intact_selections(self):
        items = listing(self.project,self.key)['items']
        selected(self.project,[items[0]['id']],self.key)[0][1].write_bytes(b'bad')
        available = listing(self.project,self.key)
        self.assertEqual(available['missing'],1)
        with self.assertRaisesRegex(ValueError,'图表文件缺失'):
            export(self.project, [items[0]['id']], self.key, self.root, False)
        ids = [item['id'] for item in available['items']]
        self.assertEqual(export(self.project, ids, self.key, self.root, False)['count'],2)

    def test_download_failures_leave_no_partial_files(self):
        ids = [item['id'] for item in listing(self.project,self.key)['items']]
        destination = self.root/'Desktop'
        destination.mkdir()
        with patch('src.chart_gallery.shutil.copyfile', side_effect=PermissionError(errno.EACCES,'denied')):
            with self.assertRaisesRegex(ValueError, '写入权限'):
                export(self.project, ids, self.key, destination, False)
        with patch('src.chart_gallery.os.link', side_effect=OSError('exfat')), \
                patch('src.chart_gallery.shutil.copyfileobj', side_effect=OSError(errno.ENOSPC,'full')):
            with self.assertRaisesRegex(ValueError, '磁盘空间不足'):
                export(self.project, [ids[0]], self.key, destination, False)
        self.assertEqual(list(destination.iterdir()),[])

    def test_old_gallery_download_needs_consent_and_matching_project_key_and_images(self):
        import desktop_app
        with patch.dict(os.environ, {'JETT_DATA_ROOT':str(self.root/'data'),'JETT_SUPPORT_ROOT':str(self.root/'support')}):
            state = desktop_app.AppState()
        state.current_project = self.project
        self.addCleanup(state.playback_proxies.close)
        data = state.chart_gallery(str(self.project))
        self.assertTrue(data['stale'])
        payload = {'project':str(self.project), 'ids':[i['id'] for i in data['items']], 'key':data['key'], 'archive':False}
        with self.assertRaisesRegex(ValueError,'已变化'):
            state.export_charts(payload,self.root)
        payload['allow_stale'] = True
        for changes in [{'key':'different'},{'project':'wrong'},{'ids':['unknown']}]:
            with self.assertRaises(ValueError):
                state.export_charts(dict(payload,**changes),self.root)
        result = state.export_charts(payload,self.root)
        self.assertEqual(len(list(Path(result['path']).glob('*.png'))),3)
        with patch('desktop_app.sys.platform','darwin'), patch('desktop_app.subprocess.run') as reveal:
            reveal.return_value.returncode = 0
            with self.assertRaises(ValueError):
                state.show_chart_download({'project':str(self.project),'path':str(self.root),'receipt':'invalid'})
            reveal.assert_not_called()
            state.show_chart_download({'project':str(self.project),'path':str(self.root),'receipt':result['receipt']})
            reveal.assert_called_once_with(['open',result['path']],capture_output=True)
