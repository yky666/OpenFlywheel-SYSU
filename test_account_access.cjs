const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {spawnSync} = require('node:child_process');

const html = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');
const context = vm.createContext({
  ME: {username: 'owner', admin: true}, UI: {},
  USERS: [
    {username: 'owner', name: 'Owner', approved: true, admin: true},
    {username: 'member', name: 'Member', approved: true},
    {username: 'pending', name: 'Pending', approved: false},
  ],
  SIM_ROLES: {member: 'Member', guest: 'Guest', admin: 'Admin'},
  DS_ROLES: {viewer: 'Viewer', admin: 'Admin'},
  SIM_ROLE_HINT: {member: ''}, DS_ROLE_HINT: {viewer: ''},
  newUserForm: () => ({username: '', name: '', password: '', sim: 'member', datasets: 'viewer'}),
  esc: String, ic: () => '', pageHead: () => '', opts: () => '', auditSection: () => '',
});
const start = html.indexOf('const simRole =');
const end = html.indexOf('// ---------- actions ----------', start);
vm.runInContext(html.match(/^const newUserForm = .*$/m)[0], context);
assert.equal(vm.runInContext('newUserForm().password', context), '12345678');
vm.runInContext(html.slice(start, end), context);
const rendered = vm.runInContext('viewUsers()', context);
const ownerRow = rendered.match(/<tr data-user="owner">[\s\S]*?<\/tr>/)[0];
const memberRow = rendered.match(/<tr data-user="member">[\s\S]*?<\/tr>/)[0];
const pendingRow = rendered.match(/<tr data-user="pending">[\s\S]*?<\/tr>/)[0];
assert.doesNotMatch(ownerRow, /setUserAccess/);
assert.match(memberRow, /setUserAccess\(this.closest\('tr'\).dataset.user, false\)/);
assert.match(memberRow, /停用账号/);
assert.match(pendingRow, /setUserAccess\(this.closest\('tr'\).dataset.user, true\)/);
assert.match(pendingRow, /启用账号/);
const scripts = [...html.matchAll(/<script([^>]*)>([\s\S]*?)<\/script>/g)];
for (const [, attributes, source] of scripts) {
  if (attributes.includes('importmap')) {
    JSON.parse(source);
    continue;
  }
  const result = spawnSync(process.execPath, ['--check', '--input-type=module'], {input: source, encoding: 'utf8'});
  assert.equal(result.status, 0, result.stderr);
}
console.log('account controls and page syntax passed');
