from __future__ import annotations
import json
from pathlib import Path
import subprocess
import unittest
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
class ShotSceneTest(unittest.TestCase):
    def node(self,body):
        script="const assert=require('node:assert/strict');const s=require('./assets/shot-scene.js');"+body
        subprocess.run(['node','-e',script],cwd=ROOT,check=True,capture_output=True,text=True)

    def test_projection_stays_finite_for_supported_camera_angles_and_shots(self):
        self.node("""for(const yaw of [-48,-16,0,48])for(const elevation of [35,55,76])for(const x of [0,25,50,75,100])for(const y of [0,25,50,75,100])for(const z of [0,10,18,50,90]){const p=s.project(x,y,z,{yaw,elevation});assert(Number.isFinite(p.x)&&Number.isFinite(p.y));}assert(s.project(50,50,20).y<s.project(50,50,0).y);""")

    def test_top_view_keeps_the_original_coordinate_orientation(self):
        self.node("""const a=s.project(10,20,0,{flat:true}),b=s.project(10,20,80,{flat:true,yaw:48,elevation:35});assert.deepEqual(a,b);assert(s.project(90,20,0,{flat:true}).x>a.x);assert(s.project(10,90,0,{flat:true}).y>a.y);""")

    def test_illustrative_paths_end_differently_without_mutating_source_data(self):
        self.node("""const shot={x:23.4,y:65.6,made:true,event_index:4},before=JSON.stringify(shot),made=s.trajectory(shot),miss=s.trajectory({...shot,made:false});assert.equal(JSON.stringify(shot),before);assert.deepEqual(made[0],{x:shot.x,y:shot.y,z:10});assert.deepEqual(made[48],s.hoop);assert(made[49].z<s.hoop.z);assert.deepEqual(miss[48],{x:s.hoop.x,y:s.hoop.y+3,z:s.hoop.z});assert(miss[49].z>miss[48].z);assert(miss.at(-1).z<miss[48].z);assert(Math.abs(Math.hypot(miss.at(-1).x-miss[48].x,miss.at(-1).y-miss[48].y)-6)<1e-8);for(const x of [3,50,97]){const path=s.trajectory({x,y:60,made:false});assert.equal(path[48].x,50);assert.equal(path[48].y,18);assert((path.at(-1).x-50)*(x-50)>=0);}assert(Math.max(...made.map(p=>p.z))>s.hoop.z);""")

    def test_loading_asset_has_only_the_brand_symbol_and_monochrome_sports(self):
        ns={'svg':'http://www.w3.org/2000/svg'}
        mark=ET.parse(ROOT/'assets/brand/jett-symbol.svg').getroot()
        self.assertFalse(mark.findall('.//svg:text',ns))
        sports=ET.parse(ROOT/'assets/brand/sport-icons.svg').getroot()
        self.assertEqual([s.attrib['id']for s in sports],['basketball','soccer','football','tennis','badminton','tabletennis','volleyball','baseball'])
        for el in sports.iter():
            for k in ['fill','stroke']:
                if k in el.attrib:self.assertIn(el.attrib[k],['black','white','none'])

if __name__=='__main__':unittest.main()
