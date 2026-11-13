const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(__dirname + '/index.html', 'utf8');
const state = {username: 'member', name: 'Member', password: '12345678', ssh_public_key: 'ssh-ed25519 AAAA'};
const calls = [];
let failSSH = false;
const ctx = vm.createContext({
  ME: {username: 'owner', admin: true}, UI: {nu: {...state}}, USERS: [],
  newUserForm: () => ({}), render: () => {}, toast: () => {}, reportError: () => {}, confirm: () => true,
  esc: value => String(value).replaceAll('<', '&lt;'),
  $: selector => ({value: selector === '#nu-user' ? 'member' : selector === '#nu-name' ? 'Member' : '12345678'}),
  api: async (url, options) => {
    calls.push({url, options});
    if (url === '/api/users') return [{username: 'member'}];
    if (options?.method === 'PUT' && failSSH) throw new Error('bad key');
    return {members: {member: {enabled: true, effective: true, fingerprint: 'sample'}}};
  },
});
vm.runInContext(html.slice(html.indexOf('let MEMBER_SSH ='), html.indexOf('function viewUsers()')), ctx);
vm.runInContext(html.slice(html.indexOf('async function createUser()'), html.indexOf('async function editUser(')), ctx);
(async () => {
  await vm.runInContext('createUser()', ctx);
  assert.equal(calls[0].url, '/api/users');
  assert.equal(JSON.parse(calls[0].options.body).ssh_public_key, undefined);
  assert.equal(calls[1].url, '/api/member-ssh?username=member');
  assert.equal(JSON.parse(calls[1].options.body).public_key, state.ssh_public_key);
  assert.equal(JSON.parse(calls[1].options.body).gpu_access, true);
  await vm.runInContext("setMemberGPU('member', true)", ctx);
  assert.ok(calls.some(c => c.options?.body && JSON.parse(c.options.body).gpu_access === true));
  assert.match(ctx.UI.cred.text, /SSH/);
  failSSH = true; ctx.UI.nu = {...state};
  await vm.runInContext('createUser()', ctx);
  assert.equal(ctx.UI.sshUser, 'member');
  assert.match(ctx.UI.sshError, /bad key/);
  assert.equal(ctx.UI.cred.username, 'member');
  failSSH = false;
  await vm.runInContext('saveMemberSSH()', ctx);
  assert.equal(ctx.UI.sshUser, null);
  assert.equal(ctx.UI.sshBusy, false);
  await vm.runInContext("revokeMemberSSH('member')", ctx);
  assert.ok(calls.some(c => c.options?.method === 'DELETE'));
  const rendered = vm.runInContext("memberSSHCell({username: 'member'})", ctx);
  assert.match(rendered, /sample/); assert.match(rendered, /revokeMemberSSH/);
  console.log('SSH UI creation, partial failure, retry, status and revoke passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
