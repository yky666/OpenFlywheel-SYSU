const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, 'roborsr.html'), 'utf8');
const base = html.slice(html.indexOf('function verdict('), html.indexOf('function episodeTime('));
const helper = html.slice(html.indexOf('function nativeCapPostureSummary('), html.indexOf('function episodeDescription('));
const context = {selectedRevision: 'grasp-v4'};
vm.runInNewContext(base + helper, context);

assert.equal(context.nativeCapPostureSummary({}), '');
const quality = {
  passed: true, target_deg: 5, tolerance_deg: 1,
  required_controls: 20, observed_controls: 20,
  measured_deg: {right: {min: 4.0672, max: 4.0692}}
};
const previous = {
  native_cap_grasp_quality: quality,
  native_task_success: false, standard_qa_passed: false,
  published_path: 'output/history/20261115T220000Z'
};
const replay = context.historyEpisode({id: 'canonical', native_cap_grasp_quality: {passed: false}}, previous);
assert.equal(replay.native_cap_grasp_quality, quality);
const text = context.nativeCapPostureSummary(replay);
assert.ok(text.includes('右前臂初始抓盖姿态 通过'));
assert.ok(text.includes('4.07–4.07°'));
assert.ok(text.includes('目标 5±1°'));
assert.ok(text.includes('20/20 个静止控制步'));
assert.ok(text.includes('完整任务 未通过'));
assert.ok(text.includes('标准 QA 未通过'));
const incomplete = context.nativeCapPostureSummary({native_cap_grasp_quality: {passed: false}});
assert.ok(incomplete.includes('完整任务 待验证'));
assert.ok(!incomplete.includes('NaN'));
assert.ok(html.includes('查看姿态检查通过回放'));
console.log('RoboRSR posture UI checks passed');

// Default landing retains the migrated original replay application and its QA evidence.
assert.ok(html.includes('id="legacy-frame"'));
assert.ok(html.includes('/roborsr/dex1/?scene=office#task-phone'));
assert.ok(html.includes("let focusedMode = ['dex1','wuji','aurora'].includes(initialQuery.get('model')) ? initialQuery.get('model') : 'aurora'"));
assert.ok(html.includes("doc.getElementById('verified-replay')"));
const selection = html.slice(html.indexOf('function selectedWujiCase()'), html.indexOf('function renderFocused()'));
const selectionContext = {
  focusedTask: {key: 'g1d_folder_return'}, focusedScene: ['office','g1d','深圳办公室'],
  candidate: {cases:[{id:'g1d_wuji_hand2_2__g1d__g1d_folder_return', native_task_success:false}]},
  progress: {cases:[{id:'g1d_wuji_hand2_2__g1d__g1d_folder_return', native_task_success:true}]}
};
vm.runInNewContext(selection, selectionContext);
assert.equal(selectionContext.selectedWujiCase().native_task_success, false);
selectionContext.focusedScene = ['school','g1d_school','绿幕实验室'];
assert.equal(selectionContext.selectedWujiCase(), undefined);
console.log('RoboRSR original replay landing and current-evidence selection checks passed');

const unprovenHistory = context.historyEpisode({native_cap_grasp_quality:quality, qa_stages:{recording:true}}, {frames:1,published_path:'output/history/20261116T000000Z'});
assert.equal(unprovenHistory.native_cap_grasp_quality, undefined);
assert.equal(unprovenHistory.qa_stages, null);

const replayUpdater = html.slice(html.indexOf('function playFocusedReplay()'), html.indexOf("el('focused-replay').onchange"));
assert.ok(replayUpdater.indexOf("el('focused-verdict').textContent") < replayUpdater.indexOf('if (loadedReplayKey===key) return;'));

assert.equal(context.movementReplay([{frames:1}, {frames:933,id:'cap'}]).id, 'cap');
assert.equal(context.movementReplay([{frames:1}]), undefined);
assert.ok(context.replayStageSummary({frames:1,native_task_success:false}).includes('尚未执行抓取'));
assert.ok(context.replayStageSummary({frames:933,error:"GraspFailure('segment_endpoint_unreachable_hover_target')"}).includes('尚未进入旋拧'));
assert.ok(html.includes('id="focused-motion"'));
assert.ok(html.includes('当前选择历史回合，手部姿态及 QA 对应该版本。'));
console.log('RoboRSR planning-stop and movement replay checks passed');

const auroraHelpers=html.slice(html.indexOf('function auroraCase()'),html.indexOf('function auroraMediaUrl('));
const auroraContext={auroraTask:'g1d_fold_towel_twice',auroraScene:'g1d_school',auroraData:{cases:[
  {task:'g1d_fold_towel_twice',env_cfg:'g1d_school',id:'school-towel',media:[{camera:'cam_head'},{camera:'tactile_left_positive'}]},
  {task:'g1d_fold_towel_twice',env_cfg:'g1d',id:'office-towel'}
]}};
vm.runInNewContext(auroraHelpers,auroraContext);
assert.equal(auroraContext.auroraCase().id,'school-towel');
assert.equal(Array.from(auroraContext.auroraRgb(auroraContext.auroraCase())).join(','),'cam_head');
assert.equal(Array.from(auroraContext.auroraRgb()).length,0);
assert.ok(html.includes('id="aurora-tab"'));
assert.ok(html.includes('id="aurora-workspace"'));
assert.ok(html.includes("['g1d_fold_towel_twice', '抹布两折']"));
assert.ok(!html.includes('<summary>极光 Lite · 四路触觉专家示教</summary>'));
console.log('Aurora five-task gallery and exact scene media selection checks passed');

const dex1App = fs.readFileSync(path.join(__dirname, 'roborsr_dex1/app.js'), 'utf8');
new vm.Script(dex1App, {filename:'roborsr_dex1/app.js'});
const acceleratedHelper = dex1App.slice(dex1App.indexOf('function acceleratedReplay('), dex1App.indexOf('function renderVideo('));
const acceleratedContext = {};
vm.runInNewContext(acceleratedHelper, acceleratedContext);
const accelerated = {preferredReplay:true,native_full_task_success:true,independent_audit_passed:true,complete_episode_preserved:true,physical_speedup:2.03};
assert.equal(acceleratedContext.acceleratedReplay([accelerated]), accelerated);
for (const missing of ['preferredReplay','native_full_task_success','independent_audit_passed','complete_episode_preserved']) {
  assert.equal(acceleratedContext.acceleratedReplay([{...accelerated,[missing]:false}]), undefined);
}
assert.equal(acceleratedContext.acceleratedReplay([{...accelerated,physical_speedup:1.99}]), undefined);
assert.ok(dex1App.includes('const verified = currentRack || acceleratedReplay(currentEntries)'));
assert.ok(dex1App.includes('相机按 30 fps 原速记录'));
console.log('Dex1 complete accelerated replay selection checks passed');

const normalizeContext = {};
const mediaAliases = dex1App.slice(dex1App.indexOf('const envScenes ='), dex1App.indexOf('const failureNames ='));
const mediaNormalizer = dex1App.slice(dex1App.indexOf('function normalizeMedia('), dex1App.indexOf('function acceleratedReplay('));
vm.runInNewContext(mediaAliases + mediaNormalizer, normalizeContext);
const rackMedia = normalizeContext.normalizeMedia([{task:'g1d_folder_return_to_rack',canonical_env_cfg:'g1d_school',video:'media/rack.mp4'}])[0];
assert.equal(rackMedia.task, 'folder');
assert.equal(rackMedia.scene, 'school');

assert.ok(dex1App.includes("fetch('data/accelerated.json'"));
assert.ok(dex1App.includes("state.media = [...clips, ...state.media.filter"));

const initialSelection = html.slice(html.indexOf('const initialQuery ='), html.indexOf('let focusedReplays ='));
for (const [requested, scene, hash, expected] of [
  ['g1d_pour_beans_cup_to_cup','g1d_shenzhen_lab','', 'g1d_pour_beans_cup_to_cup'],
  ['beans','shenzhen-lab','', 'g1d_pour_beans_cup_to_cup'],
  ['g1d_folder_return_to_rack','g1d_school','', 'g1d_folder_return'],
  ['g1d_pour_beans_cup_to_cup','g1d_school','#task-cap', 'g1d_bimanual_unscrew']
]) {
  const selected = vm.runInNewContext(initialSelection + '\n({task:focusedTask.key,scene:focusedScene[1]})', {
    URLSearchParams, location:{search:'?model=dex1&task='+requested+'&scene='+scene,hash},
    taskCards:[{key:'g1d_bimanual_unscrew',short:'cap'},{key:'g1d_pour_beans_cup_to_cup',short:'beans'},{key:'g1d_folder_return',short:'folder'}],
    sceneCards:[['school','g1d_school'],['shenzhen-lab','g1d_shenzhen_lab']],
    auroraTaskCards:[],auroraTask:'g1d_bimanual_unscrew',auroraScene:'g1d_school'
  });
  assert.equal(selected.task, expected);
  assert.equal(selected.scene, scene.includes('school') ? 'g1d_school' : 'g1d_shenzhen_lab');
}
console.log('Canonical Bench task and scene entry checks passed');

const acceleratedProgress = dex1App.slice(dex1App.indexOf('  const acceleratedCount ='), dex1App.indexOf("  $('#native-count').textContent"));
const progressNode = {};
const progressContext = {
  data:{cases:[{task:'beans',scene:'office'},{task:'beans',scene:'school'},{task:'cap',scene:'office'}]},
  state:{media:[{...accelerated,task:'beans',scene:'office'},{...accelerated,task:'beans',scene:'office'},
    {...accelerated,task:'cap',scene:'office',native_full_task_success:false}]},
  acceleratedReplay:acceleratedContext.acceleratedReplay,
  currentExpertQaPassed:()=>false,
  $:()=>progressNode
};
vm.runInNewContext(acceleratedProgress, progressContext);
assert.ok(progressNode.textContent.includes('1 / 3'));
progressContext.state.media=[];
vm.runInNewContext('{'+acceleratedProgress+'}', progressContext);
assert.ok(progressNode.textContent.includes('0 / 3'));
assert.ok(fs.readFileSync(path.join(__dirname,'roborsr_dex1/index.html'),'utf8').includes('id="accelerated-progress"'));
console.log('Dex1 accelerated progress counts unique complete audited scene/task pairs');

const towelNoteHelper = dex1App.slice(dex1App.indexOf('function towelReplayNote('), dex1App.indexOf('function acceleratedReplay('));
const towelNoteContext = {};
vm.runInNewContext(towelNoteHelper, towelNoteContext);
assert.ok(towelNoteContext.towelReplayNote({native_full_task_success:true,independent_audit_passed:true,fold_metrics:{p95_target_error_m:0.0205228}}).includes('20.5 mm'));
assert.ok(towelNoteContext.towelReplayNote({native_full_task_success:false}).includes('最终四层形状未通过'));
assert.ok(towelNoteContext.towelReplayNote({native_full_task_success:true,independent_audit_passed:false}).includes('独立复核待完成'));
const clothQaNote = towelNoteContext.towelReplayNote({native_full_task_success:true,independent_audit_passed:true,recorded_action_replay_verified:true,dataset_qualified:true});
assert.ok(clothQaNote.includes('完整记录动作原生重放通过'));
assert.ok(clothQaNote.includes('标准数据导出与独立验收通过'));
assert.ok(clothQaNote.includes('物理子步自交待验'));
const failedClothNote = towelNoteContext.towelReplayNote({native_full_task_success:true,independent_audit_passed:true,recorded_action_replay_status:'failed',standard_data_audit_passed:true});
assert.ok(failedClothNote.includes('记录动作原生重放未通过'));
assert.ok(failedClothNote.includes('标准数据导出与独立验收通过'));
console.log('Towel replay completion note follows the selected native evidence');

const remoteLiveSection = html.slice(html.indexOf('  const trials=(candidate?.native_candidate_runs'), html.indexOf('  const previousValue ='));
const selectedRemoteCase = 'g1d_wuji_hand2_2__g1d__g1d_folder_return';
const liveMessages = [];
const remoteLiveContext = {
  motionPhaseLabel:context.motionPhaseLabel,
  row:{id:selectedRemoteCase,status:'execution_failed'},
  candidate:{native_candidate_runs:[
    {host:'20847',gpu:3,canonical_case_id:selectedRemoteCase,status:'waiting_free_gpu',process_verified:false},
    {host:'20847',gpu:4,canonical_case_id:'g1d_wuji_hand2_2__g1d_school__g1d_folder_return',status:'running_job',process_verified:true,live_frames:87}
  ]},
  el:()=>({append:value=>liveMessages.push(value)}),
  node:(_tag,text)=>text
};
vm.runInNewContext(remoteLiveSection,remoteLiveContext);
assert.deepEqual(liveMessages,['20847 · GPU 3 · 等待空闲 GPU']);
remoteLiveContext.candidate.native_candidate_runs[0].process_verified=true;
remoteLiveContext.candidate.native_candidate_runs[0].live_frames=32;
liveMessages.length=0;
vm.runInNewContext('{'+remoteLiveSection+'}',remoteLiveContext);
assert.equal(liveMessages.length,1);
assert.ok(liveMessages[0].includes('20847 · GPU 3 · 正在复验 · 32 控制步'));
console.log('Remote GPU waiting and task-scene matching checks passed');

const rackHelper = dex1App.slice(dex1App.indexOf('function nativeRackReplay('), dex1App.indexOf('function renderCase('));
const rackContext = {};
vm.runInNewContext(rackHelper, rackContext);
const currentRack = {assetVersion:'blue_rack_252x257x275',native_full_task_success:true,independent_audit_passed:true,complete_episode_preserved:true};
assert.equal(rackContext.nativeRackReplay([{...currentRack,native_full_task_success:false}]), undefined);
assert.equal(rackContext.nativeRackReplay([{...currentRack,complete_episode_preserved:false}]), undefined);
assert.equal(rackContext.nativeRackReplay([{...currentRack,assetVersion:'historical_planar_folder'}]), undefined);
assert.equal(rackContext.nativeRackReplay([{...currentRack,independent_audit_passed:false},currentRack]), currentRack);
console.log('Current rack success selects complete audited insertion evidence');

const schoolTowelHelper = dex1App.slice(dex1App.indexOf('function towelSchoolNotice('), dex1App.indexOf('function towelReplayNote('));
const schoolTowelContext = {};
vm.runInNewContext(schoolTowelHelper, schoolTowelContext);
assert.ok(schoolTowelContext.towelSchoolNotice({native_full_task_success:true,physical_speedup:1.8}).includes('形状通过'));
assert.ok(schoolTowelContext.towelSchoolNotice({native_full_task_success:false}).includes('判据未通过'));
assert.ok(!schoolTowelContext.towelSchoolNotice({native_full_task_success:true}).includes('real_scene4_preview_recovered'));
console.log('School towel notice follows native result independently of speed ratio');

const evidenceStart = dex1App.lastIndexOf("    const link = el(", dex1App.indexOf("下载本回合QA证据 JSON"));
const evidenceEnd = dex1App.indexOf("    if (qa.replayVideo)", evidenceStart);
const evidenceCode = dex1App.slice(evidenceStart, evidenceEnd);
const downloadedEvidence = [];
const evidenceContext = {qa:{evidence:{trial_id:'canonical-cloth',passed:false}},el:()=>({}),body:{append:link=>downloadedEvidence.push(link)},encodeURIComponent,JSON};
vm.runInNewContext(evidenceCode,evidenceContext);
assert.ok(downloadedEvidence[0].href.startsWith('data:application/json'));
assert.equal(JSON.parse(decodeURIComponent(downloadedEvidence[0].href.split(',')[1])).trial_id,'canonical-cloth');
assert.equal(downloadedEvidence[0].download,'cloth-qa-results.json');
const legacyEvidence=[];
vm.runInNewContext(evidenceCode,{qa:{},el:()=>({}),body:{append:link=>legacyEvidence.push(link)},encodeURIComponent,JSON});
assert.equal(legacyEvidence[0].href,'data/qa-results.json');
console.log('Per-episode QA downloads use the published inline evidence and preserve legacy links');


const clothCoverageHtml = fs.readFileSync(path.join(__dirname, 'roborsr_dex1/index.html'), 'utf8');
assert.ok(clothCoverageHtml.includes('id="towel-coverage-note"'));
assert.ok(clothCoverageHtml.includes('id="towel-protocol-note"'));
assert.ok(!clothCoverageHtml.includes('最终形状尚未通过'));
assert.ok(!clothCoverageHtml.includes('抹布两折五场景尚待整任务成功'));
const coverageStart = dex1App.indexOf('  const towelCases =');
const coverageEnd = dex1App.indexOf("  document.querySelectorAll('[data-total]')", coverageStart);
const coverageCode = dex1App.slice(coverageStart, coverageEnd);
for (const [native, qualified] of [[0, 0], [3, 3], [4, 3], [5, 5]]) {
  const nodes = {'#towel-coverage-note': {}, '#towel-protocol-note': {}};
  const cases = Array.from({length: 5}, (_, i) => ({task: 'towel', native: i < native, data: i < qualified}));
  cases.push({task: 'phone', native: true, data: true});
  vm.runInNewContext(coverageCode, {data: {cases}, $: (id) => nodes[id]});
  for (const node of Object.values(nodes)) {
    assert.ok(node.textContent.includes(`${native}/5`));
    assert.ok(node.textContent.includes(`${qualified}/5`));
  }
}
const noClothNodes = {'#towel-coverage-note': {textContent: 'initial'}, '#towel-protocol-note': {textContent: 'initial'}};
vm.runInNewContext(coverageCode, {data: {cases: []}, $: (id) => noClothNodes[id]});
assert.equal(noClothNodes['#towel-coverage-note'].textContent, 'initial');
console.log('Cloth progress summaries follow current native and full-QA scene counts');

// Current blue-rack QA must use its candidate evidence, while historical cells stay frozen.
const rackApp = fs.readFileSync(path.join(__dirname, 'roborsr_dex1/app.js'), 'utf8');
const rackSelection = rackApp.slice(rackApp.indexOf('  const current = task(); const historical = cell();'), rackApp.indexOf('  const rackNative = rackUpdate'));
const historicalCell = {native:true,data:true,controls:999,qaSummary:{frames:999}};
const candidateCell = {scene:'school',native:true,data:true,controls:2629,qaSummary:{frames:2629,stateShape:[2629,17]}};
const rackTask = {id:'folder',assetUpdate:{candidateCases:[candidateCell]}};
const currentRackCaseContext = {task:()=>rackTask,cell:()=>historicalCell,state:{scene:'school'}};
vm.runInNewContext(rackSelection + 'globalThis.selectedRackRecord=record;', currentRackCaseContext);
assert.equal(currentRackCaseContext.selectedRackRecord.controls,2629);
assert.equal(currentRackCaseContext.selectedRackRecord.qaSummary.stateShape[1],17);
assert.equal(historicalCell.controls,999);
candidateCell.data=false;candidateCell.qaSummary=undefined;
vm.runInNewContext('{'+rackSelection + 'globalThis.pendingRackRecord=record;}',currentRackCaseContext);
assert.equal(currentRackCaseContext.pendingRackRecord.data,false);
assert.equal(currentRackCaseContext.pendingRackRecord.qaSummary,undefined);
console.log('Current rack qualification and historical evidence isolation checks passed');

const latestRackSelection = rackApp.slice(rackApp.indexOf('  const currentRack = state.task'), rackApp.indexOf('  const currentEntries = entries.filter'));
const legacyAccelerated = {video:'legacy.mp4',preferredReplay:true,physical_speedup:2,native_full_task_success:true};
const latestRackFailure = {video:'latest.mp4',assetVersion:'blue_rack_252x257x275',qualified_level:'debug_failed'};
const latestRackContext = {state:{task:'folder',selectedVideo:null},task:()=>({assetUpdate:{}}),entries:[latestRackFailure,legacyAccelerated],nativeRackReplay:()=>null,acceleratedReplay:()=>legacyAccelerated,cell:()=>({data:true})};
vm.runInNewContext(latestRackSelection+'globalThis.selectedLatestRack=entry;',latestRackContext);
assert.equal(latestRackContext.selectedLatestRack.video,'latest.mp4');
latestRackContext.state.selectedVideo='legacy.mp4';
vm.runInNewContext('{'+latestRackSelection+'globalThis.selectedHistoryRack=entry;}',latestRackContext);
assert.equal(latestRackContext.selectedHistoryRack.video,'legacy.mp4');
const folderNoticeHelper=rackApp.slice(rackApp.indexOf('function folderSchoolNotice('),rackApp.indexOf('function renderVideo()'));
const folderNoticeContext={};vm.runInNewContext(folderNoticeHelper,folderNoticeContext);
assert.ok(folderNoticeContext.folderSchoolNotice({room_sha256:'latest',qualified_level:'full_standard_qa'},'latest').includes('完整标准QA已通过'));
assert.ok(folderNoticeContext.folderSchoolNotice({room_sha256:'latest',native_full_task_success:false},'latest').includes('仍在调试'));
assert.ok(folderNoticeContext.folderSchoolNotice({room_sha256:'old'},'latest').includes('绑定待核对'));
console.log('Latest rack replay priority and exact school-scene binding checks passed');

const folderReplayHelper = rackApp.slice(rackApp.indexOf('function folderReplayNote('), rackApp.indexOf('function renderVideo()'));
const folderReplayContext = {nativeRackReplay:entries=>entries.find(e=>e.native_full_task_success && e.independent_audit_passed && e.complete_episode_preserved)};
vm.runInNewContext(folderReplayHelper,folderReplayContext);
assert.ok(folderReplayContext.folderReplayNote({qualified_level:'full_standard_qa',standard_dataset_qualified:true,recorded_action_replay_verified:true}).includes('完整标准数据QA均已通过'));
assert.ok(folderReplayContext.folderReplayNote({qualified_level:'native_audit_only',native_full_task_success:true,independent_audit_passed:true,complete_episode_preserved:true}).includes('QA待完成'));
assert.ok(folderReplayContext.folderReplayNote({qualified_level:'debug_failed'}).includes('尚未通过'));
assert.equal(folderReplayContext.folderReplayNote({qualified_level:'station_variant_diagnostic',qualification_reason:'登记站位待核对'}),'登记站位待核对');
assert.ok(rackApp.includes("else note.textContent = folderReplayNote(entry);"));
assert.ok(rackApp.includes("'站位变体待验'"));
console.log('Rack replay captions follow completed standard QA and station exclusions');

const replayMetricsCode = rackApp.slice(rackApp.indexOf('    if (qa.bodyChannels && Number.isFinite'), rackApp.indexOf("    body.append(el('p', 'subtle', qa.contextNote"));
const pendingReplayMetrics = [];
vm.runInNewContext(replayMetricsCode,{qa:{bodyChannels:true},body:{append:x=>pendingReplayMetrics.push(x)},el:(_tag,_class,text)=>text});
assert.equal(pendingReplayMetrics.length,1);
assert.ok(pendingReplayMetrics[0].includes('结束后统计'));
assert.ok(!pendingReplayMetrics[0].includes('NaN'));
const completeReplayMetrics = [];
vm.runInNewContext(replayMetricsCode,{qa:{bodyChannels:true,maxArmStateDeviation:1e-8,maxGripperStateDeviation:2e-8},body:{append:x=>completeReplayMetrics.push(x)},el:(_tag,_class,text)=>text});
assert.ok(completeReplayMetrics[0].includes('1.000e-8'));
assert.ok(completeReplayMetrics[0].includes('2.000e-8'));
console.log('Pending action replay has no fabricated or NaN deviation metrics');

const episodeDescriptionCode = html.slice(html.indexOf('function episodeDescription('), html.indexOf('function showEpisode('));
const blueRackContext = {nativeCapPostureSummary:()=>'',motionPhaseLabel:context.motionPhaseLabel};
vm.runInNewContext(episodeDescriptionCode, blueRackContext);
const blueRackDescription = blueRackContext.episodeDescription({frames:1,current_task_mode:'blue_three_slot_rack_middle_slot',error:'entry unreachable'},'');
assert.ok(blueRackDescription.includes('蓝色三槽资料架'));
assert.ok(blueRackDescription.includes('252 × 257 × 275 mm'));
assert.ok(blueRackDescription.includes('entry unreachable'));
assert.ok(!blueRackContext.episodeDescription({frames:890,task:'g1d_folder_return'},'').includes('蓝色三槽'));
assert.ok(html.includes("g1d_folder_return_to_rack:'资料夹归位 · 蓝色三槽架'"));
console.log('Wuji blue rack captions retain exact task mode and failure evidence');

assert.ok(blueRackContext.episodeDescription({frames:404,layout_role:'native_debug_fixture',layout_note:'isolated object positions'},'').includes('布局适配调试 · isolated object positions'));

const recordingCaptionStart=html.indexOf('  const lift = replay.auxiliary_action_keys');
const recordingCaptionCode=html.slice(recordingCaptionStart,html.indexOf("  el('focused-explanation').textContent =",recordingCaptionStart));
for (const replay of [{action_dimension:55,auxiliary_action_keys:['lift_joint_state']},{action_dimension:54}]) {
  const target={};
  vm.runInNewContext(recordingCaptionCode,{replay,el:()=>target});
  assert.ok(target.textContent.includes(replay.action_dimension+' 维'));
  assert.equal(target.textContent.includes('升降柱以米记录'),replay.action_dimension===55);
}
console.log('Wuji recording captions follow each episode dimension and metre lift channel');

const stageSummaryCode=html.slice(html.indexOf('function replayStageSummary('),html.indexOf('function episodeTime('));
const stageSummaryContext={};vm.runInNewContext(stageSummaryCode,stageSummaryContext);
for (const [error,phrase] of [
  ['whole_object_lift_not_reached_source_cup','整杯高度'],
  ['native_finger_contact_lost_bottle','瓶身'],
  ['native_finger_contact_lost_target_cup','接豆杯'],
  ['opposed_phone_contact_lost','对侧手指'],
  ['measured_cup_slip_target','实测滑移'],
  ['no_certified_cartesian_lift_step_target','运动路径检查'],
  ['No source-mesh-clear arm path','网格间隙'],
  ['native_grasp_not_confirmed_grip_target','旋拧尚未开始']
]) assert.ok(stageSummaryContext.replayStageSummary({frames:900,error,task:'g1d_bimanual_unscrew'}).includes(phrase));
console.log('Wuji stopped-stage summaries describe physical contact, height and path evidence');

assert.ok(stageSummaryContext.replayStageSummary({frames:2568,task:'g1d_pour_beans_cup_to_cup',last_phase:'lip_pour_0.0',error:'segment_endpoint_unreachable_lip_pour_0.0'}).includes('双杯已通过抓持与整杯抬升检查'));
assert.ok(stageSummaryContext.replayStageSummary({frames:1156,task:'g1d_bimanual_unscrew',error:'segment_endpoint_unreachable_align_target'}).includes('左手已通过本回合抓稳检查'));
assert.ok(stageSummaryContext.replayStageSummary({frames:2071,task:'g1d_folder_return_to_rack',error:'native_grasp_not_confirmed_grip_target'}).includes('持续承载抓持尚未确认'));
console.log('Partial grasp/lift milestones retain complete-task failure status');

const nativeFormatCode=html.slice(html.indexOf('function nativeFormatSummary('),html.indexOf('function replayHistory('));
const nativeFormatContext={};vm.runInNewContext(nativeFormatCode,nativeFormatContext);
assert.equal(nativeFormatContext.nativeFormatSummary(undefined),'');
assert.equal(nativeFormatContext.nativeFormatSummary([{dimension:54,frames:908,format_verified:false}]),'');
assert.equal(nativeFormatContext.nativeFormatSummary([{dimension:55,frames:'bad',format_verified:true}]),'');
const nativeFormatText=nativeFormatContext.nativeFormatSummary([{dimension:54,frames:908,format_verified:true},{dimension:55,frames:2071,format_verified:true}]);
assert.ok(nativeFormatText.includes('54 维 908 帧')&&nativeFormatText.includes('55 维 2071 帧'));
assert.ok(nativeFormatText.includes('完整标准 QA 按上方各项实际结果展示'));
console.log('Native format diagnostics remain distinct from complete-task QA outcomes');

assert.equal(context.historyEpisode({scene_version:'published_four_panel_37b6e776',scene_sha256:'new'}, previous).scene_sha256, null);
assert.equal(context.historyEpisode({scene_version:'new'}, previous).scene_version, null);
assert.equal(context.motionPhaseLabel('above_target'), '平移到瓶盖上方');
assert.ok(context.sceneReplaySummary({scene:'real_scene4_school',scene_version:'legacy_school_room'}).includes('旧版'));
assert.ok(context.sceneReplaySummary({scene:'real_scene4_school',scene_sha256:'37b6e776d270594c1993d666bdef78c7ea6540654508d40f925874d22d06b877'}).includes('当前四片绿幕'));
assert.ok(context.replayStageSummary({task:'g1d_pour_beans_cup_to_cup',frames:2619,last_phase:'lip_pour_30.0',error:'measured_cup_slip_source_cup'}).includes('30.0°'));

const latestQaHelper = dex1App.slice(dex1App.indexOf('function qualifiedSourceWitness('), dex1App.indexOf('function acceleratedReplay('));
const latestQaContext = {}; vm.runInNewContext(latestQaHelper, latestQaContext);
const qualifiedCase = {qualifiedFrames:30,qualifiedSourceRevision:'b'.repeat(40),task:'beans',scene:'office',native:true,data:true,replayVerified:true,qaStatus:'passed',qualifiedTrialId:'current',dataSourceBinding:{trial_id:'current',source_hdf5_sha256:'a'.repeat(64)},qaSummary:{phases:Array.from({length:5},()=>({passed:true}))}};
const qualifiedClip = {task:'beans',scene:'office',trial_id:'current',source_hdf5_sha256:'a'.repeat(64),qualified_level:'full_standard_qa',dataset_qualified:true,recorded_action_replay_verified:true};
assert.ok(latestQaContext.currentExpertQaPassed(qualifiedCase,[qualifiedClip]));
for (const change of [{trial_id:'old'},{source_hdf5_sha256:'other'},{dataset_qualified:false},{recorded_action_replay_verified:false},{scene:'school'}]) assert.ok(!latestQaContext.currentExpertQaPassed(qualifiedCase,[{...qualifiedClip,...change}]));
assert.ok(!latestQaContext.currentExpertQaPassed({...qualifiedCase,qaSummary:{phases:[{passed:true}]}},[qualifiedClip]));
const scopeNode = {};
const scopeContext = {data:{cases:[{task:'beans',scene:'office',data:true},{task:'beans',scene:'school',data:true},{task:'cap',scene:'office',data:true}]},state:{latestExpertCases:[qualifiedCase,{task:'beans',scene:'school',native:true,data:false}],media:[qualifiedClip]},acceleratedReplay:()=>null,currentExpertQaPassed:latestQaContext.currentExpertQaPassed,$:()=>scopeNode};
vm.runInNewContext(acceleratedProgress,scopeContext);
assert.ok(scopeNode.textContent.includes('原生 2 / 3'));
assert.ok(scopeNode.textContent.includes('完整 QA 1 / 3'));
assert.ok(scopeNode.textContent.includes('2 个组合沿用旧 QA'));
console.log('Current expert QA counts require exact source binding and distinguish retained older episodes');
assert.ok(stageSummaryContext.replayStageSummary({task:'g1d_pour_beans_cup_to_cup',frames:3428,last_phase:'final_hold',native_task_success:false}).includes('倾倒和回正'));
assert.ok(stageSummaryContext.replayStageSummary({task:'g1d_folder_return_to_rack',frames:2700,last_phase:'lift_verified_folder_feedback',error:'timeout'}).includes('达到任务时限'));

const continuationContext={};
vm.runInNewContext(html.slice(html.indexOf('function auroraContinuationText('),html.indexOf('function renderAurora(')),continuationContext);
assert.equal(continuationContext.auroraContinuationText({},null),'');
assert.ok(continuationContext.auroraContinuationText({continuation:{jobs:[{id:'one',status:'running'},{id:'two',status:'queued'},{id:'three',status:'native_finished'}]}},{id:'one'}).includes('运行 1，已结束 1，排队 1'));
const frozenProof = {trial_id:'current',full_standard_qa_passed:true,checksum_files_verified:12,source_binding:{case:'current',frames:30,source_manifest_sha256:'c'.repeat(64),source_hdf5_sha256:'a'.repeat(64)},standard_data_validation:{status:'validated'}};
const frozenCase = {...qualifiedCase,qualifiedSourceRevision:null,qaSummary:{...qualifiedCase.qaSummary,evidence:frozenProof}};
assert.ok(latestQaContext.qualifiedSourceWitness(frozenCase));
assert.ok(latestQaContext.currentExpertQaPassed(frozenCase,[qualifiedClip]));
for (const patch of [{case:'old'},{frames:31},{source_manifest_sha256:null},{source_hdf5_sha256:'d'.repeat(64)}]) assert.ok(!latestQaContext.qualifiedSourceWitness({...frozenCase,qaSummary:{...frozenCase.qaSummary,evidence:{...frozenProof,source_binding:{...frozenProof.source_binding,...patch}}}}));
assert.ok(!latestQaContext.qualifiedSourceWitness({...frozenCase,qaSummary:{...frozenCase.qaSummary,evidence:{...frozenProof,full_standard_qa_passed:false}}}));
assert.ok(!latestQaContext.qualifiedSourceWitness({...frozenCase,qaSummary:{...frozenCase.qaSummary,evidence:{...frozenProof,checksum_files_verified:0}}}));
const snapshotValidation = dex1App.slice(dex1App.indexOf('function validate(data)'),dex1App.indexOf('async function initialize()'));
const validateContext = {qualifiedSourceWitness:latestQaContext.qualifiedSourceWitness};vm.runInNewContext(snapshotValidation,validateContext);
const testSnapshot = {benchmarkAllowed:false,tasks:Array.from({length:5},()=>({})),scenes:Array.from({length:5},()=>({})),cases:Array.from({length:25},(_,i)=>({...qualifiedCase,task:'task'+Math.floor(i/5),scene:'scene'+i%5})),summary:{native:25,data:25}};
testSnapshot.cases[0]=frozenCase;
validateContext.validate(testSnapshot);
assert.throws(()=>validateContext.validate({...testSnapshot,cases:testSnapshot.cases.map((item,i)=>i?item:{...frozenCase,dataSourceBinding:{trial_id:'current',source_hdf5_sha256:'d'.repeat(64)}})}),/QA witness is incomplete/);
console.log('Complete frozen-source QA witnesses load without inventing Git revisions; mismatched witnesses stay rejected');

const selectedAurora=auroraContext.auroraData.cases[0];
selectedAurora.native_task_success=true;selectedAurora.standard_qa_passed=true;
selectedAurora.previous_attempts=[{history:'20261120T010000Z',frames:85,native_task_success:false,standard_qa_passed:false,media:[{camera:'cam_head'}]}];
vm.runInNewContext("auroraReplay='20261120T010000Z'",auroraContext);
assert.equal(auroraContext.auroraCase().native_task_success,false);
assert.equal(auroraContext.auroraCase().standard_qa_passed,false);
assert.equal(auroraContext.auroraCase()._history,'20261120T010000Z');
const rackProof = {taskId:'g1d_folder_return_to_rack',sourceRun:'counter_vertical_native_bi',sourceRevision:'e'.repeat(40),rawHdf5Sha256:'f'.repeat(64),frames:2661,replayFrames:2661,taskSuccess:true,collectedAccepted:true,replayAccepted:true,datasetQualified:true,qualificationLevel:'full_standard_qa',dataset:'datasets/rack'};
const rackCase = {task:'folder',scene:'counter',native:true,data:true,replayVerified:true,controls:2661,qaSummary:{evidence:rackProof,phases:['collect','loader_audit','replay','export','dataset_audit'].map(name=>({name,passed:true}))}};
const rackClip = {...currentRack,task:'folder',scene:'counter',source_run:rackProof.sourceRun,source_commit:rackProof.sourceRevision,control_steps:2661,frame_count:2662,dataset:rackProof.dataset,qualified_level:'full_standard_qa',dataset_qualified:true,standard_dataset_qualified:true,recorded_action_replay_verified:true};
assert.ok(latestQaContext.currentExpertQaPassed(rackCase,[rackClip]));
for (const patch of [{source_run:'old'},{source_commit:'a'.repeat(40)},{control_steps:2660},{dataset:'datasets/old'},{historicalReplay:true},{recorded_action_replay_verified:false},{raw_hdf5_sha256:'b'.repeat(64)}]) assert.ok(!latestQaContext.currentExpertQaPassed(rackCase,[{...rackClip,...patch}]));
assert.ok(!latestQaContext.currentExpertQaPassed({...rackCase,qaSummary:{...rackCase.qaSummary,phases:rackCase.qaSummary.phases.slice(1)}},[rackClip]));
progressContext.data.tasks=[{id:'folder',assetUpdate:{candidateCases:[rackCase,rackCase]}}];
progressContext.state.latestExpertCases=[rackCase];
progressContext.state.media=[rackClip];
progressContext.currentExpertQaPassed=latestQaContext.currentExpertQaPassed;
vm.runInNewContext('{'+acceleratedProgress+'}',progressContext);
assert.ok(progressNode.textContent.includes('完整 QA 1 / 3'));
assert.ok(progressNode.textContent.includes('原生 1 / 3'));
console.log('Current rack QA counts exact completed insertion evidence once and rejects stale variants');

// Optional multimodal fields never invent missing measurements or replace task QA.
const padHelpers=html.slice(html.indexOf('function auroraPadSummary('),html.indexOf('function drawAuroraDepth('));
const padContext={};vm.runInNewContext(padHelpers,padContext);
assert.equal(padContext.auroraPadSummary(null),'形变数据待同步');
assert.equal(padContext.auroraPadSummary({}),'本帧触觉字段待同步');
assert.ok(!padContext.auroraPadSummary({max_depth_mm:NaN}).includes('NaN'));
const fullPad=padContext.auroraPadSummary({max_depth_mm:.04,contact_area_percent:2,image_difference_rms:3,optical_change_fraction:.02,resultant_force_w_n:[1,-2,3]});
assert.ok(fullPad.includes('RMS 3.00'));assert.ok(fullPad.includes('光学变化 2.0%'));assert.ok(fullPad.includes('[1.00, -2.00, 3.00] N'));
assert.ok(!padContext.auroraPadSummary({resultant_force_w_n:[1,null,3]}).includes('合力'));
assert.ok(html.includes('V4 历史独立记录'));assert.ok(html.includes('aurora_four_pad_multimodal_v4.mp4'));
console.log('Aurora optional multimodal field checks passed');

// Current counts come only from the validated, fully merged child snapshot.
assert.ok(!html.includes('历史冻结验收'));
assert.ok(html.includes("event.origin!==location.origin || event.source!==frame.contentWindow"));
assert.ok(html.includes("event.data?.type!=='roborsr-dex1-current-summary'"));
assert.ok(!html.includes("fetch('/roborsr/dex1/data/qa-results.json'"));
assert.ok(html.indexOf('id="aurora-multimodal-example"')>html.indexOf('id="diagnostics"'));
const multimodalContext={};
vm.runInNewContext(html.slice(html.indexOf('function matchedAuroraMultimodal('),html.indexOf("let auroraMultimodalKey=")),multimodalContext);
const mmRow={id:'case1',attempt:'attempt1',frames:50};
const mmEntry={case:'case1',attempt:'attempt1',frames:50,fps:30,source_bound:true,source_frames_sha256:'a'.repeat(64)};
assert.equal(multimodalContext.matchedAuroraMultimodal({tactile_multimodal:[mmEntry]},mmRow),mmEntry);
for(const patch of [{attempt:'other'},{case:'other'},{frames:49},{source_bound:false},{source_frames_sha256:'invalid'},{fps:10}]) assert.equal(multimodalContext.matchedAuroraMultimodal({tactile_multimodal:[{...mmEntry,...patch}]},mmRow),null);
assert.equal(multimodalContext.matchedAuroraMultimodal({},mmRow),null);
console.log('Current full-snapshot counts and exact task/scene/attempt/frame tactile binding checks passed');
