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
assert.ok(html.includes("let focusedMode = initialQuery.get('model') === 'wuji' ? 'wuji' : 'dex1'"));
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
