const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const html = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');
const source = html.slice(html.indexOf('// ---------- member workspaces ----------'), html.indexOf('// ---------- navigation ----------'));
const context = vm.createContext({
  ME: {username: 'owner', admin: true}, UI: {tab: 'workspace'}, USERS: [{username: 'owner', name: 'Owner'}],
  clearTimeout: () => {}, setTimeout: () => {},
  esc: (value) => String(value).replace(/[&<>"']/g, (character) => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[character])),
  ic: () => '', pageHead: () => '',
});
vm.runInContext(source, context);
vm.runInContext("WS_DATA = {files:[{name:'<img src=x>',directory:false,bytes:4}],jobs:[],proposals:[{id:'probe',kind:'task',target:'example',owner:'member',status:'pending',patch:{description:'<script>bad</script>'}}]}", context);
const administrator = vm.runInContext('viewWorkspace()', context);
assert.match(administrator, /通过并应用/);
assert.match(administrator, /&lt;img src=x&gt;/);
assert.doesNotMatch(administrator, /<script>bad/);
vm.runInContext("ME = {username:'member', admin:false, guest:false}", context);
const member = vm.runInContext('viewWorkspace()', context);
assert.doesNotMatch(member, /通过并应用/);
assert.match(member, /保存并运行 Python/);
assert.match(member, /提交审核/);
vm.runInContext('ME.guest = true', context);
const guest = vm.runInContext('viewWorkspace()', context);
assert.doesNotMatch(guest, /保存并运行 Python/);
assert.doesNotMatch(guest, />提交审核</);
console.log('workspace rendering, role controls and escaping passed');
