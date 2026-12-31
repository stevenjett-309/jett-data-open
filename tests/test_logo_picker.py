import base64,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from desktop_app import AppState,_choose_logo_file

class LogoPickerTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name);self.state=AppState();self.state.current_project=self.root;self.payload={'project':str(self.root)}
 def test_selection_is_read_only_and_preserves_original_bytes(self):
  file=self.root/'logo.SVG';raw=b'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"/>';file.write_bytes(raw)
  with patch('desktop_app._choose_logo_file',return_value=file): result=self.state.choose_team_logo(self.payload)
  self.assertEqual(base64.b64decode(result['data_url'].split(',')[1]),raw);self.assertEqual(result['name'],'logo.SVG');self.assertEqual(list(self.root.iterdir()),[file])
 def test_cancel_does_not_write_anything(self):
  with patch('desktop_app._choose_logo_file',return_value=None):self.assertEqual(self.state.choose_team_logo(self.payload),{'cancelled':True})
  self.assertEqual(list(self.root.iterdir()),[])
 def test_wrong_project_does_not_open_dialog(self):
  with patch('desktop_app._choose_logo_file') as chooser:
   with self.assertRaisesRegex(ValueError,'切换'):self.state.choose_team_logo({'project':'elsewhere'})
   chooser.assert_not_called()
 def test_switch_while_choosing_is_rejected(self):
  def choose():self.state.current_project=self.root/'other';return self.root/'logo.png'
  with patch('desktop_app._choose_logo_file',side_effect=choose):
   with self.assertRaisesRegex(ValueError,'切换'):self.state.choose_team_logo(self.payload)
 def test_unsupported_extension_is_rejected(self):
  file=self.root/'not-a-logo.txt';file.write_text('abc')
  with patch('desktop_app._choose_logo_file',return_value=file):
   with self.assertRaisesRegex(ValueError,'PNG'):self.state.choose_team_logo(self.payload)
 def test_large_file_is_rejected(self):
  file=self.root/'logo.jpg'
  with file.open('wb') as out:out.truncate(10*1024*1024+1)
  with patch('desktop_app._choose_logo_file',return_value=file):
   with self.assertRaisesRegex(ValueError,'10 MB'):self.state.choose_team_logo(self.payload)
 def test_native_cancel_and_failure_are_distinct(self):
  with patch('desktop_app.sys.platform','darwin'),patch('desktop_app.subprocess.run') as runner:
   runner.return_value.returncode=0;runner.return_value.stdout='null';self.assertIsNone(_choose_logo_file())
   runner.return_value.returncode=1;runner.return_value.stderr='error -128';self.assertIsNone(_choose_logo_file())
   runner.return_value.stderr='error 1'
   with self.assertRaisesRegex(ValueError,'无法打开'):_choose_logo_file()
 def test_http_picker_requires_auth_and_returns_selected_bytes(self):
  import threading,urllib.request,urllib.error
  import desktop_app
  file=self.root/'logo.png';file.write_bytes(b'fixture bytes; frontend validates image')
  with patch('desktop_app.STATE',self.state),patch('desktop_app._choose_logo_file',return_value=file):
   server=desktop_app.JettHTTPServer(('127.0.0.1',0),desktop_app.JettHandler)
   worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
   try:
    url='http://127.0.0.1:'+str(server.server_port)+'/api/project/team-branding/pick'
    def request(token):
     return urllib.request.urlopen(urllib.request.Request(url,data=json.dumps(self.payload).encode(),headers={'Content-Type':'application/json','X-JETT-Token':token}),timeout=2)
    with self.assertRaises(urllib.error.HTTPError) as error:request('wrong')
    self.assertEqual(error.exception.code,403)
    with request(self.state.token) as response:result=json.load(response)
    self.assertEqual(base64.b64decode(result['data_url'].split(',')[1]),file.read_bytes())
   finally:server.shutdown();server.server_close();worker.join(timeout=2)
if __name__=='__main__':unittest.main()
