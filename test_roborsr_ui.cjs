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
