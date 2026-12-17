"""Integration smoke test against local Chrome and the real replay, no uploads."""
from .baseline import LAB,APP
import sys,json
sys.path.insert(0,str(APP/'target/ui-test-deps'))
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
    page=browser.new_page(viewport=dict(width=1320,height=960))
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto((LAB/'review.html').as_uri(),wait_until='domcontentloaded')
    page.set_default_timeout(7000)
    print(page.locator('#title').inner_text(),errors)
    assert page.locator('.jump').count()==7 and page.locator('#roster tr').count()==24
    for i in [0,1,2,3,4,5,6,0]:
        page.locator('.jump').nth(i).click()
        page.wait_for_function('''()=>{const v=document.querySelector("video");
            return v.readyState>=2 && !v.seeking && Math.abs(v.currentTime-(events[index].s-3))<0.2}''')
    assert page.locator('#pitch').is_visible()
    page.evaluate('v.currentTime=18')
    page.wait_for_function("()=>!v.seeking && document.querySelector('#positions').textContent.includes('ball missing')")
    assert page.locator('#ballTools').is_visible()
    assert page.locator('#cameraTimes button').count()>0
    page.locator('#prevBall').click()
    page.wait_for_function("()=>!v.seeking && v.currentTime<18 && document.querySelector('#sample').textContent.startsWith('Camera')")
    assert page.evaluate("()=>document.querySelector('#observed').getContext('2d').getImageData(500,400,80,60).data.some(x=>x>0)")
    page.locator('#showBall').uncheck()
    assert not page.evaluate("()=>document.querySelector('#observed').getContext('2d').getImageData(0,0,960,540).data.some(x=>x>0)")
    page.locator('#showBall').check()
    page.locator('#nextBall').click()
    page.wait_for_function('()=>!v.seeking && v.currentTime>18')
    page.locator('#cameraTimes button').last.click()
    assert page.locator('#save').is_disabled()
    page.locator('.jump').first.click()
    page.locator('#state').select_option('unclear')
    page.locator('#reason').fill('UI test only')
    page.locator('#save').click()
    with page.expect_download() as download:
        page.locator('#download').click()
    patch=json.loads(download.value.path().read_text())
    assert len(patch['edits'])==1 and patch['edits'][0]['winner'] is None
    page.locator('#goals button').last.click()
    page.wait_for_function("()=>document.querySelector('video').currentTime>330")
    assert page.locator('#save').is_disabled()
    assert page.locator('#tagChoice option').count()==16
    page.locator('#tagChoice').select_option(label='ACG PCS · YanisFcz')
    assert 'Roster match' in page.locator('#tagDetail').inner_text()
    page.locator('#tagTimes button').first.click()
    page.wait_for_function("()=>v.readyState>=2 && !v.seeking && Math.abs(v.currentTime-17.8333)<.2")
    assert page.locator('#save').is_disabled()
    page.locator('.jump').first.click()
    assert 'YanisFcz' in page.locator('#nearby').inner_text()
    assert page.locator('#save').is_enabled()
    assert page.locator('#state').input_value()=='unclear'
    page.locator('#version').click()
    assert page.locator('.jump').count()==22
    page.locator('#cameraTimes button').nth(3).click()
    assert 'loose phase' in page.locator('#nearby').inner_text()
    assert page.locator('#save').is_enabled()
    assert page.locator('#state').input_value()=='pending'
    page.locator('#state').select_option('second ball')
    page.locator('#reason').fill('Camera UI test')
    page.locator('#save').click()
    with page.expect_download() as download:
        page.locator('#download').click()
    camera_patch=json.loads(download.value.path().read_text())
    assert camera_patch['run']!=patch['run']
    assert camera_patch['edits'][0]['id'].startswith('C1-')
    if (LAB/'pass-audit.json').exists():
        assert page.locator('#passTimes button').count()==9
        page.locator('#passTimes button').last.click()
        page.wait_for_function('()=>Math.abs(document.querySelector("video").currentTime-330)<0.2')
        assert page.locator('#save').is_disabled()
        page.locator('#passTimes button').nth(1).click()
        assert 'missing' in page.locator('#nearby').inner_text()
    page.locator('#version').click()
    page.set_viewport_size(dict(width=390,height=844))
    print('mobile width',page.evaluate('document.documentElement.scrollWidth'))
    assert page.evaluate('document.documentElement.scrollWidth')<=390
    if (LAB/'live-lineup.html').exists():
        page.locator('a[href="live-lineup.html"]').click()
        marker=json.loads((LAB/'marker-replay.json').read_text())
        assert page.locator('#markerTimes tr').count()==len(marker['windows'])
        assert page.locator('#teams tr').count()==22
        assert page.locator('#changes tr').count()==24
        if marker['summary'].get('camera_tracks'):
            ledger=json.loads((LAB/'live-lineup-control.json').read_text())
            assert page.locator('#controlRows tr').count()==len(ledger['events'])
            page.locator('#controlFilter').select_option(value='held')
            assert page.locator('#controlRows tr').count()==sum(bool(e['reason']) for e in ledger['events'])
            page.locator('#controlFilter').select_option(value='supported')
            assert page.locator('#controlRows tr').count()==marker['summary']['supported_changes']
            row=page.locator('#controlRows tr').filter(has_text='PedroKuduro')
            assert row.locator('a').get_attribute('href').endswith('5812s')
            row.locator('button').first.click()
            page.wait_for_function('()=>document.querySelector("#play").textContent==="Play"')
            assert page.locator('#cameraView').is_visible()
            page.locator('#clipKind').select_option(value='possible control')
            assert 'Possible touch' in page.locator('#cameraRead').inner_text()
            assert 'position checks' in page.locator('#clipEvidence').inner_text()
            page.locator('#clipKind').select_option(value='camera track')
            assert 'Position checked' in page.locator('#cameraRead').inner_text()
            assert 'additional samples' in page.locator('#clipProof').inner_text()
            row.locator('button').last.click()
            page.locator('#verifyChoice').select_option(value='gain')
            page.locator('#collector').select_option(value='954502')
            page.locator('#keepDecision').click()
            assert 'Siege · 1 confirmed wins' in page.locator('#verifiedTotals').inner_text()
            with page.expect_download() as downloaded:
                page.locator('#exportControl').click()
            exported=json.loads(downloaded.value.path().read_text())
            assert exported['decisions'][0]['collector']==954502
            page.reload()
            def submit(doc):
                page.locator('#importControl').set_input_files(dict(name='review.json',mimeType='application/json',
                    buffer=json.dumps(doc).encode()))
            submit(dict(exported,control_key='other'))
            page.get_by_text('Different fixture, control evidence or file format.').wait_for()
            submit(dict(exported,decisions=[dict(exported['decisions'][0],lastPlayer=954502)]))
            page.get_by_text('Player does not match the fixture lineup and side.').wait_for()
            submit(exported)
            page.get_by_text('Imported 1 decision.').wait_for()
            page.locator('#controlFilter').select_option(value='open')
            assert page.locator('#controlRows tr').count()==len(ledger['events'])-1
            print('Paired losses, player control and camera view passed')
        assert page.evaluate('document.documentElement.scrollWidth')<=390
        for i,w in enumerate(marker['windows']):
            row=page.locator('#markerTimes tr').nth(i)
            assert w['basis'] in row.inner_text()
            assert row.locator('a').get_attribute('href').endswith(str(int(4970+w['start']/6-3))+'s')
            row.locator('button').click()
            assert int(page.locator('#scrub').input_value())==w['start']
        page.locator('#markerCount').click()
        assert page.locator('#markerOnly a').count()==len(marker['camera_only'])
        if marker['summary'].get('platform_matches'):
            page.locator('#slots').get_by_role('button',name='ST',exact=True).click()
            assert 'PSN' in page.locator('#clipProof').inner_text()
            assert 'Erkanblades' in page.locator('#clipTitle').inner_text()
            assert page.locator('#lobbyProof a').count()>=2
            assert page.locator('#lobbyProof a').first.get_attribute('href').endswith('4897s')
            page.locator('#zonePanel summary').click()
            assert page.locator('#zoneGrid button').count()==15
            page.locator('#zoneGrid button:enabled').first.click()
            assert 'sightings' in page.locator('#zoneRead').inner_text()
            assert 'observed' in page.locator('#readout').inner_text()
            assert page.evaluate('document.documentElement.scrollWidth')<=390
            page.locator('#clipKind').select_option(value='possible touch')
            start=int(page.locator('#scrub').input_value())
            assert page.locator('#clipSource').get_attribute('href').endswith(str(int(4970+start/6-4))+'s')
            page.locator('#clipPlay').click()
            page.wait_for_function('()=>document.querySelector("#play").textContent==="Play"')
            assert int(page.locator('#scrub').input_value())>start
            assert page.evaluate('document.documentElement.scrollWidth')<=390
            for role in ('RDM','CAM'):
                page.locator('#slots').get_by_role('button',name=role,exact=True).click()
                assert page.locator('#playerClips').is_hidden()
            assert page.locator('#lobbyProof a').count()==0
            print('Player timelines, handle proof, weak and ambiguous links passed')
        page.locator('#slots').get_by_role('button',name='LM',exact=True).click()
        page.locator('#movementFilter').select_option(value='Forward')
        assert 'toward opposing goal' in page.locator('#moveContext').inner_text()
        for label in ('Team contact','Opponent contact','Drop'):
            page.locator('#movementFilter').select_option(value=label)
            assert (label if label!='Drop' else 'toward own goal') in page.locator('#moveContext').inner_text()
        page.locator('#slots').get_by_role('button',name='GK',exact=True).click()
        assert page.locator('#movementFilter').input_value()==''
        assert page.locator('#shiftChoice option').count()==marker['summary']['transition_examples']
        page.locator('#shiftChoice').select_option(index=1)
        assert page.locator('#shiftRows tr').count()>=4
        page.locator('#shiftRows button').first.click()
        page.wait_for_function('()=>document.querySelector("#play").textContent==="Play"')
        end=int(page.locator('#scrub').input_value())
        assert page.locator('#shiftLink').get_attribute('href').endswith(str(int(4970+(end-6)/6-4))+'s')
        page.locator('#shiftPlay').click()
        page.wait_for_function('()=>document.querySelector("#play").textContent==="Play"')
        assert int(page.locator('#scrub').input_value())==end
        assert page.evaluate('document.documentElement.scrollWidth')<=390
        page.goto((LAB/'review.html').as_uri())
        print('Live archive markers, radar seeks and camera-only clips passed')
    page.locator('a[href="lineup.html"]').click()
    assert page.locator('#teams tr').count()==22
    assert page.locator('#slots tr').count()==11
    assert page.evaluate('document.documentElement.scrollWidth')<=390
    assert page.locator('#slots').inner_text().count('VPG role only')==2
    page.get_by_role('button',name='PATOHAMZA ?',exact=True).click()
    assert 'Opening triangle observed' in page.locator('#readout').inner_text()
    page.locator('#scrub').evaluate("e=>{e.value=1800;e.dispatchEvent(new Event('input'))}")
    assert 'No continuous link here' in page.locator('#readout').inner_text()
    page.locator('#sighting').click()
    assert 'Opening triangle observed' in page.locator('#readout').inner_text()
    page.get_by_role('button',name='ttttax',exact=True).click()
    assert 'Weak' in page.locator('#detail').inner_text()
    assert 'ttttax' in page.locator('#trackTitle').inner_text()
    assert page.locator('#moves option').count()>1
    page.locator('#moves').select_option(index=1)
    m=int(page.locator('#scrub').input_value())
    assert page.locator('#moveSource').get_attribute('href').endswith(str(int(4986+m/6-3))+'s')
    assert 'Median' in page.locator('#moveDetail').inner_text()
    page.locator('#markStart').click()
    page.locator('#playMove').click()
    page.wait_for_function('()=>document.querySelector("#play").textContent==="Play"')
    assert int(page.locator('#scrub').input_value())==m+12
    page.locator('#markEnd').click()
    page.locator('#person').select_option('859189')
    page.locator('#bind').click()
    assert 'Checked as ttttax' in page.locator('#readout').inner_text()
    with page.expect_download() as exported:
        page.locator('#exportTrack').click()
    doc=json.loads(exported.value.path().read_text())
    assert doc['checks']==[dict(track=14,start=m,end=m+12,uid=859189)]
    page.locator('#undo').click()
    assert 'Checked as' not in page.locator('#readout').inner_text()
    def upload_checks(value,expected):
        page.locator('#importTrack').set_input_files(dict(name='test.json',mimeType='application/json',
            buffer=json.dumps(value).encode()))
        page.wait_for_function('t=>document.querySelector("#editNote").textContent.includes(t)',arg=expected)
    upload_checks(dict(doc,match_id=1658000),'Different fixture')
    upload_checks(dict(doc,checks=doc['checks']*2),'overlap')
    upload_checks(dict(doc,checks=[dict(doc['checks'][0],uid=1)]),'unique player')
    upload_checks(dict(doc,checks=[dict(doc['checks'][0],end=0)]),'ordered range')
    upload_checks(doc,'1 check in')
    assert 'Checked as ttttax' in page.locator('#readout').inner_text()
    page.locator('#decisions button').last.click()
    page.locator('#markStart').click()
    page.locator('#markEnd').click()
    page.locator('#person').select_option('reject')
    page.locator('#bind').click()
    assert 'Link rejected' in page.locator('#readout').inner_text()
    assert page.evaluate('document.documentElement.scrollWidth')<=390
    page.locator('#undo').click()
    page.locator('#opening').click()
    page.locator('#nextSegment').click()
    first=int(page.locator('#scrub').input_value())
    page.locator('#nextSegment').click()
    assert int(page.locator('#scrub').input_value())>first
    page.locator('#prevSegment').click()
    assert int(page.locator('#scrub').input_value())==first
    assert page.evaluate('document.documentElement.scrollWidth')<=390
    page.locator('#sighting').click()
    assert 'RDM observed' in page.locator('#readout').inner_text()
    page.locator('#opening').click()
    assert page.locator('#source').get_attribute('href').endswith('4986s')
    page.locator('#play').click()
    page.wait_for_function('()=>Number(document.querySelector("#scrub").value)>8')
    page.locator('#play').click()
    assert page.locator('#lobby').get_attribute('href').endswith('4908s')
    page.set_viewport_size(dict(width=1400,height=960))
    page.locator('#scrub').evaluate("e=>{e.value=2730;e.dispatchEvent(new Event('input'))}")
    assert '01:30:41' in page.locator('#time').inner_text()
    print('Lineup viewer, 22 VPG names, RDM evidence, playback and archive links passed')
    if (LAB/'gpu-auto-kit/lineup-control.json').exists():
        page.goto((LAB/'gpu-auto-kit/lineup.html').as_uri())
        page.locator('#controlFilter').select_option(value='indicator')
        assert page.locator('#controlRows tr').count()>0
        assert 'Selection indicator' in page.locator('#controlRows').inner_text()
    for name in ('identity','identity-full','sequence','sequence-full'):
        report=LAB/(name+'-lineup.html')
        if not report.exists():continue
        page.set_viewport_size(dict(width=390,height=844))
        page.goto(report.as_uri())
        players=json.loads((LAB/(name+'-lineup-players.json')).read_text(encoding='utf8'))['players']
        assert len(players)==11
        for p in players:
            page.locator('#slots').get_by_role('button',name=p['role'],exact=True).click()
            assert page.locator('#playerClips').is_visible()
            assert page.locator('#clipChoice option').count()==len(p['clips'])
            assert page.evaluate('document.documentElement.scrollWidth')<=390
            if p['role']=='ST':
                page.locator('#lobbyProof .disputed').first.click()
                assert int(page.locator('#scrub').input_value())==504
                assert 'Player link withheld' in page.locator('#readout').inner_text()
            if p['role']=='RDM':
                assert 'ttttax' in page.locator('#clipTitle').inner_text()
                assert 'Camera checked against' in page.locator('#clipProof').inner_text()
                page.locator('#kickoffProof').click()
                page.wait_for_function('()=>document.querySelector("#play").textContent==="Play"')
                assert int(page.locator('#scrub').input_value())==p['kickoff_check']['returns'][-1]
                page.locator('#clipKind').select_option(value='possible control')
                assert page.locator('#clipChoice option').count()>=1
            if p['role']=='CAM':
                assert 'Bc99l ?' in page.locator('#clipTitle').inner_text()
                assert 'Name unconfirmed' in page.locator('#clipProof').inner_text()
                assert page.locator('#lobbyProof a').count()>=3
                assert not page.locator('#clipKind option[value="possible control"]').count()
        page.set_viewport_size(dict(width=1400,height=960))
        if name=='sequence':
            page.locator('#slots').get_by_role('button',name='RDM',exact=True).click()
            page.locator('#clipKind').select_option(value='camera estimate')
            assert 'Camera estimate' in page.locator('#readout').inner_text()
            assert 'Dashed circle' in page.locator('#detail').inner_text()
            assert 'Excluded from statistics' in page.locator('#clipEvidence').inner_text()
            page.locator('#clipKind').select_option(value='possible recovery')
            assert 'Active players near the ball' in page.locator('#clipEvidence').inner_text()
            page.locator('#controlFilter').select_option(value='sequence')
            assert page.locator('#controlRows tr').count()==3
            row=page.locator('#controlRows tr').filter(has_text='ttttax')
            row.locator('summary').click()
            row.locator('details button').first.click()
            page.wait_for_function('()=>document.querySelector("#play").textContent==="Play"')
            assert int(page.locator('#scrub').input_value())==1327
            page.locator('#clipKind').select_option(value='team response')
            assert 'pitch length' in page.locator('#clipEvidence').inner_text()
            row.locator('button').last.click()
            page.locator('#verifyChoice').select_option(value='gain')
            page.locator('#collector').select_option(value='859189')
            page.locator('#keepDecision').click()
            assert 'ttttax' in page.locator('#verifiedTotals').inner_text()
            player=page.locator('#possession-859189')
            assert player.locator('button').count()==1 and 'Won' in player.inner_text()
            player.locator('button').click()
            assert 'Won by ttttax' in page.locator('#exchange-5').inner_text()
            with page.expect_download() as downloaded:
                page.locator('#exportControl').click()
            document=json.loads(downloaded.value.path().read_text())
            assert document['confirmed']['players']==[dict(vpg_user_id=859189,won=[5],last_touch=[])]
            assert document['confirmed']['teams'][0]['lost']==document['confirmed']['teams'][1]['won']==[5]
            page.locator('#exchange-5').get_by_role('button',name='gain',exact=True).click()
            page.locator('#verifyChoice').select_option(value='retained')
            page.locator('#keepDecision').click()
            assert player.locator('button').count()==0 and 'ttttax' not in page.locator('#verifiedTotals').inner_text()
            page.reload()
            document['confirmed']['players'][0]['won']=[1,2,3]
            page.locator('#importControl').set_input_files(dict(name='correction.json',mimeType='application/json',
                buffer=json.dumps(document).encode()))
            page.get_by_text('Imported 1 decision.').wait_for()
            assert player.locator('button').count()==1 and 'Won' in player.inner_text()
            page.goto((LAB/'sequence-acg.html').as_uri())
            page.locator('#controlFilter').select_option(value='outlet')
            assert page.locator('#controlRows tr').count()==1
            assert 'No win or loss counted' in page.locator('#controlRows').inner_text()
            print('Sequence estimates, tracked response, lineup correction and withheld outlet passed')
        print(name,'all 11 role timelines, obscured kickoff replay and tentative identity passed')
    if (LAB/'guarded-lineup.html').exists():
        page.set_viewport_size(dict(width=390,height=844))
        page.goto((LAB/'guarded-lineup.html').as_uri())
        page.locator('#slots').get_by_role('button',name='LM',exact=True).click()
        page.locator('#zonePanel summary').click()
        players=json.loads((LAB/'guarded-lineup-players.json').read_text(encoding='utf8'))['players']
        lm=next(p for p in players if p['role']=='LM')
        assert page.locator('#zonePhase option').count()==3
        for key in ('team','opponent'):
            page.locator('#zonePhase').select_option(value=key)
            z=lm['phase_zones'][key]
            assert page.locator('#zoneInfo').inner_text().startswith(str(z['total'])+' oriented')
            page.locator('#zoneGrid button:enabled').first.click()
            assert int(page.locator('#scrub').input_value()) in next(c for c in z['cells'] if c)
        assert page.evaluate('document.documentElement.scrollWidth')<=390
        page.locator('#clipKind').select_option(value='possible control')
        assert 'Opponent nearby' in page.locator('#clipEvidence').inner_text()
        print('Team and opponent control zone filters, timestamps and nearby bodies passed')
        page.set_viewport_size(dict(width=1400,height=960))
    if (LAB/'gpu-contact/lineup-control.json').exists():
        page.goto((LAB/'gpu-contact/lineup.html').as_uri())
        ledger=json.loads((LAB/'gpu-contact/lineup-control.json').read_text())
        gaps=[e for e in ledger['events'] if e.get('occluded_exchange')]
        assert gaps and all(e['reason'] for e in gaps)
        page.locator('#controlFilter').select_option(value='occluded')
        assert page.locator('#controlRows tr').count()==len(gaps)
        assert 'Ball unseen' in page.locator('#controlRows').inner_text()
        print('Contested gaps filter and exclusion from movement totals passed')
    for integrated in (LAB/'gpu-camera/lineup.html',LAB/'gpu-student/lineup.html',
                       LAB/'gpu-student-checked/lineup.html',LAB/'gpu-screen/lineup.html'):
        if not integrated.exists():continue
        page.goto(integrated.as_uri(),wait_until='domcontentloaded')
        summary=json.loads((integrated.parent/'camera-control.json').read_text())
        assert page.locator('#camera').is_visible()
        assert page.locator('#changes tr').count()==len(summary['changes'])
        assert page.locator('#teams tr').count()==22
        assert page.locator('#changes a').count()==0
        print('Integrated camera control table and roster-only fallback passed')
    if (LAB/'live-worker.json').exists():
        worker=json.loads((LAB/'live-worker.json').read_text())
        integrated=LAB/'live-worker'/worker['run_id']/'lineup.html'
        page.goto(integrated.as_uri(),wait_until='domcontentloaded')
        assert page.locator('#markerTimes tr').count()==worker['coverage']['lineup_tracking']['contact_windows']
        assert page.locator('#changes tr').count()==worker['coverage']['camera_control']['changes']
        assert page.locator('#teams tr').count()==22
        print('Full queue worker report passed')
        if (LAB/'full-lineup.html').exists():
            page.goto((LAB/'full-lineup.html').as_uri())
            expected=json.loads((LAB/'full-marker-replay.json').read_text())['summary']
            assert page.locator('#shiftChoice option').count()==expected['transition_examples']
            assert page.locator('#markerTimes tr').count()==expected['contact_windows']
            page.locator('#shiftChoice').select_option(index=expected['transition_examples']-1)
            assert page.locator('#shiftRows tr').count()>=4
            if expected.get('platform_matches'):
                page.locator('#teams').get_by_role('button',name='neegy',exact=True).click()
                assert 'Origin' in page.locator('#clipProof').inner_text()
                page.locator('#zonePanel summary').click()
                assert page.locator('#zoneGrid button:enabled').count()>0
                page.locator('#zoneGrid button:enabled').last.click()
                assert 'RB observed' in page.locator('#readout').inner_text()
                page.locator('#all').click()
                assert page.locator('#playerClips').is_hidden()
            print('Full camera and radar transition replay passed')
    if (LAB/'layout-checks.json').exists():
        page.set_viewport_size(dict(width=390,height=844))
        for result in json.loads((LAB/'layout-checks.json').read_text()):
            page.goto((LAB/f"layout-{result['mid']}"/'lineup.html').as_uri())
            page.locator('#opening').click()
            assert page.locator('#slots button:enabled').count()==result['radar_slots']
            assert page.evaluate('document.documentElement.scrollWidth')<=390
            if result['layout']=='triangles':
                assert 'Blue discs' in page.locator('#shapeLegend').inner_text()
                assert 'discs' in page.locator('#readout').inner_text()
                assert 'itznien' in page.locator('#slots').inner_text()
                page.locator('#slots button:enabled').first.click()
                assert page.locator('#playerClips').is_hidden()
        print('Three league opening excerpts and alternate marker shapes passed')
    assert not errors,errors
    browser.close()
    print('7 seeks, half switch, correction export, goal jump, tag replay, edit protection and narrow layout passed')
