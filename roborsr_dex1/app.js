const $ = (selector) => document.querySelector(selector);
const el = (tag, className, text) => { const node = document.createElement(tag); if (className) node.className = className; if (text !== undefined) node.textContent = text; return node; };
const icons = {
  towel: '<path d="M3 5h18v14H3zM3 12h18M12 5v14"/>',
  phone: '<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M10 6h4M11 18h2"/>',
  cap: '<path d="M8 7V4h8v3M7 10h10v10H7zM6 7h12M10 13v4M14 13v4"/>',
  beans: '<path d="M3 9h7l-1 11H4zM14 9h7l-1 11h-5zM6 4l5 2 4-2"/><circle cx="13" cy="7" r=".7"/>',
  folder: '<path d="M3 6h7l2 3h9v11H3zM3 6V4h7l2 2h8v3"/>',
};
const state = { task: 'phone', scene: 'office', language: 'zh', camera: 'all', data: null, media: [], activeMedia: null, selectedVideo: null };
const envScenes = { g1d: 'office', g1d_counter: 'counter', g1d_shenzhen_lab: 'shenzhen-lab', g1d_lab: 'shanghai-lab', g1d_school: 'school' };
const taskNames = { g1d_put_phone_into_the_box: 'phone', g1d_bimanual_unscrew: 'cap', g1d_pour_beans_cup_to_cup: 'beans', g1d_folder_return: 'folder', g1d_folder_return_to_rack: 'folder', g1d_fold_towel_twice: 'towel' };
const failureNames = { scene_clearance_rejected: '手指与桌面未满足原有 3 mm 间隙，下一段动作被拦截。', native_joint_rate_violation: '实测关节速度或加速度超限，回合停止。', native_tracking_error: '实测关节跟踪误差超过原有限值。', measured_grasp_slip: '夹持或抬升时检测到资料夹滑移。', native_thread_lift_not_completed_after_axial_pull: '轴向拉升后仍未完成原生螺纹升程，瓶盖尚未脱扣。', robot_self_clearance_rejected: '手腕自身未满足原有 3 mm 间隙，下一段动作被拦截。', insufficient_consecutive_stability: '手机已放入并松手，但角速度反复达到或超过 0.15 rad/s，未满足连续 30 控制步稳定；不能以最后一帧稳定判成功。' };
const phaseNames = { close: '合爪', grasp_pressure: '夹持加压', lift_clearance: '抬升', lift_level: '抬升并调平', approach: '接近', final_stability: '松手后稳定性检查', thread_end_dwell: '螺纹末端保持', twist_dwell: '旋拧后保持', insertion_dwell: '入盒后保持' };
phaseNames.close_bottle = '夹紧瓶身';
const video = $('#replay-video');
Object.assign(phaseNames, { post_separation_stability: '脱盖后的瓶身稳定检查', pinch_stability: '夹持稳定等待', alignment_dwell: '平行对齐确认' });
Object.assign(phaseNames, { lower_to_home: '降低放置高度', transfer: '转移至目标区', release: '松开夹爪', release_unload: '向下转腕卸载', open_release_settle: '松手后原位等待', release_retreat: '撤手', final_settle: '放置后稳定等待' });

function toast(message) { const box = $('#toast'); box.textContent = message; box.hidden = false; clearTimeout(toast.timer); toast.timer = setTimeout(() => { box.hidden = true; }, 4200); }
function clock(seconds) { if (!Number.isFinite(seconds)) return '0:00'; const total = Math.max(0, Math.floor(seconds)); return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`; }
function badge(text, style) { return el('span', `badge ${style || ''}`, text); }
function cell(task = state.task, scene = state.scene) { return state.data.cases.find((entry) => entry.task === task && entry.scene === scene); }
function task() { return state.data.tasks.find((entry) => entry.id === state.task); }
function scene() { return state.data.scenes.find((entry) => entry.id === state.scene); }
function latestLabel(status = '') { if (status.startsWith('native_complete')) return '原生通过，动作重放待验'; if (status.includes('failed') || status.includes('superseded')) return '复验 / 调试未通过'; if (status.includes('running') || status.includes('waiting') || status === 'starting') return '调试验证中'; if (status.includes('passed')) return '已有通过的冻结回合'; return '待验证'; }
function readLocation() { const url = new URL(location.href); const sceneId = url.searchParams.get('scene'); if (state.data.scenes.some((x) => x.id === sceneId)) state.scene = sceneId; const requestedTask = url.hash.replace('#task-', ''); const selectedTask = requestedTask === 'folder-rack' ? 'folder' : requestedTask; if (state.data.tasks.some((x) => x.id === selectedTask)) state.task = selectedTask; }
function saveLocation() { const url = new URL(location.href); url.searchParams.set('scene', state.scene); url.hash = `task-${state.task}`; history.replaceState({}, '', url); }

function renderNavigation() {
  const scenes = $('#scene-tabs'); scenes.replaceChildren();
  for (const item of state.data.scenes) {
    const count = state.data.cases.filter((x) => x.scene === item.id && x.native).length;
    const button = el('button', item.id === state.scene ? 'active' : '', item.name);
    button.append(el('span', '', `${count}/${state.data.tasks.length}`)); button.type = 'button'; button.role = 'tab'; button.setAttribute('aria-selected', String(item.id === state.scene)); button.onclick = () => select(state.task, item.id); scenes.append(button);
  }
  const tasks = $('#task-tabs'); tasks.replaceChildren();
  state.data.tasks.forEach((item, index) => {
    const button = el('button', `task-button${state.task === item.id ? ' active' : ''}`); button.type = 'button'; button.role = 'tab'; button.setAttribute('aria-selected', String(state.task === item.id));
    const icon = el('span', 'task-icon'); icon.setAttribute('aria-hidden', 'true'); icon.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round">${icons[item.id]}</svg>`;
    const name = el('span'); name.append(el('strong', '', item.name), el('small', '', `TASK ${String(index + 1).padStart(2, '0')}`));
    button.append(icon, name, el('span', 'task-count', `${state.data.cases.filter((x) => x.task === item.id && x.native).length}/5`)); button.onclick = () => select(item.id, state.scene); tasks.append(button);
  });
}

function renderInstructions() {
  const current = task(); const list = $('#instruction-list'); list.replaceChildren();
  for (const instruction of current.instructions[state.language] || []) list.append(el('li', '', instruction));
  $('#instruction-review').textContent = current.instructionsApproved ? '当前指令已审阅' : '转写待审阅 · 尚未用于批量采集';
  $('#platform-prompt').textContent = current.platformPrompt || '完整平台 prompt 暂未同步。';
  document.querySelectorAll('[data-lang]').forEach((button) => { button.classList.toggle('active', button.dataset.lang === state.language); button.setAttribute('aria-pressed', String(button.dataset.lang === state.language)); });
}

function nativeRackReplay(entries) {
  return entries.find((entry) => entry.assetVersion === 'blue_rack_252x257x275'
    && entry.native_full_task_success && entry.independent_audit_passed && entry.complete_episode_preserved);
}

function renderCase() {
  const current = task(); const historical = cell();
  const rackUpdate = current.id === 'folder' && current.assetUpdate;
  const candidate = rackUpdate && current.assetUpdate.candidateCases?.find((entry) => entry.scene === state.scene);
  const record = candidate ? { ...historical, ...candidate, qaSummary: candidate.qaSummary } : historical;
  const rackNative = rackUpdate && nativeRackReplay(state.media.filter((entry) => entry.task === 'folder' && entry.scene === state.scene));
  $('#task-name').textContent = current.name; $('#task-en').textContent = current.en; $('#task-index').textContent = `TASK ${String(state.data.tasks.indexOf(current) + 1).padStart(2, '0')} / ${scene().name}`;
  $('#task-definition').textContent = current.definition;
  const criteria = $('#task-criteria'); criteria.replaceChildren(); current.criteria.forEach((text) => criteria.append(el('li', '', text)));
  const badges = $('#case-badges'); badges.replaceChildren();
  badges.append(badge(historical.data ? (rackUpdate ? '历史原位 / 标准QA通过' : '标准数据 / 回放通过') : historical.native ? '原生整任务通过' : '整任务尚未通过', historical.data ? 'full' : historical.native ? 'native' : 'pending'));
  if (rackUpdate) badges.append(badge(candidate?.data ? '蓝色三槽资料架 / 标准QA通过' : rackNative ? '蓝色三槽资料架 / 中槽原生通过' : '蓝色三槽资料架 / 中槽专家调试中', candidate?.data ? 'full' : rackNative ? 'native' : 'pending'));
  if (record.motionPending) badges.append(badge('最新双手低肘待验', 'pending'));
  if (record.stationProposal) badges.append(badge('工位适配提案', 'pending'));
  const facts = $('#case-facts'); facts.replaceChildren();
  const evidenceSource = record.qaSummary?.evidence?.source_binding?.source_manifest_sha256 || record.qaSummary?.evidence?.sourceRevision || record.qualifiedSourceRevision || record.sourceRevision;
  const values = [['原生控制步', record.controls ? String(record.controls) : '尚未整任务验收'], ['数据验收', record.data ? '标准 QA 通过' : record.qaStatus === 'running' ? '标准 QA 验证中' : record.qaStatus === 'failed' ? '原生重放未通过' : '待完整验收'], ['当前复验', rackNative ? '蓝色三槽中槽 / 原生通过' : rackUpdate ? '蓝色三槽中槽 / 专家调试中' : latestLabel(record.latestStatus)], ['证据版本', evidenceSource ? evidenceSource.slice(0, 8) : '待冻结']];
  for (const [name, value] of values) { const fact = el('div', 'case-fact', name); fact.append(el('strong', name === '证据版本' || name === '原生控制步' ? 'number' : '', value)); facts.append(fact); }
  $('#expert-update').hidden = !record.debugUpdate;
  $('#expert-update-text').textContent = record.debugUpdate || '';
  let qaBox = document.getElementById('case-qa-evidence');
  if (!qaBox) { qaBox = el('details', 'instruction-details'); qaBox.id = 'case-qa-evidence'; $('#case-facts').after(qaBox); }
  qaBox.replaceChildren();
  const qa = record.qaSummary;
  if (qa) {
    const qaPassed = qa.phases.every(p => p.passed);
    const heading = el('summary', '', qaPassed ? (rackUpdate ? '蓝色资料架 QA · 五阶段全部通过' : '标准 QA 证据 · 五阶段全部通过') : '标准 QA · 阶段结果'); qaBox.append(heading);
    const body = el('div', 'instructions-body');
    body.append(el('p', '', String(qa.frames) + ' 帧 · 三路 RGB · state/action 各' + (qa.stateShape?.[1] || 16) + '维 · 30 Hz' + (qa.bodyChannels && !qa.stateShape ? ' · 腰部与升降 state/action 各3维' : '')));
    const phases = { collect: '标准采集', loader_audit: '官方加载与原生审计', replay: '记录动作重放', export: '官方 LeRobot 导出', dataset_audit: '独立数据审计' };
    qa.phases.forEach(p => body.append(el('p', '', (p.passed ? '✓ ' : p.status === 'failed' ? '未通过 ' : '待验 ') + (phases[p.name] || p.name))));
    if (qa.bodyChannels && Number.isFinite(qa.maxArmStateDeviation) && Number.isFinite(qa.maxGripperStateDeviation)) body.append(el('p', '', '机械臂最大偏差 ' + Number(qa.maxArmStateDeviation).toExponential(3) + ' rad · 夹爪归一化状态最大偏差 ' + Number(qa.maxGripperStateDeviation).toExponential(3)));
    else if (Number.isFinite(qa.maxStateDeviation)) body.append(el('p', '', '重放最大状态偏差 ' + Number(qa.maxStateDeviation).toExponential(3) + '（限值 1e-3）'));
    else body.append(el('p', 'subtle', '重放偏差待完整动作回放结束后统计。'));
    body.append(el('p', 'subtle', qa.contextNote || '所选单布局开发验收回合，不进入训练集；不代表固定布局重复验证或模型闭环成功。'));
    const link = el('a', 'text-link', qa.evidence || qa.evidenceUrl ? '下载本回合QA证据 JSON ↓' : '下载20组QA证据 JSON ↓');
    link.href = qa.evidence
      ? 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(qa.evidence, null, 2))
      : qa.evidenceUrl || 'data/qa-results.json';
    link.download = qa.evidence || qa.evidenceUrl ? 'cloth-qa-results.json' : 'roborsr-20-qa-results.json';
    body.append(link);
    if (qa.replayVideo) { const replayLink = el('a', 'text-link', '查看本次原生重放完整视频 ↗'); replayLink.href = qa.replayVideo; replayLink.target = '_blank'; replayLink.rel = 'noopener'; body.append(replayLink); }
    qaBox.append(body);
  }
  renderInstructions(); renderVideo();
}

function normalizeMedia(raw) {
  const list = Array.isArray(raw) ? raw : raw.items || raw.media || raw.entries || [];
  return list.map((item) => ({ ...item, task: taskNames[item.task] || item.task, scene: envScenes[item.canonical_env_cfg] || envScenes[item.env_cfg] || item.scene, video: item.video, poster: item.poster }));
}

function towelSchoolNotice(entry) {
  return entry?.native_full_task_success
    ? '学校实验室完整两折回放，松手后四层形状通过。'
    : '学校实验室完整两折回放，松手后四层形状判据未通过。';
}

function towelReplayNote(entry) {
  let result = '最终四层形状未通过，详见下方实际指标。';
  if (entry?.native_full_task_success) {
    result = '原生两折与松手后四层形状通过，独立复核待完成。';
    if (entry.independent_audit_passed) {
      result = '两次对折与松手后四层形状通过。';
      const error = Number(entry.fold_metrics?.p95_target_error_m);
      if (Number.isFinite(error)) result += `材料目标 P95 误差 ${(error * 1000).toFixed(1)} mm。`;
      result += '记录帧的本体碰撞几何复核通过。';
      result += entry.recorded_action_replay_verified ? '完整记录动作原生重放通过。' : entry.recorded_action_replay_status === 'failed' ? '记录动作原生重放未通过。' : '记录动作原生重放待验。';
      result += entry.standard_data_audit_passed || entry.dataset_qualified ? '标准数据导出与独立验收通过。' : '标准数据验收待完成。';
      result += '布料物理子步自交待验。';
    }
  }
  return `完整原生两折回合，30 fps 原速。${result}夹持采用双侧实际接触判定后的原生无滑移约束。`;
}

function qualifiedSourceWitness(record) {
  if (/^[a-f0-9]{40}$/.test(record.qualifiedSourceRevision || '')) return true;
  const proof = record.qaSummary?.evidence;
  const frozen = proof?.source_binding;
  const binding = record.dataSourceBinding;
  return Boolean(frozen && binding && proof.full_standard_qa_passed === true &&
    /^[a-f0-9]{64}$/.test(frozen.source_manifest_sha256 || '') &&
    /^[a-f0-9]{64}$/.test(frozen.source_hdf5_sha256 || '') &&
    frozen.source_hdf5_sha256 === binding.source_hdf5_sha256 &&
    frozen.case === record.qualifiedTrialId && proof.trial_id === record.qualifiedTrialId &&
    binding.trial_id === record.qualifiedTrialId && frozen.frames === record.qualifiedFrames &&
    Number.isInteger(proof.checksum_files_verified) && proof.checksum_files_verified > 0 &&
    proof.standard_data_validation?.status === 'validated' &&
    record.qaSummary.phases?.length === 5 && record.qaSummary.phases.every(phase => phase.passed));
}

function currentExpertQaPassed(record, media) {
  const proof = record.qaSummary?.evidence;
  if (record.task === 'folder' && proof?.taskId === 'g1d_folder_return_to_rack') {
    const phases = record.qaSummary?.phases || [];
    return Boolean(record.native && record.data && record.replayVerified &&
      proof.taskSuccess && proof.collectedAccepted && proof.replayAccepted && proof.datasetQualified &&
      proof.qualificationLevel === 'full_standard_qa' &&
      /^[a-f0-9]{40}$/.test(proof.sourceRevision || '') &&
      /^[a-f0-9]{64}$/.test(proof.rawHdf5Sha256 || '') &&
      record.controls === proof.frames && proof.replayFrames === proof.frames &&
      phases.length === 5 && ['collect', 'loader_audit', 'replay', 'export', 'dataset_audit'].every(name =>
        phases.some(phase => phase.name === name && phase.passed === true)) &&
      media.some(clip => clip.task === record.task && clip.scene === record.scene && !clip.historicalReplay &&
        clip.assetVersion === 'blue_rack_252x257x275' && clip.source_run === proof.sourceRun &&
        clip.source_commit === proof.sourceRevision && clip.control_steps === proof.frames &&
        clip.frame_count === proof.frames + 1 && clip.dataset === proof.dataset &&
        (!clip.raw_hdf5_sha256 || clip.raw_hdf5_sha256 === proof.rawHdf5Sha256) &&
        clip.qualified_level === 'full_standard_qa' && clip.native_full_task_success &&
        clip.independent_audit_passed && clip.complete_episode_preserved &&
        clip.dataset_qualified && clip.standard_dataset_qualified && clip.recorded_action_replay_verified));
  }
  const binding = record.dataSourceBinding;
  if (!record.data || !record.replayVerified || record.qaStatus !== 'passed' || !qualifiedSourceWitness(record) || !binding ||
      !record.qualifiedTrialId || binding.trial_id !== record.qualifiedTrialId ||
      !/^[a-f0-9]{64}$/.test(binding.source_hdf5_sha256 || '') ||
      record.qaSummary?.phases?.length !== 5 || !record.qaSummary.phases.every(phase => phase.passed)) return false;
  return media.some(clip => clip.task === record.task && clip.scene === record.scene &&
    clip.trial_id === binding.trial_id && clip.source_hdf5_sha256 === binding.source_hdf5_sha256 &&
    clip.qualified_level === 'full_standard_qa' && clip.dataset_qualified && clip.recorded_action_replay_verified);
}

function acceleratedReplay(entries) {
  return entries.find((item) =>
    item.preferredReplay &&
    item.native_full_task_success &&
    item.independent_audit_passed &&
    item.complete_episode_preserved &&
    Number(item.physical_speedup) >= 2
  );
}

function folderSchoolNotice(entry, roomSha) {
  if (!roomSha || entry?.room_sha256 !== roomSha) return '当前回放的新版绿幕场景绑定待核对，可在版本列表选择最新通过回合。';
  const status = entry.qualified_level === 'full_standard_qa' ? '原生与完整标准QA已通过。' : entry.native_full_task_success ? '原生整任务已通过，标准QA进度见下方。' : '整任务仍在调试，验收进度见下方。';
  return '当前回放已绑定平台最新四片折叠绿幕、管架、窗帘与桌架重建。' + status;
}


function folderReplayNote(entry) {
  if (entry.qualified_level === 'station_variant_diagnostic') return entry.qualification_reason;
  if (entry.qualified_level === 'full_standard_qa' && entry.standard_dataset_qualified && entry.recorded_action_replay_verified) return '当前蓝色三槽资料架中槽入架回合的原生整任务、独立审计、录制动作回放和完整标准数据QA均已通过。视频按30 fps原速呈现完整放入、松手撤离。';
  if (nativeRackReplay([entry])) return '当前蓝色三槽中槽入架完整原生回合通过独立审计，动作重放和标准数据QA待完成。';
  return '当前蓝色三槽资料架中槽入架调试录像，整任务尚未通过。';
}

function renderVideo() {
  let notice = document.getElementById('scene-version-notice');
  if (!notice) { notice = el('div', '', '绿幕场景版本提示：当前回放属于旧版场景；四片折叠绿幕、管架、窗帘与桌架的新重建已接入隔离复验，尚未计为新版通过。累计18/18为历史冻结版本结果。'); notice.id='scene-version-notice'; notice.setAttribute('role','status'); notice.style.cssText='padding:14px 24px;background:#fff1d6;color:#704414;border-bottom:1px solid #ddb875;font-size:14px;line-height:1.6'; $('#player').before(notice); }
  notice.hidden = state.scene !== 'school';

  video.pause();
  const entries = state.media.filter((x) => x.task === state.task && x.scene === state.scene);
  const currentRack = state.task === 'folder' && task().assetUpdate ? nativeRackReplay(entries) : null;
  const latestRack = state.task === 'folder' && task().assetUpdate ? currentRack || entries.find((x) => x.assetVersion === 'blue_rack_252x257x275') : null;
  const entry = entries.find((x) => x.video === state.selectedVideo) || latestRack || acceleratedReplay(entries) || (cell().data ? entries.find((x) => !x.historicalReplay && x.qualified_level === 'full_standard_qa') : null) || entries.find((x) => !x.historicalReplay) || entries[0];
  const currentEntries = entries.filter((x) => !x.historicalReplay);
  if (state.scene === 'school') { notice.textContent = state.task === 'folder' ? folderSchoolNotice(entry, task().assetUpdate?.candidateCases.find((item) => item.scene === 'school')?.roomSha256) : state.task === 'towel' ? towelSchoolNotice(entry) : entry?.historicalReplay ? '历史旧版场景回放：不计入平台最新重建的通过结果。请在回放版本中选择“当前”回合。' : '当前回放已绑定平台四片折叠绿幕、管架与桌架重建。四个任务均有原生与完整标准QA通过回合；固定布局重复验证另行统计。'; }
  const latestDebug = currentEntries.find((x) => x.qualified_level === 'debug_failed' && (state.task !== 'folder' || x.assetVersion === 'blue_rack_252x257x275'));
  const verified = currentRack || acceleratedReplay(currentEntries) || currentEntries.find((x) => x.qualified_level === 'full_standard_qa') || currentEntries.find((x) => x.qualified_level === 'native_audit_only');
  for (const [id, target] of [['#latest-debug', latestDebug], ['#verified-replay', verified]]) {
    const button = $(id); button.hidden = !target; button.disabled = target === entry;
    button.onclick = () => { state.selectedVideo = target.video; renderVideo(); };
  }
  const variants = $('#replay-variant'); variants.replaceChildren();
  $('#verified-replay').textContent = verified?.assetVersion === 'blue_rack_252x257x275' ? '当前入架通过回合' : state.task === 'folder' && task().assetUpdate ? '历史原位通过回合' : '已通过回合';
  if (!entry) { const option = el('option', '', '当前蓝色三槽入架版本 · 录像待完成'); option.value = ''; option.selected = true; variants.append(option); }
  entries.forEach((item, index) => { const labels = { 'latest failed trial': '最近失败回合', 'historical v20': '历史调试 v20', 'historical failed trial': '历史失败回合', 'historical stability failure': '历史稳定性失败', 'latest native pass': '新原生成功回合' }; const label = labels[item.clip_label] || item.clip_label || item.source_commit?.slice(0, 8) || `回合 ${index + 1}`; const option = el('option', '', `${item.qualified_level === 'station_variant_diagnostic' ? '站位变体待验' : item.qualified_level === 'debug_failed' ? '失败调试' : item.qualified_level === 'diagnostic' ? '诊断未通过' : item.qualified_level === 'full_standard_qa' ? '标准 QA' : '原生成功'} · ${label} · ${item.frame_count} 帧`); option.value = item.video; option.selected = item === entry; variants.append(option); });
  variants.disabled = entries.length < 2;
  state.activeMedia = entry || null;
  const placement = entry?.completed_placement_sequence && entry.phase_ranges?.find((range) => range.phase === 'lower_to_home');
  $('#placement-jump').hidden = !placement;
  $('#placement-jump').onclick = () => { if (placement) { video.currentTime = Math.max(0, placement.start_seconds - 1); video.pause(); } };
  $('#video-seek').value = '0'; $('#video-time').textContent = '0:00 / 0:00';
  const ready = Boolean(entry?.video); $('#video-empty').hidden = ready; $('#play-button').disabled = !ready; $('#video-seek').disabled = !ready; $('#large-play').hidden = !ready;
  const note = $('#video-note'); note.classList.toggle('debug', entry?.qualified_level === 'debug_failed');
  const failed = entry?.qualified_level === 'debug_failed';
  $('#debug-details').hidden = !failed; $('#debug-jump').hidden = !failed || !Number.isFinite(entry?.failure_time_seconds);
  if (failed) {
    $('#debug-reason').textContent = entry.failure_detail_zh || failureNames[entry.failure_reason] || (entry.failure_reason === 'carried_object_scene_clearance_rejected' ? state.task === 'phone' ? '手机与盒体未满足原有 3 mm 间隙，下一段入盒或姿态调整动作被拦截。' : '被持资料夹与微波炉未满足原有 3 mm 间隙，下一段动作被拦截。' : entry.failure_detail || '该回合未通过完整任务验收。');
    const facts = $('#debug-facts'); facts.replaceChildren();
    [['终止控制步', entry.failure_control_step ?? '未记录'], ['最近记录阶段', phaseNames[entry.failure_phase] || entry.failure_phase || '未记录'], ['回合时长', `${Number(entry.duration_seconds).toFixed(2)} s`], ['回放代码', entry.source_commit?.slice(0, 8) || '未记录']].forEach(([name, value]) => { const item = el('span', '', name); item.append(el('b', '', String(value))); facts.append(item); });
  }
  if (ready) {
    video.src = entry.video; if (entry.poster) video.poster = entry.poster; else video.removeAttribute('poster'); video.load();
    const debug = entry.qualified_level === 'debug_failed'; $('#video-label').textContent = entry.qualified_level === 'station_variant_diagnostic' ? '站位变体动作回放 / 登记验收待处理' : debug ? '失败回放 / 未计入成功' : entry.qualified_level === 'full_standard_qa' ? '完整标准 QA 回放' : '原生整任务验收回放';
    note.textContent = debug ? `${cell().native ? '该组合另有原生成功回合；' : ''}当前回放整任务失败，仅展示调试过程，不计入成功或 Benchmark。` : `${cell().data && entry.qualified_level !== 'full_standard_qa' ? '该场景另有完整标准 QA 通过回合；当前展示独立原生验收回放。' : ''}网页为完整三路视频的压缩预览；30 fps 时间顺序保留，原始验收视频不变。`;
  } else {
    video.removeAttribute('src'); video.removeAttribute('poster'); video.load(); $('#video-label').textContent = '原生三路回放';
    note.textContent = cell().native ? '该场景已有通过的原生回合，网页回放素材尚未同步。' : '尚未通过整任务验收。中间步骤成功不会计为完整任务成功。';
  }
  $('#video-empty strong').textContent = state.task === 'folder' && task().assetUpdate ? '蓝色三槽资料架 · 中间槽位' : '该组合还没有通过验收的回放';
  $('#video-empty p').textContent = state.task === 'folder' && task().assetUpdate ? '当前入架版本录像待完成，历史原位回放可从版本列表选择。' : '调试结果会保留，整任务通过后再计入成功。';
  if (state.task === 'folder' && task().assetUpdate) {
    if (!ready) note.textContent = '蓝色三槽资料架中槽入架版本，本场景完整录像待完成。原位版本录像可在回放版本中查看。';
    else if (entry.assetVersion !== 'blue_rack_252x257x275') note.textContent = '历史原位归还版本回放。当前任务目标已更新为蓝色三槽资料架中槽入架。' + note.textContent;
    else note.textContent = folderReplayNote(entry);
  }
  if (entry?.historicalReplay) note.textContent = '历史回合：不代表当前版本状态。' + note.textContent;
  const third = $('#third-person-link');
  third.hidden = !entry?.third_person_video;
  if (entry?.third_person_video) third.href = entry.third_person_video;
  if (state.task === 'towel' && ready) note.textContent = towelReplayNote(entry);
  if (entry && acceleratedReplay([entry])) {
    note.textContent = `原生整任务与独立运动审计通过。完整回合 ${Number(entry.duration_seconds).toFixed(2)} s，相对同任务同场景历史完整回合实际提速 ${Number(entry.physical_speedup).toFixed(2)}×，相机按 30 fps 原速记录，${currentExpertQaPassed(cell(), [entry]) ? '完整标准 QA 与记录动作重放已通过。' : '动作重放验收待完成。'}`;
    if (state.task === 'towel') note.textContent += '夹持采用双侧实际接触判定后的原生无滑移约束。';
    if (state.scene === 'school') notice.textContent = '当前回放使用平台四片折叠绿幕、管架与桌架重建。本回合原生验收与独立运动审计通过，' + (currentExpertQaPassed(cell(), [entry]) ? '完整标准 QA 与记录动作重放已通过。' : '动作重放验收待完成。');
  }
  updatePlaying(); updateCamera();
}

function updateCamera() { $('#video-viewport').dataset.view = state.camera; document.querySelectorAll('[data-camera]').forEach((button) => { button.classList.toggle('active', button.dataset.camera === state.camera); button.setAttribute('aria-pressed', String(button.dataset.camera === state.camera)); }); $('#camera-labels').style.opacity = state.camera === 'all' ? '1' : '.5'; }
function updatePlaying() { const playing = !video.paused && !video.ended; $('#play-button').textContent = playing ? 'Ⅱ' : '▶'; $('#play-button').setAttribute('aria-label', playing ? '暂停回放' : '播放回放'); $('#large-play').hidden = playing || !state.activeMedia; }
async function toggleVideo() { if (!state.activeMedia) return; if (!video.paused) { video.pause(); return; } try { await video.play(); } catch { toast('视频暂时无法播放，请稍后重试。'); } }

function renderMatrix() {
  const head = $('#acceptance-table thead'); const body = $('#acceptance-table tbody'); head.replaceChildren(); body.replaceChildren();
  const heading = el('tr'); heading.append(el('th', '', '任务 / 场景')); for (const item of state.data.scenes) heading.append(el('th', '', item.name)); head.append(heading);
  for (const item of state.data.tasks) {
    const row = el('tr'); const name = el('th', '', item.name); name.scope = 'row'; name.append(el('small', '', item.id === 'folder' && item.assetUpdate ? `历史原位验收 5/5 · 新资料架原生 ${item.assetUpdate.candidateCases.filter((entry) => entry.native).length}/5 · 标准QA ${item.assetUpdate.candidateCases.filter((entry) => entry.data).length}/5` : item.en)); row.append(name);
    for (const place of state.data.scenes) {
      const record = cell(item.id, place.id); const td = el('td'); const style = record.data ? 'full' : record.native ? 'native' : '';
      const button = el('button', `matrix-cell ${style}${state.task === item.id && state.scene === place.id ? ' selected' : ''}`);
      button.setAttribute('aria-label', `${item.name}，${place.name}，${record.data ? '标准数据回放通过' : record.native ? '原生整任务通过' : '尚未整任务通过'}`);
      button.append(el('span', 'cell-dot', record.native ? '●' : '○'), document.createTextNode(record.data ? '标准 QA 通过' : record.native ? '原生通过' : '尚未通过'));
      button.append(el('small', '', record.data ? 'DATA + REPLAY' : record.native ? 'NATIVE + AUDIT' : state.media.some((clip) => clip.task === item.id && clip.scene === place.id) ? 'DEBUG REPLAY' : 'IN VALIDATION'));
      button.onclick = () => { select(item.id, place.id); $('#replays').scrollIntoView({ behavior: 'smooth' }); }; td.append(button); row.append(td);
    }
    body.append(row);
  }
}

function select(taskId, sceneId) { state.selectedVideo = null; state.task = taskId; state.scene = sceneId; saveLocation(); renderNavigation(); renderCase(); renderMatrix(); }
function validate(data) {
  if (data.benchmarkAllowed !== false || ![4, 5].includes(data.tasks.length) || data.scenes.length !== 5 || data.cases.length !== data.tasks.length * data.scenes.length) throw new Error('Invalid benchmark admission or coverage snapshot');
  const pairs = new Set(data.cases.map((x) => `${x.task}:${x.scene}`)); if (pairs.size !== data.cases.length) throw new Error('Duplicate task-scene pairs');
  if (data.cases.some((x) => x.data && !x.native)) throw new Error('Data status lacks native evidence');
  if (data.cases.some((x) => x.data && (!x.replayVerified || !x.qualifiedFrames || !qualifiedSourceWitness(x)))) throw new Error('QA witness is incomplete');
  if (data.cases.filter((x) => x.native).length !== data.summary.native || data.cases.filter((x) => x.data).length !== data.summary.data) throw new Error('Snapshot counts disagree');
}

async function initialize() {
  state.latestExpertCases = [];
  const [dataResponse, mediaResponse] = await Promise.all([fetch('data/benchmark.json?v=15', { cache: 'no-store' }), fetch('data/media.json?v=15', { cache: 'no-store' }).catch(() => null)]);
  if (!dataResponse.ok) throw new Error('Snapshot unavailable'); const data = await dataResponse.json(); validate(data);
  if (mediaResponse?.ok) state.media = normalizeMedia(await mediaResponse.json());
  const towelResponse = await fetch('data/towel.json', { cache: 'no-store' });
  if (towelResponse.ok) {
    const towel = await towelResponse.json();
    if (towel.task.id !== 'towel' || towel.cases.length !== 5 || towel.media.length !== 5) throw new Error('Invalid towel coverage');
    data.tasks.push(towel.task); data.cases.push(...towel.cases);
    data.summary.total = data.cases.length;
    state.media.push(...normalizeMedia(towel.media));
    data.updatedAt = towel.updatedAt;
  } else if (towelResponse.status !== 404) throw new Error('Towel snapshot unavailable');
  const acceleratedResponse = await fetch('data/accelerated.json', { cache: 'no-store' }).catch(() => null);
  if (acceleratedResponse?.ok) {
    const extra = await acceleratedResponse.json();
    if (!Array.isArray(extra.media) || !Array.isArray(extra.cases)) throw new Error('Invalid accelerated replay overlay');
    const clips = normalizeMedia(extra.media);
    state.latestExpertCases = extra.cases;
    for (const update of extra.cases) {
      const target = data.cases.find((item) => item.task === update.task && item.scene === update.scene);
      const evidence = clips.find((item) => item.task === update.task && item.scene === update.scene && item.native_full_task_success && item.independent_audit_passed && item.complete_episode_preserved);
      if (!target || !evidence) throw new Error('Native update lacks complete audited evidence');
      Object.assign(target, update);
    }
    const videos = new Set(clips.map((item) => item.video));
    state.media = [...clips, ...state.media.filter((item) => !videos.has(item.video))];
    data.summary.native = data.cases.filter((item) => item.native).length;
    data.summary.data = data.cases.filter((item) => item.data).length;
    data.updatedAt = extra.updatedAt;
  }
  validate(data); state.data = data;
  const towelCases = data.cases.filter((item) => item.task === 'towel');
  if (towelCases.length) {
    const native = towelCases.filter((item) => item.native).length;
    const qualified = towelCases.filter((item) => item.data).length;
    $('#towel-coverage-note').textContent = `抹布两折已有 ${native}/${towelCases.length} 个场景通过原生整任务验收，${qualified}/${towelCases.length} 个场景通过完整标准 QA。完整视频与逐回合证据见下方。`;
    $('#towel-protocol-note').textContent = `抹布两折原生整任务 ${native}/${towelCases.length}，完整标准 QA ${qualified}/${towelCases.length}。各组合的专家、本体、工位与证据分别绑定。`;
  }
  document.querySelectorAll('[data-total]').forEach(node => { node.textContent = '/ ' + data.cases.length; });
  $('#task-total').textContent = String(data.tasks.length).padStart(2, '0');
  const acceleratedCount = data.cases.filter((item) =>
    acceleratedReplay(state.media.filter((clip) => clip.task === item.task && clip.scene === item.scene))
  ).length;
  const latestExperts = [...new Map([...(state.latestExpertCases || []), ...(data.tasks?.find(item => item.id === 'folder')?.assetUpdate?.candidateCases || [])].map(item => [`${item.task}/${item.scene}`, item])).values()];
  const latestNativeCount = latestExperts.filter(item => item.native).length;
  const latestQaCount = latestExperts.filter(item => currentExpertQaPassed(item, state.media)).length;
  const retainedQaCount = Math.max(0, data.cases.filter(item => item.data).length - latestQaCount);
  $('#accelerated-progress').textContent = `本轮专家：原生 ${latestNativeCount} / ${data.cases.length} · 完整 QA ${latestQaCount} / ${data.cases.length}。${retainedQaCount} 个组合沿用旧 QA 回合。完整视频实测 ≥2× ${acceleratedCount} / ${data.cases.length}。`;
  $('#native-count').textContent = data.summary.native; $('#data-count').textContent = data.summary.data; $('#native-meter').style.width = `${data.summary.native / data.cases.length * 100}%`; $('#data-meter').style.width = `${data.summary.data / data.cases.length * 100}%`;
  $('#protocol-native').textContent = `${data.summary.native} / ${data.cases.length} 已有原生验收回合`; $('#protocol-data').textContent = `${data.summary.data} / ${data.cases.length} 标准 QA 通过`;
  const date = new Date(data.updatedAt); $('#snapshot-time').textContent = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(date) + ' CST'; $('#snapshot-time').dateTime = data.updatedAt;
  $('#footer-revision').textContent = `SOURCE ${data.sourceRevision.slice(0, 8)} · ${data.checks}`;
  readLocation(); renderNavigation(); renderCase(); renderMatrix();
  window.parent.postMessage({type:'roborsr-dex1-current-summary', summary:{total:data.cases.length,native:data.cases.filter(item=>item.native).length,data:data.cases.filter(item=>item.data).length}},window.location.origin);
}

$('#play-button').addEventListener('click', toggleVideo); $('#large-play').addEventListener('click', toggleVideo); video.addEventListener('click', toggleVideo); video.addEventListener('play', updatePlaying); video.addEventListener('pause', updatePlaying); video.addEventListener('ended', updatePlaying);
video.addEventListener('loadedmetadata', () => { $('#video-seek').max = Number.isFinite(video.duration) ? String(video.duration) : '100'; $('#video-time').textContent = `${clock(video.currentTime)} / ${clock(video.duration)}`; });
video.addEventListener('timeupdate', () => { $('#video-seek').value = String(video.currentTime); $('#video-time').textContent = `${clock(video.currentTime)} / ${clock(video.duration)}`; });
video.addEventListener('error', () => { if (state.activeMedia) { $('#video-note').textContent = '视频文件暂时无法读取；验收状态请以快照记录为准。'; $('#large-play').hidden = true; } });
$('#video-seek').addEventListener('input', (event) => { video.currentTime = Number(event.target.value); }); $('#video-speed').addEventListener('change', (event) => { video.defaultPlaybackRate = video.playbackRate = Number(event.target.value); });
$('#replay-variant').addEventListener('change', (event) => { state.selectedVideo = event.target.value; renderVideo(); });
$('#debug-jump').addEventListener('click', () => { const failure = state.activeMedia?.failure_time_seconds; if (Number.isFinite(failure) && Number.isFinite(video.duration)) { video.pause(); video.currentTime = Math.max(0, Math.min(video.duration - 0.05, failure - 3)); } });
$('#fullscreen-button').addEventListener('click', async () => { try { if (document.fullscreenElement) await document.exitFullscreen(); else await $('#player').requestFullscreen(); } catch { toast('当前浏览器不支持全屏显示。'); } });
document.querySelectorAll('[data-camera]').forEach((button) => button.addEventListener('click', () => { state.camera = button.dataset.camera; updateCamera(); }));
document.querySelectorAll('[data-lang]').forEach((button) => button.addEventListener('click', () => { state.language = button.dataset.lang; if (state.data) renderInstructions(); }));
window.addEventListener('hashchange', () => { if (state.data && location.hash.startsWith('#task-')) { readLocation(); renderNavigation(); renderCase(); renderMatrix(); } });
initialize().catch((error) => { console.error(error); toast('验收快照未通过校验，暂不展示统计。请刷新重试。'); $('#snapshot-time').textContent = '快照不可用'; });

fetch('data/campaign.json?v=13', {cache:'no-store'}).then(r => { if (!r.ok) throw new Error('snapshot'); return r.json(); }).then(p => {
  $('#campaign-eval').textContent = p.evaluation_full_qa_passed + ' / ' + p.evaluation_target;
  $('#campaign-eval-detail').textContent = '已记录 ' + p.evaluation_recorded + ' 回合；原生及独立审计通过 ' + p.evaluation_native_passed + '，完整QA通过 ' + p.evaluation_full_qa_passed + '。未完成回合不计成功。';
  $('#campaign-train').textContent = p.training_qualified + ' / ' + p.training_first_wave_target;
  const running = (p.workers || []).filter(w => w.status === 'running_job' || w.status === 'starting_job');
  $('#campaign-workers').textContent = running.length + ' 组执行中';
  $('#campaign-time').textContent = '快照时间：' + p.updated_at + '。此页是发布时快照，后续结果另行同步。';
  const speedBox = $('#expert-speed-progress');
  if (speedBox) {
    speedBox.replaceChildren();
    speedBox.append(el('h3', '', '拧盖接触修复与实际提速复验'));
    speedBox.append(el('p', '', '夹紧瓶身的接触段采用每指最多0.1 mm/控制步。自由运动分别请求1×、2×、3×时序，由原规划器按速度和加速度限值重新规划。实际完成用时在原生回合结束后统计。'));
    const statuses = {waiting_idle_gpu:'等待空闲GPU', running_job:'原生/QA执行中', starting_job:'正在启动', succeeded:'已结束', failed:'未通过'};
    (p.speed_probes || []).forEach(probe => {
      speedBox.append(el('p', '', `请求 ${probe.requested_speed}× · ${statuses[probe.status] || probe.status} · ${probe.frames == null ? '待记录控制步' : probe.frames + ' 控制步 / ' + (probe.frames / 30).toFixed(2) + ' s'} · ${probe.full_qa_passed ? '完整QA通过' : probe.native_passed ? '原生通过，QA待完成' : '原生验收待完成'}`));
    });
    const nativeTrain = p.training_native_passed || 0;
    speedBox.append(el('p', '', `新布局训练探针已有 ${nativeTrain} 条原生及独立审计通过，完整QA合格 ${p.training_qualified} 条。资料夹的回放文件扫描故障已修复，续跑使用已保存的动作。`));
    (p.debug_media || []).forEach(item => {
      const link = el('a', 'text-link', item.clip_label + ' · ' + item.duration_seconds.toFixed(2) + ' s →');
      link.href = item.video; link.target = '_blank'; link.rel = 'noopener';
      speedBox.append(el('p', '', '')); speedBox.lastElementChild.append(link);
    });
  }
}).catch(() => { if ($('#campaign-workers')) $('#campaign-workers').textContent = '队列快照暂不可用'; });
