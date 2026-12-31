import json,subprocess,unittest
from pathlib import Path
import pandas as pd
from src.stats_engine import compute_stats
from src.data_audit import audit_frame
from src.event_schema import EVENT_COLUMNS
ROOT=Path(__file__).resolve().parents[1]
class PersonalRecordingTest(unittest.TestCase):
    def rows(self):
        return [['个人','张三','1 - 0 : '+str(i+1),kind,info,obj,''] for i,(kind,info,obj) in enumerate([('2分球出手','进球',''),('2分球出手','不进',''),('3分球出手','进球',''),('3分球出手','不进',''),('罚球出手','进球',''),('罚球出手','不进',''),('助攻','2分',''),('抢断','抢断',''),('盖帽','盖帽',''),('篮板','前场',''),('犯规','犯规',''),('失误','违例','')])]
    def test_personal_assist_can_count_without_creating_a_second_player(self):
        rows=self.rows();config={'match_mode':'run','game':{'recording_scope':'personal','quarters':4,'total_time':40}};frame=pd.DataFrame(rows,columns=EVENT_COLUMNS);frame["source_row_index"]=range(1,len(frame)+1);result=compute_stats(frame,config)
        self.assertEqual(len(result.player_stats),1);row=result.player_stats.iloc[0];self.assertEqual(row['助攻'],1);self.assertEqual(row['得分'],6);self.assertNotIn('assist_info',[i['code'] for i in audit_frame(frame,config)[1]['issues']])
    def test_friendly_assist_still_requires_scorer(self):
        frame=pd.DataFrame(self.rows(),columns=EVENT_COLUMNS);self.assertIn('assist_info',[i['code'] for i in audit_frame(frame,{'match_mode':'run','game':{'recording_scope':'friendly'}})[1]['issues']])
    def test_live_counters_match_exported_stats(self):
        rows=self.rows();rows.append(['个人','李四','1 - 0 : 20','3分球出手','进球','','']);config={'match_mode':'run','game':{'recording_scope':'personal'}};frame=pd.DataFrame(rows,columns=EVENT_COLUMNS);frame["source_row_index"]=range(1,len(frame)+1);r=compute_stats(frame,config).player_stats.set_index('球员名').loc['张三'];data=self.node(rows)
        mapping={'points':'得分','twoMade':'2分命中','twoAttempts':'2分出手','threeMade':'3分命中','threeAttempts':'3分出手','freeMade':'罚球命中','freeAttempts':'罚球出手','assists':'助攻','steals':'抢断','blocks':'盖帽','rebounds':'篮板','fouls':'犯规','turnovers':'失误'}
        for key,column in mapping.items():self.assertEqual(data[key],r[column],column)
    def test_legacy_assisted_score_attributed_to_current_player(self):
        rows=[['个人','李四','1 - 0 : 20','助攻','3分','张三','']];d=self.node(rows);self.assertEqual(d['points'],3);self.assertEqual(d['threeMade'],1);self.assertEqual(d['assists'],0)
        d=self.node(rows,{'assist_counts_field_goal':False});self.assertEqual(d['points'],3);self.assertEqual(d['threeAttempts'],0)
    def node(self,rows,rules=None):
        script="const {stats}=require('./assets/personal.js');let s='';process.stdin.on('data',b=>s+=b);process.stdin.on('end',()=>{let x=JSON.parse(s);process.stdout.write(JSON.stringify(stats(x.rows,'个人','张三',x.rules)));});"
        p=subprocess.run(['node','-e',script],input=json.dumps({'rows':rows,'rules':rules or {}}),text=True,capture_output=True,cwd=ROOT,check=True);return json.loads(p.stdout)
